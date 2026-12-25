//! A file that the terminal reads and that is only memory for us, so pictures do not go to the disk. The one place outside the GPU with unsafe code.
#![allow(unsafe_code)]

use memmap2::MmapMut;
use std::fs::File;
use std::io::{Result, Write};
use std::path::Path;

pub struct Shared {
    file: File,
    map: Option<MmapMut>,
    /// How much of the file has its place on the disk.
    long: usize,
}

impl Shared {
    pub fn new(path: &Path) -> Result<Shared> {
        let file = File::options().read(true).append(true).create_new(true).open(path)?;
        Ok(Shared { file, map: None, long: 0 })
    }

    /// Puts bytes at the front. The file grows for them and never gets shorter, since a page that is cut off ends whoever has it mapped.
    pub fn put(&mut self, bytes: &[u8]) -> Result<()> {
        if self.long < bytes.len() {
            self.map = None;
            // Written once, so that a full disk is an error here. A hole that finds no place later would end the program.
            self.file.write_all(&vec![0; bytes.len() - self.long])?;
            self.long = bytes.len();
        }
        let map = match &mut self.map {
            Some(map) => map,
            // SAFETY: the file is new, in a folder that only its owner may enter, and nobody makes it shorter.
            none => none.insert(unsafe { MmapMut::map_mut(&self.file) }?),
        };
        map[..bytes.len()].copy_from_slice(bytes);
        Ok(())
    }
}
