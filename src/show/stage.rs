//! A scene whose time goes on, for the film and the pane.

use crate::scene::animate;
use crate::scene::commands::{Options, picture};
use crate::scene::tree::Tree;

pub struct Stage {
    pub tree: Tree,
    pub options: Options,
    /// Where on its clock the animation starts, and how long it is. `None` if nothing plays.
    plays: Option<(f64, f64)>,
}

impl Stage {
    pub fn new(tree: Tree, options: Options) -> Result<Stage, String> {
        let plays = match &options.play {
            Some(name) => Some((options.time.unwrap_or(0.0), animate::find(&tree, name)?.seconds as f64)),
            None => None,
        };
        let mut out = Stage { tree, options, plays };
        // Without an animation a time stays where it was given, and is refused with the first picture.
        if plays.is_some() {
            out.go(0.0);
        }
        Ok(out)
    }

    /// The scene as it is so many seconds after its start. This is the only place where time goes on.
    pub fn go(&mut self, seconds: f64) {
        if let Some((start, long)) = self.plays {
            let time = start + seconds;
            self.options.time = Some(if long > 0.0 && !crate::fault("film_loop") { time.rem_euclid(long) } else { time });
        }
    }

    /// How long the animation is, if one plays.
    pub fn long(&self) -> Option<f64> {
        self.plays.map(|p| p.1)
    }

    /// Takes the time back to a whole hundredth, so that somebody who reads it can draw the same picture. Gives how far that was.
    pub fn round(&mut self) -> f64 {
        let time = self.options.time.unwrap_or(0.0);
        let round = (time * 100.0).floor() / 100.0;
        self.options.time = self.options.time.map(|_| round);
        time - round
    }

    pub fn picture(&self) -> Result<Vec<u8>, String> {
        picture(&self.tree, &self.options)
    }
}
