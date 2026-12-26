//! Is what the GPU drew right? The software renderer of e3d is asked, also between samples. None of src/gpu is used, or this would share its faults.
//!
//! 1. Every sample is asked about. It is right if one surface that the software renderer finds there, or within a step, fits in node, depth and
//!    every term that is shown.
//! 2. A term fits if it is as near as the rounding of that triangle, its texels and its lamps allows.
//! 3. A step is 1/256 of the distance between two samples, or the last bits of a depth. Few samples may need one.
//! 4. A sample whose limits are too wide to see a fault does not count as judged. Each scene has a least share of judged samples.
//! 5. Of two equal triangles the first one wins. No step excuses the second.
//! 6. The light of see-through surfaces is that of the software renderer for the whole pile, in any order where they lie in one plane.
//! 7. A finished pixel is worked out from its samples, and may be half a step of 8 bits and their limits away.
//!
//! One question a line, one line of JSON back:
//!
//!     SCENE size=WxH [raw=DIR] [picture=PNG smooth=N] [eye= look= fov= camera= play= time= ambient= exposure= background=]
//!
//! `raw` is what `e3d raw --gpu` wrote at that size, and `picture` what `e3d draw --gpu --smooth N` wrote at an N-th of it. Without them
//! the answer is what the software renderer alone says: how many samples can be judged, and how many have surfaces in one plane.

mod judge;
mod limit;
mod scene;

use e3d::draw::texture::encoded;
use e3d::scene::{commands, file};
use glam::DVec3;
use judge::{Answer, Found, Given, Mix};
use limit::{LIGHT, TERMS, U};
use scene::Scene;
use serde_json::{Value, json};
use std::collections::HashMap;
use std::path::Path;

/// After so many wrong samples the rest are not asked about.
const ENOUGH: usize = 300;
const WORDS: [&str; 13] = ["size", "raw", "picture", "smooth", "eye", "look", "fov", "camera", "play", "time", "ambient", "exposure", "background"];

/// The words of a question. The numbers in them were read once by e3d, which refuses bad ones.
pub struct Asked {
    pub size: [usize; 2],
    words: HashMap<String, String>,
}

impl Asked {
    pub fn get(&self, name: &str) -> Option<&str> {
        self.words.get(name).map(String::as_str)
    }

    pub fn number(&self, name: &str) -> Option<f64> {
        self.get(name)?.parse().ok()
    }

    fn smooth(&self) -> usize {
        self.number("smooth").unwrap_or(1.0) as usize
    }

    pub fn three(&self, name: &str) -> Option<DVec3> {
        Some(DVec3::from_slice(file::numbers(self.get(name)?)?.get(..3)?))
    }
}

/// The step, from check/limits.json.
#[derive(Clone, Copy)]
pub struct Limits {
    pub aside: f64,
    pub depth: f64,
}

fn limits() -> Limits {
    let all: Value = serde_json::from_str(include_str!("../../limits.json")).unwrap();
    let of = |name: &str| all["gpu"]["step"][name].as_f64().unwrap();
    Limits { aside: of("aside"), depth: of("depth") }
}

/// The numbers of a file that numpy reads, all 4 bytes long.
fn npy(path: &Path, kind: &str, shape: &str) -> Result<Vec<[u8; 4]>, String> {
    let name = path.display();
    let bytes = std::fs::read(path).map_err(|e| format!("{name}: {e}"))?;
    let start = 10 + bytes.get(8..10).map_or(0, |b| u16::from_le_bytes([b[0], b[1]]) as usize);
    let head = String::from_utf8_lossy(bytes.get(10..start).unwrap_or_default());
    if !head.contains(kind) || !head.contains(&format!("({shape})")) || !head.contains("'fortran_order': False") {
        return Err(format!("{name} is not {kind} of {shape}: {head}"));
    }
    Ok(bytes[start..].chunks_exact(4).map(|b| [b[0], b[1], b[2], b[3]]).collect())
}

struct Arrays {
    node: Option<Vec<i32>>,
    terms: [Option<Vec<f32>>; 11],
}

impl Arrays {
    /// Everything in the folder. An array that nobody knows is an error, and so is a list of nodes that is not that of the scene.
    fn read(folder: &Path, scene: &Scene, [w, h]: [usize; 2]) -> Result<Arrays, String> {
        let mut out = Arrays { node: None, terms: Default::default() };
        for entry in std::fs::read_dir(folder).map_err(|e| format!("{}: {e}", folder.display()))? {
            let path = entry.map_err(|e| e.to_string())?.path();
            let name = path.file_name().unwrap_or_default().to_string_lossy().into_owned();
            let term = TERMS.iter().position(|t| format!("{}.npy", t.0) == name);
            if name == "nodes.json" {
                let paths: Vec<String> = serde_json::from_slice(&std::fs::read(&path).map_err(|e| e.to_string())?).map_err(|e| e.to_string())?;
                if paths != scene.paths {
                    return Err("nodes.json has other paths".into());
                }
            } else if name == "node.npy" {
                out.node = Some(npy(&path, "<i4", &format!("{h}, {w}"))?.into_iter().map(i32::from_le_bytes).collect());
            } else if let Some(i) = term {
                let three = if TERMS[i].2 - TERMS[i].1 == 3 { ", 3" } else { "" };
                out.terms[i] = Some(npy(&path, "<f4", &format!("{h}, {w}{three}"))?.into_iter().map(f32::from_le_bytes).collect());
            } else {
                return Err(format!("{} is no array of raw", path.display()));
            }
        }
        if out.node.is_none() && out.terms.iter().all(Option::is_none) {
            return Err(format!("{} has no arrays", folder.display()));
        }
        Ok(out)
    }

    fn at(&self, i: usize) -> Given<'_> {
        let of = |k: usize| self.terms[k].as_ref().map(|all| &all[i * (TERMS[k].2 - TERMS[k].1)..][..TERMS[k].2 - TERMS[k].1]);
        Given { node: self.node.as_ref().map(|n| n[i]), terms: std::array::from_fn(of) }
    }
}

/// The finished picture, from the light of its samples and how far each may be off.
///
/// `draw` takes the ground of the whole pixel for each of its samples, and `raw` that of the sample. They only differ where a pixel is not all ground.
fn picture(asked: &Asked, scene: &Scene, png: &Path, light: &[f32], mixes: &[Mix], soft: &[u8]) -> Result<Value, String> {
    let smooth = asked.smooth();
    let [w, h] = asked.size.map(|s| s / smooth);
    let mut reader = png::Decoder::new(std::io::Cursor::new(std::fs::read(png).map_err(|e| format!("{}: {e}", png.display()))?)).read_info().map_err(|e| e.to_string())?;
    let mut bytes = vec![0; reader.output_buffer_size().ok_or("a picture without a size")?];
    let info = reader.next_frame(&mut bytes).map_err(|e| e.to_string())?;
    if (info.width as usize, info.height as usize, info.color_type, info.bit_depth) != (w, h, png::ColorType::Rgb, png::BitDepth::Eight) {
        return Err(format!("{} is not {w}x{h} with 8 bits of red, green and blue", png.display()));
    }
    let share = asked.number("exposure").unwrap_or(1.0) / (smooth * smooth) as f64;
    let curve = |c: f64| encoded(c.clamp(0.0, 1.0)) * 255.0;
    let (mut wrong, mut near, mut worst) = (0, 0, (0.0, [0, 0]));
    for i in 0..w * h {
        let (x, y) = (i % w, i / w);
        let (mut sum, mut may) = ([0.0; 3], 0.0);
        for k in 0..smooth * smooth {
            let at = (y * smooth + k / smooth) * w * smooth + x * smooth + k % smooth;
            let row = |r: usize| scene.ground(r as f64 + 0.5);
            let moved = (scene.ground((y as f64 + 0.5) * smooth as f64) - row(y * smooth + k / smooth)) * mixes[at].ground;
            (0..3).for_each(|c| sum[c] += (f64::from(light[at * 3 + c]) + moved[c]) * share);
            may += mixes[at].off * share;
        }
        // Half a step to the nearest of 8 bits, and the power function of 32 bits may be 16 of its last digits off.
        let by = (0..3).map(|c| {
            let (want, give) = (curve(sum[c]), (curve(sum[c] + may) - curve(sum[c])).max(curve(sum[c]) - curve(sum[c] - may)));
            (f64::from(bytes[i * 3 + c]) - want).abs() / (0.5 + give + 255.0 * 16.0 * U)
        });
        let by = by.fold(0.0, f64::max);
        wrong += usize::from(by > 1.0);
        near += usize::from((0..3).all(|c| bytes[i * 3 + c].abs_diff(soft[i * 3 + c]) <= 1));
        if by > worst.0 {
            worst = (by, [x, y]);
        }
    }
    Ok(json!({"pixels": w * h, "wrong": wrong, "near": near, "worst": {"at": worst.1, "by": worst.0}}))
}

fn answer(line: &str) -> Result<Value, String> {
    let mut words = file::words(line)?;
    let name = if words.is_empty() { return Err("no scene".into()) } else { words.remove(0) };
    let mut asked = Asked { size: [0, 0], words: HashMap::new() };
    // e3d says what a bad value is.
    let mut options = commands::Options::default();
    for (key, value) in file::pairs(&words)? {
        match key.as_str() {
            "raw" | "picture" => {}
            known if WORDS.contains(&known) => options.set("draw", known, &value)?,
            _ => return Err(format!("no word {key}; there are {}", WORDS.join(", "))),
        }
        asked.words.insert(key, value);
    }
    asked.size = [options.width, options.height];
    let tree = scene::tree(&name, &asked)?;
    let scene = Scene::open(&asked, &tree, limits())?;
    let arrays = asked.get("raw").map(|folder| Arrays::read(Path::new(folder), &scene, asked.size)).transpose()?;

    let [w, h] = asked.size;
    let (mut hit, mut judged, mut tied, mut found, mut mixes) = (0, 0, 0, [0; 4], Vec::with_capacity(w * h));
    let mut most = HashMap::new();
    let mut wrong: Vec<([usize; 2], (&str, f64))> = vec![];
    for i in 0..w * h {
        let given = arrays.as_ref().map(|a| a.at(i));
        let Answer { found: how, judged: narrow, tied: level, mix, worst, seen } = scene.answer(i % w, i / w, given.as_ref());
        hit += usize::from(seen);
        judged += usize::from(seen && narrow);
        tied += usize::from(level);
        found[how as usize] += 1;
        mixes.push(mix);
        match how {
            Found::Right => {
                let most = most.entry(worst.0).or_insert(0f64);
                *most = most.max(worst.1);
            }
            Found::Wrong => wrong.push(([i % w, i / w], worst)),
            _ => {}
        }
        if wrong.len() == ENOUGH {
            break;
        }
    }
    let mut out = json!({"samples": w * h, "hit": hit, "judged": judged, "tied": tied});
    if arrays.is_some() {
        let whole = mixes.len() == w * h;
        for (name, how) in [("right", Found::Right), ("step", Found::Step), ("plane", Found::Plane), ("wrong", Found::Wrong)] {
            out[name] = found[how as usize].into();
        }
        out["whole"] = whole.into();
        out["most"] = json!(most);
        wrong.sort_by(|a, b| b.1.1.total_cmp(&a.1.1));
        // JSON has no infinity.
        out["worst"] = wrong.iter().take(4).map(|(at, (term, by))| json!({"at": at, "term": term, "by": by.min(1e30)})).collect();
        if let (Some(png), true) = (asked.get("picture"), whole) {
            let light = arrays.as_ref().and_then(|a| a.terms[LIGHT].as_ref()).ok_or("a picture is worked out from light, which raw did not show")?;
            (options.width, options.height) = (w / asked.smooth(), h / asked.smooth());
            out["picture"] = picture(&asked, &scene, Path::new(png), light, &mixes, &commands::picture(&tree, &options)?)?;
        }
    }
    Ok(out)
}

fn main() {
    for line in std::io::stdin().lines() {
        println!("{}", answer(&line.unwrap()).unwrap_or_else(|why| json!({"error": why})));
    }
}
