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
