//! Draws one triangle for each line on stdin and answers each with one line of JSON. check.py compares the result with e3d.
//!
//! OUT WIDTH HEIGHT FAULT SINGLE|DOUBLE, then the three corners, the eye, the point it looks at and the fov: 16 numbers.
//! OUT gets four 32 bit numbers for each pixel: distance, shares of the second and third corner, and more than 0 where it is hit.

mod gpu;

use std::time::Instant;

type V = [f64; 3];

fn dot(a: V, b: V) -> f64 {
    a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
}

fn cross(a: V, b: V) -> V {
    [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]
}

fn minus(a: V, b: V) -> V {
    [a[0] - b[0], a[1] - b[1], a[2] - b[2]]
}

fn unit(a: V) -> V {
    a.map(|x| x / dot(a, a).sqrt())
}

fn main() {
    // A number that is new each time gets past the store of compiled shaders that macOS keeps.
    let mark = std::env::args().nth(1).unwrap_or("1.0".into());
    let (mut gpu, times) = gpu::Gpu::new(&mark).unwrap_or_else(|e| {
        eprintln!("triangle: {e}");
        std::process::exit(1)
    });
    println!("{times}");
    for line in std::io::stdin().lines() {
        let line = line.unwrap();
        let words: Vec<&str> = line.split_whitespace().collect();
        let [out, width, height, fault, sides, numbers @ ..] = &words[..] else { panic!("too few words") };
        let (width, height): (usize, usize) = (width.parse().unwrap(), height.parse().unwrap());
        let n: Vec<f64> = numbers.iter().map(|w| w.parse().unwrap()).collect();
        let point = |i: usize| [n[i * 3], n[i * 3 + 1], n[i * 3 + 2]];

        // As in e3d: moved to the eye in 64 bits, and only then made 32.
        let eye = point(3);
        let forward = unit(minus(point(4), eye));
        let right = unit(cross(forward, [0.0, 1.0, 0.0]));
        let up = cross(right, forward);
        let tall = (n[15].to_radians() / 2.0).tan();
        let near = 0.001;
        let (w, h) = (width as f64, height as f64);
        let wide = tall * w / h;
        let mut seen = [0, 1, 2].map(|i| minus(point(i), eye)).map(|p| [dot(p, right), dot(p, up), dot(p, forward)]);
        if *fault == "corner" {
            seen[0][0] += 0.1 * 2.0 * wide / w * seen[0][2];
        }
        // Places are counted from a pixel by the first corner. Counted from the corner of the picture, a thin triangle loses digits in 32 bits.
        let [x, y, z] = seen[0];
        let from = if z > near { [((x / z / wide + 1.0) * w / 2.0).round().clamp(0.0, w), ((1.0 - y / z / tall) * h / 2.0).round().clamp(0.0, h)] } else { [0.0; 2] };
        let corners = [0, 1, 2].map(|i| {
            let [x, y, z] = seen[i];
            // The plane through the eye and the other two corners, for a pixel's place counted in pixels.
            let e = cross(seen[(i + 1) % 3], seen[(i + 2) % 3]);
            let hardware = if *fault == "hardware" { 1.0 } else { 0.0 };
            // The depth of the GPU is near / z, so that nothing is too far away.
            let [across, down] = [e[0] * 2.0 * wide / w, -e[1] * 2.0 * tall / h];
            let start = e[1] * tall - e[0] * wide + e[2] + across * from[0] + down * from[1];
            [x / wide, y / tall, near, z, x, y, z, hardware, across, down, start, if i < 2 { from[i] } else { 0.0 }]
        });

        let start = Instant::now();
        gpu.draw(&corners.map(|c| c.map(|x| x as f32)), width, height, *sides == "SINGLE", fault);
        let drawn = start.elapsed();
        let start = Instant::now();
        let mut pixels = gpu.read(width, height);
        let read = start.elapsed();
        if *fault == "flip" {
            pixels = pixels.chunks(width).rev().flatten().copied().collect();
        }
        if *out != "-" {
            std::fs::write(out, pixels.iter().flatten().flat_map(|x| x.to_le_bytes()).collect::<Vec<u8>>()).unwrap();
        }
        println!("{{\"draw_ms\":{:.3},\"read_ms\":{:.3}}}", drawn.as_secs_f64() * 1e3, read.as_secs_f64() * 1e3);
    }
}
