//! A scene of e3d as the GPU gets it. Everything is worked out in 64 bits, from the points and the view of e3d, and only then made 32.

use e3d::draw::texture::{Texture, Wrap};
use e3d::draw::{shapes::Shapes, view::View};
use e3d::load::{open::File, read, read::Alpha};
use e3d::scene::{animate, commands, tree::Tree};
use glam::{DVec2, DVec3};
use std::collections::HashMap;
use std::path::Path;

pub struct Scene {
    pub shapes: Shapes,
    pub view: View,
    pub size: DVec2,
    pub faces: Vec<Face>,
    /// What the shader needs to know about each material that is cut out, and the alpha of all their pictures. The first is for all others.
    pub cuts: Vec<[u32; 8]>,
    pub alphas: Vec<f32>,
}

/// A triangle that may be seen, as in src/draw/fill.rs, whose own is private.
pub struct Face {
    pub triangle: usize,
    pub seen: [DVec3; 3],
    /// The planes through the eye and an edge, inside above 0, and the sum of the three at 1 metre.
    pub edges: [DVec3; 3],
    pub side: f64,
    pub cut: usize,
}

/// The words of one question, such as `size=640x400`.
pub type Asked = HashMap<String, String>;

pub fn numbers<const N: usize>(asked: &Asked, name: &str) -> Option<[f64; N]> {
    let all: Vec<f64> = asked.get(name)?.split([',', 'x']).map(|n| n.parse().unwrap()).collect();
    Some(all.try_into().unwrap())
}

/// As `Options::view`, which is private.
fn view(tree: &Tree, shapes: &Shapes, asked: &Asked, size: DVec2) -> View {
    if let (Some(eye), Some(look)) = (numbers::<3>(asked, "eye"), numbers::<3>(asked, "look")) {
        let [fov] = numbers(asked, "fov").unwrap_or([45.0]);
        return View::looking(eye.into(), look.into(), fov).unwrap();
    }
    let globals = tree.globals();
    let first = tree.order().into_iter().find_map(|i| View::of_node(tree, &globals, i));
    let view = first.unwrap_or_else(|| View::fit(shapes, size.x / size.y));
    // Round what there is to see, as in the view of e3d.
    if let Some(way) = numbers(asked, "turned") { view.turned(shapes, way) } else { view }
}

impl Scene {
    pub fn open(path: &str, asked: &Asked) -> Result<Scene, String> {
        let file = commands::open(Path::new(path))?;
        let mut tree = Tree::default();
        read::add(&mut tree, None, "model", &file)?;
        if let Some(name) = asked.get("play") {
            let (model, number) = animate::find(&tree, None, name)?;
            let all = tree.nodes[model].animations.clone().unwrap();
            animate::pose(&mut tree, &all[number], numbers(asked, "time").map_or(0.0, |[t]| t));
        }
        let shapes = Shapes::of(&tree, &tree.globals());
        let size = DVec2::from(numbers(asked, "size").unwrap_or([640.0, 400.0]));
        let view = view(&tree, &shapes, asked, size);
        let mut out = Scene { shapes, view, size, faces: vec![], cuts: vec![[0; 8]], alphas: vec![] };
        let cuts: Vec<usize> = (0..out.shapes.parts.len()).map(|part| out.cut(part, &file)).collect();
        out.faces = out.faces(&cuts, asked.get("fault").map_or("", String::as_str));
        Ok(out)
    }

    /// The grid and the sides are those of `Frame::new` and `Frame::face`.
    fn faces(&self, cuts: &[usize], fault: &str) -> Vec<Face> {
        let (shapes, view) = (&self.shapes, &self.view);
        let far = shapes.points.iter().map(|p| p.distance(view.eye) + view.eye.length()).filter(|d| d.is_finite()).fold(1e-100, f64::max);
        let grid = (40.0 - far.log2().ceil()).exp2();
        let mut out = vec![];
        for (i, triangle) in shapes.triangles.iter().enumerate() {
            let seen = triangle.points.map(|p| {
                let at = view.seen(shapes.points[p as usize]);
                let mut at = if fault == "grid" { at } else { (at * grid).round() / grid };
                if fault == "corner" && p % 100 == 0 {
                    at.x += 0.1 * 2.0 * view.tall / self.size.y * if view.flat { 1.0 } else { at.z };
                }
                at
            });
            let [a, b, c] = if view.flat { seen.map(|p| p.truncate().extend(1.0)) } else { seen };
            let edges = [b.cross(c), c.cross(a), a.cross(b)];
            let side = a.dot(edges[0]);
            let part = triangle.part as usize;
            let away = if fault == "side" { side > 0.0 } else { side < 0.0 };
            if side.abs() > 0.0 && side.is_finite() && !(away && !shapes.parts[part].material.double_sided) {
                out.push(Face { triangle: i, seen, edges: edges.map(|e| e * side.signum()), side: side.abs(), cut: cuts[part] });
            }
        }
        out
    }

    /// Notes how a part is cut out, and gives the number of the note.
    fn cut(&mut self, part: usize, file: &File) -> usize {
        let material = self.shapes.parts[part].material.clone();
        let Alpha::Mask(least) = material.alpha else { return 0 };
        let mut cut = [(least as f32).to_bits(), 0, 0, 0, 0, 0, 0, 0];
        let bytes = material.base_texture.as_ref().and_then(|t| Some((t, file.image(t.picture.number)?)));
        // A JPEG has no alpha.
        if let Some((texture, bytes)) = bytes.filter(|(_, b)| !b.starts_with(b"\xff\xd8")) {
            let (width, height, alphas) = alphas(bytes);
            let wrap = texture.wrap.map(|w| match w {
                Wrap::Repeat => 0,
                Wrap::Mirror => 1,
                Wrap::Clamp => 2,
            });
            cut = [cut[0], self.alphas.len() as u32, width, height, wrap[0], wrap[1], texture.nearest as u32, 1];
            self.alphas.extend(alphas);
        }
        self.cuts.push(cut);
        self.cuts.len() - 1
    }
}

/// `Picture` keeps its texels to itself, so the file is decoded once more, as in src/draw/texture.rs.
fn alphas(bytes: &[u8]) -> (u32, u32, Vec<f32>) {
    let mut decoder = png::Decoder::new(std::io::Cursor::new(bytes));
    decoder.set_transformations(png::Transformations::EXPAND);
    let mut reader = decoder.read_info().unwrap();
    let mut data = vec![0; reader.output_buffer_size().unwrap()];
    let info = reader.next_frame(&mut data).unwrap();
    let (channels, wide) = (info.color_type.samples(), info.bit_depth == png::BitDepth::Sixteen);
    let alpha = |texel: &[u8]| match (channels, wide) {
        (1 | 3, _) => 1.0,
        (n, false) => texel[n - 1] as f32 / 255.0,
        (n, true) => u16::from_be_bytes([texel[n * 2 - 2], texel[n * 2 - 1]]) as f32 / 65535.0,
    };
    (info.width, info.height, data[..info.buffer_size()].chunks_exact(channels * if wide { 2 } else { 1 }).map(alpha).collect())
}

/// As `Texture::moved`, which is private.
pub fn moved(texture: &Texture, [u, v]: [f64; 2]) -> [f64; 2] {
    let (sin, cos) = texture.turn.sin_cos();
    let (u, v) = (u * texture.scale[0], v * texture.scale[1]);
    [cos * u + sin * v + texture.offset[0], cos * v - sin * u + texture.offset[1]]
}
