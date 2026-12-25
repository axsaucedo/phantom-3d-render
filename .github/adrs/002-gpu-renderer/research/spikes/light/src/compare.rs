//! Pixel by pixel: what the GPU gives, what e3d gives, and whether the difference is within the limit.

use crate::limit::{Asker, TERMS, Want};
use crate::scene::{Ask, Pictures, Tri, pose};
use crate::{Case, gpu::{Gpu, Program}};
use e3d::draw::texture::{encoded, linear};
use e3d::draw::{fill::Frame, light::Lights, shapes::Shapes, view::View};
use e3d::show::look::{GROUND_BOTTOM, GROUND_TOP};
use glam::DVec3;
use std::collections::HashMap;

/// Of the finished picture. The terms are compared at each of the 2 by 2 points of its pixels.
pub const SIZE: [usize; 2] = [640, 400];
pub const POINTS: [usize; 2] = [SIZE[0] * 2, SIZE[1] * 2];

/// The answer of e3d for a scene, which every variant of the shader is compared with.
pub struct Truth {
    /// The number of the triangle and what e3d gives there.
    pixels: Vec<Option<(usize, Want)>>,
    /// The colours from 0 to 255 that are not rounded yet, and how far they may be off.
    picture: Vec<([f64; 3], [f64; 3])>,
    pub shapes: Shapes,
    pub view: View,
    pub ambient: f64,
}

/// One term of one scene.
#[derive(Default, Clone)]
pub struct Row {
    /// The difference and the pixel, the largest last.
    pub off: Vec<(f64, usize)>,
    pub limits: Vec<f64>,
    /// Pixels over the limit, and the largest share of the limit.
    pub over: usize,
    pub worst: (f64, usize),
}

pub struct Found {
    pub rows: Vec<Row>,
    pub hit: usize,
    pub same: usize,
    /// Another triangle of the same node at the same depth, and those of them that are over a limit.
    pub beside: usize,
    pub beside_over: usize,
    /// How many pixels of the finished picture differ by 0, 1, 2 and so on in 8 bits, where all points see the same triangles.
    pub steps: [usize; 256],
    /// Those of them that are over the limit, and how many pixels see another triangle somewhere.
    pub wrong: usize,
    pub other: usize,
}

pub fn ground() -> [DVec3; 2] {
    [GROUND_TOP, GROUND_BOTTOM].map(|c| DVec3::from(c.map(|c| linear(f64::from(c) / 255.0))))
}

impl Truth {
    pub fn of(gpu: &Gpu, case: &Case, pictures: &Pictures) -> Truth {
        let globals = case.tree.globals();
        let (shapes, view) = case.shapes(&globals, POINTS);
        let lights = Lights::of(&case.tree, &globals, view.forward, None);
        let lamps: Vec<usize> = case.tree.order().into_iter().filter(|n| case.tree.nodes[*n].light.is_some()).collect();
        let ambient = if lamps.is_empty() { 0.3 } else { 0.0 };
        let lamp = lamps.iter().map(|n| globals[*n].w_axis.truncate().distance(view.eye)).fold(0.0, f64::max);
        let ask = Ask { size: POINTS, smooth: 1, ambient, ground: ground(), on: &[] };
        let tris = pose(gpu, &case.tree, &globals, &shapes, &view, pictures, &ask).tris;
        let numbers: HashMap<[u32; 3], usize> = tris.iter().enumerate().rev().map(|(i, t)| (t.corners, i)).collect();
        let frame = Frame::new(&shapes, &view, POINTS[0], POINTS[1], 16);
        let asker = Asker { frame: &frame, lights: &lights, ambient, lamp, plain: Asker::plain(false), unlit: Asker::plain(true) };
        let mut pixels = vec![];
        for band in 0..frame.bands() {
            for (i, hit) in frame.band(band).nearest().iter().enumerate() {
                let (x, y) = (i % POINTS[0], band * 16 + i / POINTS[0]);
                pixels.push(frame.surface(x, y, hit).map(|s| {
                    let number = numbers[&s.place.corners];
                    (number, asker.want(&tris[number], hit, x, y))
                }));
            }
        }

        let [top, bottom] = ground();
        let mut sums = vec![(DVec3::ZERO, 0.0); SIZE[0] * SIZE[1]];
        for (i, pixel) in pixels.iter().enumerate() {
            let (x, y) = (i % POINTS[0] / 2, i / POINTS[0] / 2);
            let (light, limit) = pixel.as_ref().map_or((top.lerp(bottom, (y as f64 + 0.5) / SIZE[1] as f64), 1e-6), |(_, w)| (DVec3::from_slice(&w.value[21..]), w.limit[9]));
            let sum = &mut sums[y * SIZE[0] + x];
            *sum = (sum.0 + light / 4.0, sum.1 + limit / 4.0);
        }
        let curve = |c: f64| encoded(c.clamp(0.0, 1.0)) * 255.0;
        let of = |(sum, limit): (DVec3, f64)| {
            let sum = sum.to_array();
            // The power function of the shader may be 16 of its last digits off.
            (sum.map(curve), sum.map(|c| (curve(c + limit) - curve(c)).max(curve(c) - curve(c - limit)) + 255.0 * 32.0 / (1u64 << 24) as f64))
        };
        let picture = sums.into_iter().map(of).collect();
        drop(frame);
        Truth { pixels, picture, shapes, view, ambient }
    }

    pub fn compare(&self, gpu: &Gpu, case: &Case, pictures: &Pictures, program: &Program, on: &[&str]) -> Found {
        let globals = case.tree.globals();
        let [w, h] = POINTS;
        let ask = |smooth| Ask { size: POINTS.map(|s| s / smooth), smooth, ambient: self.ambient, ground: ground(), on };
        let one = pose(gpu, &case.tree, &globals, &self.shapes, &self.view, pictures, &ask(1));
        let out = gpu.room(w * h * 104);
        gpu.draw(program, &one.buffers, one.tris.len(), POINTS, 1, true, 200, &out, None);
        let got: Vec<[f32; 26]> = gpu.read(&out, w * h);

        let node = |t: &Tri| self.shapes.parts[t.part as usize].node;
        let mut found = Found { rows: vec![Row::default(); TERMS.len()], hit: 0, same: 0, beside: 0, beside_over: 0, steps: [0; 256], wrong: 0, other: 0 };
        for (i, (want, got)) in self.pixels.iter().zip(&got).enumerate() {
            let Some((number, want)) = want else { continue };
            found.hit += 1;
            let there = got[0].to_bits() as usize;
            if there == 0 || node(&one.tris[there - 1]) != node(&one.tris[*number]) {
                continue;
            }
            let far = want.value[0];
            let off = |(_, from, to): (&str, usize, usize)| (from..to).map(|k| (f64::from(got[k + 1]) - want.value[k]).abs()).fold(0.0, |a, b| if b.is_nan() { f64::INFINITY } else { a.max(b) });
            if there - 1 != *number {
                if off(TERMS[0]) <= want.limit[0] {
                    found.beside += 1;
                    found.beside_over += usize::from(TERMS.iter().zip(want.limit).any(|(t, limit)| off(*t) > limit));
                }
                continue;
            }
            found.same += 1;
            for (k, term) in TERMS.iter().enumerate() {
                let (off, limit, row) = (off(*term), want.limit[k], &mut found.rows[k]);
                let size = if k < 2 { far } else { want.value[term.1..term.2].iter().fold(1.0, |a: f64, b| a.max(b.abs())) };
                row.off.push((off / size, i));
                row.limits.push(limit / size);
                row.over += usize::from(off > limit);
                row.worst = if off / limit > row.worst.0 { (off / limit, i) } else { row.worst };
            }
        }

        let two = pose(gpu, &case.tree, &globals, &self.shapes, &self.view, pictures, &ask(2));
        let out = gpu.room(w * h);
        gpu.draw(program, &two.buffers, two.tris.len(), POINTS, 2, false, 100, &out, None);
        for (i, ((want, limit), color)) in self.picture.iter().zip(gpu.read::<[u8; 3]>(&out, w * h / 4)).enumerate() {
            let first = i / SIZE[0] * 2 * w + i % SIZE[0] * 2;
            let same = |p: usize| got[p][0].to_bits() as usize == self.pixels[p].as_ref().map_or(0, |(n, _)| n + 1);
            if ![0, 1, w, w + 1].iter().all(|p| same(first + p)) {
                found.other += 1;
                continue;
            }
            let off = |k: usize| (want[k] - f64::from(color[k])).abs();
            found.steps[(0..3).map(|k| (want[k].round() - f64::from(color[k])).abs() as usize).max().unwrap()] += 1;
            found.wrong += usize::from((0..3).any(|k| off(k) > 0.5 + limit[k]));
        }
        found
    }
}
