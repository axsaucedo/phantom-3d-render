//! The commands of COMMANDS.md that work on a scene, for the command line and for the lines of `e3d run`.

use crate::draw::{fill::Frame, shapes::Shapes, view::View};
use crate::load::{check::check, read};
use crate::scene::{animate, tree::Tree};
use crate::show::files;
use crate::show::look::{GROUND_BOTTOM, GROUND_TOP};
use glam::{DMat4, DVec3};
use rayon::prelude::*;
use serde_json::Value;
use std::borrow::Cow;
use std::path::Path;

/// What `raw` can show. The rest comes with textures and light.
const SHOWN: [&str; 5] = ["depth", "position", "face", "normal", "node"];
const LATER: [&str; 7] = ["base", "metal", "rough", "diffuse", "specular", "emit", "light"];
/// The longest side of a picture, and the most points along a side of a pixel. More is a slip of the finger.
const LARGEST: usize = 16384;
const SMOOTHEST: usize = 16;

/// The options for a picture.
pub struct Options {
    pub width: usize,
    pub height: usize,
    camera: Option<String>,
    eye: Option<DVec3>,
    look: Option<DVec3>,
    fov: Option<f64>,
    play: Option<String>,
    time: Option<f64>,
    exposure: f64,
    background: Option<DVec3>,
    threads: usize,
    smooth: usize,
    show: Vec<String>,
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
            exposure: 1.0,
            background: None,
            threads: 0,
            smooth: 2,
            show: vec![],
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
            ("camera", _) => self.camera = Some(value.into()),
            ("eye", _) => self.eye = Some(three().ok_or(bad("X,Y,Z"))?),
            ("look", _) => self.look = Some(three().ok_or(bad("X,Y,Z"))?),
            ("fov", _) => self.fov = Some(number().filter(|n| *n > 0.0 && *n < 180.0).ok_or(bad("degrees between 0 and 180"))?),
            ("exposure", _) => self.exposure = number().filter(|n| *n >= 0.0).ok_or(bad("a number from 0"))?,
            ("background", _) => self.background = Some(three().ok_or(bad("R,G,B"))?),
            ("threads", _) => self.threads = count(1024).ok_or(bad("a number from 1 to 1024"))?,
            ("smooth", "draw") => self.smooth = count(SMOOTHEST).ok_or(bad("a number from 1 to 16"))?,
            ("show", "raw") => {
                self.show = value.split(',').map(String::from).collect();
                if let Some(name) = self.show.iter().find(|n| !SHOWN.contains(&n.as_str())) {
                    let later = LATER.contains(&name.as_str());
                    return Err(if later { format!("raw cannot show {name} yet") } else { format!("raw has nothing named '{name}'; it has {}", SHOWN.join(", ")) });
                }
            }
            ("play", _) => self.play = Some(value.into()),
            ("time", _) => self.time = Some(number().ok_or(bad("seconds"))?),
            ("ambient", _) => return Err(format!("{name} is not built yet")),
            _ => return Err(format!("{command} has no option {name}")),
        }
        Ok(())
    }

    /// The tree in the pose that is asked for. The one given stays as it is, so no pose depends on another.
    fn posed<'a>(&self, tree: &'a Tree) -> Result<Cow<'a, Tree>, String> {
        let Some(name) = &self.play else {
            return if self.time.is_some() { Err("time belongs to an animation: give play too".into()) } else { Ok(Cow::Borrowed(tree)) };
        };
        let animation = animate::find(tree, name)?;
        let mut posed = tree.clone();
        animate::pose(&mut posed, animation, self.time.unwrap_or(0.0));
        Ok(Cow::Owned(posed))
    }

    fn view(&self, tree: &Tree, globals: &[DMat4], shapes: &Shapes) -> Result<View, String> {
        match (self.eye, self.look) {
            (Some(_), Some(_)) if self.camera.is_some() => return Err("a camera of your own, with eye and look, takes the place of camera: give one of them".into()),
            (Some(eye), Some(look)) => return View::looking(eye, look, self.fov.unwrap_or(45.0)).ok_or("eye and look are the same point".into()),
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

    /// Runs `work` on as many threads as asked.
    fn on_threads<T: Send>(&self, work: impl FnOnce() -> T + Send) -> Result<T, String> {
        let pool = rayon::ThreadPoolBuilder::new().num_threads(self.threads).build().map_err(|e| format!("cannot start {} threads: {e}", self.threads))?;
        Ok(pool.install(work))
    }
}

/// Opens a scene. The error names everything that is wrong with it in one line.
pub fn open(name: &str) -> Result<Tree, String> {
    let path = Path::new(name);
    if !path.extension().is_some_and(|e| e.eq_ignore_ascii_case("gltf") || e.eq_ignore_ascii_case("glb")) {
        return Err(format!("{name} is no .gltf or .glb, and scene files are not built yet"));
    }
    let opened = check(path);
    if let Some(error) = opened.errors.first() {
        return Err(format!("{name} is broken: {} {}: {}", error.code, error.at, error.message));
    }
    let file = opened.file.ok_or(format!("{name} is empty"))?;
    let refused = file.refused();
    if !refused.is_empty() && !crate::fault("refuse") {
        return Err(format!("{name} requires {}, which e3d does not support", refused.join(", ")));
    }
    let mut tree = Tree::default();
    let stem = path.file_stem().unwrap_or_default().to_string_lossy();
    read::add(&mut tree, None, &stem, &file).map_err(|why| format!("{name} is broken: {why}"))?;
    Ok(tree)
}

/// Writes a picture. Until light is built, a surface has its base colour, darker the more it turns away from the eye.
pub fn draw(tree: &Tree, options: &Options, to: &Path) -> Result<(), String> {
    let tree = &*options.posed(tree)?;
    let globals = tree.globals();
    let (width, height, smooth) = (options.width, options.height, options.smooth);
    let [top, bottom] = [GROUND_TOP, GROUND_BOTTOM].map(|c| DVec3::from(c.map(linear)));
    let ground = |y: usize| options.background.unwrap_or(top.lerp(bottom, (y as f64 + 0.5) / height as f64));
    let pixels = options.on_threads(|| {
        let shapes = Shapes::of(tree, &globals);
        let view = options.view(tree, &globals, &shapes)?;
        let frame = Frame::new(&shapes, &view, width * smooth, height * smooth, 16 * smooth);
        let band = |band: usize| {
            let hits = frame.band(band);
            let mut sums = vec![DVec3::ZERO; hits.len() / smooth / smooth];
            for (i, hit) in hits.iter().enumerate() {
                let (x, y) = (i % frame.width, i / frame.width);
                let row = band * frame.rows + y;
                sums[y / smooth * width + x / smooth] += match frame.surface(x, row, hit) {
                    Some(s) => {
                        let [r, g, b, _] = s.drawn.material.base;
                        let ray = if view.flat { view.forward } else { (s.position - view.eye).normalize() };
                        DVec3::new(r, g, b) * s.normal.dot(ray).abs()
                    }
                    None => ground(row / smooth),
                };
            }
            let share = options.exposure / (smooth * smooth) as f64;
            sums.into_iter().flat_map(|sum| (sum * share).to_array().map(encoded)).collect::<Vec<u8>>()
        };
        Ok::<_, String>((0..frame.bands()).into_par_iter().flat_map_iter(band).collect::<Vec<u8>>())
    })??;
    files::png(to, width, height, &pixels)
}

/// The curve of IEC 61966-2-1, both ways.
fn linear(c: u8) -> f64 {
    let c = c as f64 / 255.0;
    if c <= 0.04045 { c / 12.92 } else { ((c + 0.055) / 1.055).powf(2.4) }
}

fn encoded(c: f64) -> u8 {
    let c = c.clamp(0.0, 1.0);
    let c = if c <= 0.0031308 { c * 12.92 } else { 1.055 * c.powf(1.0 / 2.4) - 0.055 };
    (c * 255.0).round() as u8
}

/// Writes one array for each name in `show`, and the paths of the nodes.
pub fn raw(tree: &Tree, options: &Options, to: &Path) -> Result<(), String> {
    if options.show.is_empty() {
        return Err(format!("raw needs show, with any of {}", SHOWN.join(", ")));
    }
    let tree = &*options.posed(tree)?;
    let globals = tree.globals();
    let (order, mut row_of) = (tree.order(), vec![-1i32; tree.nodes.len()]);
    for (row, node) in order.iter().enumerate() {
        row_of[*node] = row as i32;
    }
    let (width, height) = (options.width, options.height);
    // One array after the other, each as the bytes of its pixels.
    let arrays = options.on_threads(|| {
        let shapes = Shapes::of(tree, &globals);
        let view = options.view(tree, &globals, &shapes)?;
        let frame = Frame::new(&shapes, &view, width, height, 16);
        let bands: Vec<Vec<Vec<[u8; 4]>>> = (0..frame.bands())
            .into_par_iter()
            .map(|band| {
                let mut out = vec![vec![]; options.show.len()];
                for (i, hit) in frame.band(band).iter().enumerate() {
                    let surface = frame.surface(i % width, band * frame.rows + i / width, hit);
                    for (name, out) in options.show.iter().zip(&mut out) {
                        let three = |of: fn(&crate::draw::fill::Surface) -> DVec3| surface.as_ref().map_or(DVec3::ZERO, of).as_vec3().to_array().map(f32::to_le_bytes);
                        match name.as_str() {
                            "depth" => out.push(surface.as_ref().map_or(f32::INFINITY, |s| s.distance as f32).to_le_bytes()),
                            "node" => out.push(surface.as_ref().map_or(-1, |s| row_of[s.drawn.node]).to_le_bytes()),
                            "position" => out.extend(three(|s| s.position)),
                            "face" => out.extend(three(|s| s.face)),
                            _ => out.extend(three(|s| s.normal)),
                        }
                    }
                }
                out
            })
            .collect();
        Ok::<_, String>(bands)
    })??;
    std::fs::create_dir_all(to).map_err(|e| format!("cannot make {}: {e}", to.display()))?;
    for (i, name) in options.show.iter().enumerate() {
        let (kind, shape) = match name.as_str() {
            "depth" => ("<f4", format!("{height}, {width}")),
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
    let pixel = |text: &str| text.parse::<i64>().map_err(|_| format!("at takes the numbers of a pixel, not '{text}'"));
    let (px, py) = (pixel(x)?, pixel(y)?);
    if px < 0 || py < 0 || px >= width as i64 || py >= height as i64 {
        return Err(format!("pixel {px},{py} is outside the picture, which has {width}x{height}"));
    }
    let (x, y) = (px as usize, py as usize);
    let tree = &*options.posed(tree)?;
    let globals = tree.globals();
    options.on_threads(|| {
        let shapes = Shapes::of(tree, &globals);
        let view = options.view(tree, &globals, &shapes)?;
        let frame = Frame::new(&shapes, &view, width, height, 16);
        let hits = frame.band(y / frame.rows);
        let seen = frame.surface(x, y, &hits[y % frame.rows * width + x]).map(|s| Seen {
            node: tree.path(s.drawn.node),
            distance: s.distance as f32,
            position: s.position.as_vec3().to_array(),
            face: s.face.as_vec3().to_array(),
            normal: s.normal.as_vec3().to_array(),
            material: s.drawn.material.name.clone(),
        });
        Ok(At { x, y, seen })
    })?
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

/// The shortest text that reads back as the same 32 bits. JSON has no infinity, so what is too large becomes the largest there is.
fn number(n: f32) -> String {
    (n.clamp(f32::MIN, f32::MAX) + 0.0).to_string()
}

fn numbers(all: &[f32]) -> String {
    format!("[{}]", all.iter().map(|n| number(*n)).collect::<Vec<_>>().join(","))
}

/// What a node is, in the words of COMMANDS.md.
pub fn kinds(tree: &Tree, node: usize) -> Vec<&'static str> {
    let n = &tree.nodes[node];
    let light = n.light.map(|l| match l {
        read::Light::Sun => "sun",
        read::Light::Lamp => "lamp",
        read::Light::Spot => "spot",
    });
    [n.mesh.as_ref().map(|_| "mesh"), n.camera.map(|_| "camera"), light, n.animations.as_ref().map(|_| "model")].into_iter().flatten().collect()
}

pub fn tree_json(tree: &Tree) -> String {
    let globals = tree.globals();
    let (mut nodes, mut animations) = (vec![], vec![]);
    for i in tree.order() {
        let path = Value::from(tree.path(i));
        let matrix = |m: DMat4| numbers(&m.as_mat4().to_cols_array());
        let kinds = Value::from(kinds(tree, i));
        nodes.push(format!(r#"{{"path":{path},"kinds":{kinds},"local":{},"global":{}}}"#, matrix(tree.nodes[i].place.matrix()), matrix(globals[i])));
        for (k, a) in tree.nodes[i].animations.iter().flat_map(|a| a.iter()).enumerate() {
            // All digits of the last key, since `--time` is read in 64 bits and must not fall short of it.
            animations.push(format!(r#"{{"path":{path},"name":{},"number":{k},"seconds":{}}}"#, Value::from(a.name.clone()), a.seconds as f64));
        }
    }
    format!(r#"{{"nodes":[{}],"animations":[{}]}}"#, nodes.join(","), animations.join(","))
}

/// One line of `e3d run`, answered. `None` for a blank line or a comment.
pub fn line(tree: &Tree, line: &str) -> Option<String> {
    let line = line.trim();
    if line.is_empty() || line.starts_with('#') {
        return None;
    }
    Some(answer(tree, line).unwrap_or_else(|why| error(&why)))
}

pub fn error(why: &str) -> String {
    format!(r#"{{"error":{}}}"#, Value::from(why))
}

pub const OK: &str = r#"{"ok":true}"#;

fn answer(tree: &Tree, line: &str) -> Result<String, String> {
    let words = words(line)?;
    let command = words[0].as_str();
    let names = match command {
        "tree" => 0,
        "draw" | "raw" => 1,
        "at" => 2,
        "add" | "script" | "play" | "stop" | "set" | "move" | "remove" | "later" | "step" | "save" => return Err(format!("{command} is not built yet")),
        _ => return Err(format!("there is no command {command}")),
    };
    let given = words.get(1..=names).ok_or(format!("{command} needs {}", ["", "a place to write to", "X and Y"][names]))?;
    let mut options = Options::default();
    for word in &words[names + 1..] {
        let (name, value) = word.split_once('=').ok_or(format!("{command} does not take '{word}'"))?;
        if command == "tree" {
            return Err(format!("tree has no option {name}"));
        }
        options.set(command, name, value)?;
    }
    match command {
        "tree" => Ok(tree_json(tree)),
        "draw" => draw(tree, &options, Path::new(&given[0])).map(|()| OK.into()),
        "raw" => raw(tree, &options, Path::new(&given[0])).map(|()| OK.into()),
        _ => at(tree, &options, &given[0], &given[1]).map(|at| at.json()),
    }
}

/// Splits at blanks, but not between double quotes, which may also start inside a word.
fn words(line: &str) -> Result<Vec<String>, String> {
    let (mut out, mut word, mut quoted) = (vec![], None::<String>, false);
    for c in line.chars() {
        if c == '"' {
            quoted = !quoted;
            word.get_or_insert_default();
        } else if c.is_whitespace() && !quoted {
            out.extend(word.take());
        } else {
            word.get_or_insert_default().push(c);
        }
    }
    out.extend(word);
    if quoted { Err("a double quote is not closed".into()) } else { Ok(out) }
}
