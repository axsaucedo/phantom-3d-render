//! The lamps of a scene, and what a surface makes of their light: appendix B of the glTF specification and KHR_lights_punctual.

use crate::draw::fill::{Band, Frame, Hit, Surface};
use crate::draw::surface::Paint;
use crate::load::read::{Alpha, Kind};
use crate::scene::tree::Tree;
use glam::{DMat4, DVec3};
use std::f64::consts::PI;

pub struct Lights {
    pub lamps: Vec<Lamp>,
    pub ambient: f64,
}

/// A lamp in the world.
pub struct Lamp {
    pub kind: Kind,
    pub place: DVec3,
    /// Where it shines. Of length 1.
    pub forward: DVec3,
    pub power: DVec3,
    pub range: f64,
    /// The cosines of the two angles of a spot.
    pub inner: f64,
    pub outer: f64,
}

/// Light that leaves a surface towards the eye.
pub struct Shade {
    pub diffuse: DVec3,
    pub specular: DVec3,
    pub all: DVec3,
}

impl Lights {
    /// `forward` is where the camera looks, for the sun of a scene that has no light.
    pub fn of(tree: &Tree, globals: &[DMat4], forward: DVec3, ambient: Option<f64>) -> Lights {
        let of = |node: usize| {
            let light = tree.nodes[node].light?;
            let half = if crate::fault("cone") { 0.5 } else { 1.0 };
            let forward = globals[node].transform_vector3(if light.kind == Kind::Spot && crate::fault("spot_way") { DVec3::Z } else { DVec3::NEG_Z }).normalize_or_zero();
            let (inner, outer) = ((light.inner * half).cos(), (light.outer * half).cos());
            Some(Lamp { kind: light.kind, place: globals[node].w_axis.truncate(), forward, power: light.color * light.power, range: light.range, inner, outer })
        };
        let mut lamps: Vec<Lamp> = tree.order().into_iter().filter_map(of).collect();
        let ambient = ambient.unwrap_or(if lamps.is_empty() { 0.3 } else { 0.0 });
        if lamps.is_empty() {
            lamps.push(Lamp { kind: Kind::Sun, place: DVec3::ZERO, forward, power: DVec3::splat(3.0), range: f64::INFINITY, inner: 1.0, outer: 0.0 });
        }
        Lights { lamps, ambient }
    }

    /// What a surface sends to the eye, before anything in front or behind is mixed in.
    pub fn on(&self, surface: &Surface, paint: &Paint, eye: DVec3) -> Shade {
        if surface.drawn().material.unlit {
            return Shade { diffuse: DVec3::ZERO, specular: DVec3::ZERO, all: paint.base };
        }
        let normal = surface.normal();
        let (mut diffuse, mut specular) = (DVec3::ZERO, DVec3::ZERO);
        for lamp in &self.lamps {
            let (to, power) = lamp.arriving(surface.position);
            let slant = normal.dot(to);
            if slant > 0.0 {
                let (d, s) = reflected(paint, normal, eye, to);
                diffuse += d * power * slant;
                specular += s * power * slant;
            }
        }
        if crate::fault("occlusion") {
            (diffuse, specular) = (diffuse * paint.open, specular * paint.open);
        }
        if crate::fault("bright") {
            (diffuse, specular) = (diffuse * 1.1, specular * 1.1);
        }
        Shade { diffuse, specular, all: diffuse + specular + paint.emit + paint.base * paint.open * self.ambient }
    }

    /// Gives `to` the light of every pixel of a band, row by row, with its place in the frame. `ground` is the light of a row where nothing is.
    pub fn each(&self, frame: &Frame, band: usize, seen: &Band, ground: impl Fn(usize) -> DVec3, mut to: impl FnMut(usize, usize, DVec3)) {
        let mut clear = &seen.clear[..];
        for (i, solid) in seen.solid.iter().enumerate() {
            let (x, y) = (i % frame.width, band * frame.rows + i / frame.width);
            let (here, rest) = clear.split_at(clear.iter().take_while(|(pixel, _)| *pixel as usize == i).count());
            clear = rest;
            to(x, y, self.at(frame, x, y, solid, here, ground(y)));
        }
    }

    /// The light that a pixel gets: `solid` or the ground, and over it each see-through surface in `clear`, the farthest first.
    fn at(&self, frame: &Frame, x: usize, y: usize, solid: &Hit, clear: &[(u32, Hit)], ground: DVec3) -> DVec3 {
        let light = |hit: &Hit| {
            frame.surface(x, y, hit).map(|s| {
                let paint = s.place.paint();
                (self.on(&s, &paint, frame.view.towards_eye(s.position)).all, paint.alpha)
            })
        };
        let start = light(solid).map_or(ground, |(all, _)| all);
        let over = |below: DVec3, (all, alpha): (DVec3, f64)| below.lerp(all, alpha);
        let out = if crate::fault("front_first") {
            clear.iter().rev().filter_map(|(_, hit)| light(hit)).fold(start, over)
        } else {
            clear.iter().filter_map(|(_, hit)| light(hit)).fold(start, over)
        };
        if crate::fault("gamma") { out.to_array().map(super::texture::encoded).into() } else { out }
    }
}

impl Lamp {
    /// The direction to the lamp, and the light on a surface that faces it.
    fn arriving(&self, position: DVec3) -> (DVec3, DVec3) {
        if self.kind == Kind::Sun {
            return (-self.forward, self.power);
        }
        let way = self.place - position;
        let far = way.length();
        // A lamp that lies on the surface has no direction.
        let Some(to) = way.try_normalize() else { return (DVec3::ZERO, DVec3::ZERO) };
        let mut part = (1.0 - (far / self.range).powi(4)).clamp(0.0, 1.0) / if crate::fault("falloff") { far } else { far * far };
        if self.kind == Kind::Spot {
            let ramp = ((-to).dot(self.forward) - self.outer) / (self.inner - self.outer).max(0.001);
            part *= ramp.clamp(0.0, 1.0).powi(2);
        }
        (to, self.power * part)
    }
}

/// The diffuse and the specular part of the material for light from `to`, both seen from `eye`.
fn reflected(paint: &Paint, normal: DVec3, eye: DVec3, to: DVec3) -> (DVec3, DVec3) {
    // Light from exactly behind has no direction half way. Then nothing is mirrored, and nothing goes in either.
    let half = (eye + to).normalize_or_zero();
    let grazing = if crate::fault("fresnel") { 0.0 } else { (1.0 - eye.dot(half).abs()).powi(5) };
    let mirrored = 0.04 + 0.96 * grazing;
    let inside = if crate::fault("diffuse") { 1.0 } else { 1.0 - mirrored };
    let diffuse = paint.base * (1.0 - paint.metal) * inside / if crate::fault("pi") { 1.0 } else { PI };

    // A mirror would send all light into one point that no pixel meets, so there is a least roughness.
    let rough = paint.rough.max(0.045);
    let square = if crate::fault("alpha") { rough.powi(2) } else { rough.powi(4) };
    let (nl, nv, nh) = (normal.dot(to).abs(), normal.dot(eye).abs(), normal.dot(half));
    if nh <= 0.0 || half.dot(to) <= 0.0 {
        return (diffuse, DVec3::ZERO);
    }
    let spread = square / (PI * (nh * nh * (square - 1.0) + 1.0).powi(2));
    let side = |n: f64| (square + (1.0 - square) * n * n).sqrt();
    // Masking and shadowing over 4 nl nv, in a form that stays finite when one of them is 0.
    let seen = if crate::fault("shadowing") { 1.0 / ((nl + side(nl)) * (nv + side(nv))) } else { 0.5 / (nl * side(nv) + nv * side(nl)) };
    let color = DVec3::splat(mirrored * (1.0 - paint.metal)) + (paint.base + (1.0 - paint.base) * grazing) * paint.metal;
    (diffuse, color * spread * seen)
}

/// Is any alpha below this one cut out? Only for materials that say so.
pub fn cut(alpha: Alpha, of: impl FnOnce() -> f64) -> bool {
    // In 32 bits, as a file stores numbers: 0.7 at a corner is not below a limit of 0.7.
    matches!(alpha, Alpha::Mask(least) if (of() as f32) < least as f32 && !crate::fault("cutoff"))
}
