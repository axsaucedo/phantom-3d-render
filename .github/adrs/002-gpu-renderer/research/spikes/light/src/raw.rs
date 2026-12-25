//! Writes the files that `e3d raw --gpu` and `e3d draw --gpu` will write, to prove the judge in check/gpu/. It takes the lines of `e3d run`, each behind the
//! name of a scene. See-through surfaces are drawn layer by layer and mixed here.

use crate::gpu::{Gpu, Program};
use crate::scene::{Ask, Pictures, Pose, pose};
use crate::{Case, case, compare::ground};
use e3d::draw::texture::encoded;
use e3d::draw::{shapes::Shapes, view::View};
use e3d::load::read::Alpha;
use e3d::scene::{commands::Options, file};
use e3d::show::files;
use glam::{DVec3, Vec3};
use objc2_metal::MTLMathMode;
use std::collections::HashMap;
use std::path::Path;

/// Each has a place in the shader, in `pose` or below. Any other is an error.
const FAULTS: [&str; 40] = [
    "none", "bright", "gamma", "pi", "alpha", "shadowing", "fresnel", "diffuse", "falloff", "cone", "green", "decode", "late", "half_texel", "mirrored", "upside_down", "uv_turn", "uv_order", "swapped", "png_gamma",
    "occlusion", "cutoff", "second_uv", "tangent", "emission", "spot_way", "bright1", "rough1", "texel", "corner", "unrounded", "twins", "front_first", "first_lost", "last_lost", "layers_swapped", "node", "neighbour",
    "naive_uv", "naive_half",
];

/// What the shader writes for a sample: the triangle, the terms, and alpha.
type Sample = [f32; 26];

struct Drawn {
    size: [usize; 2],
    /// The solid surfaces, and over them the others from the back.
    layers: Vec<Vec<Sample>>,
    shapes: Shapes,
    view: View,
    pose: Pose,
    background: [DVec3; 2],
}

fn three(words: &HashMap<String, String>, name: &str) -> Option<[f64; 3]> {
    file::numbers(words.get(name)?)?.try_into().ok()
}

impl Drawn {
    fn new(gpu: &Gpu, program: &Program, on: &[&str], case: &Case, pictures: &Pictures, words: &HashMap<String, String>, size: [usize; 2]) -> Drawn {
        let globals = case.tree.globals();
        let shapes = Shapes::of(&case.tree, &globals);
        let view = case.view(&case.tree, &globals, &shapes, size);
        let lamps = case.tree.nodes.iter().any(|n| n.light.is_some());
        let ambient = words.get("ambient").map_or(if lamps { 0.0 } else { 0.3 }, |a| a.parse().unwrap());
        let background = three(words, "background").map_or(ground(), |b| [b.into(); 2]);
        let pose = pose(gpu, &case.tree, &globals, &shapes, &view, pictures, &Ask { size, smooth: 1, ambient, ground: background, on });
        let (count, out) = (size[0] * size[1], gpu.room(size[0] * size[1] * size_of::<Sample>()));
        let mut below = gpu.draw(program, &pose.buffers, pose.tris.len(), size, 1, true, 200, &out, None).1;
        let mut layers: Vec<Vec<Sample>> = vec![gpu.read(&out, count)];
        while shapes.parts.iter().any(|p| p.material.alpha == Alpha::Blend) {
            assert!(layers.len() < 100, "the layers do not end");
            below = gpu.draw(program, &pose.buffers, pose.tris.len(), size, 1, true, 200, &out, Some(&below)).1;
            let layer: Vec<Sample> = gpu.read(&out, count);
            if layer.iter().all(|s| s[0].to_bits() == 0) {
                break;
            }
            layers.push(layer);
        }
        Drawn { size, layers, shapes, view, pose, background }
    }

    /// The nearest surface at a sample, and the light of all.
    fn at(&self, i: usize, ground: Vec3, on: &[&str]) -> (Option<&Sample>, Vec3) {
        let there = |s: &&Sample| s[0].to_bits() > 0;
        let light = |s: &Sample| Vec3::from_slice(&s[22..25]);
        let solid = Some(&self.layers[0][i]).filter(there);
        let mut list: Vec<&Sample> = self.layers[1..].iter().map(|l| &l[i]).filter(there).collect();
        let has = |name: &str| on.contains(&name);
        if has("front_first") {
            list.reverse();
        }
        if has("layers_swapped") && list.len() > 1 {
            list.swap(0, 1);
        }
        if has("first_lost") && !list.is_empty() {
            list.remove(0);
        }
        if has("last_lost") {
            list.pop();
        }
        let mix = list.iter().fold(solid.map_or(ground, light), |below, s| below + (light(s) - below) * s[25]);
        (list.last().copied().or(solid), mix)
    }

    fn ground(&self, row: f64) -> Vec3 {
        self.background[0].lerp(self.background[1], row / self.size[1] as f64).as_vec3()
    }

    fn raw(&self, case: &Case, show: &str, to: &Path, on: &[&str]) -> Result<(), String> {
        let ([w, h], order) = (self.size, case.tree.order());
        let node = |s: Option<&Sample>| s.map_or(-1, |s| order.iter().position(|n| *n == self.shapes.parts[self.pose.tris[s[0].to_bits() as usize - 1].part as usize].node).unwrap() as i32);
        std::fs::create_dir_all(to).map_err(|e| e.to_string())?;
        let mut all: Vec<_> = (0..w * h).map(|i| self.at(i, self.ground((i / w) as f64 + 0.5), on)).collect();
        let mut nodes: Vec<i32> = all.iter().map(|(s, _)| node(*s)).collect();
        // A judge that takes the node from one surface and the colour from another would let both of these pass.
        for i in (0..w * h - 1).filter(|i| i % w < w - 1) {
            if nodes[i] != nodes[i + 1] && nodes[i] >= 0 && nodes[i + 1] >= 0 {
                if on.contains(&"node") {
                    nodes[i] = nodes[i + 1];
                }
                if on.contains(&"neighbour") {
                    all[i].1 = all[i + 1].1;
                }
            }
        }
        for name in show.split(',') {
            let bytes: Vec<[u8; 4]> = match name {
                "node" => nodes.iter().map(|n| n.to_le_bytes()).collect(),
                "depth" => all.iter().map(|(s, _)| s.map_or(f32::INFINITY, |s| s[1]).to_le_bytes()).collect(),
                "metal" | "rough" => all.iter().map(|(s, _)| s.map_or(0.0, |s| s[if name == "metal" { 11 } else { 12 }]).to_le_bytes()).collect(),
                _ => all.iter().flat_map(|(s, light)| self.three(name, *s, *light).to_array().map(f32::to_le_bytes)).collect(),
            };
            let (kind, shape) = if name == "node" { ("<i4", format!("{h}, {w}")) } else { ("<f4", format!("{h}, {w}{}", if bytes.len() > w * h { ", 3" } else { "" })) };
            files::npy(&to.join(format!("{name}.npy")), kind, &shape, bytes.into_iter())?;
        }
        let paths: Vec<String> = order.iter().map(|n| case.tree.path(*n)).collect();
        files::write(&to.join("nodes.json"), serde_json::json!(paths).to_string().as_bytes())
    }

    fn three(&self, name: &str, sample: Option<&Sample>, light: Vec3) -> Vec3 {
        let Some(s) = sample else { return if name == "light" { light } else { Vec3::ZERO } };
        let of = |i: usize| Vec3::from_slice(&s[i..i + 3]);
        match name {
            "position" => of(2) + self.view.eye.as_vec3(),
            "face" => {
                let f = self.pose.tris[s[0].to_bits() as usize - 1].face;
                Vec3::from_slice(&f) * f[3]
            }
            "normal" => of(5),
            "base" => of(8),
            "diffuse" => of(13),
            "specular" => of(16),
            "emit" => of(19),
            _ => light,
        }
    }

    fn png(&self, smooth: usize, exposure: f64, to: &Path, on: &[&str]) -> Result<(), String> {
        let [w, h] = self.size.map(|s| s / smooth);
        let mut out = Vec::with_capacity(w * h * 3);
        for i in 0..w * h {
            let (x, y) = (i % w, i / w);
            let ground = self.ground((y as f64 + 0.5) * smooth as f64);
            let sample = |k: usize| self.at((y * smooth + k / smooth) * w * smooth + x * smooth + k % smooth, ground, on).1;
            let sum = (0..smooth * smooth).map(sample).sum::<Vec3>() * exposure as f32 / (smooth * smooth) as f32;
            let curve = |c: f32| if on.contains(&"png_gamma") { f64::from(c).powf(1.0 / 2.2) } else { encoded(f64::from(c)) };
            out.extend(sum.clamp(Vec3::ZERO, Vec3::ONE).to_array().map(|c| (curve(c) as f32 * 255.0).round() as u8));
        }
        files::png(to, w, h, &out)
    }
}

/// Answers the lines of `e3d run`, each behind the name of a scene.
pub fn run(faults: &[String]) -> Result<(), String> {
    if let Some(bad) = faults.iter().find(|f| !FAULTS.contains(&f.as_str())) {
        return Err(format!("no fault {bad}; there are {}", FAULTS.join(", ")));
    }
    let on: Vec<&str> = faults.iter().map(String::as_str).chain(["safe"]).collect();
    let mut gpu = Gpu::new();
    gpu.twins = on.contains(&"twins");
    let program = gpu.program(&on, MTLMathMode::Safe, false);
    for line in std::io::stdin().lines() {
        let done = answer(&mut gpu, &program, &on, &line.map_err(|e| e.to_string())?);
        println!("{}", done.map_or_else(|e| serde_json::json!({"error": e}), |()| serde_json::json!({"ok": true})));
    }
    Ok(())
}

fn answer(gpu: &mut Gpu, program: &Program, on: &[&str], line: &str) -> Result<(), String> {
    let mut line = file::words(line)?;
    line.retain(|w| w != "gpu");
    let [scene, command, to] = <[String; 3]>::try_from(line.drain(..3).collect::<Vec<_>>()).unwrap();
    let words: HashMap<String, String> = file::pairs(&line)?.into_iter().collect();
    let mut options = Options::default();
    for (key, value) in &words {
        options.set(&command, key, value)?;
    }
    let number = |name: &str, usual: f64| words.get(name).map_or(usual, |n| n.parse().unwrap());
    let play = words.get("play").map(|p| (p.as_str(), number("time", 0.0)));
    let camera = three(&words, "eye").zip(three(&words, "look")).map(|(eye, look)| (eye, look, number("fov", 45.0)));
    let case = case("", scene, play, camera);
    let pictures = Pictures::of(gpu, &case.tree, &case.files, false);
    let smooth = if command == "draw" { number("smooth", 2.0) as usize } else { 1 };
    let drawn = Drawn::new(gpu, program, on, &case, &pictures, &words, [options.width * smooth, options.height * smooth]);
    match (command.as_str(), words.get("show")) {
        ("raw", Some(show)) => drawn.raw(&case, show, Path::new(&to), on),
        ("draw", None) => drawn.png(smooth, number("exposure", 1.0), Path::new(&to), on),
        _ => Err(format!("no command {command}")),
    }
}
