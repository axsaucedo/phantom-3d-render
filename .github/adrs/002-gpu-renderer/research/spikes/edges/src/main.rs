//! Draws scenes on the GPU and asks e3d for the same ones, sample by sample. Each line on stdin is a question, each answer one line of JSON.
//!
//! SCENE size=640x400 [eye= look= fov=] [play= time=] [fault=grid|corner|side|farther|later|broken] [depth=hardware] [clip=off] [way=copied|blitted] [tile=2048] [every=1] [judge=200] [speed=1]
//! At most `judge` samples with another answer are looked at one by one, taken evenly from all.
//! With `every` only each such band of 16 rows is compared, for pictures that take the software renderer long.

mod gpu;
mod judge;
mod pack;
mod scene;

use e3d::draw::fill::Frame;
use e3d::scene::file::{pairs, words};
use glam::DVec2;
use gpu::{Gpu, Tile, Way};
use judge::{DEEP, Step, WIDE};
use scene::{Asked, Scene, numbers};
use std::collections::HashMap;
use std::time::Instant;

const BAND: usize = 16;

/// The first and the best of 20 times in ms: drawing with all that brings the numbers to shared memory, and reading each of them once.
fn speed(gpu: &Gpu, ready: &mut gpu::Ready, tile: &Tile) -> Result<String, String> {
    let (mut all, mut copy, mut sum) = (vec![], vec![], 0u32);
    for _ in 0..20 {
        let start = Instant::now();
        gpu.draw(ready, tile)?;
        let drawn = start.elapsed().as_secs_f64() * 1e3;
        let (pixels, _) = gpu.read(ready, &mut copy);
        sum = pixels.iter().fold(sum, |s, p| s.wrapping_add(p[0] ^ p[1]));
        all.push([drawn, start.elapsed().as_secs_f64() * 1e3 - drawn]);
    }
    let best = [0, 1].map(|i| all.iter().map(|t| t[i]).fold(f64::INFINITY, f64::min));
    Ok(format!(r#"{{"first":{:.3?},"best":{best:.3?},"sum":{sum}}}"#, all[0]))
}

/// A sample where the two see something else, with the triangle of the GPU.
struct Other {
    at: [usize; 2],
    gpu: Option<usize>,
    soft: Option<usize>,
}

fn answer(gpu: &Gpu, path: &str, asked: &Asked) -> Result<String, String> {
    let scene = Scene::open(path, asked)?;
    // What judges the GPU knows nothing of a fault that is planted in its numbers.
    let sound = Scene::open(path, &asked.iter().filter(|(k, _)| *k != "fault").map(|(k, v)| (k.clone(), v.clone())).collect())?;
    let same: HashMap<usize, usize> = sound.faces.iter().enumerate().map(|(i, f)| (f.triangle, i)).collect();
    let is = |name: &str, value: &str| asked.get(name).is_some_and(|v| v == value);
    let whole = [scene.size.x as usize, scene.size.y as usize];
    let count = |name: &str, usual| numbers(asked, name).map_or(usual, |[n]: [f64; 1]| n as usize);
    let (side, every) = (count("tile", 2048), count("every", 1));
    let size = whole.map(|n| n.min(side));
    let way = if is("way", "copied") { Way::Copied } else if is("way", "blitted") { Way::Blitted } else { Way::InPlace };
    let planes = scene.planes();
    let mut ready = gpu.ready(&planes, &scene.pieces(!is("clip", "off")), &scene.cuts, &scene.alphas, size, !is("depth", "hardware"), way)?;
    if is("speed", "1") {
        return speed(gpu, &mut ready, &Tile { from: [0, 0], whole, depths: [0.0, 1.0], farther: false, later: false, broken: false });
    }
    let frame = Frame::new(&scene.shapes, &scene.view, whole[0], whole[1], BAND);
    let node = |face: Option<usize>| face.map(|f| scene.shapes.parts[scene.shapes.triangles[scene.faces[f].triangle].part as usize].node);
    let corners = |face: usize| scene.shapes.triangles[scene.faces[face].triangle].points;

    let (mut others, mut wide, mut longest, mut drawing) = (vec![], vec![], 0f64, 0f64);
    let (mut samples, mut hits, mut nodes, mut worst) = (0, 0, 0, 0f64);
    let mut over = 0f64;
    let mut full = [vec![], vec![]];
    let mut copy = vec![];
    for top in (0..whole[1]).step_by(size[1]) {
        wide.resize(whole[0] * size[1], [0u32; 2]);
        for left in (0..whole[0]).step_by(size[0]) {
            let depths = [scene.depth_of(scene.view.far), scene.depth_of(scene.view.near)].map(|d| d as f32);
            let tile = Tile { from: [left, top], whole, depths, farther: is("fault", "farther"), later: is("fault", "later"), broken: is("fault", "broken") };
            let start = Instant::now();
            longest = longest.max(gpu.draw(&mut ready, &tile)?);
            drawing += start.elapsed().as_secs_f64();
            let (pixels, row) = gpu.read(&mut ready, &mut copy);
            let some = size[0].min(whole[0] - left);
            for (from, to) in pixels.chunks(row).zip(wide.chunks_mut(whole[0])) {
                to[left..left + some].copy_from_slice(&from[..some]);
            }
        }
        for band in (top / BAND..(top + size[1]).min(whole[1]).div_ceil(BAND)).step_by(every) {
            for (i, hit) in frame.band(band).nearest().iter().enumerate() {
                let (x, y) = (i % whole[0], band * BAND + i / whole[0]);
                let [number, depth] = wide[(y - top) * whole[0] + x];
                let (mine, theirs) = (number.checked_sub(1).map(|n| n as usize), frame.surface(x, y, hit));
                samples += 1;
                hits += theirs.is_some() as usize;
                if every == 1 && whole[0] * whole[1] <= 1 << 22 {
                    full[0].push(theirs.is_some());
                    full[1].push(mine.is_some());
                }
                if mine.map(corners) == theirs.as_ref().map(|s| s.place.corners) {
                    if let Some(face) = mine {
                        let (d, [across, down]) = (f32::from_bits(depth) as f64, [0, 1].map(|i| planes[face][i] as f64));
                        let (part, unit) = if scene.view.flat { (scene.view.far, 1.0) } else { (hit.depth, d) };
                        let wrong = (scene.z_of(d) - hit.depth).abs() / part;
                        // A step in the picture changes the depth too, on a steep surface by much.
                        over = over.max(wrong / (DEEP + WIDE * across.hypot(down) / unit));
                        worst = worst.max(wrong);
                    }
                    continue;
                }
                let there = theirs.map(|s| (s.place.corners, s.drawn().node));
                nodes += (node(mine) != there.map(|t| t.1)) as usize;
                others.push((Other { at: [x, y], gpu: mine, soft: None }, there));
            }
        }
    }
    let mut found = Found::default();
    let some = others.len().div_ceil(count("judge", 200)).max(1);
    for (mut other, there) in others.iter().step_by(some).map(|(o, t)| (Other { ..*o }, t)) {
        let at = DVec2::new(other.at[0] as f64 + 0.5, other.at[1] as f64 + 0.5);
        let near = sound.near(at);
        other.soft = sound.sees(&near, at).map(|s| s.0);
        // Where the copy does not say what e3d says, nothing it says about a step counts.
        found.odd += (other.soft.map(|f| sound.shapes.triangles[sound.faces[f].triangle].points) != there.map(|t| t.0)) as usize;
        // A triangle that e3d leaves out altogether is never right.
        let answer = other.gpu.map(|f| same.get(&scene.faces[f].triangle).copied());
        match answer {
            Some(None) => found.add(&other, Step::Nothing, f64::INFINITY),
            _ => found.add(&other, sound.step(&near, at, answer.flatten()), sound.slack(&near, at, answer.flatten())),
        }
    }
    let holes = full.map(|f| holes(&f, whole[0]));
    Ok(format!(
        r#"{{"triangles":{},"samples":{samples},"hit":{hits},"other":{},"other_node":{nodes},{},"same_depth":{worst:.2e},"of_limit":{over:.3},"holes":{holes:?},"gpu_ms":{:.3},"longest_ms":{:.3}}}"#,
        scene.faces.len(),
        others.len(),
        found.json(),
        drawing * 1e3,
        longest * 1e3
    ))
}

/// What the steps say about the samples that were judged.
#[derive(Default)]
struct Found {
    odd: usize,
    depth: (usize, f64),
    aside: (usize, f64),
    left: Vec<String>,
}

impl Found {
    fn add(&mut self, other: &Other, step: Step, depth: f64) {
        let grow = |to: &mut (usize, f64), by: f64| *to = (to.0 + 1, to.1.max(by));
        match step {
            Step::Depth(d) => grow(&mut self.depth, d),
            Step::Aside(d) => grow(&mut self.aside, d),
            Step::Nothing => {}
        }
        if step == Step::Nothing || matches!(step, Step::Aside(d) if d > WIDE) {
            self.left.push(format!(r#"{{"at":{:?},"gpu":{},"soft":{},"step":{},"depth":"{depth:.1e}"}}"#, other.at, word(other.gpu), word(other.soft), if let Step::Aside(d) = step { d } else { 9.0 }));
        }
    }

    fn json(&self) -> String {
        let left = self.left.iter().take(4).cloned().collect::<Vec<_>>().join(",");
        format!(
            r#""copy_wrong":{},"by_depth":[{},{:.2e}],"by_step":[{},{:.5}],"left":{},"which":[{left}]"#,
            self.odd, self.depth.0, self.depth.1, self.aside.0, self.aside.1, self.left.len()
        )
    }
}

fn word(face: Option<usize>) -> String {
    face.map_or("null".into(), |f| f.to_string())
}

/// Samples that see through a closed shape without dents: in a row, nothing between the first and the last that is hit.
fn holes(hit: &[bool], width: usize) -> usize {
    let inside = |row: &[bool]| match (row.iter().position(|h| *h), row.iter().rposition(|h| *h)) {
        (Some(a), Some(b)) => row[a..b].iter().filter(|h| !**h).count(),
        _ => 0,
    };
    hit.chunks(width.max(1)).map(inside).sum()
}

fn main() {
    let gpu = Gpu::new().unwrap_or_else(|e| {
        eprintln!("edges: {e}");
        std::process::exit(1)
    });
    for line in std::io::stdin().lines() {
        let words = words(&line.unwrap()).unwrap();
        let asked = pairs(&words[1..]).unwrap().into_iter().collect();
        println!("{}", answer(&gpu, &words[0], &asked).unwrap_or_else(|e| format!(r#"{{"error":{e:?}}}"#)));
    }
}
