//! The properties of glTF 2.0 and of our three extensions as a table, and the walk that compares a file with it.
//!
//! Each block is a table of the specification: name, what it may hold, and `must` where it is required.
//! What needs more than one property to judge is in `check.rs`.

use super::open::{EXTENSIONS, Issue, list};
use Kind::*;
use serde_json::Value;
use std::collections::HashSet;

enum Kind {
    Text,
    Flag,
    /// A whole number of at least this.
    Whole(i64),
    /// A whole number in a range, and a multiple of the last one.
    Steps(i64, i64, i64),
    /// A number from the first to the second, both included.
    Number(f64, f64),
    /// A number greater than the first and at most the second.
    Above(f64, f64),
    /// So many numbers, any count if 0, each from the first to the second.
    Numbers(usize, f64, f64),
    /// The place of something in this list of the document.
    Index(&'static str),
    Indices(&'static str),
    /// Places in the list of accessors, by free names: attributes and morph targets.
    Accessors,
    Targets,
    /// An object, or a list of objects, of another block.
    Object(&'static str),
    List(&'static str),
    /// An object that is required, and looked at, only if `type` says its name.
    ByType(&'static str),
    Names,
}

struct Field(&'static str, Kind, bool);

const fn may(name: &'static str, kind: Kind) -> Field {
    Field(name, kind, false)
}

const fn must(name: &'static str, kind: Kind) -> Field {
    Field(name, kind, true)
}

const MAX: f64 = f64::MAX;
const ANY: Kind = Number(-MAX, MAX);
const RIGHT: f64 = std::f64::consts::FRAC_PI_2;

const BLOCKS: &[(&str, &[Field])] = &[
    (
        "glTF",
        &[
            may("accessors", List("Accessor")),
            may("animations", List("Animation")),
            must("asset", Object("Asset")),
            may("buffers", List("Buffer")),
            may("bufferViews", List("Buffer View")),
            may("cameras", List("Camera")),
            may("extensionsRequired", Names),
            may("extensionsUsed", Names),
            may("images", List("Image")),
            may("materials", List("Material")),
            may("meshes", List("Mesh")),
            may("nodes", List("Node")),
            may("samplers", List("Sampler")),
            may("scene", Index("scenes")),
            may("scenes", List("Scene")),
            may("skins", List("Skin")),
            may("textures", List("Texture")),
        ],
    ),
    (
        "Accessor",
        &[
            may("bufferView", Index("bufferViews")),
            may("byteOffset", Whole(0)),
            must("componentType", Whole(i64::MIN)),
            must("count", Whole(1)),
            may("normalized", Flag),
            may("sparse", Object("Accessor Sparse")),
            must("type", Text),
        ],
    ),
    ("Accessor Sparse", &[must("count", Whole(1)), must("indices", Object("Accessor Sparse Indices")), must("values", Object("Accessor Sparse Values"))]),
    ("Accessor Sparse Indices", &[must("bufferView", Index("bufferViews")), may("byteOffset", Whole(0)), must("componentType", Whole(i64::MIN))]),
    ("Accessor Sparse Values", &[must("bufferView", Index("bufferViews")), may("byteOffset", Whole(0))]),
    ("Animation", &[must("channels", List("Animation Channel")), must("samplers", List("Animation Sampler"))]),
    ("Animation Channel", &[must("sampler", Whole(i64::MIN)), must("target", Object("Animation Channel Target"))]),
    ("Animation Channel Target", &[may("node", Index("nodes")), must("path", Text)]),
    ("Animation Sampler", &[must("input", Index("accessors")), may("interpolation", Text), must("output", Index("accessors"))]),
    ("Asset", &[may("copyright", Text), may("generator", Text), may("minVersion", Text), must("version", Text)]),
    ("Buffer", &[must("byteLength", Whole(1)), may("uri", Text)]),
    (
        "Buffer View",
        &[must("buffer", Index("buffers")), must("byteLength", Whole(1)), may("byteOffset", Whole(0)), may("byteStride", Steps(4, 252, 4)), may("target", Whole(i64::MIN))],
    ),
    ("Camera", &[may("orthographic", ByType("Camera Orthographic")), may("perspective", ByType("Camera Perspective")), must("type", Text)]),
    ("Camera Orthographic", &[must("xmag", ANY), must("ymag", ANY), must("zfar", Above(0.0, MAX)), must("znear", Number(0.0, MAX))]),
    ("Camera Perspective", &[may("aspectRatio", Above(0.0, MAX)), must("yfov", Above(0.0, MAX)), may("zfar", Above(0.0, MAX)), must("znear", Above(0.0, MAX))]),
    ("Image", &[may("bufferView", Index("bufferViews")), may("mimeType", Text), may("uri", Text)]),
    (
        "Material",
        &[
            may("alphaCutoff", Number(0.0, MAX)),
            may("alphaMode", Text),
            may("doubleSided", Flag),
            may("emissiveFactor", Numbers(3, 0.0, 1.0)),
            may("emissiveTexture", Object("Texture Info")),
            may("normalTexture", Object("Normal Texture Info")),
            may("occlusionTexture", Object("Occlusion Texture Info")),
            may("pbrMetallicRoughness", Object("PBR Metallic Roughness")),
        ],
    ),
    ("Normal Texture Info", &[must("index", Index("textures")), may("scale", ANY), may("texCoord", Whole(0))]),
    ("Occlusion Texture Info", &[must("index", Index("textures")), may("strength", Number(0.0, 1.0)), may("texCoord", Whole(0))]),
    (
        "PBR Metallic Roughness",
        &[
            may("baseColorFactor", Numbers(4, 0.0, 1.0)),
            may("baseColorTexture", Object("Texture Info")),
            may("metallicFactor", Number(0.0, 1.0)),
            may("metallicRoughnessTexture", Object("Texture Info")),
            may("roughnessFactor", Number(0.0, 1.0)),
        ],
    ),
    ("Texture Info", &[must("index", Index("textures")), may("texCoord", Whole(0))]),
    ("Mesh", &[must("primitives", List("Mesh Primitive")), may("weights", Numbers(0, -MAX, MAX))]),
    (
        "Mesh Primitive",
        &[must("attributes", Accessors), may("indices", Index("accessors")), may("material", Index("materials")), may("mode", Steps(0, 6, 1)), may("targets", Targets)],
    ),
    (
        "Node",
        &[
            may("camera", Index("cameras")),
            may("children", Indices("nodes")),
            may("matrix", Numbers(16, -MAX, MAX)),
            may("mesh", Index("meshes")),
            may("rotation", Numbers(4, -1.0, 1.0)),
            may("scale", Numbers(3, -MAX, MAX)),
            may("skin", Index("skins")),
            may("translation", Numbers(3, -MAX, MAX)),
            may("weights", Numbers(0, -MAX, MAX)),
        ],
    ),
    ("Sampler", &[may("magFilter", Whole(i64::MIN)), may("minFilter", Whole(i64::MIN)), may("wrapS", Whole(i64::MIN)), may("wrapT", Whole(i64::MIN))]),
    ("Scene", &[may("nodes", Indices("nodes"))]),
    ("Skin", &[may("inverseBindMatrices", Index("accessors")), must("joints", Indices("nodes")), may("skeleton", Index("nodes"))]),
    ("Texture", &[may("sampler", Index("samplers")), may("source", Index("images"))]),
    // KHR_lights_punctual
    ("glTF KHR_lights_punctual", &[must("lights", List("Light"))]),
    ("Node KHR_lights_punctual", &[must("light", Index("extensions/KHR_lights_punctual/lights"))]),
    (
        "Light",
        &[
            may("color", Numbers(3, 0.0, 1.0)),
            may("intensity", Number(0.0, MAX)),
            may("name", Text),
            may("range", Above(0.0, MAX)),
            may("spot", ByType("Light Spot")),
            must("type", Text),
        ],
    ),
    ("Light Spot", &[may("innerConeAngle", Number(0.0, RIGHT)), may("outerConeAngle", Above(0.0, RIGHT))]),
    // KHR_materials_unlit
    ("Material KHR_materials_unlit", &[]),
    // KHR_texture_transform
    ("Texture Info KHR_texture_transform", TRANSFORM),
    ("Normal Texture Info KHR_texture_transform", TRANSFORM),
    ("Occlusion Texture Info KHR_texture_transform", TRANSFORM),
];
const TRANSFORM: &[Field] = &[may("offset", Numbers(2, -MAX, MAX)), may("rotation", ANY), may("scale", Numbers(2, -MAX, MAX)), may("texCoord", Whole(0))];

/// Compares the whole document with the table.
pub fn walk(json: &Value, errors: &mut Vec<Issue>) {
    Walk { json, errors }.object("glTF", json, "");
}

struct Walk<'a> {
    json: &'a Value,
    errors: &'a mut Vec<Issue>,
}

impl Walk<'_> {
    fn error(&mut self, code: &'static str, at: &str, message: String) {
        self.errors.push(Issue::new(code, at, message));
    }

    fn object(&mut self, block: &str, value: &Value, at: &str) {
        let Some(fields) = BLOCKS.iter().find(|b| b.0 == block).map(|b| b.1) else { return };
        for Field(name, kind, must) in fields {
            let found = value.get(name);
            let chosen = value["type"] == *name;
            if matches!(kind, ByType(_)) && !chosen {
                continue;
            }
            if found.is_none_or(Value::is_null) && (*must || chosen) && !crate::fault("required") {
                self.error("UNDEFINED_PROPERTY", if at.is_empty() { "/" } else { at }, format!("{block} needs '{name}'."));
            }
            if let Some(found) = found {
                self.field(kind, found, &format!("{at}/{name}"));
            }
        }
        // Every object may have a name where the specification gives it one, and extensions.
        if at.matches('/').count() == 2 && value.get("name").is_some_and(|n| !n.is_string()) {
            self.error("TYPE_MISMATCH", &format!("{at}/name"), "The name has to be a string.".into());
        }
        match value.get("extensions") {
            Some(Value::Object(all)) => all.iter().for_each(|(name, inside)| self.extension(block, name, inside, &format!("{at}/extensions/{}", escape(name)))),
            Some(_) => self.wrong(&format!("{at}/extensions"), "an object"),
            None => {}
        }
    }

    fn extension(&mut self, block: &str, name: &str, inside: &Value, at: &str) {
        if !inside.is_object() {
            self.wrong(at, "an object");
        }
        if !used(self.json).iter().any(|used| used == name) {
            return self.error("UNDECLARED_EXTENSION", at, format!("{name} is not in extensionsUsed."));
        }
        let place = format!("{block} {name}");
        if EXTENSIONS.contains(&name) && !BLOCKS.iter().any(|b| b.0 == place) {
            if !crate::fault("place") {
                self.error("UNEXPECTED_EXTENSION_OBJECT", at, format!("{name} has no place in {block}."));
            }
        } else {
            if place == "Node KHR_lights_punctual" && self.json["extensions"].get(name).is_none() {
                self.error("UNSATISFIED_DEPENDENCY", at, "The document has no lights.".into());
            }
            self.object(&place, inside, at);
        }
    }

    fn wrong(&mut self, at: &str, wanted: &str) {
        self.error("TYPE_MISMATCH", at, format!("This has to be {wanted}."));
    }

    fn field(&mut self, kind: &Kind, value: &Value, at: &str) {
        match kind {
            Text if !value.is_string() => self.wrong(at, "a string"),
            Flag if !value.is_boolean() => self.wrong(at, "true or false"),
            Text | Flag => {}
            Whole(least) => match int(value) {
                None => self.wrong(at, "a whole number"),
                Some(n) => self.range(n >= *least, at, n as f64),
            },
            Steps(least, most, step) => match int(value) {
                None => self.wrong(at, "a whole number"),
                Some(n) if (*least..=*most).contains(&n) && n % step != 0 => self.error("VALUE_MULTIPLE_OF", at, format!("{n} is not a multiple of {step}.")),
                Some(n) => self.range((*least..=*most).contains(&n), at, n as f64),
            },
            Number(least, most) => match number(value) {
                None => self.wrong(at, "a number"),
                Some(n) => self.range(n >= *least && n <= *most, at, n),
            },
            Above(least, most) => match number(value) {
                None => self.wrong(at, "a number"),
                Some(n) => self.range(n > *least && n <= *most, at, n),
            },
            Numbers(count, least, most) => {
                let Some(all) = self.list(value, at) else { return };
                if *count > 0 && all.len() != *count {
                    return self.error("ARRAY_LENGTH_NOT_IN_LIST", at, format!("There have to be {count} numbers, not {}.", all.len()));
                }
                for (i, one) in all.iter().enumerate() {
                    match number(one) {
                        None => self.error("ARRAY_TYPE_MISMATCH", at, format!("Element {i} is not a number.")),
                        Some(n) => self.range(n >= *least && n <= *most, &format!("{at}/{i}"), n),
                    }
                }
            }
            Index(to) => match int(value) {
                None => self.wrong(at, "a whole number"),
                Some(_) => self.reference(to, value, at),
            },
            Indices(to) => {
                let Some(all) = self.list(value, at) else { return };
                let mut seen = HashSet::new();
                for (i, one) in all.iter().enumerate() {
                    let at = format!("{at}/{i}");
                    if int(one).is_some_and(|n| n >= 0) && !seen.insert(one.as_number()) {
                        self.error("DUPLICATE_ELEMENTS", &at, "This is in the list already.".into());
                    }
                    self.reference(to, one, &at);
                }
            }
            Accessors => match value.as_object() {
                None => self.wrong(at, "an object"),
                Some(all) => self.accessors(all, at),
            },
            Targets => {
                let Some(all) = self.list(value, at) else { return };
                for (i, one) in all.iter().enumerate() {
                    match one.as_object() {
                        None => self.error("ARRAY_TYPE_MISMATCH", at, format!("Element {i} is not an object.")),
                        Some(all) => self.accessors(all, &format!("{at}/{i}")),
                    }
                }
            }
            Object(_) | ByType(_) if !value.is_object() => self.wrong(at, "an object"),
            Object(block) | ByType(block) => self.object(block, value, at),
            List(block) => {
                let Some(all) = self.list(value, at) else { return };
                for (i, one) in all.iter().enumerate() {
                    if one.is_object() {
                        self.object(block, one, &format!("{at}/{i}"));
                    } else if at.matches('/').count() == 1 {
                        self.wrong(&format!("{at}/{i}"), "an object");
                    } else {
                        self.error("ARRAY_TYPE_MISMATCH", at, format!("Element {i} is not an object."));
                    }
                }
            }
            Names => {
                let Some(all) = self.list(value, at) else { return };
                for (i, one) in all.iter().enumerate() {
                    let at = format!("{at}/{i}");
                    if !one.is_string() {
                        self.error("ARRAY_TYPE_MISMATCH", &at, "This has to be a string.".into());
                    } else if all[..i].contains(one) {
                        self.error("DUPLICATE_ELEMENTS", &at, "This is in the list already.".into());
                    }
                }
            }
        }
    }

    fn list<'v>(&mut self, value: &'v Value, at: &str) -> Option<&'v [Value]> {
        match value.as_array() {
            None => self.wrong(at, "a list"),
            Some(all) if all.is_empty() => self.error("EMPTY_ENTITY", at, "This may be left out, but not empty.".into()),
            Some(all) => return Some(all),
        }
        None
    }

    fn accessors(&mut self, all: &serde_json::Map<String, Value>, at: &str) {
        if all.is_empty() {
            self.error("EMPTY_ENTITY", at, "This needs at least one attribute.".into());
        }
        for (name, one) in all {
            self.reference("accessors", one, &format!("{at}/{}", escape(name)));
        }
    }

    fn range(&mut self, inside: bool, at: &str, value: f64) {
        if !inside && !crate::fault("range") {
            self.error("VALUE_NOT_IN_RANGE", at, format!("{value} is out of range."));
        }
    }

    fn reference(&mut self, to: &str, value: &Value, at: &str) {
        let Some(n) = int(value).filter(|n| *n >= 0) else {
            return self.error("INVALID_INDEX", at, "An index is a whole number from 0.".into());
        };
        // What is in the list and is no object does not count as there. One such thing and there are no lights at all.
        let lights = to.starts_with("extensions");
        let place = self
            .json
            .pointer(&format!("/{to}"))
            .filter(|all| !lights || all.as_array().is_some_and(|all| all.iter().all(Value::is_object)))
            .and_then(|all| all.get(usize::try_from(n).ok()?));
        let no_lights = lights && self.json["extensions"].get(EXTENSIONS[0]).is_none();
        if !place.is_some_and(Value::is_object) && !no_lights && !crate::fault("reference") {
            self.error("UNRESOLVED_REFERENCE", at, format!("There is no {n} in {to}."));
        }
    }
}

/// The extensions that the document says it uses. A list with something else in it is not read.
pub fn used(json: &Value) -> &[Value] {
    let names = list(json, "extensionsUsed");
    if names.iter().all(Value::is_string) { names } else { &[] }
}

/// A name as part of a JSON pointer.
pub fn escape(name: &str) -> String {
    name.replace('~', "~0").replace('/', "~1")
}

/// A number, one too big for a float as infinity.
pub fn number(value: &Value) -> Option<f64> {
    let text = value.as_number()?;
    Some(text.as_f64().unwrap_or(if text.as_str().starts_with('-') { f64::NEG_INFINITY } else { f64::INFINITY }))
}

/// A whole number, also when it is written 3.0.
pub fn int(value: &Value) -> Option<i64> {
    number(value).filter(|n| n.fract() == 0.0 && n.is_finite()).map(|n| n as i64)
}
