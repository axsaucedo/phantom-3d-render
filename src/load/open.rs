//! Opens a glTF file: JSON, buffers, images, and the elements of accessors. Never panics, whatever the bytes are.
//!
//! `open(path)` gives an `Opened`: the `File`, unless there is no JSON object to read, and what went wrong on the way.
//! `file.json` is the whole document. Indexing it is safe: `file.json["nodes"][3]["mesh"]` is `Null` where nothing is.
//! `file.elements(n)` reads accessor n, sparse or not: `.floats()`, `.ints()`, `.width` numbers for each of `.count` elements.
//! `file.image(n)` gives the bytes of a PNG or JPEG file, `file.view(n)` those of a buffer view.
//! `whole(value)` reads an index or a count. All three give `None` for anything that does not fit, and so does a buffer from the web.
//! `file.refused()` names the extensions that are required and not supported.

use crate::show::look::short;
use serde_json::Value;
use std::path::{Path, PathBuf};

pub const EXTENSIONS: [&str; 3] = ["KHR_lights_punctual", "KHR_materials_unlit", "KHR_texture_transform"];

/// One thing that is wrong. `code` and `at` are those of the Khronos validator.
#[derive(Debug, Clone, PartialEq)]
pub struct Issue {
    pub code: &'static str,
    pub at: String,
    pub message: String,
}

impl Issue {
    pub fn new(code: &'static str, at: impl Into<String>, message: impl Into<String>) -> Issue {
        Issue { code, at: at.into(), message: short(&message.into()) }
    }
}

#[derive(Default)]
pub struct Opened {
    pub file: Option<File>,
    pub errors: Vec<Issue>,
    pub warnings: Vec<Issue>,
    /// The bytes of the files that it names, each as often as it is named.
    named: u64,
}

/// The types that indices may have.
pub const INDEX: [usize; 3] = [5121, 5123, 5125];

/// The most bytes that a file may take when it is opened: its shapes and animations together, its images, and the files that it names.
pub const ROOM: usize = 4_000_000_000;

/// The most bytes of an accessor that has no data and is all zeros.
pub const BLANK: usize = 1 << 30;

pub struct File {
    pub json: Value,
    /// All bytes, which may be more than `byteLength`. `None` if the buffer has no data or it could not be read.
    pub buffers: Vec<Option<Vec<u8>>>,
    /// Only images with a `uri`. `image` also finds those in a buffer view.
    images: Vec<Option<Vec<u8>>>,
    /// Every file that was read for it, and its own.
    pub read: Vec<PathBuf>,
}

/// The numbers of an accessor, packed: `count` elements of `width` numbers, matrices column by column.
pub struct Elements {
    pub count: usize,
    pub width: usize,
    /// 5120 i8, 5121 u8, 5122 i16, 5123 u16, 5125 u32, 5126 f32.
    pub component: usize,
    pub normalized: bool,
    bytes: Vec<u8>,
}

pub fn open(path: &Path) -> Opened {
    let mut out = Opened::default();
    let bytes = match read(path) {
        Ok(bytes) => bytes,
        Err(why) => {
            out.errors.push(Issue::new("IO_ERROR", "", why));
            return out;
        }
    };
    // The name decides, as in the validator, and only without one of the two endings the first bytes do.
    let ending = path.extension().map(|e| e.to_ascii_lowercase());
    let glb = ending.as_ref().is_some_and(|e| e == "glb") || (bytes.starts_with(b"glTF") && ending.is_none_or(|e| e != "gltf"));
    let (text, bin, stopped) = if glb { container(&bytes, &mut out) } else { (Some(&bytes[..]), None, false) };
    let Some(mut text) = text else { return out };
    if text.first() == Some(&0xef) {
        out.errors.push(Issue::new("INVALID_JSON", "", "Invalid JSON: it must not start with a byte order mark."));
        text = text.strip_prefix(b"\xef\xbb\xbf").unwrap_or(text);
    }
    let json: Value = match serde_json::from_slice(text) {
        Ok(json) => json,
        Err(why) => {
            out.errors.push(Issue::new("INVALID_JSON", "", format!("Invalid JSON: {why}.")));
            return out;
        }
    };
    if !json.is_object() {
        out.errors.push(Issue::new("TYPE_MISMATCH", "", "The file has to be a JSON object."));
        return out;
    }

    let folder = path.parent().unwrap_or(Path::new(""));
    let mut file = File { json, buffers: vec![], images: vec![], read: vec![path.into()] };
    // As in the validator: without the end of the file, nothing that belongs to it is read.
    if stopped {
        out.file = Some(file);
        return out;
    }
    for (i, buffer) in list(&file.json, "buffers").iter().enumerate() {
        let at = format!("/buffers/{i}");
        let mut data = resource(buffer, &at, folder, true, &mut out, &mut file.read);
        // Only the first buffer of a GLB file may leave out its uri and mean the BIN chunk.
        if glb && i == 0 && buffer.is_object() && buffer.get("uri").is_none() {
            data = bin.map(<[u8]>::to_vec);
            if data.is_none() {
                out.errors.push(Issue::new("BUFFER_MISSING_GLB_DATA", &at, "The buffer means the BIN chunk, and there is none."));
            }
        }
        if let (Some(data), Some(length)) = (&data, whole(&buffer["byteLength"]))
            && data.len() < length
        {
            let message = format!("The buffer has {} bytes and declares {length}.", data.len());
            out.errors.push(Issue::new("BUFFER_BYTE_LENGTH_MISMATCH", &at, message));
        }
        file.buffers.push(data);
    }
    for (i, image) in list(&file.json, "images").iter().enumerate() {
        file.images.push(resource(image, &format!("/images/{i}"), folder, false, &mut out, &mut file.read));
    }
    extensions(&file.json, &mut out.warnings);
    out.file = Some(file);
    out
}

impl File {
    /// The bytes of a buffer view.
    pub fn view(&self, view: usize) -> Option<&[u8]> {
        let view = &self.json["bufferViews"][view];
        let buffer = self.buffers.get(whole(&view["buffer"])?)?.as_ref()?;
        let from = whole_or(&view["byteOffset"], 0)?;
        buffer.get(from..from.checked_add(whole(&view["byteLength"])?)?)
    }

    /// The bytes of an image file, from its `uri` or its buffer view.
    pub fn image(&self, image: usize) -> Option<&[u8]> {
        match self.images.get(image)? {
            Some(bytes) => Some(bytes),
            None => self.view(whole(&self.json["images"][image]["bufferView"])?),
        }
    }

    /// The numbers of an accessor, with its sparse values put in.
    pub fn elements(&self, index: usize) -> Option<Elements> {
        let accessor = &self.json["accessors"][index];
        let count = whole(&accessor["count"])?;
        let component = whole(&accessor["componentType"])?;
        let (columns, rows) = shape(accessor["type"].as_str()?)?;
        let mut bytes = if self.points(accessor) {
            self.pack(accessor, component, columns, rows, count)?
        } else {
            // Nothing but a count stands behind these zeros, so a damaged one could ask for all of memory.
            let length = count.checked_mul(columns * rows * size(component)?)?;
            vec![0; Some(length).filter(|n| *n <= BLANK)?]
        };
        let sparse = &accessor["sparse"];
        let many = whole(&sparse["count"]).filter(|_| sparse["indices"].is_object() && sparse["values"].is_object());
        if let Some(many) = many.filter(|_| !crate::fault("sparse")) {
            let values = self.pack(&sparse["values"], component, columns, rows, many)?;
            self.pack(&sparse["indices"], whole(&sparse["indices"]["componentType"])?, 1, 1, many)?;
            let length = columns * rows * size(component)?;
            let mut next = 0;
            for (to, value) in self.sparse_indices(index)?.into_iter().zip(values.chunks_exact(length)) {
                let from = (to as usize).saturating_mul(length);
                // The indices go up. From the first that does not, nothing is put in, as in the validator. The file is refused anyway.
                let Some(old) = bytes.get_mut(from..from.saturating_add(length)).filter(|_| to >= next) else { break };
                old.copy_from_slice(value);
                next = to.saturating_add(1);
            }
        }
        Some(Elements { count, width: columns * rows, component, normalized: accessor["normalized"] == true, bytes })
    }

    /// Whether there is a buffer view where an accessor says so.
    pub fn points(&self, accessor: &Value) -> bool {
        whole(&accessor["bufferView"]).is_some_and(|view| self.json["bufferViews"][view].is_object())
    }

    /// Which elements of an accessor its sparse values replace.
    pub fn sparse_indices(&self, accessor: usize) -> Option<Vec<u32>> {
        let sparse = &self.json["accessors"][accessor]["sparse"];
        let count = whole(&sparse["count"])?;
        let component = whole(&sparse["indices"]["componentType"]).filter(|kind| INDEX.contains(kind))?;
        // The validator reads on behind the end of the view, and tells about what it finds there.
        let view = &self.json["bufferViews"][whole(&sparse["indices"]["bufferView"])?];
        let start = whole_or(&view["byteOffset"], 0)?.checked_add(whole_or(&sparse["indices"]["byteOffset"], 0)?)?;
        let end = start.checked_add(count.checked_mul(size(component)?)?)?;
        let bytes = self.buffers.get(whole(&view["buffer"])?)?.as_ref()?.get(start..end).filter(|_| start % size(component).unwrap_or(1) == 0)?.to_vec();
        Some(Elements { count, width: 1, component, normalized: false, bytes }.ints())
    }

    /// Extensions that the file requires and e3d does not have. Such a file passes `check` and nothing else.
    pub fn refused(&self) -> Vec<&str> {
        let names = list(&self.json, "extensionsRequired").iter().filter_map(Value::as_str);
        names.filter(|name| !EXTENSIONS.contains(name)).collect()
    }

    /// Takes the elements out of the view that `from` names, without the gaps between them.
    fn pack(&self, from: &Value, component: usize, columns: usize, rows: usize, count: usize) -> Option<Vec<u8>> {
        let view = whole(&from["bufferView"])?;
        // A view may reach past its buffer, which is told, and an accessor in it still not.
        let length = whole(&self.json["bufferViews"][view]["byteLength"])?;
        let data = self.buffers.get(whole(&self.json["bufferViews"][view]["buffer"])?)?.as_ref()?;
        let data = data.get(whole_or(&self.json["bufferViews"][view]["byteOffset"], 0)?..)?;
        let column = rows * size(component)?;
        // Each column of a matrix starts at a multiple of 4 bytes.
        let step = if columns > 1 { column.next_multiple_of(4) } else { column };
        let span = step * (columns - 1) + column;
        // Sparse indices and values, which have no count of their own, stand close together.
        let stride = stride(&self.json["bufferViews"][view]).filter(|_| from.get("count").is_some()).unwrap_or(step * columns);
        if count == 0 {
            return Some(vec![]);
        }
        let start = whole_or(&from["byteOffset"], 0)?;
        let place = start.checked_add(whole_or(&self.json["bufferViews"][view]["byteOffset"], 0)?)?;
        if !place.is_multiple_of(size(component)?) {
            return None;
        }
        let end = stride.checked_mul(count - 1)?.checked_add(start)?.checked_add(span)?;
        if (stride < span || end > length.min(data.len())) && !crate::fault("bounds") {
            return None;
        }
        let mut out = Vec::with_capacity(count * columns * column);
        for element in 0..count {
            for c in 0..columns {
                let at = start + element * stride + c * step;
                out.extend_from_slice(&data[at..at + column]);
            }
        }
        Some(out)
    }
}

impl Elements {
    /// The numbers of 0..1, whether or not the file says that whole ones mean that.
    pub fn shares(mut self) -> Vec<f32> {
        self.normalized = true;
        self.floats()
    }

    /// The numbers as they are stored. An f64 holds each of them exactly.
    pub fn raw(&self) -> impl Iterator<Item = f64> + '_ {
        let (kind, size) = (self.component, size(self.component).unwrap_or(1));
        self.bytes.chunks_exact(size).map(move |b| match (kind, b) {
            (5120, &[a]) => a as i8 as f64,
            (5122, &[a, b]) => i16::from_le_bytes([a, b]) as f64,
            (5123, &[a, b]) => u16::from_le_bytes([a, b]) as f64,
            (5125, &[a, b, c, d]) => u32::from_le_bytes([a, b, c, d]) as f64,
            (5126, &[a, b, c, d]) => f32::from_le_bytes([a, b, c, d]) as f64,
            _ => b[0] as f64,
        })
    }

    /// The numbers to calculate with: normalized whole numbers become 0..1 or -1..1.
    pub fn floats(&self) -> Vec<f32> {
        let most = match (self.normalized, self.component) {
            (true, 5120) => 127.0,
            (true, 5121) => 255.0,
            (true, 5122) => 32767.0,
            (true, 5123) => 65535.0,
            _ => return self.raw().map(|v| v as f32).collect(),
        };
        self.raw().map(|v| (v / most).max(-1.0) as f32).collect()
    }

    /// Indices and joints, which are never negative.
    pub fn ints(&self) -> Vec<u32> {
        self.raw().map(|v| v as u32).collect()
    }
}

/// An index, a count or a length. JSON may write 3 as 3.0, and the validator takes that.
pub fn whole(value: &Value) -> Option<usize> {
    let number = value.as_u64().or_else(|| value.as_f64().filter(|f| (0.0..9e15).contains(f) && f.fract() == 0.0).map(|f| f as u64));
    number?.try_into().ok()
}

/// The bytes from one element of a buffer view to the next, if it says so and may.
pub fn stride(view: &Value) -> Option<usize> {
    whole(&view["byteStride"]).filter(|n| (4..=252).contains(n))
}

fn whole_or(value: &Value, default: usize) -> Option<usize> {
    if value.is_null() { Some(default) } else { whole(value) }
}

/// A list in the document, empty if it is missing or no list.
pub fn list<'a>(json: &'a Value, name: &str) -> &'a [Value] {
    json[name].as_array().map_or(&[], Vec::as_slice)
}

/// Bytes of one number of a `componentType`.
pub fn size(component: usize) -> Option<usize> {
    match component {
        5120 | 5121 => Some(1),
        5122 | 5123 => Some(2),
        5125 | 5126 => Some(4),
        _ => None,
    }
}

/// Columns and rows of an accessor's `type`.
pub fn shape(kind: &str) -> Option<(usize, usize)> {
    match kind {
        "SCALAR" => Some((1, 1)),
        "VEC2" => Some((1, 2)),
        "VEC3" => Some((1, 3)),
        "VEC4" => Some((1, 4)),
        "MAT2" => Some((2, 2)),
        "MAT3" => Some((3, 3)),
        "MAT4" => Some((4, 4)),
        _ => None,
    }
}

/// Reads ordinary files only: a device or a pipe that a file names could go on for ever.
fn read(path: &Path) -> Result<Vec<u8>, String> {
    let name = path.display();
    match std::fs::metadata(path) {
        Err(_) if path.as_os_str().is_empty() => Err("The name of the file is empty.".into()),
        Ok(m) if !m.is_file() => Err(format!("{name} is not a file.")),
        Ok(_) => std::fs::read(path).map_err(|e| format!("Cannot read {name}: {e}.")),
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => Err(format!("There is no file {name}.")),
        Err(e) => Err(format!("Cannot read {name}: {e}.")),
    }
}

/// The JSON and the BIN chunk of a GLB file, and whether the reading stopped at a fault. The JSON before it still counts.
fn container<'a>(bytes: &'a [u8], out: &mut Opened) -> (Option<&'a [u8]>, Option<&'a [u8]>, bool) {
    const JSON: u32 = 0x4E4F534A;
    const BIN: u32 = 0x004E4942;
    let number = |at: usize| bytes.get(at..at + 4).map(|b| u32::from_le_bytes([b[0], b[1], b[2], b[3]]));
    let end = bytes.len();
    let mut error = |code, at: usize, message: String| out.errors.push(Issue::new(code, format!("byte {at}"), message));

    let (Some(magic), Some(version), Some(length)) = (number(0), number(4), number(8)) else {
        error("GLB_UNEXPECTED_END_OF_HEADER", end, "The file ends inside its header.".into());
        return (None, None, true);
    };
    if magic.to_le_bytes() != *b"glTF" {
        error("GLB_INVALID_MAGIC", 0, format!("A GLB file starts with glTF, this one with {magic:#010x}."));
        return (None, None, true);
    }
    if version != 2 {
        error("GLB_INVALID_VERSION", 4, format!("The GLB version is {version}, not 2."));
        return (None, None, true);
    }
    let length = length as usize;
    if length <= 12 {
        error("GLB_LENGTH_TOO_SMALL", 8, format!("The declared length, {length}, has no room for a chunk."));
    }

    let (mut json, mut bin, mut at, mut place) = (None, None, 12, 0);
    let (mut seen_json, mut seen_bin) = (false, false);
    while at < end && at != length {
        let (Some(size), Some(kind)) = (number(at), number(at + 4)) else {
            error("GLB_UNEXPECTED_END_OF_CHUNK_HEADER", end, "The file ends inside the header of a chunk.".into());
            return (json, None, true);
        };
        let size = size as usize;
        let (start, stop) = (at + 8, (at + 8).saturating_add(size));
        if !size.is_multiple_of(4) && !crate::fault("unaligned") {
            error("GLB_CHUNK_LENGTH_UNALIGNED", at, format!("The length of chunk {kind:#010x}, {size}, is not a multiple of 4."));
        }
        if stop > length {
            error("GLB_CHUNK_TOO_BIG", at, format!("Chunk {kind:#010x} with {size} bytes goes past the declared length, {length}."));
        }
        if at == 12 && kind != JSON {
            error("GLB_UNEXPECTED_FIRST_CHUNK", at, format!("The first chunk has to be JSON and is {kind:#010x}."));
        }
        let twice = match kind {
            JSON => std::mem::replace(&mut seen_json, true),
            BIN => std::mem::replace(&mut seen_bin, true),
            _ => false,
        };
        if kind == JSON && size == 0 {
            error("GLB_EMPTY_CHUNK", at, "The JSON chunk is empty.".into());
        }
        if twice {
            error("GLB_DUPLICATE_CHUNK", at, format!("There already is a chunk {kind:#010x}."));
        } else if kind == BIN && place > 1 {
            error("GLB_UNEXPECTED_BIN_CHUNK", at, "The BIN chunk has to be the second one.".into());
        }
        let Some(data) = bytes.get(start..stop) else {
            // What is there of the JSON may be wrong before it ends.
            let rest = bytes.get(start..).unwrap_or_default();
            if kind == JSON && !twice && serde_json::from_slice::<Value>(rest).is_err_and(|why| !why.is_eof()) {
                return (Some(rest), None, true);
            }
            error("GLB_UNEXPECTED_END_OF_CHUNK_DATA", end, "The file ends inside a chunk.".into());
            return (json, None, true);
        };
        match kind {
            // The validator reads an empty JSON chunk, and finds bad JSON, only if another chunk follows.
            JSON if !twice && (size > 0 || stop < end) => json = Some(data),
            BIN if !twice => bin = Some(data),
            _ => {}
        }
        (at, place) = (stop, place + 1);
    }
    if at < end {
        out.warnings.push(Issue::new("GLB_EXTRA_DATA", format!("byte {at}"), "There is more after the declared length."));
    } else if at != length {
        error("GLB_LENGTH_MISMATCH", end, format!("The declared length is {length} and the file has {end} bytes."));
    }
    (json, bin, false)
}

/// The bytes behind the `uri` of a buffer or an image, if it has one.
fn resource(thing: &Value, at: &str, folder: &Path, buffer: bool, out: &mut Opened, files: &mut Vec<PathBuf>) -> Option<Vec<u8>> {
    let uri = thing["uri"].as_str()?;
    let at = format!("{at}/uri");
    if uri.get(..5).is_some_and(|s| s.eq_ignore_ascii_case("data:")) {
        return match data_uri(&uri[5..]) {
            Ok((kind, data)) => {
                if buffer && !["application/octet-stream", "application/gltf-buffer"].contains(&kind.to_ascii_lowercase().as_str()) {
                    let message = format!("The media type has to be application/octet-stream or application/gltf-buffer and is '{kind}'.");
                    out.errors.push(Issue::new("BUFFER_DATA_URI_MIME_TYPE_INVALID", at, message));
                } else if !buffer && super::picture::kind(&data).is_ok_and(|real| real != Some(kind.to_ascii_lowercase().as_str())) {
                    out.errors.push(Issue::new("INVALID_URI", at, format!("The image in the data URI is not '{kind}'.")));
                    return None;
                }
                Some(data)
            }
            Err(why) => {
                out.errors.push(Issue::new("INVALID_URI", at, format!("Invalid data URI: {why}.")));
                None
            }
        };
    }
    let first = uri.split(['/', '?', '#']).next().unwrap_or("");
    if let Some((scheme, _)) = first.split_once(':') {
        let letters = scheme.starts_with(|c: char| c.is_ascii_alphabetic());
        if !letters || !scheme.chars().all(|c| c.is_ascii_alphanumeric() || "+-.".contains(c)) {
            out.errors.push(Issue::new("INVALID_URI", at, format!("'{uri}' has no valid scheme before its colon.")));
            return None;
        }
    }
    // A slash can be written as %2F, and an absolute name would take the place of the folder.
    if first.contains(':') || unescape(uri).starts_with(b"/") {
        out.warnings.push(Issue::new("NON_RELATIVE_URI", at, format!("'{uri}' is not beside the file and is not read.")));
        return None;
    }
    let name = uri.split(['?', '#']).next().unwrap_or("");
    let name = if crate::fault("percent") { name.into() } else { unescape(name) };
    let data = String::from_utf8(name).map_err(|_| format!("'{uri}' is not UTF-8.")).and_then(|name| {
        let file = folder.join(name);
        // Each name gets its own copy, so a small file can ask for any number by naming the same one again.
        out.named = out.named.saturating_add(std::fs::metadata(&file).map_or(0, |m| m.len()));
        files.push(file);
        if out.named > ROOM as u64 {
            return Err(format!("The files that it names have more than {} GB together.", ROOM / 1_000_000_000));
        }
        read(&files[files.len() - 1])
    });
    data.map_err(|why| out.errors.push(Issue::new("IO_ERROR", at, why))).ok()
}

/// The media type and the bytes of what follows `data:`.
fn data_uri(rest: &str) -> Result<(&str, Vec<u8>), &'static str> {
    let (head, data) = rest.split_once(',').ok_or("it has no comma")?;
    let mut parts = head.split(';');
    let kind = parts.next().unwrap_or("");
    if !kind.is_empty() && kind.matches('/').count() != 1 {
        return Err("the media type is not two names with a slash");
    }
    let mut base64 = false;
    for part in parts {
        if base64 || (!part.eq_ignore_ascii_case("base64") && !part.contains('=')) {
            return Err("a parameter has no value");
        }
        base64 = part.eq_ignore_ascii_case("base64");
    }
    let data = unescape(data);
    let data = if base64 { decode(&data).ok_or("the base64 is damaged")? } else { data };
    Ok((kind, data))
}

/// Base64 in either alphabet, with its padding or without.
fn decode(text: &[u8]) -> Option<Vec<u8>> {
    let padding = text.iter().rev().take_while(|c| **c == b'=').count();
    let text = &text[..text.len() - padding];
    if padding > 2 || text.len() % 4 == 1 || (padding > 0 && !(text.len() + padding).is_multiple_of(4)) {
        return None;
    }
    let mut out = Vec::with_capacity(text.len() / 4 * 3 + 2);
    for four in text.chunks(4) {
        let mut bits = 0u32;
        for i in 0..4 {
            let digit = match four.get(i).copied().unwrap_or(b'A') {
                c @ b'A'..=b'Z' => c - b'A',
                c @ b'a'..=b'z' => c - b'a' + 26,
                c @ b'0'..=b'9' => c - b'0' + 52,
                b'+' | b'-' => 62,
                b'/' | b'_' => 63,
                _ => return None,
            };
            bits = bits << 6 | digit as u32;
        }
        out.extend_from_slice(&bits.to_be_bytes()[1..four.len()]);
    }
    Some(out)
}

/// Turns %20 into a space. A percent sign without two digits after it stands for itself.
fn unescape(text: &str) -> Vec<u8> {
    let bytes = text.as_bytes();
    let digit = |at: usize| bytes.get(at).and_then(|b| (*b as char).to_digit(16));
    let (mut out, mut at) = (Vec::with_capacity(bytes.len()), 0);
    while at < bytes.len() {
        match (bytes[at], digit(at + 1), digit(at + 2)) {
            (b'%', Some(high), Some(low)) => {
                out.push((high * 16 + low) as u8);
                at += 3;
            }
            (byte, ..) => {
                out.push(byte);
                at += 1;
            }
        }
    }
    out
}

/// Warns once for each extension that is not supported, where it is required if it is.
fn extensions(json: &Value, warnings: &mut Vec<Issue>) {
    let required = list(json, "extensionsRequired");
    for (place, names) in [("extensionsRequired", required), ("extensionsUsed", list(json, "extensionsUsed"))] {
        for (i, name) in names.iter().enumerate() {
            let Some(text) = name.as_str().filter(|n| !EXTENSIONS.contains(n)) else { continue };
            let what = match place {
                "extensionsRequired" => "is required and not supported, so only check reads this file",
                _ if required.contains(name) => continue,
                _ => "is not supported and is left out",
            };
            warnings.push(Issue::new("UNSUPPORTED_EXTENSION", format!("/{place}/{i}"), format!("'{text}' {what}.")));
        }
    }
}
