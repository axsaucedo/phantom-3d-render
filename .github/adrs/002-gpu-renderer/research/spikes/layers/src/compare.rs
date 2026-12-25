//! The whole list of each sample, beside the one of e3d.

use crate::judge::{DEEP, WIDE};
use crate::lists::Needed;
use crate::scene::Scene;
use crate::{BAND, Seen};
use e3d::draw::fill::Frame;
use glam::DVec2;

pub fn compare(scene: &Scene, planes: &[[f32; 20]], lists: &[Vec<Seen>], judge: usize) -> Result<String, String> {
    let wide = scene.size.x as usize;
    let frame = Frame::new(&scene.shapes, &scene.view, wide, scene.size.y as usize, BAND);
    let points = |face: usize| scene.shapes.triangles[scene.faces[face].triangle].points;
    let (mut most, mut surfaces, mut covered, mut swapped, mut over) = (0, 0, 0, 0, 0f64);
    let mut others = vec![];
    for band in 0..frame.bands() {
        let seen = frame.band(band);
        let mut clear = seen.clear.iter().peekable();
        for (i, solid) in seen.solid.iter().enumerate() {
            let (x, y) = (i % wide, band * BAND + i / wide);
            // From the back to the front, as the GPU has it: number of points and depth.
            let mut soft = vec![frame.surface(x, y, solid).map(|s| (s.place.corners, solid.depth))];
            while let Some((_, hit)) = clear.next_if(|(pixel, _)| *pixel as usize == i) {
                soft.push(frame.surface(x, y, hit).map(|s| (s.place.corners, hit.depth)));
            }
            most = most.max(soft.len() - 1);
            surfaces += soft.len() - 1;
            covered += (soft.len() > 1) as usize;
            let list = &lists[y * wide + x];
            let face = |s: &Seen| s[0].checked_sub(1).map(|n| n as usize);
            let mine: Vec<_> = list.iter().map(|s| face(s).map(points)).collect();
            let theirs: Vec<_> = soft.iter().map(|s| s.map(|s| s.0)).collect();
            if mine == theirs {
                for (s, (_, z)) in list.iter().zip(&soft).filter_map(|(s, t)| Some((s, (*t)?))) {
                    let (d, [across, down]) = (f32::from_bits(s[1]) as f64, [0, 1].map(|k| planes[s[0] as usize - 1][k] as f64));
                    let (part, unit) = if scene.view.flat { (scene.view.far, 1.0) } else { (z, d) };
                    over = over.max((scene.z_of(d) - z).abs() / part / (DEEP + WIDE * across.hypot(down) / unit));
                }
                continue;
            }
            let sorted = |mut v: Vec<_>| {
                v.sort();
                v
            };
            swapped += (sorted(mine) == sorted(theirs.clone())) as usize;
            others.push(([x, y], list.iter().map(face).collect::<Vec<_>>(), theirs));
        }
    }
    let (mut need, mut odd, mut left, mut judged) = (Needed::default(), 0, vec![], 0);
    for ([x, y], list, soft) in others.iter().step_by(others.len().div_ceil(judge).max(1)) {
        let at = DVec2::new(*x as f64 + 0.5, *y as f64 + 0.5);
        let near = scene.near(at);
        let solids: Vec<usize> = near.iter().copied().filter(|f| !scene.clear(*f)).collect();
        // The copy that judges has to say what e3d says.
        let solid = scene.sees(&solids, at);
        let copy: Vec<_> = [solid.map(|s| points(s.0))].into_iter().chain(scene.layers(&near, at, solid).into_iter().map(|f| Some(points(f)))).collect();
        odd += (copy != *soft) as usize;
        judged += 1;
        match scene.explained(&near, at, list[0], &list[1..].iter().map(|f| f.unwrap()).collect::<Vec<_>>()) {
            Ok(n) => need = Needed { aside: need.aside.max(n.aside), depth: need.depth.max(n.depth) },
            Err(why) => left.push(format!(r#"{{"at":[{x},{y}],"why":"{why}"}}"#)),
        }
    }
    Ok(format!(
        r#""samples":{},"covered":{covered},"surfaces":{surfaces},"most":{most},"other":{},"swapped":{swapped},"judged":{judged},"copy_wrong":{odd},"aside":{:.5},"depth":{:.3},"of_limit":{over:.3},"left":{},"which":[{}]"#,
        lists.len(),
        others.len(),
        need.aside,
        need.depth,
        left.len(),
        left.iter().take(3).cloned().collect::<Vec<_>>().join(",")
    ))
}
