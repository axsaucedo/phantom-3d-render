//! Peels see-through surfaces on the GPU and compares the whole list of each sample with e3d's. Each line on stdin is a question, each answer one line of JSON.
//!
//! SCENE size=640x400 [eye= look= fov=] [play= time=] [turned=degrees,degrees,1] [fault=dropped|swapped|twins|behind|last] [tile=2048] [judge=200] [speed=5]
//! At most `judge` samples with another list are looked at one by one, taken evenly from all. With `speed` nothing is compared, and the best of so many times counts.

#[path = "../../edges/src/judge.rs"]
mod judge;
#[path = "../../edges/src/pack.rs"]
mod pack;
#[path = "../../edges/src/scene.rs"]
mod scene;

mod compare;
mod gpu;
mod lists;

use compare::compare;
use e3d::draw::fill::Frame;
use e3d::scene::file::{pairs, words};
use gpu::{Gpu, Ready, Spent, place};
use scene::{Asked, Scene, numbers};
use std::time::Instant;

const BAND: usize = 16;

/// The number of the triangle from 1 on, and the bits of its depth.
type Seen = [u32; 2];

struct Job<'a> {
    gpu: &'a Gpu,
    ready: Ready,
    whole: [usize; 2],
    depths: [f32; 2],
    fault: &'a str,
}

impl Job<'_> {
    /// The whole picture, tile by tile. `lists` gets what each sample sees, the solid triangle first even if there is none.
    fn draw(&self, mut lists: Option<(&mut Vec<Vec<Seen>>, &mut usize)>) -> Result<Spent, String> {
        let ([wide, high], [w, h]) = (self.whole, self.ready.size);
        let mut spent = Spent::default();
        for (top, left) in (0..high).step_by(h).flat_map(|y| (0..wide).step_by(w).map(move |x| (y, x))) {
            let tile = place([left, top], self.whole, [w, h], self.depths);
            let Some((lists, wrong)) = &mut lists else {
                self.gpu.draw(&self.ready, &tile, self.fault, &mut spent, None)?;
                continue;
            };
            let inside = |i: usize, row: usize| Some((left + i % row, top + i / row)).filter(|(x, y)| i % row < w && *x < wide && *y < high).map(|(x, y)| y * wide + x);
            let mut first = true;
            let mut each = |seen: &[Seen]| {
                for (i, s) in seen.iter().enumerate().filter(|(_, s)| first || s[0] > 0) {
                    if let Some(at) = inside(i, seen.len() / h) {
                        lists[at].push(*s);
                    }
                }
                first = false;
            };
            self.gpu.draw(&self.ready, &tile, self.fault, &mut spent, Some(&mut each))?;
            // The count is a second witness: a surface that gets lost between the layers shows here, without e3d.
            let counts = self.gpu.counts(&self.ready);
            let some = |(i, n): (usize, &f32)| inside(i, counts.len() / h).is_some_and(|at| lists[at].len() - 1 != *n as usize);
            **wrong += if spent.most > 0 { counts.iter().enumerate().filter(|c| some(*c)).count() } else { 0 };
        }
        Ok(spent)
    }
}

fn answer(gpu: &Gpu, path: &str, asked: &Asked) -> Result<String, String> {
    let scene = Scene::open(path, asked)?;
    let whole = [scene.size.x as usize, scene.size.y as usize];
    let count = |name: &str, usual| numbers(asked, name).map_or(usual, |[n]: [f64; 1]| n as usize);
    let (side, speed) = (count("tile", 2048), count("speed", 0));
    let (corners, faces) = scene.pieces(true);
    let mut pieces = [(vec![], vec![]), (vec![], vec![])];
    for (corners, face) in corners.chunks(3).zip(faces) {
        let to = &mut pieces[scene.clear(face as usize) as usize];
        to.0.extend_from_slice(corners);
        to.1.push(face);
    }
    let fault = asked.get("fault").map_or("", String::as_str);
    let planes = scene.planes();
    let ready = gpu.ready(&planes, &pieces, &scene.cuts, &scene.alphas, whole.map(|n| n.min(side)), if speed > 0 { 2 } else { 8 }, fault)?;
    let depths = [scene.view.far, scene.view.near].map(|z| scene.depth_of(z) as f32);
    let job = Job { gpu, ready, whole, depths, fault };
    let clear = pieces[1].1.len();
    if speed > 0 {
        let mut all = vec![];
        for _ in 0..speed {
            let start = Instant::now();
            let spent = job.draw(None)?;
            all.push((start.elapsed().as_secs_f64(), spent));
        }
        let (wall, s) = all.into_iter().min_by(|a, b| a.0.total_cmp(&b.0)).unwrap();
        let start = Instant::now();
        let frame = Frame::new(&scene.shapes, &scene.view, whole[0], whole[1], BAND);
        let surfaces: usize = if asked.contains_key("alone") { 0 } else { (0..frame.bands()).map(|b| frame.band(b).clear.len()).sum() };
        let ms = [wall, s.solid, s.count, s.layers, s.longest, start.elapsed().as_secs_f64()].map(|t| t * 1e3);
        return Ok(format!(
            r#"{{"triangles":{},"clear":{clear},"layers":{},"surfaces":{surfaces},"wall_ms":{:.2},"solid_ms":{:.2},"count_ms":{:.2},"layers_ms":{:.2},"longest_ms":{:.2},"software_ms":{:.0}}}"#,
            scene.faces.len(),
            s.most,
            ms[0],
            ms[1],
            ms[2],
            ms[3],
            ms[4],
            ms[5]
        ));
    }
    let (mut lists, mut miscounted) = (vec![vec![]; whole[0] * whole[1]], 0);
    let spent = job.draw(Some((&mut lists, &mut miscounted)))?;
    compare(&scene, &planes, &lists, count("judge", 200)).map(|text| {
        format!(r#"{{"triangles":{},"clear":{clear},"layers":{},"miscounted":{miscounted},{text},"longest_ms":{:.2}}}"#, scene.faces.len(), spent.most, spent.longest * 1e3)
    })
}

fn main() {
    let gpu = Gpu::new().unwrap_or_else(|e| {
        eprintln!("layers: {e}");
        std::process::exit(1)
    });
    for line in std::io::stdin().lines() {
        let words = words(&line.unwrap()).unwrap();
        let asked = pairs(&words[1..]).unwrap().into_iter().collect();
        println!("{}", answer(&gpu, &words[0], &asked).unwrap_or_else(|e| format!(r#"{{"error":{e:?}}}"#)));
    }
}
