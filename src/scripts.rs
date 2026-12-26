//! Scripts: what a node does by itself. A new one is a type with `Script` here and a line in `make`.

use crate::scene::file::numbers;
use crate::scene::tree::Place;
use glam::{DMat4, DQuat};

/// Called when its node comes into the tree, is ready, in every frame, and when it leaves. All four may be left out.
pub trait Script {
    fn enter(&mut self, _me: &mut Me) {}
    fn ready(&mut self, _me: &mut Me) {}
    fn frame(&mut self, _me: &mut Me, _seconds: f64) {}
    fn exit(&mut self, _me: &mut Me) {}
}

/// The node of a script, as it is during one callback. A script holds nothing else of the tree, so it cannot break it.
pub struct Me {
    pub path: String,
    /// Where the node is, seen from its parent. A script may change it.
    pub place: Place,
    pub(crate) asked: Vec<String>,
    pub(crate) logged: bool,
}

impl Me {
    /// Asks for a line of `e3d run`. It runs right after the callback, before anything else happens.
    pub fn ask(&mut self, line: &str) {
        self.asked.push(line.into());
    }

    /// Puts this callback into the log.
    pub fn log(&mut self) {
        self.logged = true;
    }
}

/// The script of this name with these keys.
pub fn make(name: &str, keys: &[(String, String)]) -> Result<Box<dyn Script>, String> {
    match name {
        "spin" => {
            let mut speed = 90.0;
            for (key, value) in keys {
                speed = match (key.as_str(), numbers(value).as_deref()) {
                    ("speed", Some([speed])) => *speed,
                    ("speed", _) => return Err(format!("speed takes degrees a second, not '{value}'")),
                    _ => return Err(format!("spin has no key {key}")),
                };
            }
            Ok(Box::new(Spin { speed }))
        }
        "probe" => {
            let (mut on, mut line) = (None, None);
            for (key, value) in keys {
                match key.as_str() {
                    "on" => on = Some(["enter", "ready", "frame", "exit"].into_iter().find(|w| w == value).ok_or(format!("on takes enter, ready, frame or exit, not '{value}'"))?),
                    "do" => line = Some(value.clone()),
                    _ => return Err(format!("probe has no key {key}")),
                }
            }
            if on.is_some() != line.is_some() {
                return Err("probe takes on and do together".into());
            }
            Ok(Box::new(Probe { waits: on.zip(line) }))
        }
        _ => Err(format!("there is no script {name}; there are spin and probe")),
    }
}

/// Turns its node about its own Y axis.
struct Spin {
    /// Degrees a second.
    speed: f64,
}

impl Script for Spin {
    fn frame(&mut self, me: &mut Me, seconds: f64) {
        let angle = self.speed * seconds;
        // A step of almost for ever could turn it by no number at all.
        let by = DQuat::from_rotation_y(if angle.is_finite() { angle.to_radians() } else { 0.0 });
        match &mut me.place {
            Place::Parts { turn, .. } => *turn *= by,
            Place::Matrix { all, turn } => (*all, *turn) = (*all * DMat4::from_quat(by), *turn * by),
        }
    }
}

/// Logs each callback, and runs a line the first time that one of them comes.
struct Probe {
    waits: Option<(&'static str, String)>,
}

impl Probe {
    fn called(&mut self, what: &str, me: &mut Me) {
        me.log();
        if let Some((_, line)) = self.waits.take_if(|(on, _)| *on == what) {
            me.ask(&line);
        }
    }
}

impl Script for Probe {
    fn enter(&mut self, me: &mut Me) {
        self.called("enter", me);
    }

    fn ready(&mut self, me: &mut Me) {
        self.called("ready", me);
    }

    fn frame(&mut self, me: &mut Me, _seconds: f64) {
        self.called("frame", me);
    }

    fn exit(&mut self, me: &mut Me) {
        self.called("exit", me);
    }
}
