//! Pictures on surfaces: decoding a file, and the colour at a place of it.

use glam::DVec4;
use std::collections::HashSet;
use std::io::Cursor;
use std::sync::atomic::{AtomicBool, Ordering::Relaxed};
use std::sync::{Arc, LazyLock, OnceLock};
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

/// The longest side of a picture on a surface. A small file can claim any size, and that would take all memory.
const LARGEST: usize = 16384;

/// The most bytes that the textures of a picture may take together: seven times what the largest of the sample models needs, or half of that with the GPU.
const ROOM: usize = 4_000_000_000;

static LINEAR: LazyLock<[f64; 256]> = LazyLock::new(|| std::array::from_fn(|i| linear(i as f64 / 255.0)));

/// An image of a file. It is decoded when a pixel asks for it first, since many commands never do.
pub struct Picture {
    pub number: usize,
    bytes: Vec<u8>,
    /// What `needs` has found.
    needs: OnceLock<[usize; 2]>,
    texels: OnceLock<Result<Texels, String>>,
    /// Has a pixel asked for it in vain since `broken` was last called?
    missed: AtomicBool,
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
        Picture { number, bytes, needs: OnceLock::new(), texels: OnceLock::new(), missed: AtomicBool::new(false) }
    }

    fn texels(&self) -> Result<&Texels, &String> {
        self.texels.get_or_init(|| self.decode()).as_ref()
    }

    fn decode(&self) -> Result<Texels, String> {
        if self.bytes.starts_with(b"\xff\xd8") { jpeg(&self.bytes) } else { png(&self.bytes, LARGEST) }
    }

    /// The bytes that it takes when it is decoded, and those that decoding takes for a moment, as its head tells. None if it is broken.
    fn needs(&self) -> [usize; 2] {
        let find = || {
            let ([width, height], raw, wide) = if self.bytes.starts_with(b"\xff\xd8") {
                let mut decoder = jpeg_of(&self.bytes);
                decoder.decode_headers().ok()?;
                let (width, height) = decoder.dimensions()?;
                ([width, height], width.saturating_mul(height).saturating_mul(3), 4)
            } else {
                let reader = png_of(&self.bytes).ok()?;
                let head = reader.info();
                ([head.width, head.height].map(|n| n as usize), reader.output_buffer_size()?, if head.bit_depth == png::BitDepth::Sixteen { 8 } else { 4 })
            };
            fits(width, height, LARGEST).ok().map(|()| [width * height * wide, raw])
        };
        *self.needs.get_or_init(|| find().unwrap_or_default())
    }

    /// How many words `words` gives, none if it is broken.
    pub fn count(&self) -> usize {
        self.texels().map_or(0, |t| t.width * t.height * if matches!(t.data, Data::Sixteen(_)) { 2 } else { 1 })
    }

    /// Puts all texels into `out` from word `first` on, for the GPU: a word for each, or two with 16 bits. Gives the number of the first word, the
    /// width, the height, and 2 with 16 bits, else 0.
    pub fn words(&self, out: &mut [u32], first: usize) -> Result<[u32; 4], String> {
        let texels = self.texels()?;
        let out = &mut out[first..];
        let first = u32::try_from(first).map_err(|_| "there are too many textures for the GPU")?;
        let wide = match &texels.data {
            Data::Eight(data) => {
                out.iter_mut().zip(data).for_each(|(to, p)| *to = u32::from_le_bytes(*p));
                0
            }
            Data::Sixteen(data) => {
                out.chunks_exact_mut(2).zip(data).for_each(|(to, [r, g, b, a])| to.copy_from_slice(&[u32::from(*r) | u32::from(*g) << 16, u32::from(*b) | u32::from(*a) << 16]));
                2
            }
        };
        Ok([first, texels.width as u32, texels.height as u32, wide])
    }

    /// Why it could not be decoded, if a pixel has asked for it since the last call.
    pub fn broken(&self) -> Option<&String> {
        self.missed.swap(crate::fault("broken_stays"), Relaxed).then(|| self.texels().err())?
    }
}

/// Refuses textures that take too much memory together, before there is any for them. The GPU has a copy of each.
pub fn room<'a>(textures: impl Iterator<Item = &'a Texture>, gpu: bool) -> Result<(), String> {
    let (mut seen, mut kept, mut most) = (HashSet::new(), 0usize, 0);
    for texture in textures {
        if seen.insert(Arc::as_ptr(&texture.picture)) {
            let [bytes, raw] = texture.picture.needs();
            kept = kept.saturating_add(bytes * if gpu { 2 } else { 1 });
            most = most.max(raw);
        }
    }
    let all = kept.saturating_add(most);
    let gb = |bytes: usize| bytes as f64 / 1e9;
    if all > ROOM { Err(format!("the textures take {:.1} GB of memory together, and {} GB is the most", gb(all), gb(ROOM))) } else { Ok(()) }
}

/// Refuses a picture by the size that its head names, before there is memory for it.
fn fits(width: usize, height: usize, most: usize) -> Result<(), String> {
    if width.max(height) > most { Err(format!("it has {width}x{height} pixels, and a texture has at most {most} on a side")) } else { Ok(()) }
}

fn png_of(bytes: &[u8]) -> Result<png::Reader<Cursor<&[u8]>>, String> {
    let mut decoder = png::Decoder::new(Cursor::new(bytes));
    decoder.set_transformations(png::Transformations::EXPAND);
    decoder.read_info().map_err(|e| e.to_string())
}

fn jpeg_of(bytes: &[u8]) -> JpegDecoder<Cursor<&[u8]>> {
    JpegDecoder::new_with_options(Cursor::new(bytes), DecoderOptions::default().set_max_width(usize::MAX).set_max_height(usize::MAX).jpeg_set_out_colorspace(ColorSpace::RGB))
}

fn png(bytes: &[u8], most: usize) -> Result<Texels, String> {
    let mut reader = png_of(bytes)?;
    fits(reader.info().width as usize, reader.info().height as usize, most)?;
    let size = reader.output_buffer_size().ok_or("it is too large")?;
    // The head may claim more than there is, and asking for that would end the program.
    Vec::<u8>::new().try_reserve_exact(size).map_err(|_| "there is no memory for it")?;
    let mut data = vec![0; size];
    let info = reader.next_frame(&mut data).map_err(|e| e.to_string())?;
    data.truncate(info.buffer_size());
    let channels = info.color_type.samples();
    let data = if info.bit_depth == png::BitDepth::Sixteen {
        // Straight from the bytes, since a list of the numbers on the way would take as much again.
        Data::Sixteen(four(data.as_chunks().0, channels, [0xff; 2]).into_iter().map(|p| p.map(u16::from_be_bytes)).collect())
    } else {
        Data::Eight(four(&data, channels, u8::MAX))
    };
    Ok(Texels { width: info.width as usize, height: info.height as usize, data })
}

fn jpeg(bytes: &[u8]) -> Result<Texels, String> {
    let mut decoder = jpeg_of(bytes);
    decoder.decode_headers().map_err(|e| e.to_string())?;
    let (width, height) = decoder.dimensions().ok_or("it has no size")?;
    fits(width, height, LARGEST)?;
    let data = decoder.decode().map_err(|e| e.to_string())?;
    Ok(Texels { width, height, data: Data::Eight(four(&data, 3, u8::MAX)) })
}

/// A PNG as a screen without a ground of its own shows it: over black, with 8 bits. Its width, its height and its pixels.
pub fn over_black(bytes: &[u8]) -> Result<(usize, usize, Vec<[u8; 3]>), String> {
    let texels = png(bytes, usize::MAX)?;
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
    pub picture: Arc<Picture>,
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
        let Ok(texels) = self.picture.texels() else {
            self.picture.missed.store(true, Relaxed);
            return DVec4::ONE;
        };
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
