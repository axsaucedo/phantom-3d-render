//! Turns a file without errors into nodes of the tree. What a node needs it holds by itself, so nothing later asks the file again.

use super::open::{BLANK, Elements, File, INDEX, ROOM, list, shape, size, whole};
use crate::draw::texture::{Picture, Texture, Wrap};
use crate::draw::view::{Camera, Lens};
use crate::scene::tree::{Node, Place, Tree, unit};
use glam::{DMat4, DQuat, DVec3, Vec3};
use serde_json::Value;
use std::collections::{HashMap, HashSet};
use std::sync::Arc;

pub struct Mesh {
    pub parts: Vec<Part>,
}

/// One primitive that is made of triangles.
pub struct Part {
    pub points: Vec<Vec3>,
    /// Empty if the file has none.
    pub normals: Vec<Vec3>,
    /// The first three numbers of each tangent, and the fourth. Empty if the file has none.
    pub tangents: Vec<Vec3>,
    pub hands: Vec<f32>,
    /// Every set of uv, and the first colours. Both may be empty.
    pub uv: Vec<Vec<[f32; 2]>>,
    pub colors: Vec<[f32; 4]>,
    /// The changing shapes: what each adds to the points, the normals and the tangents. Any may be empty.
    pub shapes: Vec<[Vec<Vec3>; 3]>,
    /// Sets of four bones for each point: numbers in the skin, and weights.
    pub bones: Vec<(Vec<u32>, Vec<f32>)>,
    /// Counter-clockwise from the front.
    pub triangles: Vec<[u32; 3]>,
    pub material: Arc<Material>,
}

pub struct Material {
    pub name: Option<String>,
    /// Linear, with alpha.
    pub base: [f64; 4],
    pub base_texture: Option<Texture>,
    pub metal: f64,
    pub rough: f64,
    /// Roughness in green and metal in blue.
    pub rough_texture: Option<Texture>,
    pub normal_texture: Option<Texture>,
    pub normal_scale: f64,
    pub occlusion_texture: Option<Texture>,
    /// How strong it is.
    pub occlusion: f64,
    pub emit: DVec3,
    pub emit_texture: Option<Texture>,
    pub unlit: bool,
    pub double_sided: bool,
    pub alpha: Alpha,
}

impl Material {
    pub fn textures(&self) -> impl Iterator<Item = &Texture> {
        [&self.base_texture, &self.rough_texture, &self.normal_texture, &self.occlusion_texture, &self.emit_texture].into_iter().flatten()
    }
}

#[derive(Clone, Copy, PartialEq)]
pub enum Alpha {
    Opaque,
    /// Cut out below this alpha.
    Mask(f64),
    Blend,
}

pub struct Skin {
    /// Nodes of the tree, and what takes a point from the mesh to each.
    pub joints: Vec<usize>,
    pub inverse: Vec<DMat4>,
    /// The node whose mirror turns the front round: the skeleton, or else the lowest one above all joints.
    pub root: usize,
}

#[derive(Clone, Copy)]
pub struct Light {
    pub kind: Kind,
    pub color: DVec3,
    /// Lux for a sun, candela for the others.
    pub power: f64,
    pub range: f64,
    /// The half angles of a spot, in radians.
    pub inner: f64,
    pub outer: f64,
}

#[derive(Clone, Copy, PartialEq)]
pub enum Kind {
    Sun,
    Lamp,
    Spot,
}

pub struct Animation {
    pub name: Option<String>,
    /// The time of its last key.
    pub seconds: f32,
    /// Only those that move a node of the scene.
    pub channels: Vec<Channel>,
}

/// What moves one property of one node.
pub struct Channel {
    /// Its number in the tree.
    pub node: usize,
    pub target: Target,
    pub curve: Curve,
    /// Never empty.
    pub times: Vec<f32>,
    /// The same count of numbers for each time, and three times as many for a cubic curve.
    pub values: Vec<f32>,
}

#[derive(Clone, Copy, PartialEq)]
pub enum Target {
    Pos,
    Turn,
    Scale,
    Weights,
}

#[derive(Clone, Copy, PartialEq)]
pub enum Curve {
    Step,
    Linear,
    Cubic,
}

/// The bytes that the shapes and animations of a file take together. Each primitive and each channel gets its own copy of the numbers that it names, so a small file can ask for any number by naming the same ones again.
fn needs(file: &File) -> usize {
    let json = &file.json;
    let of = |accessor: &Value| {
        let accessor = &json["accessors"][whole(accessor).unwrap_or(usize::MAX)];
        let width = accessor["type"].as_str().and_then(shape).map_or(0, |(columns, rows)| columns * rows);
        let count = whole(&accessor["count"]).unwrap_or(0).saturating_mul(width);
        // One that is refused when it is read takes nothing, and that error names it.
        let blank = count.saturating_mul(whole(&accessor["componentType"]).and_then(size).unwrap_or(0)) > BLANK && !file.points(accessor);
        if blank { 0 } else { count.saturating_mul(4) }
    };
    let all = |names: &Value| names.as_object().into_iter().flat_map(|names| names.values()).map(of).fold(0, usize::saturating_add);
    let parts = list(json, "meshes").iter().flat_map(|mesh| list(mesh, "primitives"));
    let shapes = parts.map(|p| list(p, "targets").iter().map(all).fold(all(&p["attributes"]).saturating_add(of(&p["indices"])), usize::saturating_add));
    let curves = list(json, "animations").iter().flat_map(|a| list(a, "channels").iter().map(|c| &a["samplers"][whole(&c["sampler"]).unwrap_or(usize::MAX)]));
    shapes.chain(curves.map(|s| of(&s["input"]).saturating_add(of(&s["output"])))).fold(0, usize::saturating_add)
}

/// The numbers in a list that are those of nodes.
fn numbers(json: &Value, list_of: &Value) -> Vec<usize> {
    let count = list(json, "nodes").len();
    list_of.as_array().into_iter().flatten().filter_map(whole).filter(|n| *n < count).collect()
}

/// The nodes at the top of the scene that is drawn.
fn top(json: &Value) -> Vec<usize> {
    if list(json, "scenes").is_empty() {
        let nodes = list(json, "nodes");
        let below: HashSet<usize> = nodes.iter().flat_map(|n| numbers(json, &n["children"])).collect();
        (0..nodes.len()).filter(|i| !below.contains(i)).collect()
    } else {
        numbers(json, &json["scenes"][whole(&json["scene"]).unwrap_or(0)]["nodes"])
    }
}

/// How many nodes a file brings into a tree: those of its scene, and the `model` above them.
pub fn count(json: &Value) -> usize {
    let (nodes, mut open, mut count) = (list(json, "nodes"), top(json), 1);
    let mut inside = vec![false; nodes.len()];
    while let Some(i) = open.pop() {
        if !std::mem::replace(&mut inside[i], true) {
            count += 1;
            open.extend(numbers(json, &nodes[i]["children"]));
        }
    }
    count
}

/// Adds the scene of a file below a new `model` node. Changes nothing if it fails.
pub fn add(tree: &mut Tree, parent: Option<usize>, name: &str, file: &File) -> Result<usize, String> {
    let json = &file.json;
    let nodes = list(json, "nodes");
    // Only if all of them would be too many it counts which are in the scene.
    if tree.room(nodes.len() + 1).is_err() {
        tree.room(count(json))?;
    }
    // Each image gets its own copy too, also of bytes that another one names.
    let images: usize = (0..list(json, "images").len()).filter_map(|i| file.image(i)).map(<[u8]>::len).sum();
    for (what, needs) in [("shapes and animations", needs(file)), ("images", images)] {
        if needs > ROOM {
            return Err(format!("its {what} take {:.1} GB of memory together, and {} GB is the most", needs as f64 / 1e9, ROOM / 1_000_000_000));
        }
    }

    let pictures: Vec<Option<Arc<Picture>>> = (0..list(json, "images").len()).map(|i| Some(Arc::new(Picture::new(i, file.image(i)?.to_vec())))).collect();
    let texture = |info: &Value| texture(json, &pictures, info);
    let materials: Vec<Arc<Material>> = list(json, "materials").iter().map(|m| Arc::new(material(m, texture))).collect();
    let plain = Arc::new(material(&Value::Null, texture));
    let mut meshes = vec![];
    for mesh in list(json, "meshes") {
        let mut parts = vec![];
        for primitive in list(mesh, "primitives") {
            let material = whole(&primitive["material"]).and_then(|m| materials.get(m)).unwrap_or(&plain);
            parts.extend(part(file, primitive, material)?);
        }
        meshes.push(Arc::new(Mesh { parts }));
    }
    let mut inverses = vec![];
    for skin in list(json, "skins") {
        let count = list(skin, "joints").len();
        let given = match whole(&skin["inverseBindMatrices"]) {
            Some(n) => read(file, n, 16)?.floats(),
            None => vec![],
        };
        let mut matrices: Vec<DMat4> = given.chunks_exact(16).take(count).map(|m| DMat4::from_cols_array(&std::array::from_fn(|i| m[i] as f64))).collect();
        matrices.resize(count, DMat4::IDENTITY);
        inverses.push(matrices);
    }
    let mut animations = list(json, "animations").iter().map(|a| animation(file, a)).collect::<Result<Vec<_>, _>>()?;

    let model = tree.add(parent, Node { name: name.into(), ..Node::default() });

    // Where each node of the file is in the tree. One that is there already is not added again, so a loop ends.
    let mut placed = vec![None; nodes.len()];
    let mut open = vec![(model, top(json))];
    while let Some((above, children)) = open.pop() {
        let mut taken = HashSet::new();
        let mut last = HashMap::new();
        for i in children {
            if placed[i].is_some() {
                continue;
            }
            let from = &nodes[i];
            let mesh = whole(&from["mesh"]).and_then(|m| meshes.get(m));
            // The weights of the node come before those of the mesh.
            let weights = [&from["weights"], &json["meshes"][whole(&from["mesh"]).unwrap_or(usize::MAX)]["weights"]];
            let node = Node {
                name: free(from["name"].as_str().unwrap_or(""), i, &mut taken, &mut last),
                place: place(from),
                mesh: mesh.cloned(),
                weights: weights.iter().find_map(|w| w.as_array()).into_iter().flatten().filter_map(Value::as_f64).collect(),
                camera: whole(&from["camera"]).and_then(|c| camera(&json["cameras"][c])),
                light: whole(&from["extensions"]["KHR_lights_punctual"]["light"]).and_then(|l| light(&json["extensions"]["KHR_lights_punctual"]["lights"][l])),
                ..Node::default()
            };
            let number = tree.add(Some(above), node);
            placed[i] = Some(number);
            open.push((number, numbers(json, &from["children"])));
        }
    }

    // A joint outside of the scene has no place in the world. It counts as standing where the model does.
    let there = |i: usize| placed.get(i).copied().flatten().unwrap_or(model);
    let mut skins = vec![];
    for (skin, inverse) in list(json, "skins").iter().zip(inverses) {
        let mut joints: Vec<usize> = list(skin, "joints").iter().map(|j| there(whole(j).unwrap_or(usize::MAX))).collect();
        joints.resize(inverse.len(), model);
        let root = whole(&skin["skeleton"]).map_or_else(|| shared(tree, &joints).unwrap_or(model), there);
        skins.push(Arc::new(Skin { joints, inverse, root }));
    }
    for (from, number) in nodes.iter().zip(&placed) {
        if let (Some(number), Some(skin)) = (number, whole(&from["skin"]).and_then(|s| skins.get(s))) {
            tree.nodes[*number].skin = Some(skin.clone());
        }
    }
    // From here on a channel names a node of the tree. One that is not in the scene moves nothing.
    for animation in &mut animations {
        animation.channels.retain_mut(|c| placed.get(c.node).copied().flatten().map(|n| c.node = n).is_some());
    }
    tree.nodes[model].animations = Some(Arc::new(animations));
    Ok(model)
}

/// An animation whose channels name the nodes by their numbers in the file.
fn animation(file: &File, from: &Value) -> Result<Animation, String> {
    let mut out = Animation { name: text(&from["name"]), seconds: 0.0, channels: vec![] };
    for channel in list(from, "channels") {
        let sampler = &from["samplers"][whole(&channel["sampler"]).ok_or("an animation has a channel without a sampler")?];
        let times = read(file, whole(&sampler["input"]).ok_or("an animation has a sampler without times")?, 1)?.floats();
        out.seconds = times.iter().copied().fold(out.seconds, f32::max);
        let (target, width) = match channel["target"]["path"].as_str() {
            Some("translation") => (Target::Pos, 3),
            Some("rotation") => (Target::Turn, 4),
            Some("scale") => (Target::Scale, 3),
            Some("weights") => (Target::Weights, 1),
            _ => continue,
        };
        let Some(node) = whole(&channel["target"]["node"]) else { continue };
        let curve = match sampler["interpolation"].as_str() {
            Some("STEP") => Curve::Step,
            Some("CUBICSPLINE") => Curve::Cubic,
            _ => Curve::Linear,
        };
        let values = read(file, whole(&sampler["output"]).ok_or("an animation has a sampler without values")?, width)?.floats();
        let least = times.len() * if curve == Curve::Cubic { 3 } else { 1 };
        if times.is_empty() || values.len() % least != 0 || (target != Target::Weights && values.len() != least * width) {
            return Err("the times and the values of an animation do not fit together".into());
        }
        out.channels.push(Channel { node, target, curve, times, values });
    }
    Ok(out)
}

/// The lowest node that is above all of these, or one of them.
fn shared(tree: &Tree, joints: &[usize]) -> Option<usize> {
    let line: Vec<usize> = tree.line(*joints.first()?).collect();
    let at: HashMap<usize, usize> = line.iter().enumerate().map(|(i, n)| (*n, i)).collect();
    let highest = joints.iter().filter_map(|j| tree.line(*j).find_map(|n| at.get(&n))).max()?;
    line.get(*highest).copied()
}

/// The name of a node by the rules of COMMANDS.md. `last` keeps where the search for a free one stopped.
fn free(name: &str, number: usize, taken: &mut HashSet<String>, last: &mut HashMap<String, usize>) -> String {
    let name = if name.is_empty() { format!("node{number}") } else { name.replace('/', "_") };
    let mut out = name.clone();
    while !taken.insert(out.clone()) {
        let k = last.entry(name.clone()).or_insert(1);
        *k += 1;
        out = format!("{name}_{k}");
    }
    out
}

fn text(value: &Value) -> Option<String> {
    value.as_str().map(String::from)
}

/// `N` numbers of a list, or the default if it is missing.
fn vector<const N: usize>(value: &Value, default: [f64; N]) -> [f64; N] {
    let Some(given) = value.as_array().filter(|v| v.len() == N) else { return default };
    std::array::from_fn(|i| given[i].as_f64().unwrap_or(default[i]))
}

fn place(node: &Value) -> Place {
    if node["matrix"].is_array() {
        let all = DMat4::from_cols_array(&vector(&node["matrix"], DMat4::IDENTITY.to_cols_array()));
        return Place::Matrix { all, turn: all.to_scale_rotation_translation().1 };
    }
    let mut turn = DQuat::from_array(vector(&node["rotation"], [0.0, 0.0, 0.0, 1.0]));
    if crate::fault("turn") {
        turn = turn.conjugate();
    }
    Place::Parts { pos: vector(&node["translation"], [0.0; 3]).into(), turn: unit(turn), scale: vector(&node["scale"], [1.0; 3]).into() }
}

fn camera(from: &Value) -> Option<Camera> {
    let (lens, of) = match from["type"].as_str()? {
        "perspective" => (Lens::Angle(from["perspective"]["yfov"].as_f64()?), &from["perspective"]),
        _ => (Lens::Flat(from["orthographic"]["ymag"].as_f64()?), &from["orthographic"]),
    };
    Some(Camera { lens, near: of["znear"].as_f64().unwrap_or(0.0), far: of["zfar"].as_f64().unwrap_or(f64::INFINITY) })
}

fn light(from: &Value) -> Option<Light> {
    let kind = match from["type"].as_str()? {
        "directional" => Kind::Sun,
        "point" => Kind::Lamp,
        "spot" => Kind::Spot,
        _ => return None,
    };
    let number = |value: &Value, default| value.as_f64().unwrap_or(default);
    Some(Light {
        kind,
        color: vector(&from["color"], [1.0; 3]).into(),
        power: number(&from["intensity"], 1.0),
        range: number(&from["range"], f64::INFINITY),
        inner: number(&from["spot"]["innerConeAngle"], 0.0),
        outer: number(&from["spot"]["outerConeAngle"], std::f64::consts::FRAC_PI_4),
    })
}

/// `None` if there is none, or if its picture is not in the file and not beside it, which `check` warns about.
fn texture(json: &Value, pictures: &[Option<Arc<Picture>>], info: &Value) -> Option<Texture> {
    let texture = &json["textures"][whole(&info["index"])?];
    let picture = pictures.get(whole(&texture["source"])?)?.clone()?;
    let sampler = &json["samplers"][whole(&texture["sampler"]).unwrap_or(usize::MAX)];
    let wrap = |way: &str| match whole(&sampler[way]) {
        Some(33071) => Wrap::Clamp,
        Some(33648) => Wrap::Mirror,
        _ => Wrap::Repeat,
    };
    let moved = &info["extensions"]["KHR_texture_transform"];
    Some(Texture {
        picture,
        set: whole(&moved["texCoord"]).or(whole(&info["texCoord"])).unwrap_or(0),
        wrap: [wrap("wrapS"), wrap("wrapT")],
        nearest: whole(&sampler["magFilter"]) == Some(9728),
        offset: vector(&moved["offset"], [0.0; 2]),
        turn: moved["rotation"].as_f64().unwrap_or(0.0),
        scale: vector(&moved["scale"], [1.0; 2]),
    })
}

fn material(from: &Value, texture: impl Fn(&Value) -> Option<Texture>) -> Material {
    let alpha = match from["alphaMode"].as_str() {
        Some("MASK") => Alpha::Mask(from["alphaCutoff"].as_f64().unwrap_or(0.5)),
        Some("BLEND") => Alpha::Blend,
        _ => Alpha::Opaque,
    };
    let (pbr, one) = (&from["pbrMetallicRoughness"], |value: &Value| value.as_f64().unwrap_or(1.0));
    Material {
        name: text(&from["name"]),
        base: vector(&pbr["baseColorFactor"], [1.0; 4]),
        base_texture: texture(&pbr["baseColorTexture"]),
        metal: one(&pbr["metallicFactor"]),
        rough: one(&pbr["roughnessFactor"]),
        rough_texture: texture(&pbr["metallicRoughnessTexture"]),
        normal_texture: texture(&from["normalTexture"]),
        normal_scale: one(&from["normalTexture"]["scale"]),
        occlusion_texture: texture(&from["occlusionTexture"]),
        occlusion: one(&from["occlusionTexture"]["strength"]),
        emit: vector(&from["emissiveFactor"], [0.0; 3]).into(),
        emit_texture: texture(&from["emissiveTexture"]),
        unlit: from["extensions"]["KHR_materials_unlit"].is_object(),
        double_sided: from["doubleSided"] == true,
        alpha,
    }
}

/// The elements of an accessor that has to have `width` numbers in each.
fn read(file: &File, accessor: usize, width: usize) -> Result<Elements, String> {
    file.elements(accessor).filter(|e| e.width == width).ok_or_else(|| unread(file, accessor))
}

/// Why the elements of an accessor cannot be had, though `check` finds no error in the file.
fn unread(file: &File, accessor: usize) -> String {
    let from = &file.json["accessors"][accessor];
    let kind = &from["sparse"]["indices"]["componentType"];
    if whole(kind).is_some_and(|kind| !INDEX.contains(&kind)) {
        return format!("the sparse indices of accessor {accessor} have the type {kind}, and only 5121, 5123 and 5125 are for them");
    }
    let Some(view) = whole(&from["bufferView"]) else {
        return format!("accessor {accessor} has {} elements and no data for them, which is too many", from["count"]);
    };
    let buffer = whole(&file.json["bufferViews"][view]["buffer"]).unwrap_or(0);
    match (file.buffers.get(buffer), file.json["buffers"][buffer]["uri"].as_str()) {
        (Some(None), Some(uri)) => format!("buffer {buffer} is '{uri}', which is not beside the file and is not read"),
        (Some(None), None) => format!("buffer {buffer} has no data"),
        _ => format!("accessor {accessor} cannot be read"),
    }
}

/// `None` for points and lines, which are not drawn, and for a primitive without positions.
fn part(file: &File, primitive: &Value, material: &Arc<Material>) -> Result<Option<Part>, String> {
    let mode = whole(&primitive["mode"]).unwrap_or(4);
    let Some(position) = whole(&primitive["attributes"]["POSITION"]) else { return Ok(None) };
    if !(4..=6).contains(&mode) {
        return Ok(None);
    }
    let points = vectors(&read(file, position, 3)?);
    let same = |list: Vec<Vec3>, what| if list.len() == points.len() { Ok(list) } else { Err(format!("{what} and POSITION differ in length")) };
    let optional = |of: &Value, name| match whole(&of[name]) {
        Some(n) => same(vectors(&read(file, n, 3)?), name),
        None => Ok(vec![]),
    };
    let normals = optional(&primitive["attributes"], "NORMAL")?;
    let mut shapes = vec![];
    for target in list(primitive, "targets") {
        shapes.push([optional(target, "POSITION")?, optional(target, "NORMAL")?, optional(target, "TANGENT")?]);
    }
    // The numbers of an attribute for each point. How many that are, the file decides.
    let numbers = |name: String| -> Result<Option<(usize, Vec<f32>)>, String> {
        let Some(accessor) = whole(&primitive["attributes"][&name]) else { return Ok(None) };
        let all = file.elements(accessor).filter(|e| e.count == points.len()).ok_or_else(|| unread(file, accessor))?;
        Ok(Some((all.width, all.floats())))
    };
    let (mut tangents, mut hands) = (vec![], vec![]);
    if let Some((4, all)) = numbers("TANGENT".into())? {
        (tangents, hands) = all.chunks_exact(4).map(|t| (Vec3::from_slice(t), t[3])).unzip();
    }
    let mut uv = vec![];
    while let Some((2, all)) = numbers(format!("TEXCOORD_{}", uv.len()))? {
        uv.push(all.chunks_exact(2).map(|t| [t[0], t[1]]).collect());
    }
    let colors = match numbers("COLOR_0".into())? {
        Some((width @ 3.., all)) => all.chunks_exact(width).map(|c| [c[0], c[1], c[2], c.get(3).copied().unwrap_or(1.0)]).collect(),
        _ => vec![],
    };
    let mut bones = vec![];
    while let (Some(j), Some(w)) = (whole(&primitive["attributes"][format!("JOINTS_{}", bones.len())]), whole(&primitive["attributes"][format!("WEIGHTS_{}", bones.len())])) {
        let (joints, weights) = (read(file, j, 4)?.ints(), read(file, w, 4)?.floats());
        if joints.len() != points.len() * 4 || weights.len() != joints.len() {
            return Err("JOINTS, WEIGHTS and POSITION differ in length".into());
        }
        bones.push((joints, weights));
    }
    let index = match whole(&primitive["indices"]) {
        Some(n) => read(file, n, 1)?.ints(),
        None => (0..points.len() as u32).collect(),
    };
    if let Some(wrong) = index.iter().find(|i| **i as usize >= points.len()) {
        return Err(format!("an index is {wrong} and there are {} points", points.len()));
    }
    Ok(Some(Part { triangles: triangles(mode, &index), points, normals, tangents, hands, uv, colors, shapes, bones, material: material.clone() }))
}

fn vectors(elements: &Elements) -> Vec<Vec3> {
    elements.floats().chunks_exact(3).map(Vec3::from_slice).collect()
}

/// Section 3.7.2.1: in a strip every second triangle is wound the other way, and here turned back.
fn triangles(mode: usize, index: &[u32]) -> Vec<[u32; 3]> {
    if mode == 4 {
        return index.chunks_exact(3).map(|t| [t[0], t[1], t[2]]).collect();
    }
    let one_way = crate::fault("strip");
    let three = |(i, t): (usize, &[u32])| match mode {
        6 => [t[1], t[2], index[0]],
        _ if i % 2 == 1 && !one_way => [t[0], t[2], t[1]],
        _ => [t[0], t[1], t[2]],
    };
    index.windows(3).enumerate().map(three).collect()
}
