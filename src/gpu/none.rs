//! What stands for metal.rs on systems without Metal: the same names, so that the rest stays as it is, and a `Metal` that nobody ever gets.

use std::ops::Range;

pub enum Metal {}
pub enum Buffer {}

pub struct Target {
    none: Metal,
    pub row: usize,
}

#[expect(dead_code, reason = "nobody is there to read it")]
pub struct Pass<'a> {
    pub buffers: &'a [&'a Buffer],
    pub triangles: Range<usize>,
    pub first: bool,
    pub smaller: bool,
    pub layer: bool,
    pub onto: usize,
    pub size: [usize; 2],
}

impl Target {
    pub fn hits(&self) -> &[u32] {
        match self.none {}
    }

    pub fn out(&self) -> &[u32] {
        match self.none {}
    }

    pub fn marks(&self) -> &[u32] {
        match self.none {}
    }

    pub fn clear(&mut self, _: usize) {
        match self.none {}
    }
}

impl Metal {
    pub fn new(_: &str, _: [&str; 3]) -> Result<Metal, String> {
        Err("there is no GPU that can be used: --gpu needs a Mac".into())
    }

    pub fn buffer<T: Copy>(&self, _: &[T]) -> Result<Buffer, String> {
        match *self {}
    }

    pub fn words(&self, _: usize, _: impl FnOnce(&mut [u32])) -> Result<Buffer, String> {
        match *self {}
    }

    pub fn target(&self, _: [usize; 2], _: usize, _: usize, _: bool) -> Result<Target, String> {
        match *self {}
    }

    pub fn fill<T: Copy>(&self, _: &mut Target, _: &T, _: Pass) -> Result<(), String> {
        match *self {}
    }

    pub fn run<T: Copy>(&self, _: usize, _: &mut Target, _: usize, _: &T, _: &[&Buffer], _: [usize; 2]) -> Result<(), String> {
        match *self {}
    }
}
