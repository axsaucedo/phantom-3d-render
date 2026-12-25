//! What e3d gives at a pixel in 64 bits, and how far 32 bits may be from it.
//!
//! A limit comes from the rounding and not from what was measured. Each step of the shader rounds to 1 part in 2^24. The errors of the first
//! steps are carried on by asking e3d itself how much its answer changes when what goes in is moved by that much.

use crate::scene::{Tri, matrix, textures};
use e3d::draw::fill::{Frame, Hit, Surface};
use e3d::draw::light::Lights;
use e3d::draw::shapes::{Drawn, Shapes};
use e3d::draw::surface::{Paint, Place};
use e3d::draw::texture::{Texture, Wrap};
use glam::{DVec2, DVec3, DVec4};

/// The rounding of 32 bits, counted twice. That is the margin.
const U: f64 = 2.0 / (1u64 << 24) as f64;

/// Which numbers of the shader belong to a term, and whether its difference counts against the distance.
pub const TERMS: [(&str, usize, usize); 10] =
    [("depth", 0, 1), ("position", 1, 4), ("normal", 4, 7), ("base", 7, 10), ("metal", 10, 11), ("rough", 11, 12), ("diffuse", 12, 15), ("specular", 15, 18), ("emit", 18, 21), ("light", 21, 24)];

pub struct Want {
    pub value: [f64; 24],
    pub limit: [f64; 10],
}

pub struct Asker<'a> {
    pub frame: &'a Frame<'a>,
    pub lights: &'a Lights,
    pub ambient: f64,
    /// The farthest lamp from the eye. Its place is rounded too.
    pub lamp: f64,
    /// A surface with no texture and a normal of our choice, by which e3d tells what its light makes of other numbers.
    pub plain: Drawn,
    pub unlit: Drawn,
}

/// The place in a picture after the transform, and how far 32 bits may put it.
fn place(t: &Texture, place: &Place, [db, dc]: [f64; 2]) -> Option<(DVec2, DVec2)> {
    let uv = place.drawn.uv.get(t.set)?;
    let [a, b, c] = place.corners.map(|p| DVec2::from(uv[(p - place.drawn.first) as usize].map(f64::from)));
    let (m, share) = (matrix(t, &[]), place.share);
    let (e, f) = ((b - a).abs(), (c - a).abs());
    let off = e * db + f * dc + (e * share[1] + f * share[2]) * 3.0 * U;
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
    let (uv, d) = place(t, at, off).unwrap_or_default();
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

impl Asker<'_> {
    pub fn plain(unlit: bool) -> Drawn {
        let material = e3d::load::read::Material {
            name: None, base: [1.0; 4], base_texture: None, metal: 0.0, rough: 1.0, rough_texture: None, normal_texture: None, normal_scale: 1.0, occlusion_texture: None,
            occlusion: 0.0, emit: DVec3::ZERO, emit_texture: None, unlit, double_sided: true, alpha: e3d::load::read::Alpha::Opaque,
        };
        Drawn { node: 0, material: material.into(), first: 0, uv: vec![], colors: vec![] }
    }

    /// How much of the second and third corner 32 bits may give too much or too little.
    fn shares(tri: &Tri, share: &[f64; 3], x: usize, y: usize) -> [f64; 2] {
        let at = [x as f64 + 0.5 - f64::from(tri.right[3]), y as f64 + 0.5 - f64::from(tri.top[3])];
        let plane = |p: &[f32; 4]| [f64::from(p[0]) * at[0], f64::from(p[1]) * at[1], f64::from(p[2])];
        let sum: f64 = tri.planes.iter().flat_map(plane).sum();
        // Its three numbers are rounded, then two products and two sums.
        let off = tri.planes.map(|p| plane(&p).iter().map(|x| x.abs()).sum::<f64>() * 4.0 * U);
        let all: f64 = off.iter().sum::<f64>() + 2.0 * U * sum.abs();
        [1, 2].map(|i| (off[i] + share[i] * all) / sum.abs() + U)
    }

    /// The limit for the way from the eye, as a length.
    fn depth(&self, tri: &Tri, hit: &Hit, off: [f64; 2], ray: f64) -> f64 {
        let z = tri.planes.map(|p| f64::from(p[3]));
        let deep = (z[1] - z[0]).abs() * off[0] + (z[2] - z[0]).abs() * off[1] + 4.0 * U * z.iter().fold(hit.depth, |a, b| a.max(b.abs()));
        if self.frame.view.flat { deep + 4.0 * U * ray } else { deep * ray / hit.depth + 5.0 * U * ray }
    }

    pub fn want(&self, tri: &Tri, hit: &Hit, x: usize, y: usize) -> Want {
        let surface = self.frame.surface(x, y, hit).unwrap();
        let (at, view) = (surface.place, self.frame.view);
        let (m, paint, normal) = (&at.drawn.material, at.paint(), surface.normal());
        let off = Self::shares(tri, &at.share, x, y);
        let ray = (surface.position - view.eye).length();
        let far = self.depth(tri, hit, off, ray);

        let [base, both, map, open, emit] = textures(m).map(|(t, color)| texel(t, color, &at, off));
        let color = if at.drawn.colors.is_empty() { DVec4::ONE } else { corner_colors(&at, 0.0, 0.0) };
        let color_off = if at.drawn.colors.is_empty() { DVec4::ZERO } else { corner_colors(&at, off[0], off[1]) };
        let factor = DVec4::from(m.base);
        let base_off = (factor * (color * base.1 + color_off * base.0)).truncate() + paint.base * 6.0 * U;
        let metal_off = m.metal * both.1.z + 2.0 * U * paint.metal;
        let rough_off = m.rough * both.1.y + 2.0 * U * paint.rough;
        let emit_off = if m.unlit { DVec3::ZERO } else { m.emit * emit.1.truncate() + paint.emit * 2.0 * U };
        let open_off = m.occlusion * open.1.x + 3.0 * U;

        // The normal: the smooth one, and then the one of the map, whose three axes are each a little off.
        let (smooth, up_off) = mixed(&self.frame.shapes.normals, &at, off);
        let (up, up_off) = if smooth == DVec3::ZERO { (DVec3::new(tri.face[0].into(), tri.face[1].into(), tri.face[2].into()), 2.0 * U) } else { (smooth, up_off) };
        let mut normal_off = up_off;
        if m.normal_texture.is_some() {
            let (stored, stored_off) = mixed(&self.frame.shapes.tangents, &at, off);
            let flat = DVec3::new(tri.right[0].into(), tri.right[1].into(), tri.right[2].into());
            let across = flat - up * up.dot(flat);
            let (right, right_off) = if stored != DVec3::ZERO { (stored, stored_off) } else { (across.normalize_or_zero(), (2.0 * up_off + 4.0 * U) / across.length().max(1e-9)) };
            if right != DVec3::ZERO {
                let there = (map.0.truncate() * 2.0 - 1.0) * DVec3::new(m.normal_scale, m.normal_scale, 1.0);
                let there_off = map.1.truncate() * 2.0 * DVec3::new(m.normal_scale.abs(), m.normal_scale.abs(), 1.0) + 4.0 * U;
                let hand = f64::from(at_hand(self.frame.shapes, &at, stored != DVec3::ZERO, up, right, tri));
                let whole = (right * there.x + up.cross(right) * hand * there.y + up * there.z).length().max(1e-9);
                let axes = there.x.abs() * right_off + there.y.abs() * (right_off + up_off + 2.0 * U) + there.z.abs() * up_off;
                normal_off = (axes + there_off.length() + 6.0 * U * there.length()) / whole + 2.0 * U;
            }
        }

        // e3d says what the light makes of each of these. What is measured is the change, so the sum of all is an upper bound to first order.
        let ask = |n: DVec3, p: DVec3, base: DVec3, metal: f64, rough: f64| {
            let shapes = Shapes { points: vec![DVec3::ZERO], normals: vec![n * f64::from(tri.face[3])], tangents: vec![DVec3::ZERO], hands: vec![1.0], triangles: vec![], parts: vec![] };
            let mut s: Surface = self.frame.surface(x, y, hit).unwrap();
            s.place = Place { shapes: &shapes, drawn: if m.unlit { &self.unlit } else { &self.plain }, corners: [0; 3], share: [1.0, 0.0, 0.0] };
            s.position = p;
            let paint = Paint { base, alpha: 1.0, metal, rough, emit: DVec3::ZERO, open: 1.0 };
            let shade = self.lights.on(&s, &paint, view.towards_eye(p));
            (shade.diffuse, shade.specular)
        };
        let shade = self.lights.on(&surface, &paint, view.towards_eye(surface.position));
        let (mut diffuse_off, mut specular_off) = (shade.diffuse * 40.0 * U, shade.specular * 40.0 * U);
        if !m.unlit {
            let (n, p, rough, metal) = (normal, surface.position, paint.rough, paint.metal);
            let mut add = |a: (DVec3, DVec3), b: (DVec3, DVec3)| {
                let most = |of: fn(&(DVec3, DVec3)) -> DVec3, now: DVec3| (of(&a) - now).abs().max((of(&b) - now).abs());
                diffuse_off += most(|s| s.0, shade.diffuse);
                specular_off += most(|s| s.1, shade.specular);
            };
            let (side, other) = n.any_orthonormal_pair();
            // Half way between the lamp and the eye is a direction too, and rounded like one.
            let turn = normal_off + 6.0 * U;
            for d in [side * turn, other * turn] {
                add(ask((n + d).normalize(), p, paint.base, metal, rough), ask((n - d).normalize(), p, paint.base, metal, rough));
            }
            let moved = far + 4.0 * U * (ray + self.lamp);
            for d in [DVec3::X * moved, DVec3::Y * moved, DVec3::Z * moved] {
                add(ask(n, p + d, paint.base, metal, rough), ask(n, p - d, paint.base, metal, rough));
            }
            add(ask(n, p, paint.base, metal, rough + rough_off), ask(n, p, paint.base, metal, rough - rough_off));
            add(ask(n, p, paint.base, metal + metal_off, rough), ask(n, p, paint.base, metal - metal_off, rough));
            add(ask(n, p, paint.base + base_off, metal, rough), ask(n, p, paint.base - base_off, metal, rough));
        }
        let light_off = if m.unlit { base_off } else { diffuse_off + specular_off + emit_off + (base_off * paint.open + paint.base * open_off) * self.ambient + shade.all * 6.0 * U };

        let mut value = [0.0; 24];
        value[0] = surface.distance;
        value[10] = paint.metal;
        value[11] = paint.rough;
        for (i, v) in [(1, surface.position - view.eye), (4, normal), (7, paint.base), (12, shade.diffuse), (15, shade.specular), (18, paint.emit), (21, shade.all)] {
            value[i..i + 3].copy_from_slice(&v.to_array());
        }
        // A plain number and not 0 where nothing is, since 32 bits have a smallest step.
        let limit = [far, far + 4.0 * U * ray, normal_off, base_off.max_element(), metal_off, rough_off, diffuse_off.max_element(), specular_off.max_element(), emit_off.max_element(), light_off.max_element()];
        Want { value, limit: limit.map(|l| l + 1e-30) }
    }
}

/// The colour of the corners at a place, or how much it may be off.
fn corner_colors(at: &Place, db: f64, dc: f64) -> DVec4 {
    let [a, b, c] = at.corners.map(|p| glam::Vec4::from(at.drawn.colors[(p - at.drawn.first) as usize]).as_dvec4());
    if db == 0.0 { a * at.share[0] + b * at.share[1] + c * at.share[2] } else { (b - a).abs() * db + (c - a).abs() * dc + (a.abs() + b.abs() + c.abs()) * 4.0 * U }
}

fn at_hand(shapes: &Shapes, at: &Place, stored: bool, up: DVec3, right: DVec3, tri: &Tri) -> f32 {
    if stored { shapes.hands[at.corners[0] as usize] as f32 } else { up.cross(right).dot(DVec3::new(tri.top[0].into(), tri.top[1].into(), tri.top[2].into())).signum() as f32 }
}
