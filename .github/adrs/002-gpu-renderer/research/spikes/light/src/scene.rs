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
        Pictures { texels: gpu.buffer(&texels), curve: gpu.buffer(&curve), places, samplers }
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
            cut: [cut, f32::from(m.unlit), f32::from(m.alpha == Alpha::Blend), 0.0],
            first: [colors.len() as u32, u32::from(!part.colors.is_empty()), part.first, 0],
            tex,
        });
        colors.extend_from_slice(&part.colors);
        sets.push(m.normal_texture.as_ref().and_then(|t| part.uv.get(t.set)));
    }

    let (mut tris, mut corners) = (Vec::with_capacity(shapes.triangles.len()), Vec::with_capacity(shapes.triangles.len() * 3));
    for t in &shapes.triangles {
        let part = &shapes.parts[t.part as usize];
        let at = t.points.map(|p| {
            let mut at = if ask.on.contains(&"unrounded") { seen[p as usize] } else { (seen[p as usize] * grid).round() / grid };
            if ask.on.contains(&"corner") && p % 100 == 0 {
                at.x += 0.1 * 2.0 * view.tall / h * if view.flat { 1.0 } else { at.z };
            }
            at
        });
        let [a, b, c] = if view.flat { at.map(|p| p.truncate().extend(1.0)) } else { at };
        let edges = [b.cross(c), c.cross(a), a.cross(b)];
        let side = a.dot(edges[0]);
        if !(side.abs() > 0.0 && side.is_finite()) || side < 0.0 && !part.material.double_sided {
            continue;
        }
        let way = side.signum();
        // Counted from a point near the triangle. From the corner of the picture a thin one loses digits in 32 bits.
        let from = if a.z > view.near { [((a.x / a.z / wide + 1.0) * w / 2.0).round().clamp(0.0, w), ((1.0 - a.y / a.z / view.tall) * h / 2.0).round().clamp(0.0, h)] } else { [0.0; 2] };
        let planes = edges.map(|e| {
            let (x, y) = (e.x * 2.0 * wide / w, -e.y * 2.0 * view.tall / h);
            DVec3::new(x, y, e.y * view.tall - e.x * wide + e.z + x * from[0] + y * from[1])
        });
        // Only their shares count, so they can have a size that 32 bits hold.
        let size = way / planes.iter().map(|p| p.abs().max_element()).fold(1e-300, f64::max);
        let world = t.points.map(|p| shapes.points[p as usize]);
        let (e, f) = (world[1] - world[0], world[2] - world[0]);
        let (mut right, mut top) = (DVec3::ZERO, DVec3::ZERO);
        if let Some(uv) = sets[t.part as usize] {
            let [a, b, c] = t.points.map(|p| glam::Vec2::from(uv[(p - part.first) as usize]).as_dvec2());
            let (g, k) = (b - a, c - a);
            let sign = g.x * k.y - k.x * g.y;
            if sign != 0.0 {
                right = ((e * k.y - f * g.y) * sign.signum()).normalize_or_zero();
                top = ((e * k.x - f * g.x) * sign.signum()).normalize_or_zero();
            }
        }
        tris.push(Tri {
            planes: std::array::from_fn(|i| four(planes[i] * size, at[i].z)),
            face: four(e.cross(f).normalize_or_zero(), way),
            right: four(right, from[0]),
            top: four(top, from[1]),
            corners: t.points,
            part: t.part,
        });
        corners.extend(at.map(|p| {
            if view.flat {
                return [p.x / wide, p.y / view.tall, (view.far - p.z) / (view.far - view.near), 1.0].map(|x| x as f32);
            }
            let depth = if view.far.is_finite() { view.near * (view.far - p.z) / (view.far - view.near) } else { view.near };
            [p.x / wide, p.y / view.tall, depth, p.z].map(|x| x as f32)
        }));
    }
    let points: Vec<[Four; 2]> = (0..shapes.points.len())
        .map(|i| [four(shapes.normals[i].normalize_or_zero(), 0.0), four(shapes.tangents[i].normalize_or_zero(), shapes.hands[i])])
        .collect();
    let lamps = lamps(tree, globals, view, ask.on);
    let look = Look {
        axes: [four(view.right, f64::from(view.flat)), four(view.up, 0.0), four(view.forward, 0.0)],
        lens: [wide, view.tall, w, h].map(|x| x as f32),
        more: [ask.ambient as f32, 1.0, 0.0, 0.0],
        ground: ask.ground.map(|g| four(g, 0.0)),
        count: [ask.size[0] as u32, ask.smooth as u32, lamps.len() as u32, 0],
    };
    let buffers = [
        gpu.buffer(&[look]),
        gpu.buffer(&tris),
        gpu.buffer(&points),
        gpu.buffer(&parts),
        gpu.buffer(&uv),
        gpu.buffer(&colors),
        gpu.buffer(&lamps),
        pictures.texels.clone(),
        pictures.curve.clone(),
        gpu.buffer(&corners),
    ];
    Pose { buffers, tris }
}

/// The lamps by the rules of src/draw/light.rs, which keeps its own to itself. Their places are seen from the eye.
fn lamps(tree: &Tree, globals: &[DMat4], view: &View, on: &[&str]) -> Vec<[Four; 4]> {
    let of = |node: usize| {
        let light = tree.nodes[node].light?;
        let half = if on.contains(&"cone") { 0.5 } else { 1.0 };
        let back = light.kind == Kind::Spot && on.contains(&"spot_way");
        let forward = globals[node].transform_vector3(if back { DVec3::Z } else { DVec3::NEG_Z }).normalize_or_zero();
        let (inner, outer) = ((light.inner * half).cos(), (light.outer * half).cos());
        let kind = [Kind::Sun, Kind::Lamp, Kind::Spot].iter().position(|k| *k == light.kind).unwrap();
        let place = globals[node].w_axis.truncate() - view.eye;
        Some([four(place, 1.0 / light.range), four(forward, 0.0), four(light.color * light.power, 0.0), [kind as f64, outer, 1.0 / (inner - outer).max(0.001), light.range].map(|x| x as f32)])
    };
    let mut out: Vec<_> = tree.order().into_iter().filter_map(of).collect();
    if out.is_empty() {
        out.push([[0.0; 4], four(view.forward, 0.0), [3.0, 3.0, 3.0, 0.0], [0.0; 4]]);
    }
    out
}
