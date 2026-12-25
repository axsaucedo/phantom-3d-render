//! What e3d gives for a triangle at a place in 64 bits, and how far 32 bits may be from it.
//!
//! A limit comes from the rounding and not from what was measured. Each step in 32 bits rounds to 1 part in 2^24. The errors of the first
//! steps are carried on by asking e3d itself how much its answer changes when what goes in is moved by that much.

use crate::scene::{Hit, Scene};
use e3d::draw::fill::{self, Frame, Surface};
use e3d::draw::shapes::{Drawn, Shapes, Triangle};
use e3d::draw::surface::{Paint, Place};
use e3d::draw::texture::{Texture, Wrap};
use e3d::draw::view::View;
use e3d::load::read::{Alpha, Material};
use glam::{DVec2, DVec3, DVec4, Vec4Swizzles};
use std::sync::LazyLock;

/// The rounding of 32 bits, counted twice. That is the margin.
pub const U: f64 = 2.0 / (1u64 << 24) as f64;

/// The arrays of `raw` without node, and which numbers of a `Want` they are.
pub const TERMS: [(&str, usize, usize); 11] = [
    ("depth", 0, 1),
    ("position", 1, 4),
    ("face", 4, 7),
    ("normal", 7, 10),
    ("base", 10, 13),
    ("metal", 13, 14),
    ("rough", 14, 15),
    ("diffuse", 15, 18),
    ("specular", 18, 21),
    ("emit", 21, 24),
    ("light", 24, 27),
];
pub const LIGHT: usize = 10;

/// What a surface has at a place. Its light is that of the surface alone, before anything in front or behind is mixed in.
#[derive(Clone, Copy)]
pub struct Want {
    pub value: [f64; 27],
    pub limit: [f64; 11],
    pub alpha: (f64, f64),
}

impl Want {
    pub fn light(&self) -> DVec3 {
        DVec3::from_slice(&self.value[24..])
    }
}

/// A surface seen from its front, by which e3d tells what its light makes of numbers of our choice.
static ANY: LazyLock<(Frame<'static>, fill::Hit)> = LazyLock::new(|| {
    let points = [DVec3::new(-9.0, -9.0, -1.0), DVec3::new(9.0, -9.0, -1.0), DVec3::new(0.0, 9.0, -1.0)];
    let shapes = Shapes {
        points: points.into(),
        normals: vec![DVec3::ZERO; 3],
        tangents: vec![DVec3::ZERO; 3],
        hands: vec![1.0; 3],
        triangles: vec![Triangle { points: [0, 1, 2], part: 0 }],
        parts: vec![plain()],
    };
    let view = View::looking(DVec3::ZERO, DVec3::NEG_Z, 45.0).unwrap();
    let frame = Frame::new(Box::leak(Box::new(shapes)), Box::leak(Box::new(view)), 1, 1, 1);
    let hit = frame.band(0).nearest()[0];
    (frame, hit)
});

fn plain() -> Drawn {
    let material = Material {
        name: None,
        base: [1.0; 4],
        base_texture: None,
        metal: 0.0,
        rough: 1.0,
        rough_texture: None,
        normal_texture: None,
        normal_scale: 1.0,
        occlusion_texture: None,
        occlusion: 0.0,
        emit: DVec3::ZERO,
        emit_texture: None,
        unlit: false,
        double_sided: true,
        alpha: Alpha::Opaque,
    };
    Drawn { node: 0, material: material.into(), first: 0, uv: vec![], colors: vec![] }
}

/// A triangle as 32 bits hold it: the three planes with only their shares left, counted from a sample near it, and directions on it.
struct Tri {
    planes: [DVec3; 3],
    from: DVec2,
    right: DVec3,
    top: DVec3,
}

impl Scene {
    fn tri(&self, face: usize) -> Tri {
        let f = &self.faces[face];
        let t = &self.shapes.triangles[f.triangle];
        let part = &self.shapes.parts[t.part as usize];
        let (w, h, tall) = (self.size.x, self.size.y, self.view.tall);
        let (wide, a) = (tall * w / h, f.seen[0]);
        let flat = a.truncate() / if self.view.flat { 1.0 } else { a.z };
        // From the corner of the picture a thin triangle loses digits.
        let from = if self.view.flat || a.z > self.view.near {
            ((flat / DVec2::new(wide, tall) * DVec2::new(1.0, -1.0) + 1.0) * self.size / 2.0).round().clamp(DVec2::ZERO, self.size)
        } else {
            DVec2::ZERO
        };
        let planes = f.edges.map(|e| {
            let (x, y) = (e.x * 2.0 * wide / w, -e.y * 2.0 * tall / h);
            DVec3::new(x, y, e.y * tall - e.x * wide + e.z + x * from.x + y * from.y)
        });
        let (mut right, mut top) = (DVec3::ZERO, DVec3::ZERO);
        if let Some(uv) = part.material.normal_texture.as_ref().and_then(|map| part.uv.get(map.set)) {
            let [a, b, c] = t.points.map(|p| self.shapes.points[p as usize]);
            let (e, f) = (b - a, c - a);
            let [a, b, c] = t.points.map(|p| DVec2::from(uv[(p - part.first) as usize].map(f64::from)));
            let (g, k) = (b - a, c - a);
            let sign = g.x * k.y - k.x * g.y;
            if sign != 0.0 {
                right = ((e * k.y - f * g.y) * sign.signum()).normalize_or_zero();
                top = ((e * k.x - f * g.x) * sign.signum()).normalize_or_zero();
            }
        }
        Tri { planes, from, right, top }
    }

    /// How much of the second and third corner 32 bits may give too much or too little.
    fn shares(tri: &Tri, share: &[f64; 3], at: DVec2) -> [f64; 2] {
        let at = at - tri.from;
        let plane = |p: &DVec3| [p.x * at.x, p.y * at.y, p.z];
        let sum: f64 = tri.planes.iter().flat_map(plane).sum();
        // Its three numbers are rounded, then two products and two sums.
        let off = tri.planes.map(|p| plane(&p).iter().map(|x| x.abs()).sum::<f64>() * 4.0 * U);
        let all: f64 = off.iter().sum::<f64>() + 2.0 * U * sum.abs();
        [1, 2].map(|i| (off[i] + share[i].abs() * all) / sum.abs() + U)
    }

    /// What the light makes of these numbers.
    fn ask(&self, n: DVec3, p: DVec3, base: DVec3, metal: f64, rough: f64) -> [DVec3; 2] {
        let shapes = Shapes { points: vec![DVec3::ZERO], normals: vec![n], tangents: vec![DVec3::ZERO], hands: vec![1.0], ..Shapes::default() };
        let (frame, hit) = &*ANY;
        let mut s: Surface = frame.surface(0, 0, hit).unwrap();
        s.place = Place { shapes: &shapes, drawn: s.place.drawn, corners: [0; 3], share: [1.0, 0.0, 0.0] };
        s.position = p;
        let paint = Paint { base, alpha: 1.0, metal, rough, emit: DVec3::ZERO, open: 1.0 };
        let shade = self.lights.on(&s, &paint, self.view.towards_eye(p));
        [shade.diffuse, shade.specular]
    }
