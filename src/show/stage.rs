//! A scene whose time goes on, for the film and the pane.

use crate::scene::animate;
use crate::scene::commands::{Options, picture};
use crate::scene::world::World;
use crate::show::files;
use std::path::Path;

pub struct Stage {
    world: World,
    pub options: Options,
    /// Where on its clock the animation of `--play` starts, and how long it is.
    plays: Option<(f64, f64)>,
    /// Seconds since the start.
    clock: f64,
}

impl Stage {
    pub fn new(world: World, options: Options) -> Result<Stage, String> {
        let plays = match &options.play {
            Some(name) => {
                let (model, number) = animate::find(world.tree(), None, name)?;
                let long = world.tree().nodes[model].animations.as_ref().map_or(0.0, |all| all[number].seconds as f64);
                Some((options.time.unwrap_or(0.0), long))
            }
            None => None,
        };
        let mut out = Stage { world, options, plays, clock: 0.0 };
        out.play();
        Ok(out)
    }

    /// Goes on to so many seconds after the start, in one step. This is the only place where time goes on.
    pub fn go(&mut self, to: f64) -> Result<(), String> {
        let step = to - self.clock;
        if step > 0.0 {
            if !crate::fault("film_asleep") {
                self.world.step(step)?;
            }
            self.clock = to;
            self.play();
        }
        Ok(())
    }

    /// The moment of `--play` that belongs to the clock. Without it a time stays as it was given, and is refused with the first picture.
    fn play(&mut self) {
        if let Some((start, long)) = self.plays {
            let time = start + self.clock;
            self.options.time = Some(if long > 0.0 && !crate::fault("film_loop") { time.rem_euclid(long) } else { time });
        }
    }

    /// Does anything change as time goes on?
    pub fn lives(&self) -> bool {
        self.plays.is_some() || self.world.moves()
    }

    /// How long the animation of `--play` is.
    pub fn long(&self) -> Option<f64> {
        self.plays.map(|p| p.1)
    }

    /// The moment that is shown: on the clock of the animation of `--play`, or else since the start.
    pub fn time(&self) -> f64 {
        self.options.time.filter(|_| self.plays.is_some()).unwrap_or(self.clock)
    }

    /// Goes on to the next whole hundredth, so that somebody who reads the time can draw the same picture. Gives the seconds since the start.
    pub fn round(&mut self) -> Result<f64, String> {
        let time = self.time();
        let round = (time * 100.0).ceil() / 100.0;
        self.go(self.clock + round - time)?;
        if let Some((_, long)) = self.plays {
            // To the last bit, and at the end the loop is its first pose again.
            self.options.time = Some(if round < long { round } else { 0.0 });
        }
        Ok(self.clock)
    }

    /// Refuses an output that the scene was read from.
    pub fn spare(&self, to: &Path) -> Result<(), String> {
        files::spare(to, &self.world.tree().files)
    }

    pub fn picture(&self) -> Result<Vec<u8>, String> {
        picture(self.world.tree(), &self.options)
    }
}
