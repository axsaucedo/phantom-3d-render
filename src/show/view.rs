//! The scene in a terminal: pictures by the kitty protocol where the terminal shows them, else half blocks, and one line below.
//!
//! The terminal reads each picture from a file, since through the pseudo-terminal only a few would come in a second. The cells
//! that stand for the picture are written once, and a new picture under the same number needs no new ones. That is also how ph
//! wants it. Nothing here needs unsafe code: stty sets the terminal and knows its size.

use super::look::{BRIGHT, DIM, Look, MOVE, State, clean, ease};
use super::pane::{Pane, Said};
use super::stage::Stage;
use signal_hook::low_level::emulate_default_handler;
use std::time::{Duration, Instant};

/// Between two pictures while something moves.
const FRAME: Duration = Duration::from_micros(33_333);

/// Something that goes from where it was to where it goes, as LOOK.md says.
struct Moving<const N: usize> {
    from: [f64; N],
    to: [f64; N],
    since: Option<Instant>,
}

impl<const N: usize> Moving<N> {
    fn at(&self, now: Instant) -> [f64; N] {
        let Some(since) = self.since else { return self.to };
        let part = now.duration_since(since).as_secs_f32() / (MOVE as f32 / 1000.0);
        let part = if crate::fault("view_even") { part.min(1.0) } else { ease(part) };
        if part >= 1.0 {
            return self.to; // to the last bit
        }
        std::array::from_fn(|i| self.from[i] + (self.to[i] - self.from[i]) * f64::from(part))
    }

    /// From where it is now to somewhere else.
    fn go(&mut self, now: Instant, to: [f64; N]) {
        self.from = if crate::fault("view_jump") { self.from } else { self.at(now) };
        self.to = if crate::fault("view_short") { to.map(|n| n * 0.99) } else { to };
        self.since = Some(now);
    }
}

/// The line under the picture: the mark, the name, the time as a bar, and the keys as far as there is room.
struct Line {
    look: Look,
    name: String,
    /// The mark that was there before, and since when there is another.
    state: State,
    changed: Option<Instant>,
    /// The picture is made of half blocks, since the terminal shows no better one.
    cells: bool,
}

impl Line {
    fn draw(&self, columns: usize, now: Instant, turn: usize, time: Option<(f64, Option<f64>, f64)>) -> String {
        let look = self.look;
        // A mark that changes turns once on its way to the new one.
        let way = self.changed.map_or(1.0, |c| now.duration_since(c).as_secs_f32() / (MOVE as f32 / 1000.0));
        let state = if let State::Working(_) = self.state { State::Working(turn) } else { self.state };
        let mark = if way < 1.0 { look.turning(state, (ease(way) * 4.0) as usize) } else { look.mark(state) };
        let clock = time.map_or(String::new(), |(at, long, _)| {
            let long = long.map_or(String::new(), |long| format!(" / {long:.2}"));
            format!("{:.2}{long} s", (at * 100.0 + 1e-6).floor() / 100.0)
        });
        let keys = [("←→↑↓", "turn"), ("+-", "zoom"), ("space", if self.state == State::Idle { "go on" } else { "stop" }), ("q", "quit")];

        // What is left when the pane is narrow: first the keys go, then the time, then the name.
        let mut room = columns.saturating_sub(4);
        let mut take = |cells: usize| {
            let fits = cells <= room;
            room -= if fits { cells } else { 0 };
            fits
        };
        let mut out = " ".repeat(columns.saturating_sub(1).min(2)) + &mark;
        if take(self.name.chars().count() + 3) {
            out += &format!(" {}", look.segment(&self.name));
        }
        let clock = Some(clock).filter(|c| !c.is_empty() && take(c.chars().count() + 1));
        let cells = self.cells && take(6);
        // The bar is worth more than the last keys.
        let bar = clock.is_some() && take(11);
        // How to get out is the last to go.
        let fits: Vec<bool> = keys.iter().rev().map(|(key, what)| (time.is_some() || *key != "space") && take(key.chars().count() + what.len() + 3)).collect();
        let shown = keys.iter().zip(fits.iter().rev()).filter(|(_, fits)| **fits);
        let shown: String = shown.map(|((key, what), _)| format!("  {} {}", look.paint(look.glow(0), key), look.paint(DIM, what))).collect();
        if cells {
            out += &format!(" {}", look.paint(DIM, "cells"));
        }
        if let (true, Some((_, _, share))) = (bar, time) {
            out += &format!(" {}", look.bar(share as f32, 10 + room));
            room = 0;
        }
        if let Some(clock) = clock {
            out += &format!(" {}", look.paint(BRIGHT, &clock));
        }
        out + &shown + &" ".repeat(room)
    }
}

/// Shows the scene until somebody ends it.
pub fn view(stage: Stage, name: &str, look: Look) -> Result<(), String> {
    let mut pane = Pane::open(stage.options.pictures)?;
    let shown = show(&mut pane, stage, name, look);
    if pane.gone {
        // Its signal may come a little after the terminal has gone.
        pane.until(Duration::from_millis(200), |p| p.ends().is_some());
    }
    let signal = pane.ends();
    drop(pane);
    // A shell sees that it was ended, and by what.
    signal.map_or(Ok(()), emulate_default_handler).map_err(|e| e.to_string())?;
    shown
}

fn show(pane: &mut Pane, mut stage: Stage, name: &str, look: Look) -> Result<(), String> {
    let (most, rest) = ((stage.options.width, stage.options.height), stage.options.rest);
    let mut now = Instant::now();
    let mut camera = Moving { from: [0.0; 3], to: [0.0; 3], since: None };
    let mut bar = Moving { from: [0.0], to: [0.0], since: None };
    let state = if stage.lives() { State::Working(0) } else { State::Done };
    let mut line = Line { look, name: clean(name), state, changed: None, cells: false };
    // The seconds until the last stop, and since when time goes on again.
    let (mut clock, mut since) = (0.0, Some(now));
    let mut beat = now;
    let (mut last, mut last_line, mut at_before) = (None, String::new(), 0.0);
    // The last key, and whether time has stopped because it is so long ago.
    let (mut key, mut resting) = (now, false);
    // With nothing that moves only what is heard counts.
    let never = Duration::from_secs(3600);
    'scene: loop {
        if pane.gone || pane.ends().is_some() {
            return Ok(());
        }
        if pane.signal.take().is_some() {
            pane.stop(false);
        }
        if pane.resume() {
            // The time in between does not count.
            clock += since.map_or(0.0, |from: Instant| now.duration_since(from).as_secs_f64());
            now = Instant::now();
            since = since.map(|_| now);
            key = now;
            continue;
        }
        pane.wakened()?;
        now = Instant::now();
        if pane.tmux && !pane.keys.is_empty() {
            // Somebody may look at it from another terminal now, which has only the cells.
            last = None;
        }
        // Without a key for so long time stops, and any key makes it go on.
        let mut toggle = !resting && since.is_some() && stage.lives() && rest > 0.0 && now.duration_since(key).as_secs_f64() >= rest;
        resting |= toggle;
        for said in std::mem::take(&mut pane.keys) {
            key = now;
            let woken = std::mem::replace(&mut resting, false);
            toggle ^= woken;
            match said {
                Said::Turn(way) => {
                    let to = camera.to;
                    camera.go(now, std::array::from_fn(|i| to[i] + way[i]));
                }
                // A scene in which nothing moves has no time to stop, and a key that wakes it does not stop it again.
                Said::Space if !stage.lives() || woken => {}
                Said::Space => toggle ^= true,
                Said::Quit => return Ok(()),
                Said::Stop => {
                    // A scene that rests does so after fg too.
                    resting = woken;
                    pane.stop(true);
                    continue 'scene;
                }
                _ => {}
            }
        }
        if toggle {
            (since, line.state) = match since {
                Some(from) if !crate::fault("view_time") => {
                    clock += now.duration_since(from).as_secs_f64();
                    stage.go(clock)?;
                    clock = stage.round()?;
                    (None, State::Idle)
                }
                Some(from) => (Some(from), State::Idle),
                None => (Some(now), State::Working(0)),
            };
            line.changed = Some(now);
        }

        if !pane.free(now) {
            // Whatever has changed until then is in the next picture.
            pane.hear(now + FRAME);
            continue;
        }
        if let Some(from) = since.filter(|_| stage.lives()) {
            stage.go(clock + now.duration_since(from).as_secs_f64())?;
        }
        // In a single row there is only the line.
        let room = pane.size.1 > 1;
        if room {
            (stage.options.width, stage.options.height) = pane.picture_size(most);
        }
        stage.options.turned = camera.at(now);
        let at = stage.time();
        // At the end of a loop the bar slides back. What a scene file plays has no common end, and the bar is full.
        let share = stage.long().map_or(1.0, |long| {
            if at < at_before {
                bar.from = [(at_before - at) / long.max(1e-9)];
                bar.since = Some(now);
            }
            at / long.max(1e-9) + bar.at(now)[0]
        });
        at_before = at;
        let time = stage.lives().then_some((at, stage.long(), share));
        let (mut wipe, mut picture, mut out) = ("", vec![], String::new());
        if pane.fresh {
            wipe = "\x1b[0m\x1b[2J";
            pane.shown.clear();
            (last, last_line) = (None, String::new());
        }
        let wanted = Some((stage.options.turned, at));
        if room && (last != wanted || crate::fault("view_rest")) {
            let pixels = stage.picture()?;
            assert!(!(crate::fault("panic_scene") && at > 0.5), "planted");
            picture = pane.picture(&stage.options, &pixels)?;
            last = wanted;
        } else {
            picture.extend(pane.lost(now));
        }
        if pane.fresh && pane.placed() {
            out += &pane.places();
        }
        line.cells = pane.fell();
        let drawn = line.draw(pane.size.0, now, (at * 6.0) as usize, time);
        if drawn != last_line {
            out += &format!("\x1b[{};1H{drawn}", pane.size.1);
            last_line = drawn;
        }
        if !(wipe.is_empty() && picture.is_empty() && out.is_empty()) {
            // Held back until it is whole, so nothing flickers.
            picture.insert(0, format!("\x1b[?2026h{wipe}"));
            picture.push(format!("{out}\x1b[?2026l"));
            pane.send(picture);
        }
        pane.fresh = false;

        // As long as something moves the next picture has its moment. Else only the size is looked at.
        let mut moves = since.is_some() && stage.lives();
        for since in [&mut camera.since, &mut bar.since, &mut line.changed] {
            // Whoever is at its place needs one more picture there.
            moves |= since.is_some();
            *since = since.filter(|s| now.duration_since(*s) < Duration::from_millis(MOVE as u64));
        }
        moves |= crate::fault("view_rest");
        // From one moment to the next, not from one picture to the next: a wait always ends a little late, and that would add up. After a pause the
        // beat starts anew, so nothing is made up for.
        if now >= beat {
            beat = if beat + FRAME > now { beat + FRAME } else { now + FRAME };
        }
        let next = if moves { beat } else { pane.wakes().unwrap_or(now + never) };
        while !pane.wants() && pane.hear(next) {}
    }
}
