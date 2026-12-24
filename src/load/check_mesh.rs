//! What is wrong with meshes: names and formats of attributes, morph targets, indices, texture coordinates, and the numbers in them.

use super::check::{Check, QUANTIZED, UNIT_VECTOR, below, holds, objects};
use super::open::{EXTENSIONS, Issue, list, shape, size, stride, whole};
use super::schema::{int, used};
use serde_json::{Map, Value};
use std::collections::BTreeMap;

const POSITION: &[&str] = &["VEC3 FLOAT"];
const TANGENT: &[&str] = &["VEC4 FLOAT"];
const PAIRS: &[&str] = &["VEC2 FLOAT", "VEC2 UNSIGNED_BYTE normalized", "VEC2 UNSIGNED_SHORT normalized"];
const COLORS: &[&str] =
    &["VEC3 FLOAT", "VEC3 UNSIGNED_BYTE normalized", "VEC3 UNSIGNED_SHORT normalized", "VEC4 FLOAT", "VEC4 UNSIGNED_BYTE normalized", "VEC4 UNSIGNED_SHORT normalized"];
const JOINTS: &[&str] = &["VEC4 UNSIGNED_BYTE", "VEC4 UNSIGNED_SHORT"];
const WEIGHTS: &[&str] = &["VEC4 FLOAT", "VEC4 UNSIGNED_BYTE normalized", "VEC4 UNSIGNED_SHORT normalized"];
const INDICES: &[&str] = &["SCALAR UNSIGNED_BYTE", "SCALAR UNSIGNED_SHORT", "SCALAR UNSIGNED_INT"];
// A morph target holds differences, which may be negative.
const PAIR_STEPS: &[&str] = &["VEC2 FLOAT", "VEC2 BYTE normalized", "VEC2 SHORT normalized", "VEC2 UNSIGNED_BYTE normalized", "VEC2 UNSIGNED_SHORT normalized"];
const COLOR_STEPS: &[&str] = &[
    "VEC3 FLOAT",
    "VEC3 BYTE normalized",
    "VEC3 SHORT normalized",
    "VEC3 UNSIGNED_BYTE normalized",
    "VEC3 UNSIGNED_SHORT normalized",
    "VEC4 FLOAT",
    "VEC4 BYTE normalized",
    "VEC4 SHORT normalized",
    "VEC4 UNSIGNED_BYTE normalized",
    "VEC4 UNSIGNED_SHORT normalized",
];

/// The attributes that come in numbered sets.
const SETS: [&str; 4] = ["COLOR", "JOINTS", "TEXCOORD", "WEIGHTS"];

/// The name of a set and its number: "COLOR_1" is ("COLOR", 1). The number has no zero in front.
fn set(name: &str) -> Option<(&str, usize)> {
    let (set, number) = name.split_once('_').filter(|(set, _)| SETS.contains(set))?;
    let clean = number.bytes().all(|c| c.is_ascii_digit()) && (number == "0" || !number.starts_with('0'));
    number.parse().ok().filter(|_| clean).map(|n| (set, n))
}

/// The formats that an attribute may have. A name of our own may have any.
fn formats(name: &str, target: bool) -> Option<&'static [&'static str]> {
    match (name.split('_').next().unwrap_or(""), target) {
        ("POSITION" | "NORMAL", _) if !name.contains('_') => Some(POSITION),
        ("TANGENT", false) if !name.contains('_') => Some(TANGENT),
        ("TANGENT", true) if !name.contains('_') => Some(POSITION),
        ("TEXCOORD", false) => Some(PAIRS),
        ("TEXCOORD", true) => Some(PAIR_STEPS),
        ("COLOR", false) => Some(COLORS),
        ("COLOR", true) => Some(COLOR_STEPS),
        ("JOINTS", false) => Some(JOINTS),
        ("WEIGHTS", false) => Some(WEIGHTS),
        _ => None,
    }
}

/// How many attributes of a set there are, if they are numbered from 0 without a gap.
fn sets(attributes: &Map<String, Value>, name: &str) -> Result<usize, ()> {
    let numbers: Vec<usize> = attributes.keys().filter_map(|n| set(n)).filter(|s| s.0 == name).map(|s| s.1).collect();
    if numbers.iter().all(|n| *n < numbers.len()) { Ok(numbers.len()) } else { Err(()) }
}

/// How many morph targets a primitive has. With one that changes nothing, which is an error, none of them count.
pub fn targets(part: &Value) -> usize {
    let all = objects(part, "targets");
    if all.iter().all(|target| *target != serde_json::json!({})) { all.len() } else { 0 }
}

impl Check<'_> {
    pub fn meshes(&mut self) {
        // The accessors of each buffer view that vertices come from.
        let mut first: BTreeMap<usize, Vec<usize>> = BTreeMap::new();
        let skins = self.joint_counts();
        for (m, mesh) in list(self.json, "meshes").iter().enumerate() {
            let at = format!("/meshes/{m}");
            let parts = objects(mesh, "primitives");
            for (p, part) in parts.iter().enumerate() {
                let at = format!("{at}/primitives/{p}");
                self.primitive(part, &at, &mut first, skins.get(&m).copied());
                if targets(part) != targets(&parts[0]) {
                    let at = if targets(part) > 0 { format!("{at}/targets") } else { at };
                    self.error("MESH_PRIMITIVES_UNEQUAL_TARGETS_COUNT", at, "All primitives of a mesh have the same number of morph targets.");
                }
            }
            let weights = list(mesh, "weights");
            if !weights.is_empty() && weights.iter().all(Value::is_number) && !parts.is_empty() && weights.len() != targets(&parts[0]) {
                let message = format!("There are {} weights for {} morph targets.", weights.len(), targets(&parts[0]));
                self.error("MESH_INVALID_WEIGHTS_COUNT", format!("{at}/weights"), message);
            }
        }
    }

    /// For each mesh that a skin moves, how many joints it can name: those of its smallest skin.
    fn joint_counts(&self) -> BTreeMap<usize, usize> {
        let mut counts = BTreeMap::new();
        for node in list(self.json, "nodes") {
            if let (Some((mesh, _)), Some((_, skin))) = (self.get("meshes", &node["mesh"]), self.get("skins", &node["skin"])) {
                let joints = list(skin, "joints").len();
                if joints == 0 {
                    continue;
                }
                counts.entry(mesh).and_modify(|n: &mut usize| *n = joints.min(*n)).or_insert(joints);
            }
        }
        counts
    }

    fn primitive(&mut self, part: &Value, at: &str, first: &mut BTreeMap<usize, Vec<usize>>, joints: Option<usize>) {
        if int(&part["mode"]).is_some_and(|mode| (0..4).contains(&mode)) && !crate::fault("lines") {
            self.warnings.push(Issue::new("NOT_DRAWN", format!("{at}/mode"), "Points and lines are not drawn."));
        }
        let none = Map::new();
        let attributes = part["attributes"].as_object().unwrap_or(&none);
        let all = format!("{at}/attributes");
        for name in attributes.keys() {
            if !name.starts_with('_') && !["POSITION", "NORMAL", "TANGENT"].contains(&name.as_str()) && set(name).is_none() {
                self.error("MESH_PRIMITIVE_INVALID_ATTRIBUTE", below(&all, name), "The specification has no such attribute, and one of your own starts with _.");
            }
        }
        for name in SETS {
            if sets(attributes, name).is_err() {
                self.error("MESH_PRIMITIVE_INDEXED_SEMANTIC_CONTINUITY", &all, format!("The sets of {name} are numbered from 0 without a gap."));
            }
        }
        if sets(attributes, "JOINTS") != sets(attributes, "WEIGHTS") {
            self.error("MESH_PRIMITIVE_JOINTS_WEIGHTS_MISMATCH", &all, "Each set of joints needs its set of weights.");
        }

        let mut vertices = None;
        for (name, index) in attributes {
            let Some((n, accessor)) = self.get("accessors", index) else { continue };
            let at = below(&all, name);
            self.vertices(n, accessor, name, false, first, &at);
            let count = whole(&accessor["count"]).filter(|n| *n > 0);
            vertices = vertices.or(count);
            if vertices != count {
                self.error("MESH_PRIMITIVE_UNEQUAL_ACCESSOR_COUNT", &at, "All attributes of a primitive have the same count.");
            }
            self.vectors(n, name, &at);
        }
        self.indices(part, vertices.unwrap_or(0), &format!("{at}/indices"));
        for (t, target) in objects(part, "targets").iter().enumerate() {
            for (name, index) in target.as_object().unwrap_or(&none) {
                let at = below(&format!("{at}/targets/{t}"), name);
                let known = name.starts_with('_') || ["POSITION", "NORMAL", "TANGENT"].contains(&name.as_str());
                if !known && !set(name).is_some_and(|s| ["COLOR", "TEXCOORD"].contains(&s.0)) {
                    self.error("MESH_PRIMITIVE_INVALID_ATTRIBUTE", &at, "A morph target cannot change this.");
                }
                let Some((n, accessor)) = self.get("accessors", index) else { continue };
                let base = attributes.get(name).and_then(|index| self.get("accessors", index));
                if base.is_none() {
                    self.error("MESH_PRIMITIVE_MORPH_TARGET_NO_BASE_ACCESSOR", &at, "The primitive has no such attribute.");
                }
                self.vertices(n, accessor, name, true, first, &at);
                if base.is_some_and(|(_, base)| whole(&base["count"]) != whole(&accessor["count"])) {
                    self.error("MESH_PRIMITIVE_MORPH_TARGET_INVALID_ATTRIBUTE_COUNT", &at, "The attribute it changes has another count.");
                }
            }
        }
        self.coordinates(part, sets(attributes, "TEXCOORD").unwrap_or(0), &format!("{at}/material"));
        if let (Some(joints), Ok(count)) = (joints, sets(attributes, "JOINTS")) {
            self.bones(attributes, count, joints, &all);
        }
    }

    /// The rules for any accessor that vertices come from.
    fn vertices(&mut self, n: usize, accessor: &Value, name: &str, target: bool, first: &mut BTreeMap<usize, Vec<usize>>, at: &str) {
        self.use_accessor(n, "vertices", at);
        self.use_view(accessor, "vertices", at);
        if name == "POSITION" && ["min", "max"].iter().any(|name| !bound(accessor, name)) {
            self.error("MESH_PRIMITIVE_POSITION_ACCESSOR_WITHOUT_BOUNDS", at, "Positions need min and max.");
        }
        // KHR_mesh_quantization allows more formats. It is not in version 1, so nothing is said about them.
        let more = used(self.json).iter().any(|used| used == QUANTIZED);
        if more {
        } else if let Some(allowed) = formats(name, target) {
            self.wrong_format(accessor, allowed, "MESH_PRIMITIVE_ATTRIBUTES_ACCESSOR_INVALID_FORMAT", at);
        } else if !target && int(&accessor["componentType"]) == Some(5125) {
            self.error("MESH_PRIMITIVE_ATTRIBUTES_ACCESSOR_UNSIGNED_INT", at, "No attribute has UNSIGNED_INT.");
        }
        let Some((view, holder)) = self.get("bufferViews", &accessor["bufferView"]) else { return };
        let stride = stride(holder);
        let element = accessor["type"].as_str().and_then(shape).zip(whole(&accessor["componentType"]).and_then(size));
        let length = element.map_or(0, |((columns, rows), size)| columns * rows * size);
        if whole(&accessor["byteOffset"]).is_some_and(|n| n % 4 != 0) || (stride.is_none() && !length.is_multiple_of(4)) {
            self.error("MESH_PRIMITIVE_ACCESSOR_UNALIGNED", at, "Each attribute of a vertex starts at a multiple of 4 bytes.");
        }
        let others = first.entry(view).or_default();
        if others.contains(&n) {
            return;
        }
        others.push(n);
        if others.len() > 1 && stride.is_none() {
            self.error("MESH_PRIMITIVE_ACCESSOR_WITHOUT_BYTESTRIDE", at, format!("Buffer view {view} serves several accessors and needs a byteStride."));
        }
    }

    /// Directions have length 1, the last number of a tangent is 1 or -1, and colours stay from 0 to 1.
    fn vectors(&mut self, accessor: usize, name: &str, at: &str) {
        let width = match name {
            "NORMAL" | "COLOR_0" => 3,
            "TANGENT" => 4,
            _ => return,
        };
        let Some(elements) = self.data(accessor).filter(|e| e.component == 5126) else { return };
        let numbers = elements.floats();
        if name == "COLOR_0" {
            for (i, n) in numbers.iter().enumerate().filter(|(_, n)| **n < 0.0 || **n > 1.0) {
                self.error("ACCESSOR_NON_CLAMPED", at, format!("Number {i} is {n}, outside of 0..1."));
            }
            return;
        }
        if elements.width != width {
            return;
        }
        for (i, vector) in numbers.chunks_exact(width).enumerate() {
            let length = length(&vector[..3]);
            if (length - 1.0).abs() > UNIT_VECTOR && !crate::fault("unit") {
                self.error("ACCESSOR_VECTOR3_NON_UNIT", at, format!("Vector {i} has length {length}, not 1."));
            }
            if width == 4 && vector[3].abs() != 1.0 {
                self.error("ACCESSOR_INVALID_SIGN", at, format!("Tangent {i} ends with {}, not 1 or -1.", vector[3]));
            }
        }
    }

    fn indices(&mut self, part: &Value, vertices: usize, at: &str) {
        let Some((n, accessor)) = self.get("accessors", &part["indices"]) else { return };
        self.use_accessor(n, "indices", at);
        self.use_view(accessor, "indices", at);
        self.no_stride(accessor, "MESH_PRIMITIVE_INDICES_ACCESSOR_WITH_BYTESTRIDE", at);
        self.wrong_format(accessor, INDICES, "MESH_PRIMITIVE_INDICES_ACCESSOR_INVALID_FORMAT", at);
        let restart = match int(&accessor["componentType"]) {
            Some(5121) => u8::MAX as u32,
            Some(5123) => u16::MAX as u32,
            Some(5125) => u32::MAX,
            _ => return,
        };
        let Some(elements) = self.data(n) else { return };
        for (i, index) in elements.ints().into_iter().enumerate() {
            if index as usize >= vertices && !crate::fault("vertex") {
                self.error("ACCESSOR_INDEX_OOB", at, format!("Index {i} is {index} and there are {vertices} vertices."));
            }
            if index == restart {
                self.error("ACCESSOR_INDEX_PRIMITIVE_RESTART", at, format!("Index {i} is {index}, which would start a new strip."));
            }
        }
    }

    /// Each texture of the material needs its set of coordinates.
    fn coordinates(&mut self, part: &Value, sets: usize, at: &str) {
        let Some((_, material)) = self.get("materials", &part["material"]) else { return };
        let metal = &material["pbrMetallicRoughness"];
        let textures =
            [("baseColorTexture", metal), ("metallicRoughnessTexture", metal), ("normalTexture", material), ("occlusionTexture", material), ("emissiveTexture", material)];
        for (name, holder) in textures {
            let texture = &holder[name];
            let moved = &texture["extensions"][EXTENSIONS[2]]["texCoord"];
            let set = int(if moved.is_null() { &texture["texCoord"] } else { moved }).unwrap_or(0);
            if texture.is_object() && set >= sets as i64 {
                self.error("MESH_PRIMITIVE_TOO_FEW_TEXCOORDS", at, format!("{name} of the material needs TEXCOORD_{set}."));
            }
        }
    }

    /// The joints and weights of each vertex, over all sets. A weight on a joint that is wrong does not count.
    fn bones(&mut self, attributes: &Map<String, Value>, sets: usize, joints: usize, at: &str) {
        let read = |name: String| self.get("accessors", attributes.get(&name)?).and_then(|(n, _)| self.data(n));
        let all: Vec<_> = (0..sets).map_while(|s| Some((read(format!("JOINTS_{s}"))?, read(format!("WEIGHTS_{s}"))?))).collect();
        let vertices = all.first().map_or(0, |(j, _)| j.count);
        if all.len() != sets || all.iter().any(|(j, w)| j.count != vertices || w.count != vertices) {
            return;
        }
        // With a wrong type, which is an error of its own, there may be fewer numbers than four for each vertex.
        let vertices = all.iter().map(|(j, w)| vertices.min(j.count * j.width / 4).min(w.count * w.width / 4)).min().unwrap_or(0);
        // Whole numbers mean shares also where the file forgets to say so, which is an error of its own.
        let all: Vec<_> = all.into_iter().map(|(j, w)| (j.ints(), w.shares())).collect();
        for v in 0..vertices {
            let (mut used, mut sum) = (vec![], 0.0);
            for (s, (names, weights)) in all.iter().enumerate() {
                for i in v * 4..v * 4 + 4 {
                    let (joint, weight) = (names[i], weights[i]);
                    let (joints_at, weights_at) = (format!("{at}/JOINTS_{s}"), format!("{at}/WEIGHTS_{s}"));
                    if joint as usize >= joints {
                        if !crate::fault("joint") {
                            self.error("ACCESSOR_JOINTS_INDEX_OOB", joints_at, format!("Vertex {v} names joint {joint} and the skin has {joints}."));
                        }
                    } else if weight != 0.0 {
                        let again = used.contains(&joint);
                        if again {
                            self.error("ACCESSOR_JOINTS_INDEX_DUPLICATE", joints_at, format!("Vertex {v} names joint {joint} twice."));
                        }
                        used.push(joint);
                        if weight < 0.0 {
                            self.error("ACCESSOR_WEIGHTS_NEGATIVE", weights_at, format!("Vertex {v} has weight {weight}."));
                        } else if !again {
                            sum += weight as f64;
                        }
                    }
                }
            }
            if (sum - 1.0).abs() > 2e-7 * used.len() as f64 {
                for s in 0..sets {
                    self.error("ACCESSOR_WEIGHTS_NON_NORMALIZED", format!("{at}/WEIGHTS_{s}"), format!("The weights of vertex {v} add up to {sum}, not 1."));
                }
            }
        }
    }
}

/// Whether `min` or `max` of an accessor is there and good.
pub fn bound(accessor: &Value, name: &str) -> bool {
    let numbers = list(accessor, name);
    let width = accessor["type"].as_str().and_then(shape).map(|(columns, rows)| columns * rows);
    let component = whole(&accessor["componentType"]).unwrap_or(0);
    let good = |n: &Value| if component == 5126 { n.is_number() } else { int(n).is_some_and(|n| holds(component, n)) };
    size(component).is_some() && Some(numbers.len()) == width && numbers.iter().all(good)
}

pub fn length(vector: &[f32]) -> f64 {
    vector.iter().map(|v| *v as f64 * *v as f64).sum::<f64>().sqrt()
}
