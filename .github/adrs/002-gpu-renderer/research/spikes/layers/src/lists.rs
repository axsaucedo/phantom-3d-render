//! May a small step explain a list of layers? Each surface has to be there, each other one has to be out of reach, and no two may be in the wrong order.

use crate::judge::{DEEP, Step, WIDE};
use crate::scene::Scene;
use e3d::load::read::Alpha;
use glam::{DVec2, DVec3};

/// The most that was needed: pixels aside, and depth as a part of what is allowed.
#[derive(Default, Debug, Clone, Copy)]
pub struct Needed {
    pub aside: f64,
    pub depth: f64,
}

impl Scene {
    pub fn clear(&self, face: usize) -> bool {
        self.shapes.parts[self.shapes.triangles[self.faces[face].triangle].part as usize].material.alpha == Alpha::Blend
    }

    /// How deep the plane of a triangle is at a place, and by how much that may be off: some last places, and what its slope adds over the step.
    pub fn deep(&self, face: usize, at: DVec2) -> (f64, f64) {
        let (face, ray, pixel) = (&self.faces[face], self.ray(at), DVec2::splat(2.0 * self.view.tall / self.size.y));
        let depths = DVec3::from(face.seen.map(|p| p.z));
        let mix = |v: DVec3| (face.edges[0] * v.x + face.edges[1] * v.y + face.edges[2] * v.z) / face.side;
        let z = DVec3::from(face.edges.map(|e| e.dot(ray))).dot(depths) / face.edges.iter().map(|e| e.dot(ray)).sum::<f64>();
        let slope = |e: DVec3| (e.truncate() * pixel).length();
        if self.view.flat { (z, DEEP * self.view.far + WIDE * slope(mix(depths))) } else { (z, z * (DEEP + WIDE * slope(mix(DVec3::ONE)) * z)) }
    }

    /// Pixels to the nearest edge, below 0 outside. Near a corner that is less than the way to the triangle.
    fn edge(&self, face: usize, at: DVec2) -> f64 {
        let (ray, pixel) = (self.ray(at), 2.0 * self.view.tall / self.size.y);
        self.faces[face].edges.iter().map(|e| e.dot(ray) / (e.truncate().length() * pixel)).fold(f64::INFINITY, f64::min)
    }

    /// What e3d has at a place: see-through triangles in front of the solid one, the farthest first.
    pub fn layers(&self, near: &[usize], at: DVec2, solid: Option<(usize, f64)>) -> Vec<usize> {
        let (ray, (behind, depth)) = (self.ray(at), solid.unwrap_or((usize::MAX, f64::INFINITY)));
        let there = near.iter().filter(|f| self.clear(**f)).filter_map(|f| Some((self.hit(*f, ray)?, *f)));
        let mut all: Vec<_> = there.filter(|(z, f)| *z >= self.view.near && *z <= self.view.far && (*z, *f) < (depth, behind)).collect();
        all.sort_by(|a, b| b.0.total_cmp(&a.0).then(b.1.cmp(&a.1)));
        all.into_iter().map(|(_, f)| f).collect()
    }

    /// The step that explains what the GPU gives, or what is wrong with it.
    pub fn explained(&self, near: &[usize], at: DVec2, solid: Option<usize>, list: &[usize]) -> Result<Needed, String> {
        let mut need = Needed::default();
        let solids: Vec<usize> = near.iter().copied().filter(|f| !self.clear(*f)).collect();
        if solid != self.sees(&solids, at).map(|s| s.0) {
            match self.step(&solids, at, solid) {
                Step::Aside(d) if d <= WIDE => need.aside = d,
                Step::Depth(_) => {}
                _ => return Err("solid".into()),
            }
        }
        // How much farther `a` is than `b`, in what both may be off. Of two that are the same in every number the first is in front.
        let apart = |a: usize, b: usize| {
            let ((za, da), (zb, db)) = (self.deep(a, at), self.deep(b, at));
            if self.faces[a].seen == self.faces[b].seen { if a > b { f64::INFINITY } else { f64::NEG_INFINITY } } else { (za - zb) / (da + db) }
        };
        let (first, last) = (self.view.near, self.view.far);
        for (i, f) in list.iter().enumerate() {
            let aside = if self.hit(*f, self.ray(at)).is_some() { 0.0 } else { self.into(*f, at).map_or(-self.edge(*f, at), |to| to.distance(at)) };
            let (z, give) = self.deep(*f, at);
            let depth = ((first - z) / give).max((z - last) / give).max(solid.map_or(0.0, |s| -apart(s, *f))).max(0.0);
            let order = list[..i].iter().map(|g| -apart(*g, *f)).fold(0.0, f64::max);
            if aside > WIDE || depth > 1.0 || order > 1.0 || !self.clear(*f) {
                return Err(format!("{f} at {i}: {aside:.5} px aside, depth {depth:.1e}, order {order:.1e}"));
            }
            need = Needed { aside: need.aside.max(aside), depth: need.depth.max(depth).max(order) };
        }
        // What is missing has to be at an edge, or close to the solid one or to a plane where all ends.
        for f in near.iter().filter(|f| self.clear(**f) && !list.contains(f) && self.hit(**f, self.ray(at)).is_some()) {
            let (aside, (z, give)) = (self.edge(*f, at), self.deep(*f, at));
            let depth = ((z - first) / give).min((last - z) / give).min(solid.map_or(f64::INFINITY, |s| apart(s, *f)));
            if aside > WIDE && depth > 1.0 {
                return Err(format!("{f} is lost: {aside:.5} px from its edge, depth {depth:.1e}"));
            }
            if aside <= WIDE { need.aside = need.aside.max(aside) } else { need.depth = need.depth.max(depth) }
        }
        Ok(need)
    }
}
