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

