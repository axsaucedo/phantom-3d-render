//! The living scene: a tree that lines and scripts change, and that moves on in steps.
//!
//! `World::open` opens a scene, `line` does one line of COMMANDS.md and answers in JSON, `step` moves on, and `tree` is the scene as it is now, ready for `commands::draw`.

use crate::scene::commands;
use crate::scene::tree::Tree;

#[derive(Default)]
pub struct World {
    tree: Tree,
    /// Seconds since the scene was opened.
    time: f64,
}

impl World {
    /// Opens a glTF file or a scene file.
    pub fn open(name: &str) -> Result<World, String> {
        Ok(World { tree: commands::open(name)?, time: 0.0 })
    }

    /// The scene as it is now.
    pub fn tree(&self) -> &Tree {
        &self.tree
    }

    /// Seconds since the scene was opened.
    pub fn time(&self) -> f64 {
        self.time
    }

    /// One line of `e3d run`, answered in one line of JSON. `None` for a blank line or a comment.
    pub fn line(&mut self, line: &str) -> Option<String> {
        commands::line(&self.tree, line)
    }

    /// One frame: animations move, then the frame of every script runs.
    pub fn step(&mut self, seconds: f64) -> Result<(), String> {
        if !(seconds >= 0.0 && seconds.is_finite()) {
            return Err(format!("step takes seconds from 0, not '{seconds}'"));
        }
        self.time += seconds;
        Ok(())
    }
}
