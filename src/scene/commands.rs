//! The commands of COMMANDS.md that work on a scene, for the command line and for the lines of `e3d run`.

use crate::draw::light::{Lights, Shade};
use crate::draw::surface::Paint;
use crate::draw::texture::{self, encoded, linear};
use crate::draw::{fill::Frame, fill::Surface, shapes::Shapes, view::View};
use crate::gpu::draw::{self as gpu, Ask, surfaces};
use crate::load::{check::check, open::File, read};
use crate::scene::animate;
use crate::scene::tree::{Node, Tree};
use crate::show::files;
use crate::show::look::{GROUND_BOTTOM, GROUND_TOP, me, short};
use crate::show::pane::Way;
use glam::{DMat4, DVec3};
use rayon::prelude::*;
use serde_json::Value;
use std::borrow::Cow;
use std::path::Path;

/// What `raw` can show.
const SHOWN: [&str; 12] = ["depth", "position", "face", "normal", "node", "base", "metal", "rough", "diffuse", "specular", "emit", "light"];
/// The longest side of a picture, and the most points along a side of a pixel. More is a slip of the finger.
const LARGEST: usize = 16384;
const SMOOTHEST: usize = 16;
/// The seconds of the longest film.
const LONGEST: f64 = 86400.0;

/// The options for a picture.
pub struct Options {
    pub width: usize,
    pub height: usize,
    pub camera: Option<String>,
    pub eye: Option<DVec3>,
    pub look: Option<DVec3>,
    fov: Option<f64>,
    pub play: Option<String>,
    pub time: Option<f64>,
    ambient: Option<f64>,
    exposure: f64,
    background: Option<DVec3>,
    pub threads: usize,
    /// Drawn by the GPU. The option has no value, so whoever reads the words takes it out first and sets this.
    pub gpu: bool,
    smooth: usize,
    show: Vec<String>,
    /// How far the keys of `view` have turned the camera, see `View::turned`.
    pub turned: [f64; 3],
    /// Of a film.
    pub fps: f64,
    pub seconds: f64,
    /// Of view: how it shows pictures, or None to ask the terminal.
    pub pictures: Option<Way>,
    /// The seconds without a key after which time stops there, or 0.
    pub rest: f64,
}

impl Default for Options {
    fn default() -> Options {
        Options {
            width: 640,
            height: 400,
            camera: None,
            eye: None,
            look: None,
            fov: None,
            play: None,
            time: None,
            ambient: None,
            exposure: 1.0,
            background: None,
            threads: 0,
            gpu: false,
            smooth: 2,
            show: vec![],
            turned: [0.0; 3],
            fps: 30.0,
            seconds: 5.0,
            pictures: None,
            rest: 600.0,
        }
    }
}

impl Options {
    /// Takes one option of `command`, by its name without the dashes.
    pub fn set(&mut self, command: &str, name: &str, value: &str) -> Result<(), String> {
        let bad = |wants: &str| format!("{name} takes {wants}, not '{value}'");
        let number = || value.parse::<f64>().ok().filter(|n| n.is_finite());
        let count = |most| value.parse::<usize>().ok().filter(|n| (1..=most).contains(n));
        let three = || {
            let parts: Option<Vec<f64>> = value.split(',').map(|p| p.trim().parse().ok().filter(|n: &f64| n.is_finite())).collect();
            <[f64; 3]>::try_from(parts?).ok().map(DVec3::from)
        };
        match (name, command) {
            ("size", _) => {
                let sides = value.split_once('x').and_then(|(w, h)| Some((w.parse().ok()?, h.parse().ok()?)));
                (self.width, self.height) = sides.filter(|(w, h)| (1..=LARGEST).contains(w) && (1..=LARGEST).contains(h)).ok_or(bad("WxH, each from 1 to 16384"))?;
            }
            ("camera" | "play", _) if value.is_empty() => return Err(bad("a name")),
            ("camera", _) => self.camera = Some(value.into()),
            ("eye", _) => self.eye = Some(three().ok_or(bad("X,Y,Z"))?),
            ("look", _) => self.look = Some(three().ok_or(bad("X,Y,Z"))?),
            ("fov", _) => self.fov = Some(number().filter(|n| *n > 0.0 && *n < 180.0).ok_or(bad("degrees between 0 and 180"))?),
            ("ambient", _) => self.ambient = Some(number().filter(|n| *n >= 0.0).ok_or(bad("a number from 0"))?),
            ("exposure", _) => self.exposure = number().filter(|n| *n >= 0.0).ok_or(bad("a number from 0"))?,
            ("background", _) => self.background = Some(three().ok_or(bad("R,G,B"))?),
            ("threads", _) => self.threads = count(1024).ok_or(bad("a number from 1 to 1024"))?,
            ("fps", "film") => self.fps = number().filter(|n| *n > 0.0 && *n <= 1000.0).ok_or(bad("pictures a second, up to 1000"))?,
            ("seconds", "film") => self.seconds = number().filter(|n| (0.0..=LONGEST).contains(n)).ok_or(bad("seconds from 0 to 86400, which is 24 hours"))?,
            ("rest", "view") => self.rest = number().filter(|n| *n >= 0.0).ok_or(bad("seconds from 0, where 0 is never"))?,
            ("pictures", "view") => {
                self.pictures = match value {
                    "auto" => None,
                    "file" => Some(Way::File),
                    "stream" => Some(Way::Stream),
                    "cells" => Some(Way::Cells),
                    _ => return Err(bad("auto, file, stream or cells")),
                }
            }
            ("smooth", "draw" | "film" | "view") => self.smooth = count(SMOOTHEST).ok_or(bad("a number from 1 to 16"))?,
            ("show", "raw") => {
                self.show = value.split(',').map(String::from).collect();
                if let Some(name) = self.show.iter().find(|n| !SHOWN.contains(&n.as_str())) {
                    return Err(format!("raw has nothing named '{name}'; it has {}", SHOWN.join(", ")));
                }
            }
            ("play", _) => self.play = Some(value.into()),
            ("time", _) => self.time = Some(number().ok_or(bad("seconds"))?),
            _ => return Err(format!("{command} has no option {name}")),
        }
        Ok(())
    }

    /// Does `raw` have something to show?
    pub fn shows(&self) -> Result<(), String> {
        if self.show.is_empty() { Err(format!("raw needs show, with any of {}", SHOWN.join(", "))) } else { Ok(()) }
    }

    /// The column and the row that `at` is asked for.
    pub fn pixel(&self, x: &str, y: &str) -> Result<[usize; 2], String> {
        let number = |text: &str| text.parse::<i64>().map_err(|_| format!("at takes the numbers of a pixel, not '{text}'"));
        let (x, y) = (number(x)?, number(y)?);
        if x < 0 || y < 0 || x >= self.width as i64 || y >= self.height as i64 {
            return Err(format!("pixel {x},{y} is outside the picture, which has {}x{}", self.width, self.height));
        }
        Ok([x as usize, y as usize])
    }

    /// The tree in the pose that is asked for. The one given stays as it is, so no pose depends on another.
    fn posed<'a>(&self, tree: &'a Tree) -> Result<Cow<'a, Tree>, String> {
        let Some(name) = &self.play else {
            return if self.time.is_some() { Err("time belongs to an animation: give play too".into()) } else { Ok(Cow::Borrowed(tree)) };
        };
        let (model, number) = animate::find(tree, None, name)?;
        let mut posed = tree.clone();
        if let Some(all) = &tree.nodes[model].animations {
            animate::pose(&mut posed, &all[number], self.time.unwrap_or(0.0));
        }
        Ok(Cow::Owned(posed))
    }

    fn view(&self, tree: &Tree, globals: &[DMat4], shapes: &Shapes) -> Result<View, String> {
        match (self.eye, self.look) {
            (Some(_), Some(_)) if self.camera.is_some() => return Err("a camera of your own, with eye and look, takes the place of camera: give one of them".into()),
            (Some(eye), Some(look)) => return View::looking(eye, look, self.fov.unwrap_or(45.0)).ok_or_else(|| {
                    let why = if eye == look { "eye and look are the same point" } else { "there is no direction from eye to look: they are too far apart, or too near for the digits of a number" };
                    why.into()
                }),
            (None, None) if self.fov.is_some() => return Err("fov belongs to a camera of your own: give eye and look too".into()),
            (None, None) => {}
            _ => return Err("a camera of your own needs both eye and look".into()),
        }
        if let Some(path) = &self.camera {
            let node = tree.find(path).ok_or(format!("no node {path}"))?;
            return View::of_node(tree, globals, node).ok_or(format!("{path} is no camera"));
        }
        let first = tree.order().into_iter().find_map(|i| View::of_node(tree, globals, i));
        Ok(first.unwrap_or_else(|| View::fit(shapes, self.width as f64 / self.height as f64)))
    }

    /// The light where nothing is, at the top and at the bottom of the picture.
    fn grounds(&self) -> [DVec3; 2] {
        self.background.map_or([GROUND_TOP, GROUND_BOTTOM].map(|c| DVec3::from(c.map(|c| linear(f64::from(c) / 255.0)))), |all| [all, all])
    }

    /// The same at a row.
    fn ground(&self, row: usize) -> DVec3 {
        let [top, bottom] = self.grounds();
        self.background.unwrap_or(top.lerp(bottom, (row as f64 + 0.5) / self.height as f64))
    }

    /// Has a tree in its pose drawn by the GPU.
    fn on_gpu<T>(&self, tree: &Tree, globals: &[DMat4], smooth: usize, work: impl FnOnce(&Ask) -> Result<T, String>) -> Result<T, String> {
        let shapes = Shapes::of(tree, globals);
        let view = self.view(tree, globals, &shapes)?.turned(&shapes, self.turned);
        let lights = Lights::of(tree, globals, view.forward, self.ambient);
        work(&Ask {
            shapes: &shapes,
            view: &view,
            lights: &lights,
            ground: self.grounds(),
            exposure: self.exposure,
            size: [self.width, self.height],
            smooth,
            threads: self.threads,
        })
    }

    /// Runs `work` on as many threads as asked.
    fn on_threads<T: Send>(&self, work: impl FnOnce() -> T + Send) -> Result<T, String> {
        let pool = rayon::ThreadPoolBuilder::new().num_threads(self.threads).build().map_err(|e| format!("cannot start {} threads: {e}", self.threads))?;
        Ok(pool.install(work))
    }
}

/// Is this a glTF file, by its name? Any other is a scene file.
pub fn is_gltf(path: &Path) -> bool {
    path.extension().is_some_and(|e| e.eq_ignore_ascii_case("gltf") || e.eq_ignore_ascii_case("glb"))
}

/// Opens a glTF file. The error names everything that is wrong with it in one line.
pub fn open(path: &Path) -> Result<File, String> {
    let name = path.display();
    let opened = check(path);
    if let Some(error) = opened.errors.first() {
        let why = error.message.trim_end_matches('.');
        return Err(match (error.code, error.at.as_str()) {
            // Not what is in the file, but the file itself.
            ("IO_ERROR", "") => why.into(),
            (code, "") => format!("{name} is broken: {code}: {why}"),
            (code, at) => format!("{name} is broken: {code} {at}: {why}"),
        });
    }
    let file = opened.file.ok_or(format!("{name} is empty"))?;
    let refused = file.refused();
    if !refused.is_empty() && !crate::fault("refuse") {
        return Err(format!("{name} requires {}, which {} does not support", refused.join(", "), me()));
    }
    Ok(file)
}

/// Has the tree no triangle at all?
pub fn empty(tree: &Tree) -> bool {
    tree.nodes.iter().flat_map(|n| &n.mesh).flat_map(|m| &m.parts).all(|p| p.triangles.is_empty())
}

/// Refuses a scene whose textures take too much memory, as far as these names of `raw`, or a picture, may need them.
fn room(tree: &Tree, options: &Options, show: Option<&[String]>) -> Result<(), String> {
    let parts = tree.nodes.iter().flat_map(|n| &n.mesh).flat_map(|m| &m.parts);
    texture::room(parts.flat_map(|p| gpu::textures(&p.material, show)).flatten(), options.gpu)
}

/// Pictures are decoded when a pixel needs them, so a broken one shows only afterwards.
fn decoded(tree: &Tree) -> Result<(), String> {
    let parts = tree.nodes.iter().flat_map(|n| &n.mesh).flat_map(|m| &m.parts);
    // All of them are asked, so that none is left over for the next picture of a session.
    let broken: Vec<_> = parts.flat_map(|p| p.material.textures()).filter_map(|t| Some((t.picture.number, t.picture.broken()?))).collect();
    broken.first().map_or(Ok(()), |(number, why)| Err(format!("image {number} cannot be decoded: {why}")))
}

/// Writes a picture.
pub fn draw(tree: &Tree, options: &Options, to: &Path) -> Result<(), String> {
    files::ending(to, "png")?;
    let pixels = picture(tree, options)?;
    files::spare(to, &tree.files)?;
    files::png(to, options.width, options.height, &pixels)
}

/// Red, green and blue of each pixel, as a screen takes them.
pub fn picture(tree: &Tree, options: &Options) -> Result<Vec<u8>, String> {
    let tree = &*options.posed(tree)?;
    room(tree, options, None)?;
    let globals = tree.globals();
    let (width, height, smooth) = (options.width, options.height, options.smooth);
    if options.gpu {
        return options.on_gpu(tree, &globals, smooth, gpu::picture);
    }
    let pixels = options.on_threads(|| {
        let shapes = Shapes::of(tree, &globals);
        let view = options.view(tree, &globals, &shapes)?.turned(&shapes, options.turned);
        let lights = Lights::of(tree, &globals, view.forward, options.ambient);
        let frame = Frame::new(&shapes, &view, width * smooth, height * smooth, 16 * smooth);
        let band = |band: usize| {
            assert!(!(crate::fault("panic_drawing") && options.time > Some(0.5)), "planted");
            let seen = frame.band(band);
            let mut sums = vec![DVec3::ZERO; seen.solid.len() / smooth / smooth];
            lights.each(&frame, band, &seen, |row| options.ground(row / smooth), |x, y, light| sums[(y - band * frame.rows) / smooth * width + x / smooth] += light);
            let share = options.exposure / (smooth * smooth) as f64;
            sums.into_iter().flat_map(|sum| (sum * share).to_array().map(eight)).collect::<Vec<u8>>()
        };
        Ok::<_, String>((0..frame.bands()).into_par_iter().flat_map_iter(band).collect::<Vec<u8>>())
    })??;
    decoded(tree)?;
    Ok(pixels)
}

fn eight(c: f64) -> u8 {
    let c = c.clamp(0.0, 1.0);
    ((if crate::fault("png_gamma") { c.powf(1.0 / 2.2) } else { encoded(c) }) * 255.0).round() as u8
}

/// Writes one array for each name in `show`, and the paths of the nodes.
pub fn raw(tree: &Tree, options: &Options, to: &Path) -> Result<(), String> {
    options.shows()?;
    let tree = &*options.posed(tree)?;
    room(tree, options, Some(&options.show))?;
    let globals = tree.globals();
    let (order, mut row_of) = (tree.order(), vec![-1i32; tree.nodes.len()]);
    for (row, node) in order.iter().enumerate() {
        row_of[*node] = row as i32;
    }
    let (width, height) = (options.width, options.height);
    let shows = |names: &[&str]| options.show.iter().any(|n| names.contains(&n.as_str()));
    let (painted, lit) = (shows(&["base", "metal", "rough", "diffuse", "specular", "emit"]), shows(&["diffuse", "specular"]));
    // One array after the other, each as the bytes of its pixels.
    let on_processor = || {
        let shapes = Shapes::of(tree, &globals);
        let view = options.view(tree, &globals, &shapes)?;
        let lights = Lights::of(tree, &globals, view.forward, options.ambient);
        let frame = Frame::new(&shapes, &view, width, height, 16);
        let bands: Vec<Vec<Vec<[u8; 4]>>> = (0..frame.bands())
            .into_par_iter()
            .map(|band| {
                let mut out = vec![vec![]; options.show.len()];
                let seen = frame.band(band);
                let mut light = vec![];
                if shows(&["light"]) {
                    lights.each(&frame, band, &seen, |row| options.ground(row), |_, _, l| light.push(l));
                }
                for (i, hit) in seen.nearest().iter().enumerate() {
                    let surface = frame.surface(i % width, band * frame.rows + i / width, hit);
                    let surface = surface.as_ref();
                    let paint = surface.filter(|_| painted).map(|s| s.place.paint());
                    let shade = surface.zip(paint.as_ref()).filter(|_| lit).map(|(s, p)| lights.on(s, p, view.towards_eye(s.position)));
                    for (name, out) in options.show.iter().zip(&mut out) {
                        let of = |f: fn(&Surface) -> DVec3| surface.map_or(DVec3::ZERO, f);
                        let shaded = |f: fn(&Shade) -> DVec3| shade.as_ref().map_or(DVec3::ZERO, f);
                        let three = match name.as_str() {
                            "depth" => {
                                out.push(surface.map_or(f32::INFINITY, |s| s.distance as f32).to_le_bytes());
                                continue;
                            }
                            "node" => {
                                out.push(surface.map_or(-1, |s| row_of[s.drawn().node]).to_le_bytes());
                                continue;
                            }
                            "metal" | "rough" => {
                                let of = |p: &Paint| if name == "metal" { p.metal } else { p.rough };
                                out.push((paint.as_ref().map_or(0.0, of) as f32).to_le_bytes());
                                continue;
                            }
                            "position" => of(|s| s.position),
                            "face" => of(|s| s.face),
                            "normal" => of(|s| s.normal()),
                            "base" => paint.as_ref().map_or(DVec3::ZERO, |p| p.base),
                            "emit" => paint.as_ref().map_or(DVec3::ZERO, |p| p.emit),
                            "diffuse" => shaded(|s| s.diffuse),
                            "specular" => shaded(|s| s.specular),
                            _ => light[i],
                        };
                        out.extend(three.as_vec3().to_array().map(f32::to_le_bytes));
                    }
                }
                out
            })
            .collect();
        Ok::<_, String>(bands)
    };
    let arrays = if options.gpu {
        let empty = |name: &String| match name.as_str() {
            "depth" => vec![f32::INFINITY.to_le_bytes(); width * height],
            "node" => vec![(-1i32).to_le_bytes(); width * height],
            "metal" | "rough" => vec![[0; 4]; width * height],
            "light" => (0..height).flat_map(|row| vec![options.ground(row).as_vec3().to_array().map(f32::to_le_bytes); width]).flatten().collect(),
            _ => vec![[0; 4]; width * height * 3],
        };
        let mut out: Vec<_> = options.show.iter().map(empty).collect();
        let each = |term: usize, [x, y]: [usize; 2], seen: gpu::Seen| {
            let (at, out) = (y * width + x, &mut out[term]);
            let three = match options.show[term].as_str() {
                "depth" => return out[at] = (seen.distance as f32).to_le_bytes(),
                "node" => return out[at] = row_of[seen.drawn.node].to_le_bytes(),
                "metal" | "rough" => return out[at] = seen.term[0].to_le_bytes(),
                "position" => seen.position.as_vec3().to_array(),
                "face" => seen.face.as_vec3().to_array(),
                _ => seen.term,
            };
            out[at * 3..][..3].copy_from_slice(&three.map(f32::to_le_bytes));
        };
        options.on_gpu(tree, &globals, 1, |ask| surfaces(ask, &options.show, None, each))?;
        vec![out]
    } else {
        let out = options.on_threads(on_processor)??;
        decoded(tree)?;
        out
    };
    if to.as_os_str().is_empty() {
        return Err("the name to write to is empty".into());
    }
    let names = options.show.iter().map(|name| format!("{name}.npy")).chain(["nodes.json".into()]);
    names.into_iter().try_for_each(|name| files::spare(&to.join(name), &tree.files))?;
    std::fs::create_dir_all(to).map_err(|e| format!("cannot make {}: {e}", to.display()))?;
    for (i, name) in options.show.iter().enumerate() {
        let (kind, shape) = match name.as_str() {
            "depth" | "metal" | "rough" => ("<f4", format!("{height}, {width}")),
            "node" => ("<i4", format!("{height}, {width}")),
            _ => ("<f4", format!("{height}, {width}, 3")),
        };
        files::npy(&to.join(format!("{name}.npy")), kind, &shape, arrays.iter().flat_map(|band| band[i].iter().copied()))?;
    }
    let paths: Vec<Value> = order.iter().map(|i| tree.path(*i).into()).collect();
    files::write(&to.join("nodes.json"), format!("{}\n", Value::from(paths)).as_bytes())
}

/// What is at a pixel.
pub struct At {
    pub x: usize,
    pub y: usize,
    pub seen: Option<Seen>,
}

pub struct Seen {
    pub node: String,
    pub distance: f32,
    pub position: [f32; 3],
    pub face: [f32; 3],
    pub normal: [f32; 3],
    pub material: Option<String>,
}

pub fn at(tree: &Tree, options: &Options, x: &str, y: &str) -> Result<At, String> {
    let (width, height) = (options.width, options.height);
    let [x, y] = options.pixel(x, y)?;
    let tree = &*options.posed(tree)?;
    room(tree, options, Some(&["normal".into()]))?;
    let globals = tree.globals();
    if options.gpu {
        let mut out = At { x, y, seen: None };
        let each = |_, _, seen: gpu::Seen| {
            out.seen = Some(Seen {
                node: tree.path(seen.drawn.node),
                distance: seen.distance as f32,
                position: seen.position.as_vec3().to_array(),
                face: seen.face.as_vec3().to_array(),
                normal: seen.term,
                material: seen.drawn.material.name.clone(),
            });
        };
        options.on_gpu(tree, &globals, 1, |ask| surfaces(ask, &["normal".into()], Some([x, y]), each))?;
        return Ok(out);
    }
    let at = options.on_threads(|| {
        let shapes = Shapes::of(tree, &globals);
        let view = options.view(tree, &globals, &shapes)?;
        let frame = Frame::new(&shapes, &view, width, height, 16);
        let hits = frame.band(y / frame.rows).nearest();
        let seen = frame.surface(x, y, &hits[y % frame.rows * width + x]).map(|s| Seen {
            node: tree.path(s.drawn().node),
            distance: s.distance as f32,
            position: s.position.as_vec3().to_array(),
            face: s.face.as_vec3().to_array(),
            normal: s.normal().as_vec3().to_array(),
            material: s.drawn().material.name.clone(),
        });
        Ok::<_, String>(At { x, y, seen })
    })??;
    decoded(tree)?;
    Ok(at)
}

impl At {
    pub fn json(&self) -> String {
        let (x, y) = (self.x, self.y);
        let Some(s) = &self.seen else { return format!(r#"{{"x":{x},"y":{y},"node":null}}"#) };
        format!(
            r#"{{"x":{x},"y":{y},"node":{},"distance":{},"position":{},"face":{},"normal":{},"material":{}}}"#,
            Value::from(s.node.as_str()),
            number(s.distance),
            numbers(&s.position),
            numbers(&s.face),
            numbers(&s.normal),
            Value::from(s.material.clone()),
        )
    }
}

/// The shortest text that reads back as the same 32 bits. JSON has no infinity, so what is too large becomes the largest there is, and infinite less infinite nothing.
fn number(n: f32) -> String {
    if n.is_nan() { "0".into() } else { (n.clamp(f32::MIN, f32::MAX) + 0.0).to_string() }
}

fn numbers(all: &[f32]) -> String {
    format!("[{}]", all.iter().map(|n| number(*n)).collect::<Vec<_>>().join(","))
}

/// What a node is, in the words of COMMANDS.md.
pub fn kinds(n: &Node) -> Vec<&'static str> {
    let light = n.light.map(|l| match l.kind {
        read::Kind::Sun => "sun",
        read::Kind::Lamp => "lamp",
        read::Kind::Spot => "spot",
    });
    [n.mesh.as_ref().map(|_| "mesh"), n.camera.map(|_| "camera"), light, n.animations.as_ref().map(|_| "model")].into_iter().flatten().collect()
}

pub fn tree_json(tree: &Tree) -> String {
    let globals = tree.globals();
    let (mut nodes, mut animations) = (vec![], vec![]);
    for i in tree.order() {
        let path = Value::from(tree.path(i));
        let matrix = |m: DMat4| numbers(&m.as_mat4().to_cols_array());
        let kinds = Value::from(kinds(&tree.nodes[i]));
        nodes.push(format!(r#"{{"path":{path},"kinds":{kinds},"local":{},"global":{}}}"#, matrix(tree.nodes[i].place.matrix()), matrix(globals[i])));
        for (k, a) in tree.nodes[i].animations.iter().flat_map(|a| a.iter()).enumerate() {
            // All digits of the last key, since `--time` is read in 64 bits and must not fall short of it.
            animations.push(format!(r#"{{"path":{path},"name":{},"number":{k},"seconds":{}}}"#, Value::from(a.name.clone()), a.seconds as f64));
        }
    }
    format!(r#"{{"nodes":[{}],"animations":[{}]}}"#, nodes.join(","), animations.join(","))
}

pub const OK: &str = r#"{"ok":true}"#;

pub fn error(why: &str) -> String {
    format!(r#"{{"error":{}}}"#, Value::from(short(why)))
}
