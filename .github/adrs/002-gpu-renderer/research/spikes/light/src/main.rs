//! Spike 3: the light of e3d on the GPU, against e3d itself. See ../light.md.

mod compare;
mod gpu;
mod limit;
mod made;
mod raw;
mod scene;

use e3d::draw::{shapes::Shapes, view::View};
use e3d::load::read::Alpha;
use e3d::scene::{animate, commands, tree::Tree, world::World};
use glam::DVec3;
use gpu::Gpu;
use objc2_metal::MTLMathMode;
use std::path::Path;
use std::time::Instant;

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
    let all: [&dyn Fn() -> Case; 16] = [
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
        &|| case("street", format!("{}/../../../../../../scenes/street.scene", env!("CARGO_MANIFEST_DIR")), None, None),
        &|| case("sheet", made::sheet(1_000_000), None, Some(([0.0, 0.0, 2.5], [0.0; 3], 45.0))),
        &|| case("small", made::sheet(10_000), None, Some(([0.0, 0.0, 2.5], [0.0; 3], 45.0))),
    ];
    let known = ["DamagedHelmet", "Sponza", "TextureSettingsTest", "TextureTransformTest", "NormalTangentMirrorTest", "NormalTangentTest", "MetalRoughSpheres", "LightsPunctualLamp", "AlphaBlendModeTest", "Fox", "UnlitTest", "CesiumMan", "made", "street", "sheet", "small"];
    known.iter().zip(all).filter(|(n, _)| names.iter().any(|m| m == *n) || names.is_empty() && !["street", "sheet", "small"].contains(n)).map(|(_, c)| c()).collect()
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
    let mut all = vec![[(0, 0, 0.0f64, 0.0f64); 12]; ways.len()];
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
            // A fault can also change which triangle a point sees. Edges do that too, so this is a number to compare.
            all[n][11].0 += f.other;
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
        for (name, (over, scenes, near, most)) in limit::TERMS.iter().map(|t| t.0).chain(["picture", "other"]).zip(all).filter(|(_, t)| t.0 > 0 || ways.len() < 9) {
            println!("  {name:9} over {over} in {scenes} scenes, {near:.1e} {most:.1e}");
        }
    }
}

/// From the pose to the pixels in memory, best of ten, beside e3d on one thread with its textures decoded.
fn time(ways: &[String], names: &[String]) {
    // macOS keeps compiled shaders, so one that it has not seen needs a number that is new.
    let mark = format!("mark{}", std::time::UNIX_EPOCH.elapsed().unwrap().as_nanos());
    for on in [&["safe", &mark][..], &["safe"]] {
        let (gpu, start) = (Gpu::new(), Instant::now());
        gpu.program(on, MTLMathMode::Safe, false);
        println!("compiled in {:.1} ms, {}", start.elapsed().as_secs_f64() * 1e3, if on.len() > 1 { "new" } else { "seen before" });
    }
    println!("scene | size | e3d | way | whole | shapes | buffers | fill | light | longest piece | read, in ms");
    for name in ["small", "sheet", "Sponza", "DamagedHelmet", "CesiumMan", "street"].into_iter().filter(|n| names.is_empty() || names.iter().any(|m| m == n)) {
        let mut gpu = Gpu::new();
        let c = cases(&[name.into()]).remove(0);
        let start = Instant::now();
        let pictures = scene::Pictures::of(&mut gpu, &c.tree, &c.files, ways.iter().any(|w| w.contains("sampler")));
        eprintln!("{name}: pictures in {:.0} ms", start.elapsed().as_secs_f64() * 1e3);
        for size in [[640, 400], [1920, 1080], [3840, 2160]] {
            let mut options = commands::Options::default();
            let mut set = |name: &str, value: String| options.set("draw", name, &value).unwrap();
            set("size", format!("{}x{}", size[0], size[1]));
            set("threads", "1".into());
            if let Some([eye, look]) = c.camera {
                let three = |v: DVec3| format!("{},{},{}", v.x, v.y, v.z);
                set("eye", three(eye));
                set("look", three(look));
                set("fov", c.fov.to_string());
            }
            let ms = |start: Instant| start.elapsed().as_secs_f64() * 1e3;
            let e3d = (0..3).map(|_| (Instant::now(), commands::picture(&c.tree, &options).unwrap())).map(|(s, _)| ms(s)).skip(1).fold(f64::INFINITY, f64::min);
            for way in ways.iter().map(|w| Way(w.clone())) {
                let program = way.program(&gpu);
                let mut best = [f64::INFINITY; 7];
                for _ in 0..10 {
                    let start = Instant::now();
                    let globals = c.tree.globals();
                    let (shapes, view) = c.shapes(&globals, size);
                    let shaped = ms(start);
                    let ask = scene::Ask { size, smooth: 2, ambient: 0.3, ground: compare::ground(), on: &[] };
                    let pose = scene::pose(&gpu, &c.tree, &globals, &shapes, &view, &pictures, &ask);
                    let ready = ms(start);
                    let out = gpu.room(size[0] * size[1] * 3);
                    let gpu_times = gpu.draw(&program, &pose.buffers, pose.tris.len(), size.map(|s| s * 2), 2, false, 270, &out, None).0;
                    let drawn = ms(start);
                    let pixels: Vec<u8> = gpu.read(&out, size[0] * size[1] * 3);
                    let whole = ms(start);
                    std::hint::black_box(pixels);
                    let light = &gpu_times[1..];
                    let now = [whole, shaped, ready - shaped, gpu_times[0] * 1e3, light.iter().sum::<f64>() * 1e3, gpu_times.iter().fold(0.0, |a: f64, b| a.max(*b)) * 1e3, whole - drawn];
                    best = std::array::from_fn(|i| best[i].min(now[i]));
                }
                println!("{name} | {}x{} | {e3d:.0} | {} | {}", size[0], size[1], way.0, best.map(|t| format!("{t:.2}")).join(" | "));
            }
        }
    }
}

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let split = args.iter().position(|a| a == "--").unwrap_or(args.len());
    match args.first().map(String::as_str) {
        Some("terms") => terms(&args[1..split], args.get(split + 1..).unwrap_or(&[])),
        Some("time") => time(&args[1..split], args.get(split + 1..).unwrap_or(&[])),
        Some("run") => {
            if let Err(e) = raw::run(&args[1..]) {
                eprintln!("light: {e}");
                std::process::exit(1);
            }
        }
        _ => println!("light run [FAULT...] | light terms WAY... [-- SCENE...] | light time WAY... [-- SCENE...]"),
    }
}
