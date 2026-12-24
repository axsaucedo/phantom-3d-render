//! Which triangle each pixel sees, and where in it.
//!
//! A pixel is inside a triangle when its ray is on the inner side of the three planes through the eye and an edge. That needs no
//! cutting at the near plane: each pixel compares its own depth with it. Two triangles that share an edge get the same plane with
//! the sign turned, to the last bit, so a pixel on it belongs to exactly one of them.

use crate::draw::shapes::{Drawn, Shapes};
use crate::draw::view::View;
use glam::DVec3;
use rayon::prelude::*;

pub struct Frame<'a> {
    pub shapes: &'a Shapes,
    pub view: &'a View,
    pub width: usize,
    pub height: usize,
    /// Rows that are filled in one go, by one thread.
    pub rows: usize,
    faces: Vec<Face>,
    /// For each band of rows, the faces that touch it, in their order.
    bands: Vec<Vec<u32>>,
}

/// A triangle that may be seen.
struct Face {
    triangle: usize,
    edges: [DVec3; 3],
    depths: DVec3,
    /// Its front looks away from the eye.
    away: bool,
    /// The pixels it can touch: first and last column, first and last row.
    columns: [usize; 2],
    rows: [usize; 2],
}

/// What a pixel sees. `face` is `u32::MAX` where nothing is.
#[derive(Clone, Copy)]
pub struct Hit {
    pub depth: f64,
    face: u32,
    /// How much of the second and the third corner is in it.
    share: [f32; 2],
}

const NOTHING: Hit = Hit { depth: f64::INFINITY, face: u32::MAX, share: [0.0; 2] };

/// The surface at a pixel. All directions have length 1 and look to the eye's side.
pub struct Surface<'a> {
    pub drawn: &'a Drawn,
    pub position: DVec3,
    pub distance: f64,
    pub face: DVec3,
    pub normal: DVec3,
}

impl<'a> Frame<'a> {
    pub fn new(shapes: &'a Shapes, view: &'a View, width: usize, height: usize, rows: usize) -> Frame<'a> {
        let mut out = Frame { shapes, view, width, height, rows, faces: vec![], bands: vec![vec![]; height.div_ceil(rows)] };
        out.faces = (0..shapes.triangles.len()).into_par_iter().filter_map(|t| out.face(t)).collect();
        for (i, face) in out.faces.iter().enumerate() {
            for band in &mut out.bands[face.rows[0] / rows..=face.rows[1] / rows] {
                band.push(i as u32);
            }
        }
        out
    }

    pub fn bands(&self) -> usize {
        self.bands.len()
    }

    /// Where the middle of a pixel is in the picture: x to the right and y up, in the units of `View::tall`.
    pub fn at(&self, x: usize, y: usize) -> (f64, f64) {
        let half = if crate::fault("half_pixel") { 1.0 } else { 0.5 };
        let (w, h) = (self.width as f64, self.height as f64);
        (((x as f64 + half) / w * 2.0 - 1.0) * self.view.tall * w / h, (1.0 - (y as f64 + half) / h * 2.0) * self.view.tall)
    }

    fn face(&self, number: usize) -> Option<Face> {
        let view = self.view;
        let triangle = &self.shapes.triangles[number];
        let seen = triangle.points.map(|p| view.seen(self.shapes.points[p as usize]));
        // In a flat view every point is as good as 1 metre away, and the same planes serve.
        let [a, b, c] = if view.flat { seen.map(|p| p.truncate().extend(1.0)) } else { seen };
        let edges = [b.cross(c), c.cross(a), a.cross(b)];
        let side = a.dot(edges[0]);
        // Also gone here: triangles without a surface, and those with a corner that is no number.
        if !(side.abs() > 0.0 && side.is_finite()) {
            return None;
        }
        let double = self.shapes.parts[triangle.part as usize].material.double_sided;
        if side < 0.0 && !double && !crate::fault("hidden") {
            return None;
        }

        // The part beyond the near plane decides which pixels can be touched.
        let mut around = [f64::INFINITY, f64::NEG_INFINITY, f64::INFINITY, f64::NEG_INFINITY];
        let mut add = |p: DVec3| {
            let (x, y) = if view.flat { (p.x, p.y) } else { (p.x / p.z, p.y / p.z) };
            around = [around[0].min(x), around[1].max(x), around[2].min(y), around[3].max(y)];
        };
        for (p, q) in [(seen[0], seen[1]), (seen[1], seen[2]), (seen[2], seen[0])] {
            if p.z >= view.near {
                add(p);
            }
            if (p.z >= view.near) != (q.z >= view.near) {
                add(p.lerp(q, (view.near - p.z) / (q.z - p.z)).truncate().extend(view.near));
            }
        }
        let (w, h) = (self.width as f64, self.height as f64);
        let column = |x: f64| (x / (view.tall * w / h) + 1.0) / 2.0 * w;
        let row = |y: f64| (1.0 - y / view.tall) / 2.0 * h;
        let pixels = |low: f64, high: f64, count: usize| {
            // A whole pixel more on each side costs little and leaves no doubt about rounding.
            let (low, high) = ((low - 1.0).max(0.0), high.min(count as f64 - 1.0));
            (low <= high).then_some([low as usize, high as usize])
        };
        Some(Face {
            triangle: number,
            edges: edges.map(|e| e * side.signum()),
            depths: DVec3::new(seen[0].z, seen[1].z, seen[2].z),
            away: side < 0.0,
            columns: pixels(column(around[0]), column(around[1]), self.width)?,
            rows: pixels(row(around[3]), row(around[2]), self.height)?,
        })
    }

    /// The pixels of one band, row by row.
    pub fn band(&self, band: usize) -> Vec<Hit> {
        let first = band * self.rows;
        let last = (first + self.rows).min(self.height) - 1;
        let across: Vec<f64> = (0..self.width).map(|x| self.at(x, 0).0).collect();
        let farthest = crate::fault("farthest");
        let mut out = vec![NOTHING; (last - first + 1) * self.width];
        for number in &self.bands[band] {
            let face = &self.faces[*number as usize];
            // A pixel on an edge belongs to the side where this is true, and it is true for one of the two.
            let own = face.edges.map(|e| e.x > 0.0 || (e.x == 0.0 && (e.y > 0.0 || (e.y == 0.0 && e.z > 0.0))));
            for y in face.rows[0].max(first)..=face.rows[1].min(last) {
                let up = self.at(0, y).1;
                let start = face.edges.map(|e| e.y * up + e.z);
                let row = &mut out[(y - first) * self.width..][..self.width];
                for x in face.columns[0]..=face.columns[1] {
                    let inner: [f64; 3] = std::array::from_fn(|i| face.edges[i].x * across[x] + start[i]);
                    if (0..3).any(|i| inner[i] < 0.0 || (inner[i] == 0.0 && !own[i])) {
                        continue;
                    }
                    let share = DVec3::from(inner) / (inner[0] + inner[1] + inner[2]);
                    let depth = share.dot(face.depths);
                    let nearer = if farthest { row[x].face == u32::MAX || depth > row[x].depth } else { depth < row[x].depth };
                    if nearer && depth >= self.view.near && depth <= self.view.far {
                        row[x] = Hit { depth, face: *number, share: [share.y as f32, share.z as f32] };
                    }
                }
            }
        }
        out
    }

    /// The surface behind a pixel, or `None` where nothing is.
    pub fn surface(&self, x: usize, y: usize, hit: &Hit) -> Option<Surface<'a>> {
        let face = self.faces.get(hit.face as usize)?;
        let triangle = &self.shapes.triangles[face.triangle];
        let [a, b, c] = triangle.points.map(|p| self.shapes.points[p as usize]);
        let sign = if face.away { -1.0 } else { 1.0 };
        let flat = (b - a).cross(c - a).normalize_or_zero() * sign;
        let [na, nb, nc] = triangle.points.map(|p| self.shapes.normals[p as usize].normalize_or_zero());
        let [sb, sc] = hit.share.map(f64::from);
        let smooth = (na * (1.0 - sb - sc) + nb * sb + nc * sc).normalize_or_zero() * sign;
        let (x, y) = self.at(x, y);
        Some(Surface {
            drawn: &self.shapes.parts[triangle.part as usize],
            position: self.view.place(x, y, hit.depth),
            distance: self.view.distance(x, y, hit.depth),
            face: flat,
            normal: if smooth == DVec3::ZERO { flat } else { smooth },
        })
    }
}
