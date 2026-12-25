//! Pictures on surfaces: decoding a file, and the colour at a place of it.

use glam::DVec4;
use std::io::Cursor;
use std::sync::{LazyLock, OnceLock};
use zune_jpeg::JpegDecoder;
use zune_jpeg::zune_core::{colorspace::ColorSpace, options::DecoderOptions};

/// The curve of IEC 61966-2-1, from a stored colour to linear light.
pub fn linear(c: f64) -> f64 {
    if c <= 0.04045 { c / 12.92 } else { ((c + 0.055) / 1.055).powf(2.4) }
}

/// The same curve the other way.
pub fn encoded(c: f64) -> f64 {
    if c <= 0.0031308 { c * 12.92 } else { 1.055 * c.powf(1.0 / 2.4) - 0.055 }
}

static LINEAR: LazyLock<[f64; 256]> = LazyLock::new(|| std::array::from_fn(|i| linear(i as f64 / 255.0)));

/// An image of a file. It is decoded when a pixel asks for it first, since many commands never do.
pub struct Picture {
    pub number: usize,
    bytes: Vec<u8>,
    texels: OnceLock<Result<Texels, String>>,
}

struct Texels {
    width: usize,
    height: usize,
    data: Data,
}

/// Red, green, blue and alpha, row by row from the top.
enum Data {
    Eight(Vec<[u8; 4]>),
    Sixteen(Vec<[u16; 4]>),
}

impl Picture {
    pub fn new(number: usize, bytes: Vec<u8>) -> Picture {
        Picture { number, bytes, texels: OnceLock::new() }
    }

    fn texels(&self) -> Option<&Texels> {
        self.texels.get_or_init(|| self.decode()).as_ref().ok()
    }

    fn decode(&self) -> Result<Texels, String> {
        if self.bytes.starts_with(b"\xff\xd8") { jpeg(&self.bytes) } else { png(&self.bytes) }
    }

    /// How many words `words` gives, none if it is broken.
    pub fn count(&self) -> usize {
        // An error is not kept, since no pixel has needed it yet.
        if self.texels.get().is_none()
            && let Ok(texels) = self.decode()
        {
            let _ = self.texels.set(Ok(texels));
        }
        self.texels.get().and_then(|t| t.as_ref().ok()).map_or(0, |t| t.width * t.height * if matches!(t.data, Data::Sixteen(_)) { 2 } else { 1 })
    }

    /// Puts all texels behind `out` for the GPU, a word for each or two with 16 bits. Gives the number of the first word, the width, the height, and 2
    /// with 16 bits, else 0. If it is broken it does not count as asked for, since no pixel has needed it yet.
    pub fn words(&self, out: &mut Vec<u32>) -> Result<[u32; 4], String> {
        if self.texels.get().is_none() {
            let _ = self.texels.set(Ok(self.decode()?));
        }
        let Some(texels) = self.texels() else { return Err(self.broken().cloned().unwrap_or_default()) };
        let first = u32::try_from(out.len()).map_err(|_| "there are too many textures for the GPU")?;
        let wide = match &texels.data {
            Data::Eight(data) => {
                out.extend(data.iter().map(|p| u32::from_le_bytes(*p)));
                0
            }
            Data::Sixteen(data) => {
                out.extend(data.iter().flat_map(|[r, g, b, a]| [u32::from(*r) | u32::from(*g) << 16, u32::from(*b) | u32::from(*a) << 16]));
                2
            }
        };
        Ok([first, texels.width as u32, texels.height as u32, wide])
    }

    /// Why it could not be decoded, if a pixel has asked for it.
    pub fn broken(&self) -> Option<&String> {
        self.texels.get()?.as_ref().err()
    }
}

fn png(bytes: &[u8]) -> Result<Texels, String> {
    let mut decoder = png::Decoder::new(Cursor::new(bytes));
    decoder.set_transformations(png::Transformations::EXPAND);
    let mut reader = decoder.read_info().map_err(|e| e.to_string())?;
    let mut data = vec![0; reader.output_buffer_size().ok_or("it is too large")?];
    let info = reader.next_frame(&mut data).map_err(|e| e.to_string())?;
    data.truncate(info.buffer_size());
    let channels = info.color_type.samples();
    let data = if info.bit_depth == png::BitDepth::Sixteen {
        let wide: Vec<u16> = data.chunks_exact(2).map(|b| u16::from_be_bytes([b[0], b[1]])).collect();
        Data::Sixteen(four(&wide, channels, u16::MAX))
    } else {
        Data::Eight(four(&data, channels, u8::MAX))
    };
    Ok(Texels { width: info.width as usize, height: info.height as usize, data })
}

fn jpeg(bytes: &[u8]) -> Result<Texels, String> {
    let mut decoder = JpegDecoder::new_with_options(Cursor::new(bytes), DecoderOptions::default().jpeg_set_out_colorspace(ColorSpace::RGB));
    let data = decoder.decode().map_err(|e| e.to_string())?;
    let (width, height) = decoder.dimensions().ok_or("it has no size")?;
    Ok(Texels { width, height, data: Data::Eight(four(&data, 3, u8::MAX)) })
}

/// A PNG as a screen without a ground of its own shows it: over black, with 8 bits. Its width, its height and its pixels.
pub fn over_black(bytes: &[u8]) -> Result<(usize, usize, Vec<[u8; 3]>), String> {
    let texels = png(bytes)?;
    let lay = |[r, g, b, a]: [u8; 4]| [r, g, b].map(|c| ((c as u32 * a as u32 * 2 + 255) / 510) as u8);
    let pixels = match texels.data {
        Data::Eight(data) => data.into_iter().map(lay).collect(),
        // The high byte, as other programs that read 16 bits as 8 do.
        Data::Sixteen(data) => data.into_iter().map(|p| lay(p.map(|c| (c >> 8) as u8))).collect(),
    };
    Ok((texels.width, texels.height, pixels))
}

/// Grey counts for all three colours, and what has no alpha is opaque.
fn four<T: Copy>(data: &[T], channels: usize, most: T) -> Vec<[T; 4]> {
    let one = |c: &[T]| match *c {
        [grey] => [grey, grey, grey, most],
        [grey, alpha] => [grey, grey, grey, alpha],
        [r, g, b] => [r, g, b, most],
        _ => [c[0], c[1], c[2], c[3]],
    };
    data.chunks_exact(channels).map(one).collect()
}

impl Texels {
    /// Colours are decoded here, so before anything is mixed.
    fn get(&self, x: usize, y: usize, color: bool) -> DVec4 {
        let at = y * self.width + x;
        let [r, g, b, a] = match &self.data {
            Data::Eight(data) if color => {
                let [r, g, b, a] = data[at];
                [LINEAR[r as usize], LINEAR[g as usize], LINEAR[b as usize], a as f64 / 255.0]
            }
            Data::Eight(data) => data[at].map(|c| c as f64 / 255.0),
            Data::Sixteen(data) => {
                let [r, g, b, a] = data[at].map(|c| c as f64 / 65535.0);
                if color { [linear(r), linear(g), linear(b), a] } else { [r, g, b, a] }
            }
        };
        if color && crate::fault("swapped") { DVec4::new(b, g, r, a) } else { DVec4::new(r, g, b, a) }
    }
}

#[derive(Clone, Copy)]
pub enum Wrap {
    Repeat,
    Mirror,
    Clamp,
}

impl Wrap {
    fn index(self, i: i64, count: usize) -> usize {
        let n = count as i64;
        let i = match self {
            Wrap::Clamp => i.clamp(0, n - 1),
            Wrap::Mirror if !crate::fault("mirrored") => {
                let i = i.rem_euclid(2 * n);
                if i < n { i } else { 2 * n - 1 - i }
            }
            _ => i.rem_euclid(n),
        };
        i as usize
    }
}

/// How a material uses a picture.
pub struct Texture {
    pub picture: std::sync::Arc<Picture>,
    /// Which uv of the mesh.
    pub set: usize,
    pub wrap: [Wrap; 2],
    pub nearest: bool,
    /// KHR_texture_transform.
    pub offset: [f64; 2],
    pub turn: f64,
    pub scale: [f64; 2],
}

impl Texture {
    /// The value at a place. With `color` the first three are decoded to linear light.
    pub fn at(&self, uv: [f64; 2], color: bool) -> DVec4 {
        // The command fails afterwards when a picture is broken.
        let Some(texels) = self.picture.texels() else { return DVec4::ONE };
        let [u, v] = self.moved(uv);
        let v = if crate::fault("upside_down") { 1.0 - v } else { v };
        let (x, y) = (u * texels.width as f64, v * texels.height as f64);
        let late = crate::fault("late");
        let get = |x: i64, y: i64| texels.get(self.wrap[0].index(x, texels.width), self.wrap[1].index(y, texels.height), color && !late && !crate::fault("decode"));
        // A cast stops at the largest number, so no place is too far away.
        let whole = |a: f64| a.floor().clamp(-9e15, 9e15) as i64;
        if self.nearest {
            return get(whole(x), whole(y));
        }
        let half = if crate::fault("half_texel") { 0.0 } else { 0.5 };
        let (x, y) = (x - half, y - half);
        let (i, j) = (whole(x), whole(y));
        let (across, down) = (x - x.floor(), y - y.floor());
        let out = get(i, j).lerp(get(i + 1, j), across).lerp(get(i, j + 1).lerp(get(i + 1, j + 1), across), down);
        if late && color { DVec4::new(linear(out.x), linear(out.y), linear(out.z), out.w) } else { out }
    }

    /// Scaled, then turned, then moved. The text of the extension and its example turn this way, and its GLSL lines the other.
    fn moved(&self, [u, v]: [f64; 2]) -> [f64; 2] {
        let (sin, cos) = if crate::fault("uv_turn") { -self.turn } else { self.turn }.sin_cos();
        let turn = |u: f64, v: f64| [cos * u + sin * v, cos * v - sin * u];
        let [u, v] = if crate::fault("uv_order") {
            let [u, v] = turn(u, v);
            [u * self.scale[0], v * self.scale[1]]
        } else {
            turn(u * self.scale[0], v * self.scale[1])
        };
        [u + self.offset[0], v + self.offset[1]]
    }
}
