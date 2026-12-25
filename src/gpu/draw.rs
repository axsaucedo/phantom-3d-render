//! Draws a scene on the GPU: blocks that are packed at once, tiles of them, and short pieces of work, since the same GPU draws the owner's screen.

use super::metal::{Buffer, Metal, Target};
use super::pack::{Block, Faces, Four, Part, cut_by, flat_scale};
use crate::draw::shapes::{Drawn, Shapes};
use crate::draw::texture::Picture;
use crate::draw::view::View;
use glam::DVec3;
use std::cell::RefCell;
use std::ops::Range;
use std::sync::Arc;

/// Samples along a side: what 32 bits can count well enough, and what is drawn at once.
const BLOCK: usize = 16384;
const TILE: usize = 2048;
/// The most triangles in a piece of work, and the most samples that they may cover together. No clock has a say, so the same command gives the same bytes.
const TRIANGLES: usize = 500_000;
const SAMPLES: f64 = 64e6;
/// The flag of a picture that cannot be decoded, as in draw.metal.
const BROKEN: u32 = 16;

pub struct Ask<'a> {
    pub shapes: &'a Shapes,
    pub view: &'a View,
    pub size: [usize; 2],
    /// Also the direction after smoothing and normal map.
    pub normals: bool,
    /// Only this pixel, as it is in the whole picture.
    pub only: Option<[usize; 2]>,
}

/// The surface at a pixel.
pub struct Seen<'a> {
    pub drawn: &'a Drawn,
    pub distance: f64,
    pub position: DVec3,
    pub face: DVec3,
    pub normal: [f32; 3],
}

/// `Tile` in draw.metal.
#[derive(Clone, Copy)]
#[repr(C)]
struct Tile {
    from: [f32; 2],
    depths: [f32; 2],
    scale: [f32; 2],
    shift: [f32; 2],
    origin: [u32; 2],
    wide: u32,
    normals: u32,
}

/// What stays from one picture to the next. Triangles do not, since they would grow stale.
struct Gpu {
    metal: Metal,
    texels: Buffer,
    pictures: Vec<Loaded>,
}

/// A picture and where it is in `Gpu::texels`, or why it is not. It is held, so no other can take its place in memory.
type Loaded = (Arc<Picture>, Result<[u32; 4], String>);

/// Gives `each` the column and the row of every pixel that sees something, in any order.
pub fn surfaces<'a>(ask: &Ask<'a>, each: impl FnMut([usize; 2], Seen<'a>)) -> Result<(), String> {
    thread_local!(static KEPT: RefCell<Option<Gpu>> = const { RefCell::new(None) });
    KEPT.with_borrow_mut(|kept| {
        let gpu = match kept {
            Some(gpu) => gpu,
            None => kept.insert(Gpu::new()?),
        };
        gpu.surfaces(ask, each)
    })
}

impl Gpu {
    fn new() -> Result<Gpu, String> {
        let mut source = include_str!("draw.metal").to_string();
        while let Some((before, (name, after))) = source.split_once("FAULT(").and_then(|(b, a)| Some((b, a.split_once(')')?))) {
            source = format!("{before}{}{after}", crate::fault(&format!("gpu_{name}")));
        }
        let metal = Metal::new(&source)?;
        Ok(Gpu { texels: metal.buffer::<u32>(&[])?, metal, pictures: vec![] })
    }

    /// Brings the pictures to the GPU, if they are not the ones that are there.
    fn load(&mut self, wanted: Vec<Arc<Picture>>) -> Result<(), String> {
        if wanted.len() == self.pictures.len() && wanted.iter().zip(&self.pictures).all(|(a, (b, _))| Arc::ptr_eq(a, b)) {
            return Ok(());
        }
        let mut texels = vec![];
        let pictures = wanted.into_iter().map(|p| (p.clone(), p.words(&mut texels))).collect();
        self.texels = self.metal.buffer(&texels)?;
        self.pictures = pictures;
        Ok(())
    }

    fn surfaces<'a>(&mut self, ask: &Ask<'a>, mut each: impl FnMut([usize; 2], Seen<'a>)) -> Result<(), String> {
        let (shapes, view) = (ask.shapes, ask.view);
        let mut wanted: Vec<Arc<Picture>> = vec![];
        for m in shapes.parts.iter().map(|p| &p.material) {
            for texture in cut_by(m).into_iter().chain(m.normal_texture.as_ref().filter(|_| ask.normals)) {
                if !wanted.iter().any(|w| Arc::ptr_eq(w, &texture.picture)) {
                    wanted.push(texture.picture.clone());
                }
            }
        }
        self.load(wanted)?;
        let place = |texture: &crate::draw::texture::Texture| {
            let number = self.pictures.iter().position(|(p, _)| Arc::ptr_eq(p, &texture.picture)).expect("all are loaded");
            (self.pictures[number].1.clone().unwrap_or([0, 0, 0, BROKEN]), number)
        };
        let (mut parts, mut uv, mut colors) = (vec![], vec![], vec![]);
        for part in &shapes.parts {
            let firsts: Vec<usize> = part.uv.iter().map(|set| (uv.len(), uv.extend_from_slice(set)).0).collect();
            parts.push(Part::new(part, ask.normals, &firsts, colors.len(), place));
            colors.extend_from_slice(&part.colors);
        }
        let bend = |i: usize| {
            let [normal, tangent] = [shapes.normals[i], shapes.tangents[i]].map(DVec3::normalize_or_zero);
            [normal.extend(0.0).as_vec4().to_array(), tangent.extend(shapes.hands[i]).as_vec4().to_array()]
        };
        let bends: Vec<[Four; 2]> = (0..if ask.normals { shapes.points.len() } else { 0 }).map(bend).collect();
        let (parts, uv, colors, bends) = (self.metal.buffer(&parts)?, self.metal.buffer(&uv)?, self.metal.buffer(&colors)?, self.metal.buffer(&bends)?);

        for from in corners(ask.size, BLOCK).filter(|from| holds(*from, BLOCK, ask.only)) {
            let block = Block { from, size: [0, 1].map(|i| (ask.size[i] - from[i]).min(BLOCK)), whole: ask.size };
            let faces = block.faces(shapes, view);
            let (tris, corners, numbers) = (self.metal.buffer(&faces.tris)?, self.metal.buffer(&faces.corners)?, self.metal.buffer(&faces.numbers)?);
            let buffers = [&tris, &parts, &uv, &colors, &self.texels, &bends, &corners, &numbers];
            self.block(ask, &block, &faces, &buffers, &mut each)?;
        }
        Ok(())
    }

    fn block<'a>(&self, ask: &Ask<'a>, block: &Block, faces: &Faces, buffers: &[&Buffer; 8], each: &mut impl FnMut([usize; 2], Seen<'a>)) -> Result<(), String> {
        let (view, size) = (ask.view, block.size.map(|s| s.min(TILE)));
        let mut target = self.metal.target(size, ask.normals, self.pictures.len())?;
        let pieces = pieces(&faces.samples, (size[0] * size[1]) as f64);
        // Where every picture is whole and no normal is asked for, there is nothing to work out.
        let terms = ask.normals || self.pictures.iter().any(|p| p.1.is_err());
        let only = ask.only.map(|p| [p[0] - block.from[0], p[1] - block.from[1]]);
        for (number, from) in corners(block.size, TILE).enumerate().filter(|(_, from)| holds(*from, TILE, only)) {
            // One pixel is drawn like the whole tile, so it sees what it sees there, but no other is asked about.
            let (origin, area) = match only {
                Some(p) => ([p[0] - from[0], p[1] - from[1]], [1, 1]),
                None => ([0, 0], [0, 1].map(|i| (block.size[i] - from[i]).min(TILE))),
            };
            let tile = self.tile(ask, block, from, size, origin, target.row);
            // The larger depth is the nearer one, but not in a flat view.
            let smaller = view.flat != crate::fault("gpu_farther");
            for (i, piece) in pieces.iter().enumerate().filter(|_| number != 1 || !crate::fault("gpu_tile")) {
                self.metal.fill(&mut target, &tile, buffers, piece.clone(), i == 0, smaller)?;
            }
            if terms {
                self.metal.terms(&mut target, &tile, &buffers[..6], area)?;
            }
            let at = |x: usize, y: usize| [block.from[0] + from[0] + x, block.from[1] + from[1] + y];
            for (x, y) in (origin[1]..origin[1] + area[1]).flat_map(|y| (origin[0]..origin[0] + area[0]).map(move |x| (x, y))) {
                if let Some(seen) = seen(ask, faces, &target, y * target.row + x, at(x, y)) {
                    each(at(x, y), seen);
                }
            }
        }
        let broken = target.marks().iter().zip(&self.pictures).find_map(|(mark, (picture, place))| Some((picture.number, place.as_ref().err().filter(|_| *mark > 0)?)));
        broken.map_or(Ok(()), |(number, why)| Err(format!("image {number} cannot be decoded: {why}")))
    }

    fn tile(&self, ask: &Ask, block: &Block, from: [usize; 2], size: [usize; 2], origin: [usize; 2], row: usize) -> Tile {
        let (view, [x, y], [w, h], [wide, high]) = (ask.view, from.map(|n| n as f64), size.map(|n| n as f64), block.size.map(|n| n as f64));
        let depths = if view.flat { [view.near, view.far].map(|z| z * flat_scale(view)) } else { [view.near / view.far, 1.0] };
        Tile {
            from: [x as f32, y as f32],
            depths: depths.map(|d| d as f32),
            scale: [wide / w, high / h].map(|n| n as f32),
            shift: [(wide - 2.0 * x - w) / w, (h - high + 2.0 * y) / h].map(|n| n as f32),
            origin: origin.map(|n| n as u32),
            wide: row as u32,
            normals: ask.normals.into(),
        }
    }
}

/// What the GPU says of a sample, and the rest as in `Frame::surface`.
fn seen<'a>(ask: &Ask<'a>, faces: &Faces, target: &Target, at: usize, [x, y]: [usize; 2]) -> Option<Seen<'a>> {
    let (number, depth) = (target.hits()[at * 2].checked_sub(1)? as usize, f64::from(f32::from_bits(target.hits()[at * 2 + 1])));
    let (shapes, view, (triangle, away)) = (ask.shapes, ask.view, faces.from[number]);
    let depth = if view.flat { depth / flat_scale(view) } else { view.near / depth };
    let triangle = &shapes.triangles[triangle];
    let [a, b, c] = triangle.points.map(|p| shapes.points[p as usize]);
    let (x, y) = view.at(ask.size[0], ask.size[1], x, y);
    Some(Seen {
        drawn: &shapes.parts[triangle.part as usize],
        distance: view.distance(x, y, depth),
        position: view.place(x, y, depth),
        face: (b - a).cross(c - a).normalize_or_zero() * if away { -1.0 } else { 1.0 },
        normal: if ask.normals { [0, 1, 2].map(|i| f32::from_bits(target.terms()[at * 3 + i])) } else { [0.0; 3] },
    })
}

/// The first sample of each square of so many a side.
fn corners(size: [usize; 2], side: usize) -> impl Iterator<Item = [usize; 2]> {
    (0..size[1]).step_by(side).flat_map(move |y| (0..size[0]).step_by(side).map(move |x| [x, y]))
}

/// Is this pixel in the square, or is no single one asked for?
fn holds(from: [usize; 2], side: usize, only: Option<[usize; 2]>) -> bool {
    only.is_none_or(|p| (0..2).all(|i| (from[i]..from[i] + side).contains(&p[i])))
}

/// Cuts the triangles into pieces of work, in their order. There is always one, which empties the tile.
fn pieces(samples: &[f64], tile: f64) -> Vec<Range<usize>> {
    let (mut out, mut start, mut sum) = (vec![], 0, 0.0);
    for (i, n) in samples.iter().enumerate() {
        if i - start == TRIANGLES || sum > SAMPLES {
            out.push(start..i);
            (start, sum) = (i, 0.0);
        }
        sum += n.min(tile);
    }
    out.push(start..samples.len());
    out
}
