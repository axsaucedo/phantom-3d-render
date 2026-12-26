//! How different two pictures look: LDR-FLIP, written from the formulas of Andersson and others, "FLIP: A Difference Evaluator for Alternating Images", 2020.
//!
//! Both pictures are blurred as the eye blurs them from a distance, and their colours compared. Edges and points count more.

use crate::draw::texture::{linear, over_black};
use crate::show::{files, look};
use glam::{DMat3, DVec3};
use rayon::prelude::*;
use std::f64::consts::PI;
use std::path::{Path, PathBuf};

/// Pixels in one degree of what is seen: a screen of 0.7 metres with 3840 pixels, from 0.7 metres away.
const DEGREE: f64 = 67.0;

pub struct Compared {
    pub flip: f64,
    pub max: f64,
    pub same: bool,
    pub width: usize,
    pub height: usize,
}

impl Compared {
    pub fn json(&self) -> String {
        format!(r#"{{"flip":{},"max":{},"same":{},"size":[{},{}]}}"#, self.flip as f32, self.max as f32, self.same, self.width, self.height)
    }
}

/// Compares two files, and writes the picture of their difference to `to`.
pub fn compare(a: &str, b: &str, to: Option<&Path>) -> Result<Compared, String> {
    let read = |name: &str| {
        let bytes = std::fs::read(name).map_err(|e| format!("cannot read {name}: {e}"))?;
        over_black(&bytes).map_err(|e| format!("{name} is no PNG that can be read: {e}"))
    };
    let names = [a, b].map(PathBuf::from);
    let ((width, height, a), (w, h, b)) = (read(a)?, read(b)?);
    if (width, height) != (w, h) {
        return Err(format!("the pictures have different sizes: {width}x{height} and {w}x{h}"));
    }
    let values = flip(&a, &b, width);
    if let Some(to) = to {
        files::spare(to, &names)?;
        let pixels: Vec<u8> = values.iter().flat_map(|v| look::difference(*v)).collect();
        files::png(to, width, height, &pixels)?;
    }
    let (sum, max) = values.iter().fold((0.0, 0.0f64), |(sum, max), v| (sum + v, max.max(*v)));
    Ok(Compared { flip: sum / values.len() as f64, max, same: a == b, width, height })
}

/// The FLIP value of each pixel, from 0 to 1.
fn flip(a: &[[u8; 3]], b: &[[u8; 3]], width: usize) -> Vec<f64> {
    let xyz = xyz();
    let ([colors_a, marks_a], [colors_b, marks_b]) = (seen(a, width, xyz), seen(b, width, xyz));
    // The largest difference there is counts as that of green and blue.
    let most = apart(lab(xyz * DVec3::Y), lab(xyz * DVec3::Z));
    let each = |i: usize| {
        let far = apart(colors_a[i], colors_b[i]);
        // Differences up to 0.4 of the largest take 0.95 of the scale, the rest is pressed into what is left.
        let color = if far < 0.4 * most { far * 0.95 / (0.4 * most) } else { 0.95 + (far - 0.4 * most) / (0.6 * most) * 0.05 };
        let mark = (marks_a[i] - marks_b[i]).abs().max_element();
        let mark = if crate::fault("flip_edges") { 0.0 } else { (mark / 2f64.sqrt()).sqrt() };
        color.powf(1.0 - mark)
    };
    (0..a.len()).into_par_iter().map(each).collect()
}

/// From linear sRGB to XYZ, divided by the XYZ of white.
fn xyz() -> DMat3 {
    let of = |x: f64, y: f64| DVec3::new(x / y, 1.0, (1.0 - x - y) / y);
    let (primaries, white) = (DMat3::from_cols(of(0.64, 0.33), of(0.3, 0.6), of(0.15, 0.06)), of(0.3127, 0.329));
    DMat3::from_diagonal(1.0 / white) * primaries * DMat3::from_diagonal(primaries.inverse() * white)
}

/// For each pixel its colour as the eye sees it, in Lab, and how much of an edge (x) and of a point (y) it is.
fn seen(picture: &[[u8; 3]], width: usize, xyz: DMat3) -> [Vec<DVec3>; 2] {
    let degree = if crate::fault("flip_degree") { 60.0 } else { DEGREE };
    // Brightness, red against green, and blue against yellow: the eye blurs each in its own way.
    let opponent: Vec<DVec3> = picture
        .par_iter()
        .map(|p| {
            let c = xyz * DVec3::from(p.map(|c| linear(f64::from(c) / 255.0)));
            DVec3::new(116.0 * c.y - 16.0, 500.0 * (c.x - c.y), 200.0 * (c.y - c.z))
        })
        .collect();

    // Two bells for each, of a height and a width. Only blue against yellow uses the second.
    let bells = [(DVec3::new(1.0, 1.0, 34.1), DVec3::new(0.0047, 0.0053, 0.04)), (DVec3::new(0.0, 0.0, 13.5), DVec3::new(1e-5, 1e-5, 0.025))];
    let reach = (3.0 * (0.04 / (2.0 * PI * PI)).sqrt() * degree).ceil() as i64;
    let [wide, narrow] = bells.map(|(_, b)| (-reach..=reach).map(|i| (-(PI * i as f64 / degree).powi(2) / b).exp()).collect::<Vec<DVec3>>());
    let sum = |kernel: &[DVec3]| kernel.iter().sum::<DVec3>();
    let weight = |(a, b): (DVec3, DVec3), kernel: &[DVec3]| a * (PI / b).powf(0.5) * sum(kernel) * sum(kernel);
    let weights = [weight(bells[0], &wide), weight(bells[1], &narrow)];
    let blur = |kernel: &[DVec3]| {
        let kernel: Vec<DVec3> = kernel.iter().map(|k| *k / sum(kernel)).collect();
        down(&across(&opponent, width, &kernel), width, &kernel)
    };
    let (first, second, all, back) = (blur(&wide), blur(&narrow), weights[0] + weights[1], xyz.inverse());
    let colors = (0..picture.len()).into_par_iter().map(|i| {
        let c = if crate::fault("flip_filter") { opponent[i] } else { (first[i] * weights[0] + second[i] * weights[1]) / all };
        let y = (c.x + 16.0) / 116.0;
        // The blur can leave what a screen can show.
        lab(xyz * (back * DVec3::new(y + c.y / 500.0, y, y - c.z / 200.0)).clamp(DVec3::ZERO, DVec3::ONE))
    });

    // An edge is the first derivative of a bell and a point the second. Each is made so that its two signs weigh 1.
    let sigma = 0.5 * 0.082 * degree;
    let reach = (3.0 * sigma).ceil() as i64;
    let bell = |i: i64| (-((i * i) as f64) / (2.0 * sigma * sigma)).exp();
    let even = |of: &dyn Fn(i64) -> f64| {
        let (more, less) = (-reach..=reach).map(of).fold((0.0, 0.0), |(m, l), v| (m + v.max(0.0), l - v.min(0.0)));
        (-reach..=reach).map(|i| of(i) / if of(i) > 0.0 { more } else { less.max(1e-300) }).collect::<Vec<f64>>()
    };
    let (bell, edge, point) = (even(&bell), even(&|i| -i as f64 * bell(i)), even(&|i| ((i * i) as f64 / (sigma * sigma) - 1.0) * bell(i)));
    let three = |x: &[f64], y: &[f64], z: &[f64]| (0..x.len()).map(|i| DVec3::new(x[i], y[i], z[i])).collect::<Vec<DVec3>>();
    let bright: Vec<DVec3> = opponent.iter().map(|c| DVec3::splat((c.x + 16.0) / 116.0)).collect();
    let rows = across(&bright, width, &three(&bell, &edge, &point));
    let (one, two) = (down(&rows, width, &three(&edge, &bell, &bell)), down(&rows, width, &three(&point, &bell, &bell)));
    let marks = one.iter().zip(&two).map(|(e, p)| DVec3::new(e.x.hypot(e.y), p.x.hypot(e.z), 0.0));
    [colors.collect(), marks.collect()]
}

/// Lab, with less colour where it is dark, as Hunt found.
fn lab(xyz: DVec3) -> DVec3 {
    let c = DVec3::from(xyz.to_array().map(|t| if t > (6.0f64 / 29.0).powi(3) { t.cbrt() } else { t * (29.0f64 / 6.0).powi(2) / 3.0 + 4.0 / 29.0 }));
    let bright = 116.0 * c.y - 16.0;
    DVec3::new(bright, 0.01 * bright * 500.0 * (c.x - c.y), 0.01 * bright * 200.0 * (c.y - c.z))
}

/// How far two colours are apart: brightness in a straight line, the other two as the crow flies.
fn apart(a: DVec3, b: DVec3) -> f64 {
    let d = a - b;
    (d.x.abs() + d.y.hypot(d.z)).powf(0.7)
}

/// Each pixel becomes the sum of those beside it in its row, times `kernel`. Past the edge the last pixel goes on.
fn across(plane: &[DVec3], width: usize, kernel: &[DVec3]) -> Vec<DVec3> {
    let reach = kernel.len() as i64 / 2;
    let one = |i: usize| {
        let (row, x) = (i / width * width, (i % width) as i64);
        kernel.iter().zip(x - reach..).map(|(k, x)| *k * plane[row + x.clamp(0, width as i64 - 1) as usize]).sum()
    };
    (0..plane.len()).into_par_iter().with_min_len(4096).map(one).collect()
}

/// The same with those above and below it.
fn down(plane: &[DVec3], width: usize, kernel: &[DVec3]) -> Vec<DVec3> {
    let (reach, height) = (kernel.len() as i64 / 2, (plane.len() / width) as i64);
    let one = |i: usize| {
        let (y, x) = ((i / width) as i64, i % width);
        kernel.iter().zip(y - reach..).map(|(k, y)| *k * plane[y.clamp(0, height - 1) as usize * width + x]).sum()
    };
    (0..plane.len()).into_par_iter().with_min_len(4096).map(one).collect()
}
