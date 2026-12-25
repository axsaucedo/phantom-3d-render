//! What the software renderer sees at any place of the picture, also between the middles of pixels. A copy of `Frame::band` in src/draw/fill.rs,
//! which only knows pixels. At each pixel that is judged, it has to say what e3d itself says.

use crate::scene::Scene;
use e3d::draw::{light::cut, surface::Place};
use e3d::load::read::Alpha;
use glam::{DVec2, DVec3};
use std::f64::consts::TAU;

/// What a step may add to the depth: 4 units in the last place of 32 bits.
pub const DEEP: f64 = 4.0 / (1 << 23) as f64;

/// What a step may add to the place: 1/256 of a pixel, the grid that the GPU rounds corners to. Rounding moves a corner by at most 0.71 of that.
pub const WIDE: f64 = 1.0 / 256.0;

/// The smallest step that makes the software renderer give the GPU's answer.
#[derive(Clone, Copy, PartialEq)]
pub enum Step {
    /// None at all, but another depth by this part of it.
    Depth(f64),
    /// Pixels in the picture.
    Aside(f64),
    Nothing,
}

impl Scene {
    /// The triangles that may cover a place at most one pixel from here.
    pub fn near(&self, at: DVec2) -> Vec<usize> {
        let half = self.half();
        let pixel = 2.0 * half.y / self.size.y * 1.01;
        let ray = self.ray(at);
        let close = |f: &crate::scene::Face| {
            let flat = self.clipped(f.seen).into_iter().map(|p| if self.view.flat { p.truncate() } else { p.truncate() / p.z });
            let (low, high) = flat.fold((DVec2::INFINITY, DVec2::NEG_INFINITY), |(low, high), p| (low.min(p), high.max(p)));
            ray.truncate().cmpge(low - pixel).all() && ray.truncate().cmple(high + pixel).all()
        };
        (0..self.faces.len()).filter(|i| close(&self.faces[*i])).collect()
    }

    pub fn ray(&self, at: DVec2) -> DVec3 {
        let (w, h, tall) = (self.size.x, self.size.y, self.view.tall);
        DVec3::new((at.x / w * 2.0 - 1.0) * tall * w / h, (1.0 - at.y / h * 2.0) * tall, 1.0)
    }

    /// How deep a triangle is at a place, if it is there and not cut out.
    pub fn hit(&self, face: usize, ray: DVec3) -> Option<f64> {
        let face = &self.faces[face];
        // In the order of e3d, to the last bit.
        let inner = face.edges.map(|e| e.x * ray.x + (e.y * ray.y + e.z));
        let own = |e: DVec3| e.x > 0.0 || (e.x == 0.0 && (e.y > 0.0 || (e.y == 0.0 && e.z > 0.0)));
        if (0..3).any(|i| inner[i] < 0.0 || (inner[i] == 0.0 && !own(face.edges[i]))) {
            return None;
        }
        let share = DVec3::from(inner) / (inner[0] + inner[1] + inner[2]);
        let triangle = &self.shapes.triangles[face.triangle];
        let drawn = &self.shapes.parts[triangle.part as usize];
        let [b, c] = [share.y, share.z].map(|s| f64::from(s as f32));
        let place = Place { shapes: &self.shapes, drawn, corners: triangle.points, share: [1.0 - b - c, b, c] };
        let gone = matches!(drawn.material.alpha, Alpha::Mask(_)) && cut(drawn.material.alpha, || place.base().w);
        (!gone).then(|| share.dot(DVec3::new(face.seen[0].z, face.seen[1].z, face.seen[2].z)))
    }

    /// The nearest triangle at a place, the first of two at the same depth.
    pub fn sees(&self, near: &[usize], at: DVec2) -> Option<(usize, f64)> {
        let ray = self.ray(at);
        let there = near.iter().filter_map(|f| Some((*f, self.hit(*f, ray)?)));
        there.filter(|(_, z)| *z >= self.view.near && *z <= self.view.far).min_by(|a, b| a.1.total_cmp(&b.1).then(a.0.cmp(&b.0)))
    }

    /// How much every depth may be wrong so that the GPU's answer is right here. Endless if the triangle is not here at all.
    pub fn slack(&self, near: &[usize], at: DVec2, answer: Option<usize>) -> f64 {
        let (ray, view) = (self.ray(at), &self.view);
        // Of a flat view, the depth is a part of the farthest.
        let apart = |z: f64, from: f64| if view.flat { (z - from) / view.far } else { z / from - 1.0 };
        // How far a triangle is from being cut away by the near or the far plane. Below 0 it is cut.
        let room = |z: f64| apart(z, view.near).min(if view.far.is_finite() { apart(view.far, z) } else { f64::INFINITY });
        let mine = match answer {
            Some(face) => match self.hit(face, ray) {
                Some(z) => Some((face, z)),
                None => return f64::INFINITY,
            },
            None => None,
        };
        let own = mine.map_or(0.0, |(_, z)| -room(z));
        near.iter().filter(|f| Some(**f) != answer).filter_map(|f| self.hit(*f, ray)).filter(|z| room(*z) >= 0.0).fold(own.max(0.0), |worst, z| {
            let front = mine.map_or(f64::INFINITY, |(_, m)| apart(m, z));
            worst.max(front.min(room(z)))
        })
    }

    /// The nearest place inside a triangle, in pixels.
    pub fn into(&self, face: usize, at: DVec2) -> Option<DVec2> {
        let seen = self.faces[face].seen;
        if !self.view.flat && seen.iter().any(|p| p.z < self.view.near) {
            return None;
        }
        let corners = seen.map(|p| (p.truncate() / if self.view.flat { 1.0 } else { p.z } / self.half() * DVec2::new(1.0, -1.0) + 1.0) * self.size / 2.0);
        let on = |i: usize| {
            let (a, b) = (corners[i], corners[(i + 1) % 3]);
            a.lerp(b, ((at - a).dot(b - a) / (b - a).length_squared()).clamp(0.0, 1.0))
        };
        let nearest = [on(0), on(1), on(2)].into_iter().min_by(|p, q| p.distance(at).total_cmp(&q.distance(at)))?;
        // A little further, off the edge.
        Some(nearest.lerp((corners[0] + corners[1] + corners[2]) / 3.0, 1e-6))
    }

    pub fn step(&self, near: &[usize], at: DVec2, answer: Option<usize>) -> Step {
        // Of two that are the same in every number the first has to win, on the GPU too.
        if answer.is_some_and(|a| near.iter().any(|f| *f < a && self.faces[*f].seen == self.faces[a].seen && self.hit(*f, self.ray(at)).is_some())) {
            return Step::Nothing;
        }
        let here = self.slack(near, at, answer);
        if here <= DEEP {
            return Step::Depth(here);
        }
        // Straight into the GPU's triangle first: it may be thinner than what lies between two steps.
        let into = answer.and_then(|face| self.into(face, at)).filter(|to| self.slack(near, *to, answer) <= DEEP).map_or(f64::INFINITY, |to| to.distance(at));
        // Steps from 1/4096 of a pixel to a whole one, in 64 directions.
        for k in 0..=24 {
            if into <= 2f64.powf(k as f64 / 2.0 - 12.0) {
                return Step::Aside(into);
            }
            let far = 2f64.powf(k as f64 / 2.0 - 12.0);
            if (0..64).any(|i| self.slack(near, at + DVec2::from_angle(i as f64 / 64.0 * TAU) * far, answer) <= DEEP) {
                return Step::Aside(far);
            }
        }
        Step::Nothing
    }
}
