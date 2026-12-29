//! The living scene: a tree that lines and scripts change, and that moves on in steps.
//!
//! `World::open` opens a scene, `line` does one line of COMMANDS.md and answers in JSON, `step` moves on, and `tree` is the scene as it is now, ready for `commands::draw`.
//!
//! The order of the callbacks is Godot's. A change is refused before anything has happened, or it is done to its end.

use crate::load::read::{self, Target};
use crate::scene::commands::{self, Options, is_gltf};
use crate::scene::file::{carried, new, pairs, quote, relative, set, words, written};
use crate::scene::tree::{Place, Tree, degrees_of, turn_of};
use crate::scripts::{self, Me, Script};
use crate::show::files;
use crate::show::look::short;
use glam::{DMat3, DMat4, DQuat, DVec3, DVec4};
use serde_json::Value;
use std::collections::{HashMap, HashSet, VecDeque};
use std::path::{Component, Path, PathBuf};
use std::sync::Arc;

#[derive(Default)]
pub struct World {
    tree: Tree,
    /// The scene file that all began with, onto which it may be saved, and what was in it when we last read or wrote it.
    opened: Option<(PathBuf, String)>,
    /// What the tree does not know about its nodes, by the same numbers.
    lives: Vec<Life>,
    /// Seconds since the scene was opened.
    time: f64,
    /// What happened since the last answer, each in JSON.
    log: Vec<String>,
    /// How many passes of callbacks are under way, one inside the other.
    passes: usize,
    /// Lines that wait for the end of the outermost pass, with the path of who asked.
    waiting: VecDeque<(String, String, Arc<Origin>)>,
    /// The tops of the branches that are leaving right now.
    leaving: Vec<usize>,
    /// Where moved nodes go once they have left: the new parent has to stay, and the name in it free.
    awaited: Vec<(usize, String)>,
    /// The tops of the branches that have left. A pass may still hold their numbers, so they are emptied after it.
    gone: Vec<usize>,
}

#[derive(Default)]
struct Life {
    /// Its enter has come, and its exit has not.
    inside: bool,
    /// The ready pass has reached it, so what is added to it now becomes ready at once.
    reached: bool,
    /// It was ready once.
    ready: bool,
    /// How often it entered. A node that was moved is not the one that a frame has on its list.
    visits: usize,
    /// How many passes go through its children right now.
    locked: usize,
    scripts: Vec<Put>,
    play: Option<Play>,
    /// The turn of a node of our own in degrees, from which its place is made. Saved, they give back every bit.
    degrees: DVec3,
    /// Of a model: its file, and whether its name was a whole path.
    file: Option<(PathBuf, bool)>,
    /// It came with the file of a model, along with this many scripts and maybe an animation that plays.
    given: Option<(usize, bool)>,
    /// What a scene file cannot say about a node that was given: it was changed, or the one of this path is not below it any more.
    changed: bool,
    lost: Option<String>,
}

/// A script on a node.
struct Put {
    script: Box<dyn Script>,
    name: String,
    keys: Vec<(String, String)>,
    origin: Arc<Origin>,
    entered: bool,
    ready: bool,
}

/// An animation that plays.
struct Play {
    name: String,
    number: usize,
    once: bool,
    given: bool,
    time: f64,
    /// What each channel moves, without the animation.
    rest: Vec<(Place, Vec<f64>)>,
}

/// Where a line comes from: `run`, or a scene file.
#[derive(Default)]
struct Origin {
    /// Files are found from here.
    folder: PathBuf,
    /// This scene file and all that it is a part of.
    files: Vec<PathBuf>,
    /// The model that this file is, below which its paths start.
    top: Option<usize>,
}

#[derive(Clone, Copy, PartialEq)]
enum When {
    Enter,
    Ready,
    Frame,
    Exit,
}

enum Answer {
    Done,
    Stepped,
    Whole(String),
}

/// A step of a pass through a branch.
enum Go {
    In(usize),
    Out(usize),
}

impl World {
    /// Opens a glTF file or a scene file.
    pub fn open(name: &str) -> Result<World, String> {
        let (path, mut world) = (Path::new(name), World::default());
        if is_gltf(path) {
            let stem = path.file_stem().unwrap_or_default().to_string_lossy();
            world.add(&["add".into(), stem.into(), "model".into(), format!("file={name}")], &Arc::default())?;
        } else {
            let said = text(path)?;
            world.read(path, None, &Origin::default())?;
            world.opened = path.canonicalize().ok().map(|path| (path, said));
        }
        world.pass(|w| w.enter(&w.tree.roots.clone()));
        Ok(world)
    }

    /// The scene as it is now.
    pub fn tree(&self) -> &Tree {
        &self.tree
    }

    /// Does anything play, or has any node a script? Then the next step may change the scene.
    pub fn moves(&self) -> bool {
        self.lives.iter().any(|life| life.inside && (life.play.is_some() || !life.scripts.is_empty()))
    }

    /// Seconds since the scene was opened.
    pub fn time(&self) -> f64 {
        // Steps of 0.1 do not sum up exactly, and nobody wants to read that.
        let round = (self.time * 1e12).round() / 1e12;
        if round.is_finite() { round } else { self.time }
    }

    /// One line of `e3d run`, answered in one line of JSON. `None` for a blank line or a comment.
    pub fn line(&mut self, line: &str) -> Option<String> {
        let line = line.trim();
        if line.is_empty() || line.starts_with('#') {
            return None;
        }
        self.log.clear();
        Some(match self.answer(line, &Arc::default(), None) {
            Ok(Answer::Whole(text)) => text,
            Ok(done) => self.told(matches!(done, Answer::Stepped)),
            Err(why) => commands::error(&why),
        })
    }

    /// That all went well, with what scripts said since the last answer.
    pub fn told(&mut self, stepped: bool) -> String {
        let time = if stepped { format!(r#","time":{}"#, self.time()) } else { String::new() };
        let log = if self.log.is_empty() { String::new() } else { format!(r#","log":[{}]"#, std::mem::take(&mut self.log).join(",")) };
        format!(r#"{{"ok":true{time}{log}}}"#)
    }

    /// One frame: animations move, then the frame of every script runs.
    pub fn step(&mut self, seconds: f64) -> Result<(), String> {
        if !(seconds >= 0.0 && seconds.is_finite()) {
            return Err(format!("step takes seconds from 0, not '{seconds}'"));
        }
        if !(self.time + seconds).is_finite() {
            return Err("after this step the time would be no number any more".into());
        }
        self.log.clear();
        self.time += seconds;
        for node in 0..self.lives.len() {
            if let Some(play) = &mut self.lives[node].play {
                play.time += seconds;
                self.pose(node);
            }
        }
        // Who is in the frame is settled before any of it runs.
        let mut frame: Vec<(usize, usize, usize)> = self.tree.order().into_iter().map(|n| (n, self.lives[n].visits, self.lives[n].scripts.len())).filter(|f| f.2 > 0).collect();
        self.pass(|w| {
            let mut next = 0;
            while let Some((node, visits, scripts)) = frame.get(next).copied() {
                next += 1;
                if w.lives[node].inside && w.lives[node].visits == visits {
                    w.call(node, When::Frame, scripts, seconds);
                }
                if crate::fault("frame_new") {
                    let new = w.tree.order().into_iter().filter(|n| !w.lives[*n].scripts.is_empty() && !frame.iter().any(|f| f.0 == *n)).collect::<Vec<_>>();
                    frame.extend(new.iter().map(|n| (*n, w.lives[*n].visits, w.lives[*n].scripts.len())));
                }
            }
        });
        Ok(())
    }

    // ---- Lines.

    /// Does a line. `asker` is the path of the node whose script asks, if one does.
    fn answer(&mut self, line: &str, origin: &Arc<Origin>, asker: Option<&str>) -> Result<Answer, String> {
        let line = line.trim();
        let mut words = words(line)?;
        // It goes first, so that it is never the name of a file, and the rest reads as it does without it.
        let mut gpu = false;
        if words.first().is_some_and(|w| ["draw", "raw", "at", "save"].contains(&w.as_str())) {
            gpu = words.iter().any(|w| w == "gpu");
            words.retain(|w| w != "gpu");
            if words.iter().any(|w| w.starts_with("gpu=")) {
                return Err("gpu takes no value".into());
            }
        }
        let words = words;
        let command = words.first().map_or("", |w| w);
        let usage = |takes: &str| Err(format!("{command} takes {takes}"));
        match (command, &words[words.len().min(1)..]) {
            ("later", rest) => {
                let after = line.split_once(char::is_whitespace).map_or("", |(_, after)| after.trim());
                if rest.is_empty() || after.is_empty() {
                    return usage("a line");
                }
                if self.passes == 0 || crate::fault("later_now") {
                    // A scene may hold any number of them in a row, so they all go at once and not one inside the other.
                    let row = words.iter().take_while(|w| *w == "later").count();
                    let after = (1..row).try_fold(after, |line, _| line.split_once(char::is_whitespace).map(|(_, after)| after.trim_start()));
                    return after.map_or_else(|| usage("a line"), |after| self.answer(after, origin, asker));
                }
                self.waiting.push_back((asker.unwrap_or_default().into(), after.into(), origin.clone()));
            }
            ("add", _) => {
                let node = self.add(&words, origin)?;
                self.pass(|w| w.enter(&[node]));
            }
            ("script", _) => {
                let node = self.script(&words, origin)?;
                // It does alone what its node has behind it.
                self.pass(|w| {
                    for (when, there) in [(When::Enter, w.lives[node].inside), (When::Ready, w.lives[node].ready)] {
                        if there {
                            w.call(node, when, usize::MAX, 0.0);
                        }
                    }
                });
            }
            ("play", _) => self.play(&words, origin)?,
            ("stop", [path]) => {
                let node = self.find(path, origin)?;
                if self.lives[node].play.is_none() {
                    return Err(format!("nothing plays on {path}"));
                }
                self.stop(node);
            }
            ("stop", _) => return usage("a PATH"),
            ("set", [path, keys @ ..]) if !keys.is_empty() => self.set(path, &pairs(keys)?, origin)?,
            ("set", _) => return usage("a PATH and KEY=VALUE..."),
            ("move", [path, to, keep @ ..]) if keep.is_empty() || keep == ["keep"] => {
                let (node, to) = (self.find(path, origin)?, self.find(to, origin)?);
                self.shift(node, to, !keep.is_empty() && !crate::fault("no_keep"))?;
            }
            ("move", _) => return usage("PATH NEW_PARENT [keep]"),
            ("remove", [path]) => {
                let node = self.find(path, origin)?;
                self.may_leave(node)?;
                if self.awaited.iter().any(|(to, _)| self.tree.line(*to).any(|n| n == node)) {
                    return Err(format!("{path} waits for a node that is moved into it"));
                }
                self.pass(|w| {
                    w.exit(node);
                    w.detach(node);
                    w.gone.push(node);
                });
            }
            ("remove", _) => return usage("a PATH"),
            ("step", _) if asker.is_some() => return Err("step cannot run inside a script".into()),
            ("step", [seconds]) => {
                self.step(seconds.parse().map_err(|_| format!("step takes seconds from 0, not '{seconds}'"))?)?;
                return Ok(Answer::Stepped);
            }
            ("step", _) => return usage("SECONDS"),
            ("save", _) if gpu => return Err("save does not take 'gpu'".into()),
            ("save", [file]) => self.save(&target(file, Some("scene"), origin, asker)?)?,
            ("save", _) => return usage("a FILE"),
            ("tree", []) => return Ok(Answer::Whole(commands::tree_json(&self.tree))),
            ("tree", [word, ..]) => return Err(format!("tree does not take '{word}'")),
            ("draw", [to, more @ ..]) => commands::draw(&self.tree, &options(command, more, gpu)?, &target(to, Some("png"), origin, asker)?)?,
            ("raw", [to, more @ ..]) => {
                let (how, folder) = (options(command, more, gpu)?, target(to, None, origin, asker)?);
                // The names in the folder are its own, but one that is there already can be a link.
                for name in &how.show {
                    target(&format!("{to}/{name}.npy"), Some("npy"), origin, asker)?;
                }
                target(&format!("{to}/nodes.json"), Some("json"), origin, asker)?;
                commands::raw(&self.tree, &how, &folder)?;
            }
            ("draw" | "raw", _) => return usage("a place to write to and KEY=VALUE..."),
            ("at", [x, y, more @ ..]) => return Ok(Answer::Whole(commands::at(&self.tree, &options(command, more, gpu)?, x, y)?.json())),
            ("at", _) => return usage("X Y and KEY=VALUE..."),
            _ => return Err(format!("there is no command {command}")),
        }
        Ok(Answer::Done)
    }

    /// The node of a path. In a scene file paths start below its model. What a script asks for may also start at the roots.
    fn find(&self, path: &str, origin: &Origin) -> Result<usize, String> {
        self.tree.find_from(origin.top, path).or_else(|| self.tree.find(path)).ok_or_else(|| format!("no node {}", if path.is_empty() { "''" } else { path }))
    }

    /// Adds a node, and for a model all that is in its file. Nothing has entered yet.
    fn add(&mut self, words: &[String], origin: &Arc<Origin>) -> Result<usize, String> {
        let [_, path, kind, keys @ ..] = words else { return Err("add takes PATH KIND [KEY=VALUE...]".into()) };
        let (parent, name) = match path.rsplit_once('/') {
            Some((parent, name)) => (Some(self.find(parent, origin)?), name),
            None => (origin.top, path.as_str()),
        };
        if name.is_empty() {
            return Err(format!("'{path}' ends without a name"));
        }
        self.may_come(parent, name)?;
        let (mut node, mut life) = (new(kind, name)?, Life::default());
        let mut keys = pairs(keys)?;
        let file = keys.iter().position(|(k, _)| k == "file" && kind == "model").map(|k| keys.remove(k).1);
        set(&mut node, &mut life.degrees, &keys)?;
        self.tree.room(1)?;
        if kind != "model" {
            let number = self.tree.add(parent, node);
            self.lives.push(life);
            return Ok(number);
        }
        let given = file.filter(|f| !f.is_empty()).ok_or("a model needs file=, a glTF file or a scene file")?;
        let file = found(&given, origin);
        life.file = Some((file.clone(), Path::new(&given).is_absolute()));
        let number = if is_gltf(&file) {
            let opened = commands::open(&file)?;
            let number = read::add(&mut self.tree, parent, name, &opened).map_err(|why| format!("{given}: {why}"))?;
            self.tree.files.extend(opened.read);
            self.tree.nodes[number].place = node.place;
            self.lives.push(life);
            self.lives.resize_with(self.tree.nodes.len(), Life::default);
            number
        } else {
            let number = self.tree.add(parent, node);
            self.lives.push(life);
            if let Err(why) = self.read(&file, Some(number), origin) {
                self.detach(number);
                self.tree.nodes.truncate(number);
                self.lives.truncate(number);
                return Err(why);
            }
            number
        };
        for life in &mut self.lives[number + 1..] {
            life.given = Some((life.scripts.len(), life.play.is_some()));
            if let Some(play) = &mut life.play {
                play.given = true;
            }
        }
        Ok(number)
    }

    /// Reads the lines of a scene file, below a model or at the roots. Nothing has entered yet.
    fn read(&mut self, file: &Path, top: Option<usize>, above: &Origin) -> Result<(), String> {
        let name = file.display();
        let said = text(file)?;
        let whole = file.canonicalize().map_err(|e| format!("cannot read {name}: {e}"))?;
        if above.files.contains(&whole) {
            return Err(format!("{name} contains itself"));
        }
        if above.files.is_empty() {
            self.tree.room(count(file, &mut HashMap::new())).map_err(|why| format!("{name}: {why}"))?;
        }
        self.tree.files.insert(whole.clone());
        let files = above.files.iter().cloned().chain([whole]).collect();
        let origin = Arc::new(Origin { folder: file.parent().unwrap_or(Path::new("")).into(), files, top });
        for (number, line) in said.trim_start_matches('\u{feff}').split('\n').enumerate() {
            let line = line.trim();
            if line.is_empty() || line.starts_with('#') {
                continue;
            }
            let words = words(line);
            let done = words.and_then(|words| {
                // A file has its paths below its model. What it put elsewhere would stay when a later line fails.
                let on = words.get(1).and_then(|path| if words[0] == "add" { path.rsplit_once('/').map(|(parent, _)| parent) } else { Some(path) });
                if let Some(path) = on.filter(|path| top.is_some() && ["add", "script", "play"].contains(&words[0].as_str()) && self.tree.find_from(top, path).is_none()) {
                    return Err(format!("no node {}", if path.is_empty() { "''" } else { path }));
                }
                match words[0].as_str() {
                    "add" => self.add(&words, &origin).map(|_| ()),
                    "script" => self.script(&words, &origin).map(|_| ()),
                    "play" => self.play(&words, &origin),
                    other => Err(format!("a scene file has only add, script and play, not '{other}'")),
                }
            });
            done.map_err(|why| {
                let all = self.tree.order();
                let there = if top.is_none() && why.starts_with("no node ") && !all.is_empty() { format!("; there are {}", self.tree.some(&all)) } else { String::new() };
                format!("{name} line {}: {why}{there}", number + 1)
            })?;
        }
        Ok(())
    }

    /// Puts a script on a node. Nothing is called yet.
    fn script(&mut self, words: &[String], origin: &Arc<Origin>) -> Result<usize, String> {
        let [_, path, name, keys @ ..] = words else { return Err("script takes PATH NAME [KEY=VALUE...]".into()) };
        let (node, keys) = (self.find(path, origin)?, pairs(keys)?);
        let script = scripts::make(name, &keys)?;
        self.lives[node].scripts.push(Put { script, name: name.clone(), keys, origin: origin.clone(), entered: false, ready: false });
        Ok(node)
    }

    fn play(&mut self, words: &[String], origin: &Arc<Origin>) -> Result<(), String> {
        let (path, name, once) = match words {
            [_, path, name] => (path, name, false),
            [_, path, name, once] if once == "once" => (path, name, true),
            _ => return Err("play takes PATH NAME [once]".into()),
        };
        let node = self.find(path, origin)?;
        let (_, number) = crate::scene::animate::find(&self.tree, Some(node), name)?;
        self.stop(node);
        let channels = self.tree.nodes[node].animations.iter().flat_map(|a| &a[number].channels);
        let rest = channels.map(|c| (self.tree.nodes[c.node].place, self.tree.nodes[c.node].weights.clone())).collect();
        self.lives[node].play = Some(Play { name: name.clone(), number, once, given: false, time: 0.0, rest });
        self.pose(node);
        Ok(())
    }

    /// Gives back what the animation on a model moved.
    fn stop(&mut self, model: usize) {
        let (Some(play), Some(animations)) = (self.lives[model].play.take(), self.tree.nodes[model].animations.clone()) else { return };
        for (channel, rest) in animations[play.number].channels.iter().zip(&play.rest) {
            crate::scene::animate::back(&mut self.tree.nodes[channel.node], channel.target, rest);
        }
    }

    /// Moves what the animation on a model moves to where it is now.
    fn pose(&mut self, model: usize) {
        let (Some(play), Some(animations)) = (&self.lives[model].play, self.tree.nodes[model].animations.clone()) else { return };
        let animation = &animations[play.number];
        let long = animation.seconds as f64;
        let round = if long > 0.0 { play.time % long } else { 0.0 };
        // Many small steps end a hair before the end of a round, where the first pose has to be.
        let time = if play.once {
            play.time
        } else if long - round < 1e-9 * long.max(play.time) {
            0.0
        } else {
            round
        };
        crate::scene::animate::pose(&mut self.tree, animation, time);
    }

    fn set(&mut self, path: &str, keys: &[(String, String)], origin: &Origin) -> Result<(), String> {
        let number = self.find(path, origin)?;
        let (mut node, mut degrees) = (self.tree.nodes[number].clone(), self.lives[number].degrees);
        set(&mut node, &mut degrees, keys)?;
        self.tree.nodes[number] = node;
        let life = &mut self.lives[number];
        (life.degrees, life.changed) = (degrees, true);
        let targets: Vec<Target> =
            keys.iter().filter_map(|(k, _)| [("pos", Target::Pos), ("turn", Target::Turn), ("scale", Target::Scale)].into_iter().find(|t| t.0 == k).map(|t| t.1)).collect();
        self.rests(number, &targets);
        Ok(())
    }

    /// The place of a node was changed by somebody else than its animation, so this is what `stop` goes back to.
    fn rests(&mut self, node: usize, targets: &[Target]) {
        let place = self.tree.nodes[node].place;
        for (life, model) in self.lives.iter_mut().zip(&self.tree.nodes) {
            if let (Some(play), Some(animations)) = (&mut life.play, &model.animations) {
                for (channel, rest) in animations[play.number].channels.iter().zip(&mut play.rest) {
                    if channel.node == node && targets.contains(&channel.target) {
                        rest.0 = place;
                    }
                }
            }
        }
    }

    /// Puts a node somewhere else in its parent.
    fn put(&mut self, node: usize, place: Place) {
        let life = &mut self.lives[node];
        life.changed = true;
        self.tree.nodes[node].place = match place {
            Place::Parts { pos, turn, scale } if life.given.is_none() => {
                life.degrees = degrees_of(turn);
                Place::Parts { pos, turn: turn_of(life.degrees), scale }
            }
            other => other,
        };
    }

    /// Moves a node to another parent, as its last child.
    fn shift(&mut self, node: usize, to: usize, keep: bool) -> Result<(), String> {
        if self.tree.nodes[node].parent == Some(to) {
            return Ok(());
        }
        let (old, name) = (self.tree.nodes[node].parent, self.tree.nodes[node].name.clone());
        let refused = if self.tree.line(to).any(|n| n == node) { Err(format!("{} is below {name}, or the same", self.tree.path(to))) } else { self.may_come(Some(to), &name) };
        if refused.is_err() && crate::fault("lost_node") {
            self.detach(node);
        }
        refused?;
        self.may_leave(node)?;
        let (all, turn) = (self.tree.global(node), self.tree.turned(node));
        let mut place = if keep { Some(self.kept(all, turn, to)?) } else { None };
        self.pass(|w| {
            w.awaited.push((to, name));
            w.exit(node);
            w.awaited.pop();
            w.detach(node);
            // A script may have moved the new parent meanwhile.
            if keep {
                place = w.kept(all, turn, to).ok().or(place);
            }
            w.tree.nodes[node].parent = Some(to);
            w.tree.nodes[to].children.push(node);
            w.lives[node].changed = true;
            if let Some(lost) = old.filter(|_| w.lives[node].given.is_some()).and_then(|p| w.lives[p].lost.as_mut()) {
                *lost = format!("{lost}, now {}", w.tree.path(node));
            }
            if let Some(place) = place {
                w.put(node, place);
                w.rests(node, &[Target::Pos, Target::Turn, Target::Scale]);
            }
            w.enter(&[node]);
        });
        Ok(())
    }

    /// The place in `to` that is this one in the world.
    fn kept(&self, all: DMat4, turn: DQuat, to: usize) -> Result<Place, String> {
        let above = self.tree.global(to);
        let local = above.inverse() * all;
        // So little is lost when a file rounds its numbers to 32 bits. Each column has its own size, since a node may be tiny and far away.
        let near = |a: DMat4, b: DMat4| {
            let most = b.x_axis.length().max(b.y_axis.length()).max(b.z_axis.length());
            let close = |a: DVec4, b: DVec4, least: f64| (a - b).length() <= 1e-6 * b.length() + least;
            close(a.w_axis, b.w_axis, 0.0) && [(a.x_axis, b.x_axis), (a.y_axis, b.y_axis), (a.z_axis, b.z_axis)].into_iter().all(|(a, b)| close(a, b, most * 1e-12))
        };
        if !near(above * local, all) {
            return Err(format!("{} is so flat that no place in it is the same", self.tree.path(to)));
        }
        let pos = local.w_axis.truncate();
        let turn = self.tree.turned(to).inverse() * turn;
        let left = DMat3::from_quat(turn.inverse()) * DMat3::from_mat4(local);
        // The turn that a camera sees comes first. Where that leaves a skew, another one may not.
        let straight = Place::Parts { pos, turn, scale: DVec3::new(left.x_axis.x, left.y_axis.y, left.z_axis.z) };
        let (_, other, scale) = Place::Matrix { all: local, turn }.parts();
        let fits = [straight, Place::Parts { pos, turn: other, scale }].into_iter().find(|p| near(p.matrix(), local));
        Ok(fits.unwrap_or(Place::Matrix { all: local, turn }))
    }

    // ---- Coming and going.

    /// May a node of this name become a child of `parent` now?
    fn may_come(&self, parent: Option<usize>, name: &str) -> Result<(), String> {
        let among = parent.map_or(&self.tree.roots, |p| &self.tree.nodes[p].children);
        let there = || parent.map_or("the scene".into(), |p| self.tree.path(p));
        if among.iter().any(|n| self.tree.nodes[*n].name == name) || self.awaited.iter().any(|(to, n)| Some(*to) == parent && n == name) {
            return Err(format!("{} already has a node '{name}'", there()));
        }
        let Some(parent) = parent else { return Ok(()) };
        if self.leaving.iter().any(|top| self.tree.line(parent).any(|n| n == *top)) {
            return Err(format!("{} is leaving", there()));
        }
        self.unlocked(parent)
    }

    /// May a node leave its parent now?
    fn may_leave(&self, node: usize) -> Result<(), String> {
        if self.leaving.contains(&node) {
            return Err(format!("{} is leaving already", self.tree.path(node)));
        }
        self.tree.nodes[node].parent.map_or(Ok(()), |p| self.unlocked(p))
    }

    fn unlocked(&self, node: usize) -> Result<(), String> {
        if self.lives[node].locked == 0 || crate::fault("no_lock") { Ok(()) } else { Err(format!("{} is locked while its children come or go", self.tree.path(node))) }
    }

    /// Takes a node out of its parent's list. What it was a part of cannot be saved without it any more.
    fn detach(&mut self, node: usize) {
        let path = self.lives.get(node).filter(|l| l.given.is_some()).map(|_| self.tree.path(node));
        match self.tree.nodes[node].parent.take() {
            Some(p) => {
                self.tree.nodes[p].children.retain(|n| *n != node);
                self.lives[p].lost = path.or(self.lives[p].lost.take());
            }
            None => self.tree.roots.retain(|n| *n != node),
        }
    }

    /// Runs callbacks. When the outermost of all passes is over, so is the time of those who left, and the lines that wait have their turn.
    fn pass(&mut self, work: impl FnOnce(&mut World)) {
        self.passes += 1;
        work(self);
        self.passes -= 1;
        if self.passes > 0 {
            return;
        }
        self.forget();
        while let Some((asker, line, origin)) = self.waiting.pop_front() {
            self.ask(&asker, &line, &origin);
        }
    }

    /// Empties the nodes that have left. A mesh whose bone is gone takes the place of its model for it, as for one that its file leaves out.
    fn forget(&mut self) {
        let mut all = HashSet::new();
        let mut open = std::mem::take(&mut self.gone);
        while let Some(node) = open.pop() {
            all.insert(node);
            open.extend(std::mem::take(&mut self.tree.nodes[node]).children);
            self.lives[node] = Life::default();
        }
        self.tree.gone += all.len();
        if all.is_empty() {
            return;
        }
        for node in self.tree.order() {
            let Some(skin) = self.tree.nodes[node].skin.clone().filter(|s| all.contains(&s.root) || s.joints.iter().any(|j| all.contains(j))) else { continue };
            let model = self.tree.line(node).find(|n| self.tree.nodes[*n].animations.is_some()).unwrap_or(node);
            let there = |n: usize| if all.contains(&n) { model } else { n };
            self.tree.nodes[node].skin =
                Some(Arc::new(read::Skin { joints: skin.joints.iter().map(|j| there(*j)).collect(), inverse: skin.inverse.clone(), root: there(skin.root) }));
        }
    }

    /// Branches come into the tree: enter runs from their tops down, then ready from below up.
    fn enter(&mut self, tops: &[usize]) {
        for top in tops {
            // The callbacks of one top may have taken away the next.
            if self.tree.nodes[*top].parent.is_some() || self.tree.roots.contains(top) {
                self.walk_in(*top);
            }
        }
        for top in tops {
            if self.tree.nodes[*top].parent.is_none_or(|p| self.lives[p].reached) {
                self.walk_ready(*top);
            }
        }
    }

    // None of these three calls itself, since a file may nest deeper than the stack allows.

    fn walk_in(&mut self, top: usize) {
        let late = crate::fault("children_first");
        let mut open = vec![Go::In(top)];
        while let Some(go) = open.pop() {
            match go {
                Go::In(n) => {
                    if self.lives[n].inside || self.leaving.contains(&n) || self.tree.nodes[n].parent.is_some_and(|p| !self.lives[p].inside) {
                        continue;
                    }
                    self.lives[n].inside = true;
                    self.lives[n].visits += 1;
                    if !late {
                        self.call(n, When::Enter, usize::MAX, 0.0);
                    }
                    self.lives[n].locked += 1;
                    open.push(Go::Out(n));
                    open.extend(self.tree.nodes[n].children.iter().rev().map(|c| Go::In(*c)));
                }
                Go::Out(n) => {
                    self.lives[n].locked -= 1;
                    if late {
                        self.call(n, When::Enter, usize::MAX, 0.0);
                    }
                }
            }
        }
    }

    fn walk_ready(&mut self, top: usize) {
        let early = crate::fault("parent_first");
        let mut open = vec![Go::In(top)];
        while let Some(go) = open.pop() {
            match go {
                Go::In(n) => {
                    if !self.lives[n].inside {
                        continue;
                    }
                    self.lives[n].reached = true;
                    if early {
                        self.call(n, When::Ready, usize::MAX, 0.0);
                    }
                    self.lives[n].locked += 1;
                    open.push(Go::Out(n));
                    open.extend(self.tree.nodes[n].children.iter().rev().map(|c| Go::In(*c)));
                }
                Go::Out(n) => {
                    self.lives[n].locked -= 1;
                    if self.lives[n].inside {
                        self.lives[n].ready = true;
                        self.call(n, When::Ready, usize::MAX, 0.0);
                    }
                }
            }
        }
    }

    /// A branch leaves: the last child first, and children before their parent. It is still in its place, and the node above is locked, as in Godot.
    fn exit(&mut self, top: usize) {
        let above = self.tree.nodes[top].parent.filter(|_| !crate::fault("free_above"));
        if let Some(above) = above {
            self.lives[above].locked += 1;
        }
        self.leaving.push(top);
        let mut open = vec![Go::In(top)];
        while let Some(go) = open.pop() {
            match go {
                Go::In(n) => {
                    if !self.lives[n].inside {
                        continue;
                    }
                    self.lives[n].locked += 1;
                    open.push(Go::Out(n));
                    open.extend(self.tree.nodes[n].children.iter().map(|c| Go::In(*c)));
                    if crate::fault("exit_forward") {
                        let from = open.len() - self.tree.nodes[n].children.len();
                        open[from..].reverse();
                    }
                }
                Go::Out(n) => {
                    self.lives[n].locked -= 1;
                    if self.lives[n].inside {
                        (self.lives[n].inside, self.lives[n].reached) = (false, false);
                        self.call(n, When::Exit, usize::MAX, 0.0);
                    }
                }
            }
        }
        self.leaving.pop();
        if let Some(above) = above {
            self.lives[above].locked -= 1;
        }
    }

    // ---- Scripts.

    /// Calls the scripts of a node, at most the first `most`, each with the lines that it asks for.
    fn call(&mut self, node: usize, when: When, most: usize, seconds: f64) {
        let visits = self.lives[node].visits;
        let mut next = 0;
        // Its own lines may put more scripts on the node.
        while next < self.lives[node].scripts.len().min(most) {
            let (path, place) = (self.tree.path(node), self.tree.nodes[node].place);
            let put = &mut self.lives[node].scripts[next];
            next += 1;
            let again = crate::fault("ready_again");
            match when {
                When::Enter if put.entered => continue,
                When::Enter => put.entered = true,
                _ if !put.entered => continue,
                When::Ready if put.ready && !again => continue,
                When::Ready => put.ready = true,
                When::Frame => {}
                When::Exit => put.entered = false,
            }
            let mut me = Me { path, place, asked: vec![], logged: false };
            let (what, origin) = (["enter", "ready", "frame", "exit"][when as usize], put.origin.clone());
            match when {
                When::Enter => put.script.enter(&mut me),
                When::Ready => put.script.ready(&mut me),
                When::Frame => put.script.frame(&mut me, seconds),
                When::Exit => put.script.exit(&mut me),
            }
            if me.logged {
                self.log.push(format!(r#"{{"call":"{what}","path":{}}}"#, Value::from(me.path.as_str())));
            }
            if me.place != place {
                self.put(node, me.place);
            }
            for line in me.asked {
                self.ask(&me.path, &line, &origin);
            }
            // A line may have taken the node away, and then its other scripts have had their exit.
            if when != When::Exit && (!self.lives[node].inside || self.lives[node].visits != visits) {
                break;
            }
        }
    }

    /// Runs a line for a script and logs how it went, before what it brings about.
    fn ask(&mut self, path: &str, line: &str, origin: &Arc<Origin>) {
        let at = self.log.len();
        self.log.push(String::new());
        let went = match self.answer(line, origin, Some(path)) {
            Ok(_) => r#""ok":true"#.into(),
            Err(why) => format!(r#""error":{}"#, Value::from(short(&why))),
        };
        self.log[at] = format!(r#"{{"path":{},"do":{},{went}}}"#, Value::from(path), Value::from(line));
    }

    // ---- Saving.

    fn save(&mut self, to: &Path) -> Result<(), String> {
        if is_gltf(to) {
            return Err(format!("{} would be opened as a glTF file: give a scene file another name", to.display()));
        }
        let folder = to.parent().filter(|p| !p.as_os_str().is_empty()).unwrap_or(Path::new("."));
        let folder = folder.canonicalize().map_err(|e| format!("cannot write {}: {e}", to.display()))?;
        let there = to.canonicalize().ok();
        let mut out = String::new();
        // The opened file may be gone by now. It is still the same one, by its place.
        let place = there.clone().or_else(|| to.file_name().map(|name| folder.join(name)));
        let onto = self.opened.as_ref().filter(|(file, _)| place.as_ref() == Some(file));
        if let Some((_, said)) = onto {
            if there.is_some() && text(to)? != *said {
                return Err(format!("{} was changed since it was opened, and that would be lost: give it another name", to.display()));
            }
            // The nodes have no place for the comments, so they go to the top.
            for line in said.trim_start_matches('\u{feff}').lines().filter(|line| line.trim().starts_with('#')) {
                out += line;
                out.push('\n');
            }
        }
        let onto = onto.is_some();
        for node in self.tree.order() {
            let (life, from) = (&self.lives[node], &self.tree.nodes[node]);
            let path = self.tree.path(node);
            let cannot = |what: &str| Err(format!("a scene file cannot say that {what}"));
            if there.is_some() && life.file.as_ref().is_some_and(|(file, _)| file.canonicalize().ok() == there) {
                return Err(format!("{} is the file of the model {path}", to.display()));
            }
            if let Some(lost) = &life.lost {
                return cannot(&format!("{lost}, a part of a model file, is gone from there"));
            }
            if life.given.is_some() && life.changed {
                return cannot(&format!("{path}, a part of a model file, was changed"));
            }
            if matches!(from.place, Place::Matrix { .. }) && life.given.is_none() {
                return cannot(&format!("{path} is skewed, as move with keep left it"));
            }
            let (scripts, plays) = life.given.unwrap_or_default();
            if plays && life.play.is_none() {
                return cannot(&format!("{path}, a part of a model file, was stopped"));
            }
            let mut lines = vec![];
            if life.given.is_none() {
                let file = life.file.as_ref().map(|(file, whole)| if *whole { Ok(file.to_string_lossy().into_owned()) } else { relative(file, &folder) }).transpose()?;
                let file = file.map_or(String::new(), |f| format!(" {}", quote(&format!("file={f}"))));
                lines.push(format!("add {} {}{file}", quote(&path), written(from, life.degrees)));
            }
            for put in &life.scripts[scripts..] {
                let mut line = format!("script {} {}", quote(&path), quote(&put.name));
                for (key, value) in &put.keys {
                    if key == "do" && put.origin.top.is_some() {
                        return cannot(&format!("the paths of a script on {path} start at a model"));
                    }
                    let value = if key == "do" { carried(value, &put.origin.folder, &folder)? } else { value.clone() };
                    line += &format!(" {}", quote(&format!("{key}={value}")));
                }
                lines.push(line);
            }
            if let Some(play) = life.play.as_ref().filter(|p| !p.given) {
                lines.push(format!("play {} {}{}", quote(&path), quote(&play.name), if play.once { " once" } else { "" }));
            }
            for line in lines {
                if line.contains('\n') {
                    return cannot(&format!("the name {} goes over two lines", quote(&path)));
                }
                out += &line;
                out.push('\n');
            }
        }
        files::spare(to, self.tree.files.iter().filter(|file| self.opened.as_ref().is_none_or(|(opened, _)| opened != *file)))?;
        files::write(to, out.as_bytes())?;
        if let Some((_, said)) = self.opened.as_mut().filter(|_| onto) {
            *said = out;
        }
        Ok(())
    }
}

/// How many nodes a scene file brings in at least, before any of them is there. Each scene file is read once, however often it is named, and no model is.
/// What is wrong with a file is told when it is opened.
fn count(file: &Path, known: &mut HashMap<PathBuf, usize>) -> usize {
    let Ok(whole) = file.canonicalize() else { return 0 };
    if let Some(count) = known.get(&whole) {
        return *count;
    }
    // One that contains itself is refused later.
    known.insert(whole.clone(), 0);
    let mut sum = 0usize;
    for line in text(file).unwrap_or_default().split('\n').filter(|line| line.trim_start().starts_with("add")) {
        let words = words(line).unwrap_or_default();
        let below = words.iter().find_map(|w| w.strip_prefix("file=")).map(Path::new).filter(|f| !is_gltf(f));
        let below = below.map_or(0, |f| count(&file.parent().unwrap_or(Path::new("")).join(f), known));
        sum = sum.saturating_add(below).saturating_add(1);
    }
    known.insert(whole, sum);
    sum
}

/// What a scene file says. A device could go on for ever, and a pipe would wait.
fn text(file: &Path) -> Result<String, String> {
    let name = file.display();
    if name.to_string().is_empty() {
        return Err("the name of the scene is empty".into());
    }
    if std::fs::metadata(file).is_ok_and(|m| !m.is_file() && !m.is_dir()) {
        return Err(format!("{name} is not a file"));
    }
    std::fs::read_to_string(file).map_err(|e| format!("cannot read {name}: {e}"))
}

/// A file as the one that names it sees it.
fn found(file: &str, origin: &Origin) -> PathBuf {
    if crate::fault("folder") { file.into() } else { origin.folder.join(file) }
}

/// A place to write to. A scene may come from a stranger and its scripts run when it is only opened. So what a script asks for stays inside the folder
/// of its scene, and becomes no file that another program would run or read as its settings.
fn target(file: &str, ending: Option<&str>, origin: &Origin, asker: Option<&str>) -> Result<PathBuf, String> {
    let to = found(file, origin);
    if asker.is_none() {
        return Ok(to);
    }
    let outside = || format!("a script writes only inside the folder of its scene, not to {file}");
    let given = Path::new(file);
    if given.components().any(|c| !matches!(c, Component::Normal(_) | Component::CurDir)) {
        return Err(outside());
    }
    let folder = if origin.folder.as_os_str().is_empty() { Path::new(".") } else { &origin.folder };
    let folder = folder.canonicalize().map_err(|_| outside())?;
    // What is there already is followed through its links. A link to nothing counts as there, since a write would follow it.
    let there = to.ancestors().find(|p| p.symlink_metadata().is_ok()).unwrap_or(Path::new(""));
    let rest = to.strip_prefix(there).map_err(|_| outside())?;
    let real = if there.as_os_str().is_empty() { Path::new(".") } else { there }.canonicalize().map_err(|_| outside())?.join(rest);
    let real = real.strip_prefix(&folder).map_err(|_| outside())?;
    // The name counts as it is given and as its links lead, since a write leaves a link and changes the file behind it.
    for path in [given, real] {
        if path.components().any(|c| matches!(c, Component::Normal(name) if name.to_string_lossy().starts_with('.'))) {
            return Err(format!("a script writes to no name that begins with a dot, so not to {file}"));
        }
        if let Some(ending) = ending.filter(|ending| !path.extension().is_some_and(|e| e.eq_ignore_ascii_case(ending))) {
            return Err(format!("a script writes this only to a name that ends in .{ending}, not to {file}"));
        }
    }
    Ok(to)
}

fn options(command: &str, words: &[String], gpu: bool) -> Result<Options, String> {
    let mut options = Options::default();
    options.gpu = gpu;
    for word in words {
        let (name, value) = word.split_once('=').ok_or(format!("{command} does not take '{word}'"))?;
        options.set(command, name, value)?;
    }
    Ok(options)
}
