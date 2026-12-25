//! Spike 3: the light of e3d on the GPU, against e3d itself. See ../light.md.

mod compare;
mod gpu;
mod limit;
mod made;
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
    Case { name, files: names.iter().map(images).collect(), tree, camera: camera.map(|c| [c.0.into(), c.1.into()]), fov: camera.map_or(45.0, |c| c.2) }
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

fn cases(names: &[String]) -> Vec<Case> {
    let assets = std::env::var("ENGINE_ASSETS").expect("ENGINE_ASSETS is not set");
    let model = |name: &str| format!("{assets}/samples/Models/{name}/glTF/{name}.gltf");
    let all: [&dyn Fn() -> Case; 15] = [
        &|| case("DamagedHelmet", model("DamagedHelmet"), None, None),
        &|| case("Sponza", model("Sponza"), None, Some(([-8.0, 2.0, 0.0], [5.0, 3.0, 0.0], 60.0))),
        &|| case("TextureSettingsTest", model("TextureSettingsTest"), None, None),
        &|| case("TextureTransformTest", model("TextureTransformTest"), None, None),
        &|| case("NormalTangentMirrorTest", model("NormalTangentMirrorTest"), None, None),
        &|| case("NormalTangentTest", model("NormalTangentTest"), None, None),
        &|| case("MetalRoughSpheres", model("MetalRoughSpheres"), None, None),
        &|| case("LightsPunctualLamp", model("LightsPunctualLamp"), None, None),
        &|| case("AlphaBlendModeTest", model("AlphaBlendModeTest"), None, None),
        &|| case("Fox", model("Fox"), Some(("Run", 0.5)), None),
        &|| case("UnlitTest", model("UnlitTest"), None, None),
        &|| case("CesiumMan", model("CesiumMan"), Some(("0", 0.5)), None),
        &|| case("made", made::corners(), None, Some(([0.0, 0.3, 3.0], [0.0, 0.0, 0.0], 45.0))),
        &|| case("street", format!("{}/../../../../../../../scenes/street.scene", env!("CARGO_MANIFEST_DIR")), None, None),
        &|| case("sheet", made::sheet(1_000_000), None, Some(([0.0, 0.0, 2.5], [0.0; 3], 45.0))),
    ];
    let known = ["DamagedHelmet", "Sponza", "TextureSettingsTest", "TextureTransformTest", "NormalTangentMirrorTest", "NormalTangentTest", "MetalRoughSpheres", "LightsPunctualLamp", "AlphaBlendModeTest", "Fox", "UnlitTest", "CesiumMan", "made", "street", "sheet"];
    known.iter().zip(all).filter(|(n, _)| names.iter().any(|m| m == *n) || names.is_empty() && !["street", "sheet"].contains(n)).map(|(_, c)| c()).collect()
}

/// What a variant of the shader is called: its mode, own or sampler, and the faults and ways in it, with a comma between.
struct Way(String);

impl Way {
    fn program(&self, gpu: &Gpu) -> gpu::Program {
        let mode = [("safe", MTLMathMode::Safe), ("relaxed", MTLMathMode::Relaxed), ("fast", MTLMathMode::Fast)];
        gpu.program(&self.on(), mode.iter().find(|m| self.on().contains(&m.0)).map_or(MTLMathMode::Safe, |m| m.1), self.on().contains(&"sampler"))
    }

    fn on(&self) -> Vec<&str> {
        self.0.split(',').collect()
    }
}

/// Compares every scene with each variant. The first one is told term by term, the others by what they change.
fn terms(ways: &[String], names: &[String]) {
    let mut gpu = Gpu::new();
    let ways: Vec<(Way, gpu::Program)> = ways.iter().map(|w| Way(w.clone())).map(|w| (w.program(&gpu), w)).map(|(p, w)| (w, p)).collect();
    // For each variant and term: pixels over the limit, scenes with such, the largest 99.9th part and the largest difference.
    let mut all = vec![[(0, 0, 0.0f64, 0.0f64); 11]; ways.len()];
    for c in cases(names) {
        let pictures = scene::Pictures::of(&mut gpu, &c.tree, &c.files, ways.iter().any(|w| w.0.on().contains(&"sampler")));
        let truth = compare::Truth::of(&gpu, &c, &pictures);
        for (n, (way, program)) in ways.iter().enumerate() {
            let f = truth.compare(&gpu, &c, &pictures, program, &way.on());
            let two = f.steps[2..].iter().sum::<usize>();
            if n == 0 {
                let part = |n: usize| n as f64 * 100.0 / f.hit as f64;
                println!("{} hit {} same {:.3}% beside {} of them over {} | picture: other triangle {} step 0:{} 1:{} more:{two} over {}", c.name, f.hit, part(f.same), f.beside, f.beside_over, f.other, f.steps[0], f.steps[1], f.wrong);
            }
            let total = &mut all[n][10];
            *total = (total.0 + f.wrong, total.1 + usize::from(f.wrong > 0), 0.0, total.3.max(two as f64));
            for (((name, ..), mut row), total) in limit::TERMS.iter().zip(f.rows).zip(&mut all[n]) {
                row.off.sort_by(|a, b| a.0.total_cmp(&b.0));
                row.limits.sort_by(f64::total_cmp);
                let count = row.off.len();
                let ((most, at), (worst, by), near) = (row.off[count - 1], row.worst, row.off[count * 999 / 1000].0);
                *total = (total.0 + row.over, total.1 + usize::from(row.over > 0), total.2.max(near), total.3.max(most));
                let place = |i: usize| format!("{},{}", i % compare::POINTS[0], i / compare::POINTS[0]);
                if n == 0 && most > 0.0 {
                    println!("  {name:9} {:.1e} {near:.1e} {most:.1e} at {:8} | limit {:.1e} {:.1e} {:.1e} over {} worst {worst:.2} at {}", row.off[count / 2].0, place(at), row.limits[count / 2], row.limits[count * 999 / 1000], row.limits[count - 1], row.over, place(by));
                }
            }
        }
    }
    for ((way, _), all) in ways.iter().zip(all) {
        println!("{}", way.0);
        for (name, (over, scenes, near, most)) in limit::TERMS.iter().map(|t| t.0).chain(["picture"]).zip(all).filter(|(_, t)| t.0 > 0 || ways.len() < 9) {
            println!("  {name:9} over {over} in {scenes} scenes, {near:.1e} {most:.1e}");
        }
    }
}

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    match args.first().map(String::as_str) {
        Some("terms") => {
            let split = args.iter().position(|a| a == "--").unwrap_or(args.len());
            terms(&args[1..split], args.get(split + 1..).unwrap_or(&[]))
        }
        _ => println!("light terms WAY... [-- SCENE...]"),
    }
}
