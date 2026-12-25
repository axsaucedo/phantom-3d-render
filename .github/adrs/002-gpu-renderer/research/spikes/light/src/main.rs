//! Spike 3: the light of e3d on the GPU, against e3d itself. See ../light.md.

mod gpu;
mod scene;

use e3d::draw::{shapes::Shapes, view::View};
use e3d::load::read::Alpha;
use e3d::scene::{animate, commands, tree::Tree, world::World};
use glam::DVec3;
use gpu::Gpu;
use objc2_metal::MTLMathMode;
use std::path::Path;

pub struct Case {
    name: &'static str,
    file: String,
    tree: Tree,
    files: Vec<Vec<Vec<u8>>>,
    camera: Option<[DVec3; 2]>,
    fov: f64,
}

/// A model with its own camera, or one that looks from the first place to the second.
fn case(name: &'static str, file: String, play: Option<(&str, f64)>, camera: Option<([f64; 3], [f64; 3], f64)>) -> Case {
    let mut tree = World::open(&file).unwrap_or_else(|e| panic!("{e}")).tree().clone();
    if let Some((play, time)) = play {
        let (model, number) = animate::find(&tree, None, play).unwrap();
        let all = tree.nodes[model].animations.clone().unwrap();
        animate::pose(&mut tree, &all[number], time);
    }
    let mut names = vec![file.clone()];
    if !commands::is_gltf(Path::new(&file)) {
        let text = std::fs::read_to_string(&file).unwrap();
        names = text.split_whitespace().filter_map(|w| w.strip_prefix("file=")).map(|f| Path::new(&file).with_file_name(f).display().to_string()).collect();
    }
    let images = |name: &String| {
        let file = commands::open(Path::new(name)).unwrap();
        (0..file.json["images"].as_array().map_or(0, Vec::len)).map(|i| file.image(i).unwrap_or_default().to_vec()).collect()
    };
    Case { name, files: names.iter().map(images).collect(), file, tree, camera: camera.map(|c| [c.0.into(), c.1.into()]), fov: camera.map_or(45.0, |c| c.2) }
}

impl Case {
    fn view(&self, tree: &Tree, globals: &[glam::DMat4], shapes: &Shapes, [w, h]: [usize; 2]) -> View {
        if let Some([eye, look]) = self.camera {
            return View::looking(eye, look, self.fov).unwrap();
        }
        let first = tree.order().into_iter().find_map(|i| View::of_node(tree, globals, i));
        first.unwrap_or_else(|| View::fit(shapes, w as f64 / h as f64))
    }

    /// The scene without what is see-through, which is not a part of this spike.
    fn shapes(&self, globals: &[glam::DMat4], size: [usize; 2]) -> (Shapes, View) {
        let mut shapes = Shapes::of(&self.tree, globals);
        let view = self.view(&self.tree, globals, &shapes, size);
        shapes.triangles.retain(|t| shapes.parts[t.part as usize].material.alpha != Alpha::Blend);
        (shapes, view)
    }
}

fn main() {
    let mut gpu = Gpu::new();
    let program = gpu.program(&[], MTLMathMode::Safe, false);
    let samples = std::env::var("ENGINE_ASSETS").expect("ENGINE_ASSETS is not set");
    let c = case("DamagedHelmet", format!("{samples}/samples/Models/DamagedHelmet/glTF/DamagedHelmet.gltf"), None, None);
    let globals = c.tree.globals();
    let size = [640, 400];
    let (shapes, view) = c.shapes(&globals, size);
    let pictures = scene::Pictures::of(&mut gpu, &c.tree, &c.files, false);
    let ask = scene::Ask { size, smooth: 2, ambient: 0.3, ground: [DVec3::ZERO; 2], on: &[] };
    let pose = scene::pose(&gpu, &c.tree, &globals, &shapes, &view, &pictures, &ask);
    let out = gpu.room(size[0] * size[1] * 3);
    let times = gpu.draw(&program, &pose.buffers, pose.tris.len(), [size[0] * 2, size[1] * 2], 2, false, 400, &out);
    println!("{} {} {times:?} {} bytes", c.name, c.file, pictures.bytes);
    e3d::show::files::png(Path::new("tmp/light.png"), size[0], size[1], &gpu.read::<u8>(&out, size[0] * size[1] * 3)).unwrap();
}
