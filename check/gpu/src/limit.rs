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

    pub fn want(&self, hit: &Hit, at: DVec2) -> Want {
        let (tri, place, view) = (self.tri(hit.face), self.place(hit), &self.view);
        let (m, paint, front) = (&place.drawn.material, place.paint(), self.faces[hit.face].front);
        let [a, b, c] = place.corners.map(|p| self.shapes.points[p as usize]);
        let flat = (b - a).cross(c - a).normalize_or_zero();
        let normal = place.normal(flat) * front;
        let way = self.ray(at);
        let position = view.place(way.x, way.y, hit.z);
        let off = Self::shares(&tri, &place.share, at);
        let ray = (position - view.eye).length();
        let z = self.faces[hit.face].seen.map(|p| p.z);
        let deep = (z[1] - z[0]).abs() * off[0] + (z[2] - z[0]).abs() * off[1] + 4.0 * U * z.iter().fold(hit.z, |a, b| a.max(b.abs()));
        let far = if view.flat { deep + 4.0 * U * ray } else { deep * ray / hit.z + 5.0 * U * ray };

        let textures = [(&m.base_texture, true), (&m.rough_texture, false), (&m.normal_texture, false), (&m.occlusion_texture, false), (&m.emit_texture, true)];
        let [base, both, map, open, emit] = textures.map(|(t, color)| texel(t, color, &place, off));
        let plain = place.drawn.colors.is_empty();
        let color = if plain { DVec4::ONE } else { corner_colors(&place, 0.0, 0.0) };
        let color_off = if plain { DVec4::ZERO } else { corner_colors(&place, off[0], off[1]) };
        let all_off = DVec4::from(m.base) * (color * base.1 + color_off * base.0) + paint.base.extend(paint.alpha) * 6.0 * U;
        let (base_off, alpha_off) = (all_off.xyz(), all_off.w);
        let metal_off = m.metal * both.1.z + 2.0 * U * paint.metal;
        let rough_off = m.rough * both.1.y + 2.0 * U * paint.rough;
        let emit_off = if m.unlit { DVec3::ZERO } else { m.emit * emit.1.truncate() + paint.emit * 2.0 * U };
        let open_off = m.occlusion * open.1.x + 3.0 * U;

        // The normal: the smooth one, and then the one of the map, whose three axes are each a little off.
        let (smooth, up_off) = mixed(&self.shapes.normals, &place, off);
        let (up, up_off) = if smooth == DVec3::ZERO { (flat, 2.0 * U) } else { (smooth, up_off) };
        let mut normal_off = up_off;
        if m.normal_texture.is_some() {
            let (stored, stored_off) = mixed(&self.shapes.tangents, &place, off);
            let across = tri.right - up * up.dot(tri.right);
            let flat = (across.normalize_or_zero(), (2.0 * up_off + 4.0 * U) / across.length().max(1e-9));
            let kept = stored != DVec3::ZERO && smooth != DVec3::ZERO;
            let (right, right_off) = if kept { (stored, stored_off) } else { flat };
            if right != DVec3::ZERO {
                let scale = DVec3::new(m.normal_scale, m.normal_scale, 1.0);
                let there = (map.0.truncate() * 2.0 - 1.0) * scale;
                let there_off = map.1.truncate() * 2.0 * scale.abs() + 4.0 * U;
                let hand = if kept { self.shapes.hands[place.corners[0] as usize] } else { up.cross(right).dot(tri.top).signum() };
                let whole = (right * there.x + up.cross(right) * hand * there.y + up * there.z).length().max(1e-9);
                let axes = there.x.abs() * right_off + there.y.abs() * (right_off + up_off + 2.0 * U) + there.z.abs() * up_off;
                normal_off = (axes + there_off.length() + 6.0 * U * there.length()) / whole + 2.0 * U;
            }
        }

        let (mut lit, mut lit_off) = ([DVec3::ZERO; 2], [DVec3::ZERO; 2]);
        if !m.unlit {
            let (n, p, base, metal, rough) = (normal, position, paint.base, paint.metal, paint.rough);
            lit = self.ask(n, p, base, metal, rough);
            lit_off = lit.map(|l| l * 40.0 * U);
            // What is measured is the change, so the sum of all is an upper bound to first order.
            let mut add = |a: [DVec3; 2], b: [DVec3; 2]| (0..2).for_each(|i| lit_off[i] += (a[i] - lit[i]).abs().max((b[i] - lit[i]).abs()));
            let (side, other) = n.any_orthonormal_pair();
            // Half way between the lamp and the eye is a direction too, and rounded like one.
            let turn = normal_off + 6.0 * U;
            for d in [side * turn, other * turn] {
                add(self.ask((n + d).normalize(), p, base, metal, rough), self.ask((n - d).normalize(), p, base, metal, rough));
            }
            let moved = far + 4.0 * U * (ray + self.lamp);
            for d in [DVec3::X * moved, DVec3::Y * moved, DVec3::Z * moved] {
                add(self.ask(n, p + d, base, metal, rough), self.ask(n, p - d, base, metal, rough));
            }
            add(self.ask(n, p, base, metal, rough + rough_off), self.ask(n, p, base, metal, rough - rough_off));
            add(self.ask(n, p, base, metal + metal_off, rough), self.ask(n, p, base, metal - metal_off, rough));
            add(self.ask(n, p, base + base_off, metal, rough), self.ask(n, p, base - base_off, metal, rough));
        }
        let all = if m.unlit { paint.base } else { lit[0] + lit[1] + paint.emit + paint.base * paint.open * self.ambient };
        let light_off = if m.unlit { base_off } else { lit_off[0] + lit_off[1] + emit_off + (base_off * paint.open + paint.base * open_off) * self.ambient + all * 6.0 * U };

        let mut value = [0.0; 27];
        value[0] = view.distance(way.x, way.y, hit.z);
        value[13] = paint.metal;
        value[14] = paint.rough;
        for (i, v) in [(1, position), (4, flat * front), (7, normal), (10, paint.base), (15, lit[0]), (18, lit[1]), (21, paint.emit), (24, all)] {
            value[i..i + 3].copy_from_slice(&v.to_array());
        }
        // The place is counted from the middle of the world, and rounded there too.
        let place_off = far + 4.0 * U * ray + 2.0 * U * (view.eye.length() + position.length());
        let most = |v: DVec3| v.max_element();
        let limit = [far, place_off, 4.0 * U, normal_off, most(base_off), metal_off, rough_off, most(lit_off[0]), most(lit_off[1]), most(emit_off), most(light_off)];
        // A plain number and not 0 where nothing is, since 32 bits have a smallest step.
        Want { value, limit: limit.map(|l| l + 1e-30), alpha: (paint.alpha, alpha_off) }
    }
}

/// The place in a picture after the transform, and how far 32 bits may put it.
fn placed(t: &Texture, place: &Place, [db, dc]: [f64; 2]) -> Option<(DVec2, DVec2)> {
    let uv = place.drawn.uv.get(t.set)?;
    let [a, b, c] = place.corners.map(|p| DVec2::from(uv[(p - place.drawn.first) as usize].map(f64::from)));
    let (sin, cos) = t.turn.sin_cos();
    let [su, sv] = t.scale;
    let (m, share) = ([cos * su, sin * sv, -sin * su, cos * sv], place.share);
    let (e, f) = ((b - a).abs(), (c - a).abs());
    let off = e * db + f * dc + (e * share[1].abs() + f * share[2].abs()) * 3.0 * U;
    let at = a * share[0] + b * share[1] + c * share[2];
    // The numbers of the transform are 32 bits too. The far whole turns are taken off without a loss, where the picture repeats.
    let lost = m.map(|x| (x - f64::from(x as f32)).abs() * 2.0);
    let row = |i: usize, axis: usize| {
        let (p, q) = (m[i], m[i + 1]);
        let kept = if matches!(t.wrap[axis], Wrap::Clamp) { (p * at.x).abs() + (q * at.y).abs() + t.offset[axis].abs() } else { 2.0 };
        (p * at.x + q * at.y + t.offset[axis], p.abs() * off.x + q.abs() * off.y + lost[i] * a.x.abs() + lost[i + 1] * a.y.abs() + 4.0 * U * kept)
    };
    let ((u, du), (v, dv)) = (row(0, 0), row(2, 1));
    Some((DVec2::new(u, v), DVec2::new(du, dv)))
}

/// The value of a texture, and how much it changes when its place moves by that much.
fn texel(t: &Option<Texture>, color: bool, at: &Place, off: [f64; 2]) -> (DVec4, DVec4) {
    let Some(t) = t else { return (DVec4::ONE, DVec4::ZERO) };
    let (uv, d) = placed(t, at, off).unwrap_or_default();
    let plain = Texture { picture: t.picture.clone(), set: 0, wrap: t.wrap, nearest: t.nearest, offset: [0.0; 2], turn: 0.0, scale: [1.0; 2] };
    let get = |x: f64, y: f64| plain.at([uv.x + x, uv.y + y], color);
    let here = get(0.0, 0.0);
    // The largest change can also be on the way, at the middle of a texel.
    let change = |x: f64, y: f64| [-1.0, -0.5, 0.5, 1.0].map(|k| (get(x * k, y * k) - here).abs()).into_iter().fold(DVec4::ZERO, DVec4::max);
    (here, change(d.x, 0.0) + change(0.0, d.y) + here.abs() * 5.0 * U)
}

/// Mixed directions of the corners: their length, and how far 32 bits may turn the mix.
fn mixed(values: &[DVec3], at: &Place, [db, dc]: [f64; 2]) -> (DVec3, f64) {
    let [a, b, c] = at.corners.map(|p| values[p as usize].normalize_or_zero());
    let mix = a * at.share[0] + b * at.share[1] + c * at.share[2];
    let off = (b - a).length() * db + (c - a).length() * dc + 4.0 * U;
    (mix.normalize_or_zero(), off / mix.length().max(1e-9) + 2.0 * U)
}

/// The colour of the corners at a place, or how much it may be off.
fn corner_colors(at: &Place, db: f64, dc: f64) -> DVec4 {
    let [a, b, c] = at.corners.map(|p| glam::Vec4::from(at.drawn.colors[(p - at.drawn.first) as usize]).as_dvec4());
    if db == 0.0 { a * at.share[0] + b * at.share[1] + c * at.share[2] } else { (b - a).abs() * db + (c - a).abs() * dc + (a.abs() + b.abs() + c.abs()) * 4.0 * U }
}
