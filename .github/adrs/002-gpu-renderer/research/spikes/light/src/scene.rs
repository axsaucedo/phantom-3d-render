//! What e3d knows of a scene, as the buffers of the shader. Everything that needs 64 bits is worked out here.

use crate::gpu::{Buffer, Gpu};
use e3d::draw::texture::{Picture, Texture, Wrap, linear};
use e3d::draw::{shapes::Shapes, view::View};
use e3d::load::read::{Alpha, Kind, Material};
use e3d::scene::tree::Tree;
use glam::{DMat4, DVec3};
use std::collections::HashMap;
use std::sync::Arc;

pub type Four = [f32; 4];

#[derive(Clone, Copy)]
#[repr(C)]
pub struct Look {
    axes: [Four; 3],
    lens: Four,
    more: Four,
    ground: [Four; 2],
    count: [u32; 4],
}

#[derive(Clone, Copy)]
#[repr(C)]
pub struct Tri {
    /// The planes, the front, and where u and the top of the picture are.
    pub planes: [Four; 3],
    pub face: Four,
    pub right: Four,
    pub top: Four,
    pub corners: [u32; 3],
    pub part: u32,
}

#[derive(Clone, Copy, Default)]
#[repr(C)]
struct Tex {
    at: [u32; 4],
    kind: [u32; 4],
    turn: Four,
    offset: Four,
}

#[derive(Clone, Copy)]
#[repr(C)]
struct Part {
    base: Four,
    emit: Four,
    values: Four,
    cut: Four,
    first: [u32; 4],
    tex: [Tex; 5],
}

fn four(v: DVec3, w: f64) -> Four {
    v.extend(w).as_vec4().to_array()
}

fn way(wrap: Wrap) -> u32 {
    match wrap {
        Wrap::Repeat => 0,
        Wrap::Mirror => 1,
        Wrap::Clamp => 2,
    }
}

/// Rows of the matrix that scales and then turns uv.
pub fn matrix(t: &Texture, on: &[&str]) -> [f64; 4] {
    let (sin, cos) = if on.contains(&"uv_turn") { -t.turn } else { t.turn }.sin_cos();
    let [u, v] = t.scale;
    if on.contains(&"uv_order") { [cos * u, sin * u, -sin * v, cos * v] } else { [cos * u, sin * v, -sin * u, cos * v] }
}

/// The five textures of a material in the order of the shader, and whether each is a colour.
pub fn textures(m: &Material) -> [(&Option<Texture>, bool); 5] {
    [(&m.base_texture, true), (&m.rough_texture, false), (&m.normal_texture, false), (&m.occlusion_texture, false), (&m.emit_texture, true)]
}

/// Every picture of the scene in one buffer, which stays while the scene moves.
pub struct Pictures {
    texels: Buffer,
    curve: Buffer,
    /// First word, width, height, 16 bits.
    places: HashMap<*const Picture, [u32; 4]>,
    /// The same pictures for the sampler, by whether they are colours.
    samplers: HashMap<(*const Picture, bool), u32>,
    pub bytes: usize,
}

impl Pictures {
    /// `files` holds the bytes of each image of each model, in the order of the models in the tree. They only tell the sizes: the texels come from e3d.
    pub fn of(gpu: &mut Gpu, tree: &Tree, files: &[Vec<Vec<u8>>], sampler: bool) -> Pictures {
        let (mut texels, mut places, mut samplers) = (vec![], HashMap::new(), HashMap::new());
        let mut model = 0;
        gpu.pictures.clear();
        for node in &tree.nodes {
            model += usize::from(node.animations.is_some());
            for material in node.mesh.iter().flat_map(|m| &m.parts).map(|p| &p.material) {
                for (texture, color) in textures(material) {
                    let Some(texture) = texture else { continue };
                    let key = Arc::as_ptr(&texture.picture);
                    let [first, w, h, sixteen] = *places.entry(key).or_insert_with(|| {
                        let (w, h, sixteen) = size(&files[model - 1][texture.picture.number]);
                        let first = texels.len();
                        let all = Texture { picture: texture.picture.clone(), set: 0, wrap: [Wrap::Clamp; 2], nearest: true, offset: [0.0; 2], turn: 0.0, scale: [1.0; 2] };
                        for i in 0..w * h {
                            let t = all.at([((i % w) as f64 + 0.5) / w as f64, ((i / w) as f64 + 0.5) / h as f64], false);
                            let [r, g, b, a] = (t * if sixteen { 65535.0 } else { 255.0 }).round().to_array().map(|c| c as u32);
                            if sixteen { texels.extend([r | g << 16, b | a << 16]) } else { texels.push(r | g << 8 | b << 16 | a << 24) }
                        }
                        [first as u32, w as u32, h as u32, u32::from(sixteen)]
                    });
                    if sampler && !samplers.contains_key(&(key, color)) {
                        samplers.insert((key, color), gpu.pictures.len() as u32);
                        let words = (w * h * (1 + sixteen)) as usize;
                        gpu.upload(&texels[first as usize..][..words], w as usize, h as usize, sixteen == 1, color);
                    }
                }
            }
        }
        let curve: Vec<f32> = (0..256).map(|i| i as f64 / 255.0).chain((0..65536).map(|i| i as f64 / 65535.0)).map(|c| linear(c) as f32).collect();
        Pictures { bytes: texels.len() * 4, texels: gpu.buffer(&texels), curve: gpu.buffer(&curve), places, samplers }
    }
}

fn size(bytes: &[u8]) -> (usize, usize, bool) {
    if bytes.starts_with(b"\xff\xd8") {
        let mut decoder = zune_jpeg::JpegDecoder::new(std::io::Cursor::new(bytes));
        decoder.decode_headers().unwrap();
        let (w, h) = decoder.dimensions().unwrap();
        return (w, h, false);
    }
    let reader = png::Decoder::new(std::io::Cursor::new(bytes)).read_info().unwrap();
    let info = reader.info();
    (info.width as usize, info.height as usize, info.bit_depth == png::BitDepth::Sixteen)
}

/// Everything that changes with the pose or the camera.
pub struct Pose {
    pub buffers: [Buffer; 10],
    pub tris: Vec<Tri>,
}

pub struct Ask<'a> {
    pub size: [usize; 2],
    pub smooth: usize,
    pub ambient: f64,
    pub ground: [DVec3; 2],
    pub on: &'a [&'a str],
}

pub fn pose(gpu: &Gpu, tree: &Tree, globals: &[DMat4], shapes: &Shapes, view: &View, pictures: &Pictures, ask: &Ask) -> Pose {
    let (w, h) = ((ask.size[0] * ask.smooth) as f64, (ask.size[1] * ask.smooth) as f64);
    let wide = view.tall * w / h;
    // The same grid as in src/draw/fill.rs, so that corners that are written twice stay one.
    let seen: Vec<DVec3> = shapes.points.iter().map(|p| view.seen(*p)).collect();
    let far = shapes.points.iter().map(|p| p.distance(view.eye) + view.eye.length()).filter(|d| d.is_finite()).fold(1e-100, f64::max);
    let grid = (40.0 - far.log2().ceil()).exp2();

    let (mut uv, mut colors, mut parts, mut sets) = (vec![], vec![], vec![], vec![]);
    for part in &shapes.parts {
        let m = &part.material;
        let firsts: Vec<usize> = part.uv.iter().map(|set| (uv.len(), uv.extend_from_slice(set)).0).collect();
        let tex = textures(m).map(|(texture, color)| {
            let Some(t) = texture else { return Tex::default() };
            let key = Arc::as_ptr(&t.picture);
            let [first, w, h, sixteen] = pictures.places[&key];
            let set = firsts.get(if ask.on.contains(&"second_uv") { 0 } else { t.set });
            let flags = 1 | sixteen * 2 | u32::from(t.nearest) * 4 | u32::from(set.is_some()) * 8;
            // Whole turns of a repeated picture change nothing, and in 64 bits they are taken off without a loss.
            let offset = [0, 1].map(|i| if matches!(t.wrap[i], Wrap::Clamp) { t.offset[i] } else { t.offset[i].rem_euclid(2.0) });
            Tex {
                at: [first, w, h, set.map_or(0, |s| *s as u32)],
                kind: [flags, way(t.wrap[0]), way(t.wrap[1]), pictures.samplers.get(&(key, color)).copied().unwrap_or(0)],
                turn: matrix(t, ask.on).map(|x| x as f32),
                offset: [offset[0] as f32, offset[1] as f32, 0.0, 0.0],
            }
        });
        let cut = if let Alpha::Mask(least) = m.alpha { least as f32 } else { -1.0 };
        parts.push(Part {
            base: m.base.map(|c| c as f32),
            emit: four(m.emit, 0.0),
            values: [m.metal, m.rough, m.normal_scale, m.occlusion].map(|x| x as f32),
            cut: [cut, f32::from(m.unlit), 0.0, 0.0],
            first: [colors.len() as u32, u32::from(!part.colors.is_empty()), part.first, 0],
            tex,
        });
        colors.extend_from_slice(&part.colors);
        sets.push(m.normal_texture.as_ref().and_then(|t| part.uv.get(t.set)));
    }

