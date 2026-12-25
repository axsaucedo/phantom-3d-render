//! What the software renderer sees at any place of the picture, also between samples. `Frame` in src/draw/fill.rs only knows samples, so
//! the filling is written here once more. The topic feeds the judge the software renderer's own arrays to show that both say the same.

use crate::{Asked, Limits};
use e3d::draw::light::{Lights, cut};
use e3d::draw::{shapes::Shapes, surface::Place, texture::linear, view::View};
use e3d::load::read::Alpha;
use e3d::scene::{animate, tree::Tree, world::World};
use e3d::show::look::{GROUND_BOTTOM, GROUND_TOP};
use glam::{DVec2, DVec3};

/// Samples along a side of a square that keeps its own list of triangles.
const TILE: usize = 8;

pub struct Scene {
    pub shapes: Shapes,
    pub view: View,
    /// In samples.
    pub size: DVec2,
    pub faces: Vec<Face>,
    pub lights: Lights,
    pub ambient: f64,
    /// The farthest lamp from the eye. Its place is rounded too.
    pub lamp: f64,
    pub paths: Vec<String>,
    pub limits: Limits,
    /// The row in nodes.json of each node.
    rows: Vec<i32>,
    background: Option<DVec3>,
    tiles: Vec<Vec<u32>>,
}

/// A triangle that may be seen, as in src/draw/fill.rs.
pub struct Face {
    pub triangle: usize,
    pub seen: [DVec3; 3],
    /// The planes through the eye and an edge, inside above 0, and the sum of the three at 1 metre.
    pub edges: [DVec3; 3],
    pub side: f64,
    /// -1 if its front looks away from the eye.
    pub front: f64,
    /// The box round it, in samples.
    low: DVec2,
    high: DVec2,
}

/// A triangle at a place.
#[derive(Clone, Copy)]
pub struct Hit {
    pub face: usize,
    pub z: f64,
    pub share: [f64; 3],
}

/// As `Options::view`, which is private.
fn view(tree: &Tree, shapes: &Shapes, asked: &Asked, size: DVec2) -> Result<View, String> {
    let globals = tree.globals();
    if let (Some(eye), Some(look)) = (asked.three("eye"), asked.three("look")) {
        return View::looking(eye, look, asked.number("fov").unwrap_or(45.0)).ok_or("eye and look are the same point".into());
    }
    if let Some(path) = asked.get("camera") {
        return tree.find(path).and_then(|node| View::of_node(tree, &globals, node)).ok_or(format!("no camera {path}"));
    }
    let first = tree.order().into_iter().find_map(|i| View::of_node(tree, &globals, i));
    Ok(first.unwrap_or_else(|| View::fit(shapes, size.x / size.y)))
}

impl Scene {
    pub fn open(asked: &Asked, tree: &Tree, limits: Limits) -> Result<Scene, String> {
        let globals = tree.globals();
        let shapes = Shapes::of(tree, &globals);
        let size = DVec2::new(asked.size[0] as f64, asked.size[1] as f64);
        let view = view(tree, &shapes, asked, size)?;
        let lights = Lights::of(tree, &globals, view.forward, asked.number("ambient"));
        let (order, mut rows) = (tree.order(), vec![-1; tree.nodes.len()]);
        for (row, node) in order.iter().enumerate() {
            rows[*node] = row as i32;
        }
        let lamps: Vec<usize> = order.iter().copied().filter(|n| tree.nodes[*n].light.is_some()).collect();
        let ambient = asked.number("ambient").unwrap_or(if lamps.is_empty() { 0.3 } else { 0.0 });
        let lamp = lamps.iter().map(|n| globals[*n].w_axis.truncate().distance(view.eye)).fold(0.0, f64::max);
        let paths = order.iter().map(|n| tree.path(*n)).collect();
        let mut out = Scene { shapes, view, size, faces: vec![], lights, ambient, lamp, paths, limits, rows, background: asked.three("background"), tiles: vec![] };
        out.faces = out.faces();
        out.tiles = vec![vec![]; asked.size[0].div_ceil(TILE) * asked.size[1].div_ceil(TILE)];
        for (i, face) in out.faces.iter().enumerate() {
            let across = asked.size[0].div_ceil(TILE);
            // One sample more on each side is far more than any step.
            let at = |v: f64, most: usize| (v / TILE as f64).clamp(0.0, most as f64 - 1.0) as usize;
            if face.high.cmplt(DVec2::splat(-1.0)).any() || face.low.cmpgt(size + 1.0).any() {
                continue;
            }
            for y in at(face.low.y - 1.0, asked.size[1].div_ceil(TILE))..=at(face.high.y + 1.0, asked.size[1].div_ceil(TILE)) {
                for x in at(face.low.x - 1.0, across)..=at(face.high.x + 1.0, across) {
                    out.tiles[y * across + x].push(i as u32);
                }
            }
        }
        Ok(out)
    }

    /// The grid and the sides are those of `Frame::new` and `Frame::face`.
    fn faces(&self) -> Vec<Face> {
        let (shapes, view) = (&self.shapes, &self.view);
        let far = shapes.points.iter().map(|p| p.distance(view.eye) + view.eye.length()).filter(|d| d.is_finite()).fold(1e-100, f64::max);
        let grid = (40.0 - far.log2().ceil()).exp2();
        let mut out = vec![];
        for (i, triangle) in shapes.triangles.iter().enumerate() {
            let seen = triangle.points.map(|p| (view.seen(shapes.points[p as usize]) * grid).round() / grid);
            let [a, b, c] = if view.flat { seen.map(|p| p.truncate().extend(1.0)) } else { seen };
            let edges = [b.cross(c), c.cross(a), a.cross(b)];
            let side = a.dot(edges[0]);
            if !(side.abs() > 0.0 && side.is_finite()) || side < 0.0 && !shapes.parts[triangle.part as usize].material.double_sided {
                continue;
            }
            let flat = self.clipped(seen).into_iter().map(|p| self.sample(p));
            let (low, high) = flat.fold((DVec2::INFINITY, DVec2::NEG_INFINITY), |(low, high), p| (low.min(p), high.max(p)));
            out.push(Face { triangle: i, seen, edges: edges.map(|e| e * side.signum()), side: side.abs(), front: side.signum(), low, high });
        }
        out
    }

    /// The part of a triangle that is not behind the eye. Nearer than half the near plane nothing is drawn.
    fn clipped(&self, seen: [DVec3; 3]) -> Vec<DVec3> {
        let inside = |p: DVec3| if self.view.flat { 1.0 } else { p.z - self.view.near / 2.0 };
        let mut out = vec![];
        for (i, a) in seen.iter().enumerate() {
            let b = seen[(i + 1) % 3];
            if inside(*a) >= 0.0 {
                out.push(*a);
            }
            if (inside(*a) >= 0.0) != (inside(b) >= 0.0) {
                out.push(a.lerp(b, inside(*a) / (inside(*a) - inside(b))));
            }
        }
        out
    }

    /// Where a point is in the picture, in samples from the top left.
    fn sample(&self, p: DVec3) -> DVec2 {
        let half = DVec2::new(self.view.tall * self.size.x / self.size.y, self.view.tall);
        (p.truncate() / if self.view.flat { 1.0 } else { p.z } / half * DVec2::new(1.0, -1.0) + 1.0) * self.size / 2.0
    }

    /// Through a place of the picture, 1 metre forward.
    pub fn ray(&self, at: DVec2) -> DVec3 {
        let (w, h, tall) = (self.size.x, self.size.y, self.view.tall);
        DVec3::new((at.x / w * 2.0 - 1.0) * tall * w / h, (1.0 - at.y / h * 2.0) * tall, 1.0)
    }

    /// The triangles that may cover a place or be within a step of it.
    pub fn near(&self, at: DVec2) -> Vec<usize> {
        let tile = (at / TILE as f64).floor();
        let list = &self.tiles[tile.y as usize * (self.size.x as usize).div_ceil(TILE) + tile.x as usize];
        let close = |f: &Face| at.cmpge(f.low - 0.01).all() && at.cmple(f.high + 0.01).all();
        list.iter().map(|f| *f as usize).filter(|f| close(&self.faces[*f])).collect()
    }

    /// The plane of a triangle at a place, inside it or not.
    pub fn on(&self, face: usize, at: DVec2) -> Hit {
        let (f, ray) = (&self.faces[face], self.ray(at));
        // In the order of e3d, to the last bit.
        let inner = DVec3::from(f.edges.map(|e| e.x * ray.x + (e.y * ray.y + e.z)));
        let share = inner / (inner.x + inner.y + inner.z);
        let [b, c] = [share.y, share.z].map(|s| f64::from(s as f32));
        Hit { face, z: share.dot(DVec3::from(f.seen.map(|p| p.z))), share: [1.0 - b - c, b, c] }
    }

    pub fn place(&self, hit: &Hit) -> Place<'_> {
        let triangle = &self.shapes.triangles[self.faces[hit.face].triangle];
        Place { shapes: &self.shapes, drawn: &self.shapes.parts[triangle.part as usize], corners: triangle.points, share: hit.share }
    }

    pub fn alpha(&self, face: usize) -> Alpha {
        self.shapes.parts[self.shapes.triangles[self.faces[face].triangle].part as usize].material.alpha
    }

    /// Everything at a place that is not cut out by its alpha at `cut_at`, the nearest first, and of two at the same depth the first in the file.
    pub fn hits(&self, near: &[usize], at: DVec2, cut_at: DVec2) -> Vec<Hit> {
        let ray = self.ray(at);
        let own = |e: DVec3| e.x > 0.0 || (e.x == 0.0 && (e.y > 0.0 || (e.y == 0.0 && e.z > 0.0)));
        let inside = |f: &Face| f.edges.iter().all(|e| (e.x * ray.x + (e.y * ray.y + e.z), own(*e)) > (0.0, false));
        let there = near.iter().filter(|f| inside(&self.faces[**f])).map(|f| self.on(*f, at));
        let there = there.filter(|h| !matches!(self.alpha(h.face), Alpha::Mask(_)) || !cut(self.alpha(h.face), || self.place(&self.on(h.face, cut_at)).base().w));
        let mut out: Vec<Hit> = there.collect();
        out.sort_by(|a, b| a.z.total_cmp(&b.z).then(a.face.cmp(&b.face)));
        out
    }

    pub fn within(&self, z: f64) -> bool {
        z >= self.view.near && z <= self.view.far
    }

    pub fn node(&self, face: usize) -> i32 {
        self.rows[self.shapes.parts[self.shapes.triangles[self.faces[face].triangle].part as usize].node]
    }

    /// The light where nothing is, as `Options::ground`.
    pub fn ground(&self, row: f64) -> DVec3 {
        let [top, bottom] = [GROUND_TOP, GROUND_BOTTOM].map(|c| DVec3::from(c.map(|c| linear(f64::from(c) / 255.0))));
        self.background.unwrap_or(top.lerp(bottom, row / self.size.y))
    }

    /// By how much a depth may be off: some last places, and what its slope adds over the step, but never past the triangle.
    pub fn give(&self, hit: &Hit) -> f64 {
        let (f, pixel) = (&self.faces[hit.face], 2.0 * self.view.tall / self.size.y);
        let depths = f.seen.map(|p| p.z);
        let mix = |v: [f64; 3]| (f.edges[0] * v[0] + f.edges[1] * v[1] + f.edges[2] * v[2]) / f.side;
        let slope = if self.view.flat { mix(depths).truncate().length() } else { mix([1.0; 3]).truncate().length() * hit.z * hit.z } * pixel * self.limits.aside;
        let room = depths.iter().map(|z| (z - hit.z).abs()).fold(0.0, f64::max);
        self.limits.depth * if self.view.flat { self.view.far.min(f64::MAX) } else { hit.z } + slope.min(room)
    }

    /// The nearest place inside a triangle, if a step reaches it.
    pub fn into(&self, face: usize, at: DVec2) -> Option<DVec2> {
        let seen = self.faces[face].seen;
        if !self.view.flat && seen.iter().any(|p| p.z < self.view.near) {
            return None;
        }
        let corners = seen.map(|p| self.sample(p));
        let on = |i: usize| {
            let (a, b) = (corners[i], corners[(i + 1) % 3]);
            a.lerp(b, ((at - a).dot(b - a) / (b - a).length_squared()).clamp(0.0, 1.0))
        };
        let nearest = [on(0), on(1), on(2)].into_iter().min_by(|p, q| p.distance(at).total_cmp(&q.distance(at)))?;
        // A little further, off the edge.
        Some(nearest.lerp((corners[0] + corners[1] + corners[2]) / 3.0, 1e-6)).filter(|p| p.distance(at) <= self.limits.aside)
    }

    /// Is an edge of it, or of a hole in it, so close that a step may cross it?
    pub fn edgy(&self, face: usize, at: DVec2) -> bool {
        let (ray, pixel) = (self.ray(at), 2.0 * self.view.tall / self.size.y);
        matches!(self.alpha(face), Alpha::Mask(_)) || self.faces[face].edges.iter().any(|e| (e.dot(ray) / (e.truncate().length() * pixel)).abs() <= self.limits.aside)
    }
}

/// The scene as its lines and `play` leave it.
pub fn tree(name: &str, asked: &Asked) -> Result<Tree, String> {
    let mut tree = World::open(name)?.tree().clone();
    if let Some(play) = asked.get("play") {
        let (model, number) = animate::find(&tree, None, play)?;
        let all = tree.nodes[model].animations.clone().ok_or("no animation")?;
        animate::pose(&mut tree, &all[number], asked.number("time").unwrap_or(0.0));
    }
    Ok(tree)
}
