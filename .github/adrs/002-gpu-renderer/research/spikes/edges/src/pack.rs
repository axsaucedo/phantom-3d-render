//! The numbers of each triangle in 32 bits, as the shader reads them.

use crate::scene::{Face, Scene, moved};
use glam::{DVec2, DVec3};

impl Scene {
    /// Half the width and half the height of the picture, at 1 metre if the view is not flat.
    pub fn half(&self) -> DVec2 {
        DVec2::new(self.view.tall * self.size.x / self.size.y, self.view.tall)
    }

    /// For each triangle five planes: the depth, u, v, alpha, and what u, v and alpha are divided by.
    pub fn planes(&self) -> Vec<[f32; 20]> {
        self.faces.iter().map(|f| self.pack(f)).collect()
    }

    /// What is filled: corners in the clip space of Metal, three for each piece, and the number of its triangle.
    pub fn pieces(&self, clip: bool) -> (Vec<[f32; 4]>, Vec<u32>) {
        let (mut corners, mut numbers) = (vec![], vec![]);
        for (i, face) in self.faces.iter().enumerate() {
            let points = if clip { self.clipped(face.seen) } else { face.seen.to_vec() };
            for k in 2..points.len() {
                corners.extend([points[0], points[k - 1], points[k]].map(|p| self.corner(p)));
                numbers.push(i as u32);
            }
        }
        (corners, numbers)
    }

    fn corner(&self, p: DVec3) -> [f32; 4] {
        let (z, w) = if self.view.flat { (self.depth_of(p.z), 1.0) } else { (self.view.near, p.z) };
        [p.x / self.half().x, p.y / self.half().y, z, w].map(|x| x as f32)
    }

    /// The part of a triangle in and round the picture. A corner far outside has too few digits in 32 bits for the edge that crosses the picture.
    pub fn clipped(&self, seen: [DVec3; 3]) -> Vec<DVec3> {
        // Twice the picture on each side, so that few triangles are cut. Nearer than half the near plane nothing is drawn.
        let (reach, flat) = (self.half() * 2.0, self.view.flat);
        let sides: [&dyn Fn(DVec3) -> f64; 5] = [
            &|p| if flat { 1.0 } else { p.z - self.view.near / 2.0 },
            &|p| reach.x * if flat { 1.0 } else { p.z } - p.x,
            &|p| reach.x * if flat { 1.0 } else { p.z } + p.x,
            &|p| reach.y * if flat { 1.0 } else { p.z } - p.y,
            &|p| reach.y * if flat { 1.0 } else { p.z } + p.y,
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
        points
    }

    /// The depth of the GPU grows towards the eye: near / z, so that nothing is too far away, or in a flat view 1 - z / far.
    pub fn depth_of(&self, z: f64) -> f64 {
        if self.view.flat { 1.0 - z / self.view.far } else { self.view.near / z }
    }

    pub fn z_of(&self, depth: f64) -> f64 {
        if self.view.flat { (1.0 - depth) * self.view.far } else { self.view.near / depth }
    }

    fn pack(&self, face: &Face) -> [f32; 20] {
        let (view, half, size) = (&self.view, self.half(), self.size);
        let mut out = [0f32; 20];
        // Places are counted from a pixel by the first corner. Counted from the corner of the picture, a thin triangle loses digits.
        let first = face.seen[0];
        let at = if view.flat { first.truncate() } else { first.truncate() / first.z };
        let from = if view.flat || first.z > view.near { ((DVec2::new(at.x, -at.y) / half + 1.0) * size / 2.0).round().clamp(DVec2::ZERO, size) } else { DVec2::ZERO };
        // A plane that takes a direction from the eye, as one that takes a pixel.
        let plane = |e: DVec3| {
            let (across, down) = (e.x * 2.0 * half.x / size.x, -e.y * 2.0 * half.y / size.y);
            DVec3::new(across, down, e.y * half.y - e.x * half.x + e.z + across * from.x + down * from.y)
        };
        let mix = |v: [f64; 3]| (face.edges[0] * v[0] + face.edges[1] * v[1] + face.edges[2] * v[2]) / face.side;
        let one = mix([1.0; 3]);
        // In a flat view the shares add up to 1 for all directions, which are 1 long.
        let depth = if view.flat { DVec3::Z - mix(face.seen.map(|p| p.z)) / view.far } else { one * view.near };
        let mut planes = [plane(depth), DVec3::ZERO, DVec3::ZERO, DVec3::ZERO, plane(one)];
        let triangle = &self.shapes.triangles[face.triangle];
        let part = &self.shapes.parts[triangle.part as usize];
        if face.cut > 0 {
            let own = triangle.points.map(|p| (p - part.first) as usize);
            let set = part.material.base_texture.as_ref().and_then(|t| Some((t, part.uv.get(t.set)?)));
            let uv = own.map(|p| set.map_or([0.0; 2], |(t, uv)| moved(t, uv[p].map(f64::from))));
            let alpha = own.map(|p| part.material.base[3] * part.colors.get(p).map_or(1.0, |c| f64::from(c[3])));
            for (to, values) in planes[1..4].iter_mut().zip([uv.map(|c| c[0]), uv.map(|c| c[1]), alpha]) {
                *to = plane(mix(values));
            }
        }
        let last = [from.x, from.y, face.cut as f64, 0.0, 0.0];
        for (to, (plane, last)) in out.chunks_exact_mut(4).zip(planes.into_iter().zip(last)) {
            to.copy_from_slice(&[plane.x, plane.y, plane.z, last].map(|x| x as f32));
        }
        out
    }
}
