//! A scene as the shader reads it, see draw.metal. All that needs 64 bits is worked out here.

use crate::draw::shapes::{Drawn, Shapes, Triangle};
use crate::draw::texture::{Texture, Wrap};
use crate::draw::view::View;
use crate::load::read::{Alpha, Material};
use glam::{DVec2, DVec3, Vec2};

pub type Four = [f32; 4];

/// The part of the picture that is packed at once. Samples and tiles are counted from its first one.
#[derive(Clone, Copy)]
pub struct Block {
    pub from: [usize; 2],
    pub size: [usize; 2],
    /// Samples of the whole picture.
    pub whole: [usize; 2],
}

#[derive(Clone, Copy)]
#[repr(C)]
pub struct Tri {
    planes: [Four; 4],
    face: Four,
    right: Four,
    top: Four,
    corners: [u32; 3],
    part: u32,
}

#[derive(Clone, Copy, Default)]
#[repr(C)]
pub struct Tex {
    place: [u32; 4],
    kind: [u32; 4],
    turn: Four,
    offset: Four,
}

#[derive(Clone, Copy)]
#[repr(C)]
pub struct Part {
    alpha: f32,
    least: f32,
    bumps: f32,
    none: f32,
    first: [u32; 4],
    base: Tex,
    normal: Tex,
}

/// The triangles of a block that may be seen.
#[derive(Default)]
pub struct Faces {
    pub tris: Vec<Tri>,
    /// The number of each in `Shapes`, and whether its front looks away.
    pub from: Vec<(usize, bool)>,
    /// What is filled: three corners for each piece of a triangle, in the clip space of the block, and the number of the triangle.
    pub corners: Vec<[f32; 2]>,
    pub numbers: Vec<u32>,
    /// How many samples each piece may cover.
    pub samples: Vec<f64>,
}

fn four(v: DVec3, w: f64) -> Four {
    v.extend(w).as_vec4().to_array()
}

/// The depth of the GPU as 32 bits hold it best: near / z, so that nothing is too far away. A flat view may start at 0 and always ends, so it takes z
/// times a power of two, which loses nothing. Gives that power, or 0.
pub fn flat_scale(view: &View) -> f64 {
    if view.flat { (-view.far.clamp(1e-30, 1e30).log2().ceil()).exp2() } else { 0.0 }
}

impl Block {
    /// The middle of the block and half its size, in the units of `View::tall`.
    fn window(&self, view: &View) -> (DVec2, DVec2) {
        let [from, size, whole] = [self.from, self.size, self.whole].map(|s| DVec2::new(s[0] as f64, s[1] as f64));
        let half = DVec2::new(view.tall * whole.x / whole.y, view.tall);
        (((from * 2.0 + size) / whole - 1.0) * half * DVec2::new(1.0, -1.0), half * size / whole)
    }

    pub fn faces(&self, shapes: &Shapes, view: &View) -> Faces {
        // The grid is that of src/draw/fill.rs, so that corners that a file writes twice become one here too.
        let far = shapes.points.iter().map(|p| p.distance(view.eye) + view.eye.length()).filter(|d| d.is_finite()).fold(1e-100, f64::max);
        let grid = if crate::fault("gpu_grid") { f64::INFINITY } else { (40.0 - far.log2().ceil()).exp2() };
        let pixel = 2.0 * view.tall / self.whole[1] as f64;
        let mut out = Faces::default();
        for (number, triangle) in shapes.triangles.iter().enumerate() {
            let seen = triangle.points.map(|p| {
                let at = view.seen(shapes.points[p as usize]);
                let mut at = if grid.is_finite() { (at * grid).round() / grid } else { at };
                if crate::fault("gpu_corner") && p % 100 == 0 {
                    at.x += 0.1 * pixel * if view.flat { 1.0 } else { at.z };
                }
                at
            });
            let [a, b, c] = if view.flat { seen.map(|p| p.truncate().extend(1.0)) } else { seen };
            let edges = [b.cross(c), c.cross(a), a.cross(b)];
            let side = a.dot(edges[0]);
            let part = &shapes.parts[triangle.part as usize];
            let away = (side < 0.0) != crate::fault("gpu_sides");
            if !(side.abs() > 0.0 && side.is_finite()) || away && !part.material.double_sided {
                continue;
            }
            let points = self.clipped(view, seen);
            if points.len() < 3 {
                continue;
            }
            let (low, high) = points.iter().fold((DVec2::INFINITY, DVec2::NEG_INFINITY), |(low, high), p| (low.min(*p), high.max(*p)));
            let samples = (high.min(DVec2::ONE) - low.max(DVec2::NEG_ONE)).max(DVec2::ZERO).element_product() / 4.0 * (self.size[0] * self.size[1]) as f64;
            for k in 2..points.len() {
                out.corners.extend([points[0], points[k - 1], points[k]].map(|p| p.as_vec2().to_array()));
                out.numbers.push(out.tris.len() as u32);
                out.samples.push(samples);
            }
            out.tris.push(self.tri(view, shapes, triangle, seen, edges, side));
            out.from.push((number, side < 0.0));
        }
        out
    }

    /// The part of a triangle in and round the block, in its clip space. In 32 bits a corner far outside has too few digits for the edge that crosses it.
    fn clipped(&self, view: &View, seen: [DVec3; 3]) -> Vec<DVec2> {
        let (middle, half) = self.window(view);
        let deep = |p: DVec3| if view.flat { 1.0 } else { p.z };
        // Twice the block on each side, so that few triangles are cut. Nearer than half the near plane nothing is drawn.
        let sides: [&dyn Fn(DVec3) -> f64; 5] = [
            &|p| if view.flat { 1.0 } else { p.z - view.near / 2.0 },
            &|p| (middle.x + 2.0 * half.x) * deep(p) - p.x,
            &|p| p.x - (middle.x - 2.0 * half.x) * deep(p),
            &|p| (middle.y + 2.0 * half.y) * deep(p) - p.y,
            &|p| p.y - (middle.y - 2.0 * half.y) * deep(p),
        ];
        let mut points = seen.to_vec();
        for inside in sides {
            if points.iter().all(|p| inside(*p) >= 0.0) {
                continue;
            }
            let mut out = vec![];
            for (i, a) in points.iter().enumerate() {
                let b = points[(i + 1) % points.len()];
                if inside(*a) >= 0.0 {
                    out.push(*a);
                }
                if (inside(*a) >= 0.0) != (inside(b) >= 0.0) {
                    // Always from the same end, so that the triangle across the edge gets the same point.
                    let (p, q) = if a.to_array() < b.to_array() { (*a, b) } else { (b, *a) };
                    out.push(p.lerp(q, inside(p) / (inside(p) - inside(q))));
                }
            }
            points = out;
        }
        points.into_iter().map(|p| (p.truncate() / deep(p) - middle) / half).collect()
    }
}
