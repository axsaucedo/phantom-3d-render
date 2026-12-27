//! What is wrong with a file, by the names and places of the Khronos validator.
//!
//! `schema.rs` looks at each property alone. The rules here compare several: this file has the document, extensions, buffers, accessors,
//! images, cameras and lights, `check_mesh.rs` the meshes, and `check_node.rs` the nodes, skins and animations.

use super::check_mesh::bound;
use super::open::{Elements, File, INDEX, Issue, Opened, list, open, shape, size, stride, whole};
use super::read::count;
use super::schema::{escape, int, number, used, walk};
use crate::scene::tree::MOST;
use serde_json::Value;
use std::collections::BTreeMap;
use std::path::Path;

pub fn check(path: &Path) -> Opened {
    let mut out = open(path);
    if let Some(file) = &out.file {
        walk(&file.json, &mut out.errors);
        let mut check = Check { file, json: &file.json, errors: &mut out.errors, warnings: &mut out.warnings, views: BTreeMap::new(), accessors: BTreeMap::new() };
        check.asset();
        check.extensions();
        check.buffer_views();
        // The first use of a buffer view or an accessor says what it is for, so the order counts.
        check.accessors();
        check.images();
        check.meshes();
        check.nodes();
        check.skins();
        check.animations();
        check.cameras();
        check.lights();
        check.many();
    }
    out
}

/// Lengths may be off by this much, as files store them in bytes: vectors, and turns.
pub const UNIT_VECTOR: f64 = 0.00674;
pub const UNIT_TURN: f64 = 0.00769;

/// Allows more formats of vertices.
pub const QUANTIZED: &str = "KHR_mesh_quantization";

pub struct Check<'a> {
    pub file: &'a File,
    pub json: &'a Value,
    pub errors: &'a mut Vec<Issue>,
    pub warnings: &'a mut Vec<Issue>,
    /// What each buffer view and each accessor is used for.
    views: BTreeMap<usize, &'static str>,
    accessors: BTreeMap<usize, &'static str>,
}

impl<'a> Check<'a> {
    pub fn error(&mut self, code: &'static str, at: impl Into<String>, message: impl Into<String>) {
        self.errors.push(Issue::new(code, at, message));
    }

    /// What an index in the document points to, if it is there.
    pub fn get(&self, to: &str, index: &Value) -> Option<(usize, &'a Value)> {
        let n = whole(index)?;
        list(self.json, to).get(n).filter(|v| v.is_object()).map(|v| (n, v))
    }

    /// The numbers of an accessor that has some. Without data all is zero, and nobody holds that against it.
    pub fn data(&self, accessor: usize) -> Option<Elements> {
        let this = &self.json["accessors"][accessor];
        if self.file.points(this) || this.get("sparse").is_some() { self.file.elements(accessor) } else { None }
    }

    /// A buffer view holds vertices, or indices, or something else, and never two of them.
    pub fn use_view(&mut self, holder: &Value, what: &'static str, at: &str) {
        let Some((n, view)) = self.get("bufferViews", &holder["bufferView"]) else { return };
        let target = match int(&view["target"]) {
            Some(34962) => "vertices",
            Some(34963) => "indices",
            _ => what,
        };
        let first = *self.views.entry(n).or_insert(target);
        if first != what && !crate::fault("target") {
            self.error("BUFFER_VIEW_TARGET_OVERRIDE", at, format!("Buffer view {n} holds {first} and cannot hold {what} too."));
        }
    }

    pub fn use_accessor(&mut self, n: usize, what: &'static str, at: &str) {
        let first = *self.accessors.entry(n).or_insert(what);
        if first != what {
            self.error("ACCESSOR_USAGE_OVERRIDE", at, format!("Accessor {n} holds {first} and cannot hold {what} too."));
        }
    }

    /// Only vertices may have a stride.
    pub fn no_stride(&mut self, holder: &Value, code: &'static str, at: &str) {
        if self.get("bufferViews", &holder["bufferView"]).is_some_and(|(_, view)| view.get("byteStride").is_some()) {
            self.error(code, at, "Its buffer view must not have a byteStride.");
        }
    }

    pub fn wrong_format(&mut self, accessor: &Value, allowed: &[&str], code: &'static str, at: &str) {
        let format = format(accessor);
        if !allowed.contains(&format.as_str()) {
            self.error(code, at, format!("The accessor has {format}, not {}.", allowed.join(" or ")));
        }
    }

    fn asset(&mut self) {
        let mut version = |name| {
            let text = self.json["asset"][name].as_str()?;
            let parsed = text.split_once('.').filter(|(a, b)| [a, b].iter().all(|s| !s.is_empty() && s.bytes().all(|c| c.is_ascii_digit())));
            if parsed.is_none() {
                self.error("PATTERN_MISMATCH", format!("/asset/{name}"), format!("'{text}' is not two numbers with a dot."));
            }
            parsed.map(|(a, b)| (a.parse().unwrap_or(u64::MAX), b.parse().unwrap_or(u64::MAX)))
        };
        let (version, least) = (version("version"), version("minVersion"));
        if let Some((major, _)) = version.filter(|v| v.0 != 2) {
            self.error("UNKNOWN_ASSET_MAJOR_VERSION", "/asset/version", format!("This is glTF {major}, not 2."));
        }
        if version.is_some() && least > version {
            self.error("ASSET_MIN_VERSION_GREATER_THAN_VERSION", "/asset/minVersion", "It needs a newer version than its own.");
        }
    }

    /// The file is good, but no command but this one opens it.
    fn many(&mut self) {
        if list(self.json, "nodes").len() >= MOST {
            let count = count(self.json);
            if count > MOST {
                self.warnings.push(Issue::new("TOO_MANY_NODES", "/nodes", format!("A tree holds at most {MOST} nodes, and this makes it {count}, so it cannot be opened.")));
            }
        }
    }

    fn extensions(&mut self) {
        let required = list(self.json, "extensionsRequired");
        // Without it, the formats of a quantized file are wrong, so it cannot be left to the reader.
        if let Some(i) = used(self.json).iter().position(|name| name == QUANTIZED).filter(|_| !required.iter().any(|name| name == QUANTIZED)) {
            self.error("NON_REQUIRED_EXTENSION", format!("/extensionsUsed/{i}"), format!("{QUANTIZED} has to be required too."));
        }
        if !required.is_empty() && self.json.get("extensionsUsed").is_none() {
            self.error("UNSATISFIED_DEPENDENCY", "/extensionsRequired", "What is required has to be in extensionsUsed too.");
        }
        if required.iter().all(Value::is_string) {
            for (i, name) in required.iter().enumerate().filter(|(i, name)| !used(self.json).contains(name) && !required[..*i].contains(name)) {
                self.error("UNUSED_EXTENSION_REQUIRED", format!("/extensionsRequired/{i}"), format!("{name} is not in extensionsUsed."));
            }
        }
    }

    fn buffer_views(&mut self) {
        for (i, view) in list(self.json, "bufferViews").iter().enumerate() {
            let at = format!("/bufferViews/{i}");
            let (from, length) = (whole(&view["byteOffset"]).unwrap_or(0), whole(&view["byteLength"]).filter(|n| *n > 0));
            if let (Some(stride), Some(length)) = (stride(view), length) {
                if stride > length {
                    self.error("BUFFER_VIEW_TOO_BIG_BYTE_STRIDE", format!("{at}/byteStride"), format!("The stride, {stride}, is longer than the whole view, {length}."));
                }
                if int(&view["target"]) == Some(34963) {
                    self.error("BUFFER_VIEW_INVALID_BYTE_STRIDE", format!("{at}/byteStride"), "Only vertices may have a stride.");
                }
            }
            let there = self.get("buffers", &view["buffer"]).and_then(|(_, buffer)| whole(&buffer["byteLength"])).filter(|n| *n > 0);
            if let (Some(there), Some(length)) = (there, length) {
                if from >= there {
                    self.error("BUFFER_VIEW_TOO_LONG", format!("{at}/byteOffset"), format!("It starts at {from} of {there} bytes."));
                } else if from.saturating_add(length) > there {
                    self.error("BUFFER_VIEW_TOO_LONG", format!("{at}/byteLength"), format!("It ends at {} of {there} bytes.", from.saturating_add(length)));
                }
            }
        }
    }

    fn accessors(&mut self) {
        for (i, accessor) in list(self.json, "accessors").iter().enumerate() {
            let at = format!("/accessors/{i}");
            let component = whole(&accessor["componentType"]).unwrap_or(0);
            let form = accessor["type"].as_str().and_then(shape);
            let count = whole(&accessor["count"]);
            if accessor.get("byteOffset").is_some() && whole(&accessor["bufferView"]).is_none() {
                self.error("UNSATISFIED_DEPENDENCY", format!("{at}/byteOffset"), "An offset needs a bufferView.");
            }
            if accessor["normalized"] == true && matches!(component, 5125 | 5126) {
                self.error("ACCESSOR_NORMALIZED_INVALID", format!("{at}/normalized"), "Only bytes and shorts can be normalized.");
            }
            if form.is_some_and(|f| f.0 > 1) && whole(&accessor["byteOffset"]).is_some_and(|n| n % 4 != 0) {
                self.error("ACCESSOR_MATRIX_ALIGNMENT", format!("{at}/byteOffset"), "Matrices start at a multiple of 4 bytes.");
            }
            self.fits(accessor, component, form, count, &at);
            self.bounds(accessor, component, form, &at);

            let sparse = &accessor["sparse"];
            if sparse.is_object() {
                let many = whole(&sparse["count"]);
                if many > count && count.is_some() {
                    self.error("ACCESSOR_SPARSE_COUNT_OUT_OF_RANGE", format!("{at}/sparse/count"), "It replaces more elements than there are.");
                }
                // The validator only warns of any other type, and does not judge the numbers.
                let kind = whole(&sparse["indices"]["componentType"]).filter(|kind| INDEX.contains(kind)).unwrap_or(0);
                for (name, component, form) in [("indices", kind, Some((1, 1))), ("values", component, form)] {
                    let (part, at) = (&sparse[name], format!("{at}/sparse/{name}"));
                    self.fits(part, component, form, many, &at);
                    self.no_stride(part, "BUFFER_VIEW_INVALID_BYTE_STRIDE", &format!("{at}/bufferView"));
                    self.use_view(part, "other data", &format!("{at}/bufferView"));
                }
                self.replaced(i, count, &format!("{at}/sparse"));
            }
            self.numbers(i, accessor, &at);
        }
    }

    /// Elements have to lie inside their buffer view and start where their type wants it.
    fn fits(&mut self, part: &Value, component: usize, form: Option<(usize, usize)>, count: Option<usize>, at: &str) {
        let (Some(size), Some(offset)) = (size(component), whole(&part["byteOffset"]).or(Some(0))) else { return };
        if offset % size != 0 {
            self.error("ACCESSOR_OFFSET_ALIGNMENT", format!("{at}/byteOffset"), format!("{offset} is not a multiple of {size}."));
        }
        let Some((_, view)) = self.get("bufferViews", &part["bufferView"]) else { return };
        let total = offset.saturating_add(whole(&view["byteOffset"]).unwrap_or(0));
        if total % size != 0 {
            self.error("ACCESSOR_TOTAL_OFFSET_ALIGNMENT", at, format!("It starts at byte {total}, not at a multiple of {size}."));
        }
        let (Some((columns, rows)), Some(count)) = (form, count) else { return };
        let column = if columns > 1 && !crate::fault("padding") { (rows * size).next_multiple_of(4) } else { rows * size };
        let span = column * (columns - 1) + rows * size;
        let stride = stride(view).filter(|_| part.get("count").is_some());
        if let Some(stride) = stride.filter(|s| *s < span) {
            self.error("ACCESSOR_SMALL_BYTESTRIDE", at, format!("One element has {span} bytes and the stride only {stride}."));
        }
        let end = stride.unwrap_or(column * columns).saturating_mul(count.saturating_sub(1)).saturating_add(span).saturating_add(offset);
        match whole(&view["byteLength"]).filter(|n| *n > 0) {
            Some(length) if end > length && offset <= length => self.error("ACCESSOR_TOO_LONG", at, format!("It ends at {end} of {length} bytes.")),
            Some(length) if end <= length => {}
            _ => self.error("ACCESSOR_TOO_LONG", format!("{at}/byteOffset"), format!("Its buffer view ends before byte {offset}.")),
        }
    }

    /// The form of `min` and `max`: as many numbers as an element has, each one that the type can hold.
    fn bounds(&mut self, accessor: &Value, component: usize, form: Option<(usize, usize)>, at: &str) {
        for name in ["min", "max"] {
            let at = format!("{at}/{name}");
            let Some(value) = accessor.get(name) else { continue };
            let (Some((columns, rows)), Some(_)) = (form, size(component)) else { continue };
            let Some(numbers) = value.as_array() else {
                self.error("TYPE_MISMATCH", at, "This has to be a list.");
                continue;
            };
            if numbers.is_empty() && component == 5126 {
                self.error("EMPTY_ENTITY", at, "This may be left out, but not empty.");
                continue;
            }
            if numbers.len() != columns * rows {
                self.error("ARRAY_LENGTH_NOT_IN_LIST", at, format!("There have to be {} numbers, not {}.", columns * rows, numbers.len()));
                continue;
            }
            for one in numbers {
                match (component, number(one), int(one)) {
                    (5126, Some(n), _) if n.is_finite() => {}
                    (5126, Some(n), _) => self.error("VALUE_NOT_IN_RANGE", &at, format!("{n} is out of range.")),
                    (5126, None, _) | (_, _, None) => self.error("ARRAY_TYPE_MISMATCH", &at, format!("{one} is not a number of this type.")),
                    (_, _, Some(n)) if !holds(component, n) => self.error("INVALID_GL_VALUE", &at, format!("{n} does not fit the component type.")),
                    _ => {}
                }
            }
        }
    }

    /// Sparse indices go up and stay below the count.
    fn replaced(&mut self, accessor: usize, count: Option<usize>, at: &str) {
        let (Some(indices), Some(count)) = (self.file.sparse_indices(accessor), count) else { return };
        for (i, n) in indices.iter().enumerate() {
            if *n as usize >= count {
                self.error("ACCESSOR_SPARSE_INDEX_OOB", at, format!("Index {i} is {n} and there are {count} elements."));
            }
            if i > 0 && indices[i - 1] >= *n && !crate::fault("order") {
                self.error("ACCESSOR_SPARSE_INDICES_NON_INCREASING", at, format!("Index {i} is {n}, after {}.", indices[i - 1]));
            }
        }
    }

    /// Every float is finite, and `min` and `max` are what the elements really reach.
    fn numbers(&mut self, i: usize, accessor: &Value, at: &str) {
        let Some(elements) = self.data(i) else { return };
        for (k, value) in elements.raw().enumerate().filter(|(_, v)| !v.is_finite()) {
            self.error("ACCESSOR_INVALID_FLOAT", at, format!("Number {k} is {value}."));
        }
        for (name, mismatch, outside, sign) in
            [("min", "ACCESSOR_MIN_MISMATCH", "ACCESSOR_ELEMENT_OUT_OF_MIN_BOUND", 1.0), ("max", "ACCESSOR_MAX_MISMATCH", "ACCESSOR_ELEMENT_OUT_OF_MAX_BOUND", -1.0)]
        {
            let limits: Vec<f64> = list(accessor, name).iter().filter_map(number).map(|v| if elements.component == 5126 { v as f32 as f64 } else { v }).collect();
            if elements.count == 0 || !bound(accessor, name) {
                continue;
            }
            // Both ends are looked for as the smallest number, the largest one with its sign turned.
            // Where the first number is none, there is no smallest one.
            let mut found: Vec<(f64, usize)> = elements.raw().take(elements.width).map(|v| (v * sign, 0)).collect();
            for (k, value) in elements.raw().enumerate() {
                let c = k % elements.width;
                if value * sign < found[c].0 {
                    found[c].0 = value * sign;
                }
                found[c].1 += (value * sign < limits[c] * sign) as usize;
            }
            for (c, (reached, beyond)) in found.into_iter().enumerate() {
                let (limit, reached, at) = (limits[c], reached * sign, format!("{at}/{name}/{c}"));
                if limit != reached {
                    self.error(mismatch, &at, format!("The declared {name} is {limit} and the real one {reached}."));
                }
                if beyond > 0 {
                    self.error(outside, &at, format!("{beyond} elements are beyond the declared {name}, {limit}."));
                }
            }
        }
    }

    fn images(&mut self) {
        let mut kinds = vec![None; list(self.json, "images").len()];
        for (i, image) in list(self.json, "images").iter().enumerate().filter(|(_, image)| image.is_object()) {
            let at = format!("/images/{i}");
            let (view, uri) = (whole(&image["bufferView"]).is_some(), image["uri"].is_string());
            if view == uri {
                self.error("ONE_OF_MISMATCH", &at, "An image has either a uri or a bufferView.");
            }
            if view && !image["mimeType"].is_string() {
                self.error("UNSATISFIED_DEPENDENCY", format!("{at}/bufferView"), "An image in a buffer view needs a mimeType.");
            }
            self.use_view(image, "an image", &format!("{at}/bufferView"));
            self.no_stride(image, "IMAGE_BUFFER_VIEW_WITH_BYTESTRIDE", &format!("{at}/bufferView"));
            kinds[i] = image["mimeType"].as_str();
            let Some(bytes) = self.file.image(i).filter(|_| !crate::fault("image")) else { continue };
            match super::picture::kind(bytes) {
                Err((code, why)) => self.error(code, &at, why),
                Ok(Some(kind)) => {
                    kinds[i] = kinds[i].or(Some(kind));
                    if kind == "image/webp" && !used(self.json).iter().any(|name| name == "EXT_texture_webp") {
                        self.error("IMAGE_NON_ENABLED_MIME_TYPE", &at, "WebP needs the extension EXT_texture_webp.");
                    }
                    if let Some(declared) = image["mimeType"].as_str().filter(|d| *d != kind) {
                        let at = format!("{at}/{}", if uri { "uri" } else { "bufferView" });
                        self.error("IMAGE_MIME_TYPE_INVALID", at, format!("The image is {kind} and declared as {declared}."));
                    }
                }
                Ok(None) => {}
            }
        }
        for (i, texture) in list(self.json, "textures").iter().enumerate() {
            let kind = self.get("images", &texture["source"]).and_then(|(n, _)| kinds[n]);
            if let Some(kind) = kind.filter(|kind| !["image/png", "image/jpeg"].contains(kind)) {
                self.error("TEXTURE_INVALID_IMAGE_MIME_TYPE", format!("/textures/{i}/source"), format!("A texture is image/png or image/jpeg, not {kind}."));
            }
        }
    }

    fn cameras(&mut self) {
        for (i, camera) in list(self.json, "cameras").iter().enumerate().filter(|(_, camera)| camera.is_object()) {
            let at = format!("/cameras/{i}");
            if camera.get("orthographic").is_some() && camera.get("perspective").is_some() {
                self.error("ONE_OF_MISMATCH", &at, "A camera is either orthographic or perspective.");
            }
            let Some(kind @ ("orthographic" | "perspective")) = camera["type"].as_str() else { continue };
            let lens = &camera[kind];
            for name in ["xmag", "ymag"] {
                if kind == "orthographic" && number(&lens[name]) == Some(0.0) {
                    self.error("CAMERA_XMAG_YMAG_ZERO", format!("{at}/{kind}/{name}"), "It must not be zero.");
                }
            }
            if let (Some(near), Some(far)) = (number(&lens["znear"]), number(&lens["zfar"]))
                && far > 0.0
                && far <= near
            {
                self.error("CAMERA_ZFAR_LEQUAL_ZNEAR", format!("{at}/{kind}"), format!("zfar, {far}, has to be greater than znear, {near}."));
            }
        }
    }

    fn lights(&mut self) {
        let lights = &self.json["extensions"]["KHR_lights_punctual"];
        for (i, light) in list(lights, "lights").iter().enumerate().filter(|(_, light)| light["type"] == "spot" && light["spot"].is_object()) {
            let angle = |name, default| light["spot"].get(name).map_or(Some(default), number);
            let (Some(inner), Some(outer)) = (angle("innerConeAngle", 0.0), angle("outerConeAngle", std::f64::consts::FRAC_PI_4)) else { continue };
            if inner >= outer && outer > 0.0 && inner <= std::f64::consts::FRAC_PI_2 {
                let at = format!("/extensions/KHR_lights_punctual/lights/{i}/spot/outerConeAngle");
                self.error("KHR_LIGHTS_PUNCTUAL_LIGHT_SPOT_ANGLES", at, format!("The outer angle, {outer}, has to be greater than the inner one, {inner}."));
            }
        }
    }
}

/// Whether a type of whole numbers has this one.
pub fn holds(component: usize, n: i64) -> bool {
    let Some(bits) = size(component).map(|size| 8 * size) else { return false };
    if matches!(component, 5120 | 5122) { (-(1 << (bits - 1))..1 << (bits - 1)).contains(&n) } else { (0..1 << bits).contains(&n) }
}

/// A list of objects. With anything else in it, it counts as not there.
pub fn objects<'a>(value: &'a Value, name: &str) -> &'a [Value] {
    let all = list(value, name);
    if all.iter().all(Value::is_object) { all } else { &[] }
}

/// An accessor's type in the words of the specification, such as "VEC4 UNSIGNED_BYTE normalized".
pub fn format(accessor: &Value) -> String {
    let component = match int(&accessor["componentType"]) {
        Some(5120) => "BYTE",
        Some(5121) => "UNSIGNED_BYTE",
        Some(5122) => "SHORT",
        Some(5123) => "UNSIGNED_SHORT",
        Some(5125) => "UNSIGNED_INT",
        Some(5126) => "FLOAT",
        _ => "unknown numbers",
    };
    format!("{} {component}{}", accessor["type"].as_str().unwrap_or("?"), if accessor["normalized"] == true { " normalized" } else { "" })
}

/// The place of an attribute, whose name may hold anything.
pub fn below(at: &str, name: &str) -> String {
    format!("{at}/{}", escape(name))
}
