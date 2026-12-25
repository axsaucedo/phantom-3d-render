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

