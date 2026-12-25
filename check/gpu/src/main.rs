//! Is what the GPU drew right? The rules 1 to 7 of ADR-002, by the software renderer of e3d.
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
