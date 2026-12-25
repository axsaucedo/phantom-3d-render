//! Two scenes that no sample has.

use serde_json::{Value, json};
use std::path::Path;

/// Numbers that look random and are the same each time.
fn noise(count: usize) -> Vec<u8> {
    let mut x = 88172645463325252u64;
    (0..count).map(|_| { x ^= x << 13; x ^= x >> 7; x ^= x << 17; (x >> 32) as u8 }).collect()
}

fn image(name: &str, side: usize, sixteen: bool) -> Value {
    let mut bytes = vec![];
    let mut encoder = png::Encoder::new(&mut bytes, side as u32, side as u32);
    encoder.set_color(png::ColorType::Rgb);
    encoder.set_depth(if sixteen { png::BitDepth::Sixteen } else { png::BitDepth::Eight });
    encoder.write_header().unwrap().write_image_data(&noise(side * side * if sixteen { 6 } else { 3 })).unwrap();
    std::fs::write(folder().join(name), bytes).unwrap();
    json!({"uri": name})
}

fn folder() -> std::path::PathBuf {
    let folder = std::env::var("LIGHT_TMP").expect("LIGHT_TMP is not set");
    std::fs::create_dir_all(&folder).unwrap();
    Path::new(&folder).to_path_buf()
}

/// Meshes of places, normals, two sets of uv and triangles, one node each, and a file for their numbers.
fn save(name: &str, meshes: Vec<(Vec<[f32; 10]>, Vec<u32>)>, mut json: Value) -> String {
    let (mut data, mut views, mut accessors, mut all) = (vec![], vec![], vec![], vec![]);
    for (m, (points, index)) in meshes.iter().enumerate() {
        let first = accessors.len();
        for (from, width, kind) in [(0, 3, "VEC3"), (3, 3, "VEC3"), (6, 2, "VEC2"), (8, 2, "VEC2")] {
            views.push(json!({"buffer": 0, "byteOffset": data.len(), "byteLength": points.len() * width * 4}));
            data.extend(points.iter().flat_map(|p| &p[from..from + width]).flat_map(|x| x.to_le_bytes()));
            let edge = |f: fn(f32, f32) -> f32| (from..from + width).map(|k| points.iter().map(|p| p[k]).reduce(f).unwrap()).collect::<Vec<_>>();
            accessors.push(json!({"bufferView": views.len() - 1, "componentType": 5126, "count": points.len(), "type": kind, "min": edge(f32::min), "max": edge(f32::max)}));
        }
        views.push(json!({"buffer": 0, "byteOffset": data.len(), "byteLength": index.len() * 4}));
        data.extend(index.iter().flat_map(|x| x.to_le_bytes()));
        accessors.push(json!({"bufferView": views.len() - 1, "componentType": 5125, "count": index.len(), "type": "SCALAR"}));
        all.push(json!({"primitives": [{"attributes": {"POSITION": first, "NORMAL": first + 1, "TEXCOORD_0": first + 2, "TEXCOORD_1": first + 3}, "indices": first + 4, "material": m}]}));
    }
    json["asset"] = json!({"version": "2.0"});
    json["scenes"] = json!([{"nodes": (0..json["nodes"].as_array().unwrap().len()).collect::<Vec<_>>()}]);
    json["buffers"] = json!([{"uri": format!("{name}.bin"), "byteLength": data.len()}]);
    (json["bufferViews"], json["accessors"], json["meshes"]) = (json!(views), json!(accessors), json!(all));
    std::fs::write(folder().join(format!("{name}.bin")), data).unwrap();
    let file = folder().join(format!("{name}.gltf"));
    std::fs::write(&file, json.to_string()).unwrap();
    file.display().to_string()
}

/// Four squares: a texture that repeats a thousand times, one whose uv start at 1000, one of 16 bits that is mirrored and uses the second uv,
/// and one that is smooth as a mirror. Above them a spot with a range and a lamp without one.
pub fn corners() -> String {
    let square = |x: f32, y: f32, u: [f32; 2], v: [f32; 2]| {
        let corner = |i: f32, j: f32| [x + i * 0.95, y + j * 0.95, 0.2 * i, 0.0, 0.0, 1.0, u[0] + (u[1] - u[0]) * i, u[0] + (u[1] - u[0]) * j, v[0] + (v[1] - v[0]) * i, v[0] + (v[1] - v[0]) * j];
        (vec![corner(0.0, 0.0), corner(1.0, 0.0), corner(1.0, 1.0), corner(0.0, 1.0)], vec![0, 1, 2, 0, 2, 3])
    };
    let meshes = vec![
        square(-1.0, 0.0, [0.0, 1000.0], [0.0, 1.0]),
        square(0.0, 0.0, [1000.3, 1001.1], [0.0, 1.0]),
        square(-1.0, -1.0, [0.0, 1.0], [-1.3, 1.7]),
        square(0.0, -1.0, [0.0, 3.0], [0.0, 1.0]),
    ];
    let paint = |base: Value, metal: f64, rough: f64| {
        let mut out = json!({"pbrMetallicRoughness": {"metallicFactor": metal, "roughnessFactor": rough}, "doubleSided": true});
        if base.is_object() {
            out["pbrMetallicRoughness"]["baseColorTexture"] = base;
        }
        out
    };
    let moved = json!({"KHR_texture_transform": {"scale": [2.3, 0.9], "rotation": 0.4, "offset": [0.1, -0.2]}});
    let mut third = paint(json!({"index": 1, "texCoord": 1, "extensions": moved}), 0.3, 0.6);
    third["occlusionTexture"] = json!({"index": 0, "texCoord": 1, "strength": 0.7});
    let kind = json!({"KHR_lights_punctual": {"lights": [
        {"type": "spot", "intensity": 30, "range": 6, "spot": {"innerConeAngle": 0.2, "outerConeAngle": 0.45}}, {"type": "point", "intensity": 4, "color": [1, 0.6, 0.3]}]}});
    let light = |n: usize, place: [f64; 3]| json!({"translation": place, "extensions": {"KHR_lights_punctual": {"light": n}}});
    let nodes = json!([{"mesh": 0}, {"mesh": 1}, {"mesh": 2}, {"mesh": 3}, light(0, [0.1, 0.2, 2.5]), light(1, [0.8, -0.6, 1.0])]);
    save("made", meshes, json!({
        "extensionsUsed": ["KHR_lights_punctual", "KHR_texture_transform"], "extensions": kind, "nodes": nodes,
        "images": [image("eight.png", 1024, false), image("sixteen.png", 200, true)], "samplers": [{}, {"wrapS": 33648, "wrapT": 33071}],
        "textures": [{"source": 0, "sampler": 0}, {"source": 1, "sampler": 1}],
        "materials": [paint(json!({"index": 0}), 0.0, 0.5), paint(json!({"index": 0}), 0.2, 0.4), third, paint(Value::Null, 1.0, 0.0)],
    }))
}

/// The bumpy sheet of check/speed.py with so many triangles.
pub fn sheet(count: usize) -> String {
    let across = (count as f64 / 2.0 * 1.6).sqrt().round() as usize;
    let down = count / 2 / across;
    let mut points = vec![];
    for j in 0..=down {
        for i in 0..=across {
            let (x, y) = (-1.7 + 3.4 * i as f32 / across as f32, -1.1 + 2.2 * j as f32 / down as f32);
            let ((a, b), (c, d)) = ((5.0 * x).sin_cos(), (6.0 * y).sin_cos());
            let n = glam::Vec3::new(-0.5 * b * d, 0.6 * a * c, 1.0).normalize();
            points.push([x, y, 0.1 * a * d, n.x, n.y, n.z, x * 2.0, -y * 2.0, 0.0, 0.0]);
        }
    }
    let row = across as u32 + 1;
    let index = (0..down as u32).flat_map(|j| (0..across as u32).map(move |i| j * row + i)).flat_map(|c| [c, c + 1, c + row + 1, c, c + row + 1, c + row]).collect();
    save("sheet", vec![(points, index)], json!({
        "extensionsUsed": ["KHR_lights_punctual"], "extensions": {"KHR_lights_punctual": {"lights": [{"type": "point", "intensity": 20}]}},
        "nodes": [{"mesh": 0}, {"translation": [1, 1, 2], "extensions": {"KHR_lights_punctual": {"light": 0}}}],
        "images": [image("sheet.png", 1024, false)], "textures": [{"source": 0}],
        "materials": [{"pbrMetallicRoughness": {"baseColorTexture": {"index": 0}, "metallicFactor": 0.2, "roughnessFactor": 0.5}}],
    }))
}
