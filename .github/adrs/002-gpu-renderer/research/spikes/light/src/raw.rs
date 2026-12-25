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

