//! Draws a scene on the GPU: blocks that are packed at once, tiles of them, and short pieces of work, since the same GPU draws the screen.

use super::metal::{Buffer, Metal, Pass, Target};
use super::pack::{Block, Faces, Four, Part, flat_scale, four, lamps, wanted};
use crate::draw::light::Lights;
use crate::draw::shapes::{Drawn, Shapes};
use crate::draw::texture::{Picture, Texture, linear};
use crate::draw::view::View;
use crate::load::read::Material;
use glam::DVec3;
use rayon::prelude::*;
use std::cell::RefCell;
use std::ops::Range;
use std::sync::Arc;

/// Samples along a side: what 32 bits can count well enough, and what is drawn at once.
const BLOCK: usize = 16384;
const TILE: usize = 2048;
/// The most triangles in a piece of work, the most samples that they may cover together, and the most lamps on samples in a piece of light, where the
/// textures count as 8 lamps. No clock has a say, so the same command gives the same bytes.
const TRIANGLES: usize = 500_000;
const SAMPLES: f64 = 64e6;
const LAMPS: usize = 40_000_000;
/// The most lamps that one thread of the GPU works out one after the other, about 6 ms. Nothing can cut a thread but fewer of them.
const CHAIN: usize = 10_000;
/// The flag of a picture that cannot be decoded, as in draw.metal.
const BROKEN: u32 = 16;
/// What the GPU works out, by the names of `raw` and in the order of draw.metal. The rest is worked out here from the depth.
const TERMS: [&str; 8] = ["normal", "base", "metal", "rough", "diffuse", "specular", "emit", "light"];

pub struct Ask<'a> {
    pub shapes: &'a Shapes,
    pub view: &'a View,
    pub lights: &'a Lights,
    /// The light at the top and at the bottom where nothing is.
    pub ground: [DVec3; 2],
    pub exposure: f64,
    /// In pixels, and how many samples each has along a side.
    pub size: [usize; 2],
    pub smooth: usize,
    pub threads: usize,
}

/// The surface at a pixel.
pub struct Seen<'a> {
    pub drawn: &'a Drawn,
    pub distance: f64,
    pub position: DVec3,
    pub face: DVec3,
    /// What the GPU worked out, if it did.
    pub term: [f32; 3],
}

/// The number of the last of `TERMS`.
const LIGHT: u32 = TERMS.len() as u32;

/// `Tile` in draw.metal.
#[derive(Clone, Copy)]
#[repr(C)]
struct Tile {
    from: [f32; 2],
    depths: [f32; 2],
    scale: [f32; 2],
    shift: [f32; 2],
    origin: [u32; 2],
    wide: u32,
    smooth: u32,
    axes: [Four; 3],
    lens: Four,
    ground: Four,
    step: Four,
    show: u32,
    first: u32,
    lamps: u32,
    layer: u32,
    pictures: u32,
    none: [u32; 3],
}

/// The kernels of light.metal.
const KERNELS: [&str; 3] = ["terms", "picture", "over"];
/// What is filled or lit, as in draw.metal.
const ALL: u32 = 0;
const SOLID: u32 = 1;
const FIRST: u32 = 2;
const MORE: u32 = 3;

/// What is wanted of the samples.
#[derive(Clone, Copy)]
enum Want<'a> {
    /// Terms of all pixels, or of one.
    Terms(&'a [String], Option<[usize; 2]>),
    Picture,
}

/// A part of a tile that is done: where its first sample is in the picture and in the tile, and how many columns and rows it has.
struct Done<'t> {
    from: [usize; 2],
    origin: [usize; 2],
    area: [usize; 2],
    target: &'t Target,
    faces: &'t Faces,
}

/// What stays from one picture to the next. Triangles do not, since they would grow stale.
struct Gpu {
    metal: Metal,
    /// From stored colours to linear light, for 8 bits and then for 16.
    curve: Buffer,
    texels: Buffer,
    pictures: Vec<Loaded>,
}

/// A picture and where it is in `Gpu::texels`, or why it is not. It is held, so no other can take its place in memory.
type Loaded = (Arc<Picture>, Result<[u32; 4], String>);

thread_local!(static KEPT: RefCell<Option<Gpu>> = const { RefCell::new(None) });

fn with<T>(work: impl FnOnce(&mut Gpu) -> Result<T, String>) -> Result<T, String> {
    KEPT.with_borrow_mut(|kept| match kept {
        Some(gpu) => work(gpu),
        None => work(kept.insert(Gpu::new()?)),
    })
}

/// Gives `each` the number of a term in `show`, and the column and the row of a pixel that sees something, in any order. `only` asks for one pixel.
pub fn surfaces<'a>(ask: &Ask<'a>, show: &[String], only: Option<[usize; 2]>, mut each: impl FnMut(usize, [usize; 2], Seen<'a>)) -> Result<(), String> {
    with(|gpu| {
        gpu.tiles(ask, Want::Terms(show, only), |term, done| {
            for (x, y) in (0..done.area[1]).flat_map(|y| (0..done.area[0]).map(move |x| (x, y))) {
                let at = [done.from[0] + x, done.from[1] + y];
                if let Some(seen) = seen(ask, done, (done.origin[1] + y) * done.target.row + done.origin[0] + x, at) {
                    each(term, at, seen);
                }
            }
        })
    })
}

/// Red, green and blue of each pixel.
pub fn picture(ask: &Ask) -> Result<Vec<u8>, String> {
    let mut out = vec![0; ask.size[0] * ask.size[1] * 3];
    with(|gpu| {
        gpu.tiles(ask, Want::Picture, |_, done| {
            let ([x, y], [width, height], row) = (done.from.map(|n| n / ask.smooth), done.area.map(|n| n / ask.smooth), done.target.row / ask.smooth);
            for i in 0..height {
                let to = &mut out[((y + i) * ask.size[0] + x) * 3..][..width * 3];
                for (to, word) in to.chunks_exact_mut(3).zip(&done.target.out()[i * row..]) {
                    to.copy_from_slice(&word.to_le_bytes()[..3]);
                }
            }
        })
    })?;
    Ok(out)
}

/// Do these names of `raw`, or a finished picture, need the colours of a surface, and its direction?
fn shows(show: Option<&[String]>) -> (bool, bool) {
    let any = |names: &[&str]| show.is_none_or(|show| show.iter().any(|n| names.contains(&n.as_str())));
    (any(&TERMS[1..]), any(&["normal", "diffuse", "specular", "light"]))
}

/// The textures of a material that these names, or a finished picture, may need, with either renderer.
pub fn textures<'a>(material: &'a Material, show: Option<&[String]>) -> [Option<&'a Texture>; 5] {
    let (painted, bent) = shows(show);
    wanted(material, painted, bent)
}

impl Gpu {
    fn new() -> Result<Gpu, String> {
        let mut source = concat!(include_str!("draw.metal"), include_str!("light.metal")).to_string();
        while let Some((before, (name, after))) = source.split_once("FAULT(").and_then(|(b, a)| Some((b, a.split_once(')')?))) {
            source = format!("{before}{}{after}", crate::fault(&format!("gpu_{name}")));
        }
        let metal = Metal::new(&source, KERNELS)?;
        let curve: Vec<f32> = [255, 65535].iter().flat_map(|most| (0..=*most).map(|i| linear(f64::from(i) / f64::from(*most)) as f32)).collect();
        Ok(Gpu { curve: metal.buffer(&curve)?, texels: metal.buffer::<u32>(&[])?, metal, pictures: vec![] })
    }

    /// Brings the pictures to the GPU, if they are not the ones that are there.
    fn load(&mut self, wanted: Vec<Arc<Picture>>, threads: usize) -> Result<(), String> {
        if wanted.len() == self.pictures.len() && wanted.iter().zip(&self.pictures).all(|(a, (b, _))| Arc::ptr_eq(a, b)) {
            return Ok(());
        }
        // The ones before go first, so that never both are there.
        let first = std::mem::take(&mut self.pictures).is_empty();
        if !crate::fault("gpu_stale") {
            self.texels = self.metal.buffer::<u32>(&[])?;
        }
        // Decoding takes longer than drawing, and each picture keeps what it decoded.
        let pool = rayon::ThreadPoolBuilder::new().num_threads(threads).build().map_err(|e| format!("cannot start {threads} threads: {e}"))?;
        pool.install(|| wanted.par_iter().for_each(|p| _ = p.count()));
        // Straight into the memory of the GPU: a copy on the way there would take as much again.
        let (mut pictures, mut at) = (vec![], 0);
        let texels = self.metal.words(wanted.iter().map(|p| p.count()).sum(), |out| {
            for picture in wanted {
                pictures.push((picture.clone(), picture.words(out, at)));
                at += picture.count();
            }
        })?;
        if !crate::fault("gpu_stale") || first {
            self.texels = texels;
        }
        self.pictures = pictures;
        Ok(())
    }

    /// Draws the picture and gives `done` each tile, for each term that is wanted.
    fn tiles(&mut self, ask: &Ask, want: Want, mut done: impl FnMut(usize, &Done)) -> Result<(), String> {
        let shapes = ask.shapes;
        let show = if let Want::Terms(show, _) = want { Some(show) } else { None };
        let bent = shows(show).1;
        let mut pictures: Vec<Arc<Picture>> = vec![];
        for texture in shapes.parts.iter().flat_map(|p| textures(&p.material, show)).flatten() {
            if !pictures.iter().any(|p| Arc::ptr_eq(p, &texture.picture)) {
                pictures.push(texture.picture.clone());
            }
        }
        self.load(pictures, ask.threads)?;
        let place = |texture: &Texture| {
            let number = self.pictures.iter().position(|(p, _)| Arc::ptr_eq(p, &texture.picture)).expect("all are loaded");
            (self.pictures[number].1.clone().unwrap_or([0, 0, 0, BROKEN]), number)
        };
        let (mut parts, mut uv, mut colors) = (vec![], vec![], vec![]);
        for part in &shapes.parts {
            let firsts: Vec<usize> = part.uv.iter().map(|set| (uv.len(), uv.extend_from_slice(set)).0).collect();
            parts.push(Part::new(part, textures(&part.material, show), &firsts, colors.len(), place));
            colors.extend_from_slice(&part.colors);
        }
        let bend = |i: usize| [four(shapes.normals[i].normalize_or_zero(), 0.0), four(shapes.tangents[i].normalize_or_zero(), shapes.hands[i])];
        let bends: Vec<[Four; 2]> = (0..if bent { shapes.points.len() } else { 0 }).map(bend).collect();
        let (parts, uv, colors, bends) = (self.metal.buffer(&parts)?, self.metal.buffer(&uv)?, self.metal.buffer(&colors)?, self.metal.buffer(&bends)?);
        let lamps = self.metal.buffer(&lamps(ask.lights, ask.view))?;

        let (whole, side) = (ask.size.map(|s| s * ask.smooth), BLOCK / ask.smooth * ask.smooth);
        let only = if let Want::Terms(_, only) = want { only } else { None };
        for from in corners(whole, side).filter(|from| holds(*from, side, only)) {
            let block = Block { from, size: [0, 1].map(|i| (whole[i] - from[i]).min(side)), whole };
            let faces = block.faces(shapes, ask.view);
            let tris = self.metal.buffer(&faces.tris)?;
            let [all, clear] = faces.strips.each_ref().map(|s| Ok::<_, String>([self.metal.buffer(&s.corners)?, self.metal.buffer(&s.numbers)?]));
            let ([corners, numbers], [clear_corners, clear_numbers]) = (all?, clear?);
            let buffers = [&tris, &parts, &uv, &colors, &self.texels, &bends, &self.curve, &lamps, &corners, &numbers, &clear_corners, &clear_numbers];
            self.block(ask, want, &block, &faces, &buffers, &mut done)?;
        }
        Ok(())
    }

    fn block(&self, ask: &Ask, want: Want, block: &Block, faces: &Faces, buffers: &[&Buffer; 12], done: &mut impl FnMut(usize, &Done)) -> Result<(), String> {
        let side = TILE / ask.smooth * ask.smooth;
        let size = block.size.map(|s| s.min(side));
        let (show, only) = if let Want::Terms(show, only) = want { (show, only.map(|p| [p[0] - block.from[0], p[1] - block.from[1]])) } else { (&[][..], None) };
        let show: Vec<u32> = show.iter().map(|name| TERMS.iter().position(|t| t == name).map_or(0, |i| i as u32 + 1)).collect();
        let room = if matches!(want, Want::Picture) {
            1
        } else if show.iter().any(|s| *s > 0) {
            3
        } else {
            0
        };
        let (pictures, picture) = (self.pictures.len(), matches!(want, Want::Picture));
        // Two more marks: the most layers of a sample, and whether they were not as many as counted.
        let clear = !faces.strips[1].numbers.is_empty() && (picture || show.contains(&LIGHT));
        // The finished picture lights all samples of a pixel in one thread. With many lamps each sample is lit by itself, as those with layers are.
        let layers = clear || picture && ask.lights.lamps.len() * ask.smooth * ask.smooth > CHAIN;
        let mut target = self.metal.target(size, room, pictures + 2, layers)?;
        let broken = self.pictures.iter().any(|p| p.1.is_err());
        for (number, from) in corners(block.size, side).enumerate().filter(|(_, from)| holds(*from, side, only)) {
            if number == 1 && crate::fault("gpu_tile") {
                continue;
            }
            // Only what is part of the picture, since nothing else would be counted from 0.
            let size = [0, 1].map(|i| (block.size[i] - from[i]).min(side));
            // One pixel is drawn like the whole tile, so it sees what it sees there, but no other is asked about.
            let (origin, area) = match only {
                Some(p) => ([p[0] - from[0], p[1] - from[1]], [1, 1]),
                None => ([0, 0], size),
            };
            let mut tile = Tile { pictures: pictures as u32, ..tile(ask, block, from, size, target.row) };
            let pieces = faces.strips.each_ref().map(|s| pieces(&s.samples, (size[0] * size[1]) as f64));
            let fill = |target: &mut Target, tile: &Tile, layer: bool, onto: usize| {
                // The larger depth is the nearer one, but not in a flat view, and layers start with the farthest.
                let smaller = (ask.view.flat != crate::fault("gpu_farther")) != layer;
                let strip = 8 + 2 * usize::from(layer);
                let buffers = [&buffers[..8], &buffers[strip..strip + 2]].concat();
                pieces[usize::from(layer)]
                    .iter()
                    .enumerate()
                    .try_for_each(|(i, piece)| self.metal.fill(target, tile, Pass { buffers: &buffers, triangles: piece.clone(), first: i == 0, smaller, layer, onto, size }))
            };
            if layers {
                tile.layer = SOLID;
                fill(&mut target, &tile, false, 0)?;
                self.light(2, &mut target, 0, &mut tile, buffers, origin, area)?;
                target.clear(pictures);
                tile.layer = FIRST;
                fill(&mut target, &tile, true, 1)?;
                let most = target.marks()[pictures] as usize;
                // The count ends this, and it can never be above the number of triangles.
                if most > faces.strips[1].numbers.len() {
                    return Err(format!("the GPU counts {most} layers of {} see-through surfaces", faces.strips[1].numbers.len()));
                }
                for layer in 0..most.saturating_sub(crate::fault("gpu_last_layer").into()) {
                    let onto = (layer + 1) % 2;
                    if layer > 0 {
                        tile.layer = MORE;
                        fill(&mut target, &tile, true, onto)?;
                    }
                    let swapped = crate::fault("gpu_layers_swapped") && most > 1;
                    let lit: &[usize] = match layer {
                        0 if swapped || crate::fault("gpu_layer") => &[],
                        1 if swapped => &[0, 1],
                        _ => &[onto],
                    };
                    for onto in lit {
                        self.light(2, &mut target, *onto, &mut tile, buffers, origin, area)?;
                    }
                }
            }
            if !layers || !picture {
                tile.layer = ALL;
                fill(&mut target, &tile, false, 0)?;
            }
            tile.layer = if layers { SOLID } else { ALL };
            let mut give = |term, target: &Target| done(term, &Done { from: [0, 1].map(|i| block.from[i] + from[i] + origin[i]), origin, area, target, faces });
            if picture {
                self.light(1, &mut target, 0, &mut tile, buffers, origin, area)?;
                give(0, &target);
            }
            for (term, show) in show.iter().enumerate() {
                tile.show = *show;
                // Without a term there is only to see which broken pictures are needed, and once is enough.
                if *show > 0 || broken && term == 0 {
                    self.light(0, &mut target, 0, &mut tile, buffers, origin, area)?;
                }
                give(term, &target);
            }
        }
        if target.marks()[pictures + 1] > 0 {
            return Err("the GPU did not draw as many layers as it counted".into());
        }
        let broken = target.marks().iter().zip(&self.pictures).find_map(|(mark, (picture, place))| Some((picture.number, place.as_ref().err().filter(|_| *mark > 0)?)));
        broken.map_or(Ok(()), |(number, why)| Err(format!("image {number} cannot be decoded: {why}")))
    }

    /// Runs a kernel over a part of a tile, in pieces of some rows.
    #[allow(clippy::too_many_arguments)]
    fn light(&self, kernel: usize, target: &mut Target, from: usize, tile: &mut Tile, buffers: &[&Buffer; 12], [x, y]: [usize; 2], area: [usize; 2]) -> Result<(), String> {
        // The first counts samples and the second pixels.
        let side = if kernel == 1 { tile.smooth as usize } else { 1 };
        let [width, height] = area.map(|n| n / side);
        let every = tile.lamps;
        // Only light needs the lamps, and that of a finished picture is there if they are many.
        let lit = kernel == 2 || kernel == 0 && [5, 6, LIGHT].contains(&tile.show) && !(tile.show == LIGHT && tile.layer > ALL);
        for first in (0..if lit { every.max(1) } else { 1 }).step_by(CHAIN) {
            (tile.first, tile.lamps) = (first, if lit { every.min(first + CHAIN as u32) } else { every });
            let rows = (LAMPS / (area[0] * side * ((tile.lamps - first) as usize + 8))).max(1);
            for row in (0..height).step_by(rows) {
                tile.origin = [x as u32, (y + row) as u32];
                self.metal.run(kernel, target, from, tile, &buffers[..8], [width, rows.min(height - row)])?;
            }
        }
        (tile.first, tile.lamps) = (0, every);
        Ok(())
    }
}

fn tile(ask: &Ask, block: &Block, from: [usize; 2], size: [usize; 2], row: usize) -> Tile {
    let (view, [x, y], [w, h], [wide, high]) = (ask.view, from.map(|n| n as f64), size.map(|n| n as f64), block.size.map(|n| n as f64));
    let depths = if view.flat { [view.near, view.far].map(|z| z * flat_scale(view)) } else { [view.near / view.far, 1.0] };
    let first = [0, 1].map(|i| block.from[i] + from[i]);
    let (right, up) = view.at(block.whole[0], block.whole[1], first[0], first[1]);
    let next = 2.0 * view.tall / block.whole[1] as f64;
    let step = (ask.ground[1] - ask.ground[0]) / ask.size[1] as f64;
    Tile {
        from: [x as f32, y as f32],
        depths: depths.map(|d| d as f32),
        scale: [wide / w, high / h].map(|n| n as f32),
        shift: [(wide - 2.0 * x - w) / w, (h - high + 2.0 * y) / h].map(|n| n as f32),
        origin: [0, 0],
        wide: row as u32,
        smooth: ask.smooth as u32,
        axes: [four(view.right, view.flat.into()), four(view.up, ask.lights.ambient), four(view.forward, if view.flat { 1.0 / flat_scale(view) } else { view.near })],
        lens: [right, up, next, -next].map(|n| n as f32),
        ground: four(ask.ground[0] + step * ((first[1] / ask.smooth) as f64 + 0.5), ask.exposure / (ask.smooth * ask.smooth) as f64),
        step: four(step, 0.0),
        show: 0,
        first: 0,
        lamps: ask.lights.lamps.len() as u32,
        layer: ALL,
        pictures: 0,
        none: [0; 3],
    }
}

/// What the GPU says of a sample, and the rest as in `Frame::surface`.
fn seen<'a>(ask: &Ask<'a>, done: &Done, at: usize, [x, y]: [usize; 2]) -> Option<Seen<'a>> {
    let [number, depth] = [0, 1].map(|i| done.target.hits()[at * 2 + i]);
    let (shapes, view, (triangle, away)) = (ask.shapes, ask.view, done.faces.from[number.checked_sub(1)? as usize]);
    let depth = f64::from(f32::from_bits(depth));
    let depth = if view.flat { depth / flat_scale(view) } else { view.near / depth };
    let triangle = &shapes.triangles[triangle];
    let [a, b, c] = triangle.points.map(|p| shapes.points[p as usize]);
    let (x, y) = view.at(ask.size[0], ask.size[1], x, y);
    Some(Seen {
        drawn: &shapes.parts[triangle.part as usize],
        distance: view.distance(x, y, depth),
        position: view.place(x, y, depth),
        face: (b - a).cross(c - a).normalize_or_zero() * if away { -1.0 } else { 1.0 },
        term: [0, 1, 2].map(|i| done.target.out().get(at * 3 + i).map_or(0.0, |n| f32::from_bits(*n))),
    })
}

/// The first sample of each square of so many a side.
fn corners(size: [usize; 2], side: usize) -> impl Iterator<Item = [usize; 2]> {
    (0..size[1]).step_by(side).flat_map(move |y| (0..size[0]).step_by(side).map(move |x| [x, y]))
}

/// Is this pixel in the square, or is no single one asked for?
fn holds(from: [usize; 2], side: usize, only: Option<[usize; 2]>) -> bool {
    only.is_none_or(|p| (0..2).all(|i| (from[i]..from[i] + side).contains(&p[i])))
}

/// Cuts the triangles into pieces of work, in their order. There is always one, which empties the tile.
fn pieces(samples: &[f64], tile: f64) -> Vec<Range<usize>> {
    let (mut out, mut start, mut sum) = (vec![], 0, 0.0);
    for (i, n) in samples.iter().enumerate() {
        if i - start == TRIANGLES || sum > SAMPLES {
            out.push(start..i);
            (start, sum) = (i, 0.0);
        }
        sum += n.min(tile);
    }
    out.push(start..samples.len());
    out
}
