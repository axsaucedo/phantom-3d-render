//! The scene in a terminal: pictures by the kitty protocol where the terminal shows them, else half blocks, and one line below.
//!
//! The terminal reads each picture from a file, since through the pseudo-terminal only a few would come in a second. The cells
//! that stand for the picture are written once, and a new picture under the same number needs no new ones. That is also how ph
//! wants it. Nothing here needs unsafe code: stty sets the terminal and knows its size.

use super::look::{BRIGHT, DIM, Look, MOVE, Rgb, State, clean, ease};
use super::map::Shared;
use super::stage::Stage;
use crate::scene::commands::Options;
use std::io::{IsTerminal, Read, Write};
use std::path::PathBuf;
use std::process::{Command, Stdio};
use std::sync::mpsc::{Receiver, RecvTimeoutError, channel};
use std::time::{Duration, Instant};

/// Between two pictures while something moves, and between two looks at the size of the terminal.
const FRAME: Duration = Duration::from_micros(33_333);
const LOOK_AT_SIZE: Duration = Duration::from_millis(500);
/// Files that are used in turn, so that a terminal that is behind still finds a whole picture.
const FILES: usize = 8;
/// The character that stands for a cell of a picture, and those that say in which row of it, in the order of the protocol.
const PLACE: char = '\u{10EEEE}';
const ROWS: [(u32, u32); 50] = [
    (0x305, 0x305),
    (0x30d, 0x30e),
    (0x310, 0x310),
    (0x312, 0x312),
    (0x33d, 0x33f),
    (0x346, 0x346),
    (0x34a, 0x34c),
    (0x350, 0x352),
    (0x357, 0x357),
    (0x35b, 0x35b),
    (0x363, 0x36f),
    (0x483, 0x487),
    (0x592, 0x595),
    (0x597, 0x599),
    (0x59c, 0x5a1),
    (0x5a8, 0x5a9),
    (0x5ab, 0x5ac),
    (0x5af, 0x5af),
    (0x5c4, 0x5c4),
    (0x610, 0x617),
    (0x657, 0x65b),
    (0x65d, 0x65e),
    (0x6d6, 0x6dc),
    (0x6df, 0x6e2),
    (0x6e4, 0x6e4),
    (0x6e7, 0x6e8),
    (0x6eb, 0x6ec),
    (0x730, 0x730),
    (0x732, 0x733),
    (0x735, 0x736),
    (0x73a, 0x73a),
    (0x73d, 0x73d),
    (0x73f, 0x741),
    (0x743, 0x743),
    (0x745, 0x745),
    (0x747, 0x747),
    (0x749, 0x74a),
    (0x7eb, 0x7f1),
    (0x7f3, 0x7f3),
    (0x816, 0x819),
    (0x81b, 0x823),
    (0x825, 0x827),
    (0x829, 0x82d),
    (0x951, 0x951),
    (0x953, 0x954),
    (0xf82, 0xf83),
    (0xf86, 0xf87),
    (0x135d, 0x135f),
    (0x17dd, 0x17dd),
    (0x193a, 0x193a),
];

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

/// What came from the terminal: a key, or an answer.
enum Said {
    /// How far it turns the camera: steps to the right, up and nearer.
    Turn([f64; 3]),
    Space,
    Quit,
    Pictures,
    Cell(usize, usize),
    /// It has answered all it was asked before this.
    Done,
}

/// Takes what is whole from the front of `held`.
fn said(held: &mut Vec<u8>) -> Option<Said> {
    loop {
        let (used, said) = match held.as_slice() {
            [] | [0x1b] => return None,
            [0x1b, b'_', rest @ ..] => {
                let end = rest.windows(2).position(|w| w == b"\x1b\\")?;
                (end + 4, rest[..end].ends_with(b";OK").then_some(Said::Pictures))
            }
            [0x1b, b'[' | b'O', rest @ ..] => {
                let end = rest.iter().position(|b| (0x40..=0x7e).contains(b))?;
                let numbers: Vec<usize> = rest[..end].split(|b| *b == b';').filter_map(|n| std::str::from_utf8(n).ok()?.parse().ok()).collect();
                let turn = if crate::fault("view_keys") { -1.0 } else { 1.0 };
                let said = match (rest[end], &numbers[..]) {
                    (b'C', _) => Some(Said::Turn([turn, 0.0, 0.0])),
                    (b'D', _) => Some(Said::Turn([-turn, 0.0, 0.0])),
                    (b'A', _) => Some(Said::Turn([0.0, turn, 0.0])),
                    (b'B', _) => Some(Said::Turn([0.0, -turn, 0.0])),
                    (b't', [6, high, wide]) if high * wide > 0 => Some(Said::Cell(*wide, *high)),
                    (b'c', _) => Some(Said::Done),
                    _ => None,
                };
                (end + 3, said)
            }
            // "=" is "+" without the shift key.
            [key, ..] => (
                1,
                match key {
                    b'+' | b'=' => Some(Said::Turn([0.0, 0.0, 1.0])),
                    b'-' => Some(Said::Turn([0.0, 0.0, -1.0])),
                    b' ' => Some(Said::Space),
                    b'q' | 3 => Some(Said::Quit),
                    _ => None,
                },
            ),
        };
        held.drain(..used);
        if said.is_some() {
            return said;
        }
    }
}

fn stty(args: &[&str]) -> Option<String> {
    let out = Command::new("/bin/stty").args(args).stdin(Stdio::inherit()).stderr(Stdio::null()).output().ok()?;
    out.status.success().then(|| String::from_utf8_lossy(&out.stdout).trim().to_string())
}

/// Columns and rows of the terminal.
fn size() -> Option<(usize, usize)> {
    let out = stty(&["size"])?;
    let (rows, columns) = out.split_once(' ')?;
    Some((columns.parse().ok().filter(|n| *n > 0)?, rows.parse().ok().filter(|n| *n > 0)?))
}

/// The terminal while the scene is in it. It is put back when this goes away.
struct Pane {
    before: String,
    /// The number of our picture in the terminal. ph gives it one of its own.
    number: u32,
    folder: PathBuf,
    files: [Option<Shared>; FILES],
    /// Pictures sent so far.
    sent: usize,
    pictures: bool,
    cell: (usize, usize),
    size: (usize, usize),
    /// The two colours of each half-block cell that is on the screen now. Empty if none is.
    shown: Vec<[Rgb; 2]>,
}

fn write(text: &str) -> Result<(), String> {
    let mut out = std::io::stdout().lock();
    out.write_all(text.as_bytes()).and_then(|()| out.flush()).map_err(|e| format!("the terminal is gone: {e}"))
}

impl Drop for Pane {
    fn drop(&mut self) {
        if crate::fault("view_left") {
            return;
        }
        let picture = if self.pictures { format!("\x1b_Ga=d,d=I,i={},q=2\x1b\\", self.number) } else { String::new() };
        let back = if crate::fault("view_alternate") { "" } else { "\x1b[?1049l" };
        let _ = write(&format!("{picture}\x1b[0m\x1b[?25h{back}"));
        stty(&[&self.before]);
        // macOS marks a terminal that takes whole lines again until somebody reads from it. The thread that listens does so, and is given the time.
        for _ in 0..20 {
            if stty(&["-g"]).is_none_or(|now| now == self.before) {
                break;
            }
            std::thread::sleep(Duration::from_millis(5));
        }
        if !crate::fault("view_files") {
            let _ = std::fs::remove_dir_all(&self.folder);
        }
    }
}

impl Pane {
    fn open() -> Result<Pane, String> {
        let dumb = std::env::var_os("TERM").is_none_or(|t| t.is_empty() || t == "dumb");
        if dumb || !std::io::stdin().is_terminal() || !std::io::stdout().is_terminal() {
            return Err("view needs a terminal that can show it".into());
        }
        let ask = || Some((stty(&["-g"])?, size()?));
        let (before, size) = ask().ok_or("view cannot ask the terminal for its size")?;
        let id = std::process::id();
        let folder = std::env::temp_dir().join(format!("e3d-view-{id}"));
        std::fs::create_dir_all(&folder).map_err(|e| format!("cannot make {}: {e}", folder.display()))?;
        // A cell is about twice as high as wide, if the terminal does not say.
        let pane = Pane { before, number: 0x0e_3000 | (id & 0xfff), folder, files: Default::default(), sent: 0, pictures: false, cell: (10, 20), size, shown: vec![] };
        stty(&["raw", "-echo"]).ok_or("view cannot set the terminal")?;
        // The last question is one that every terminal answers, so nobody waits long for one that shows no pictures.
        let test = pane.folder.join("test");
        std::fs::write(&test, [0; 3]).map_err(|e| format!("cannot write {}: {e}", test.display()))?;
        write(&format!("\x1b[?1049h\x1b[?25l\x1b[2J\x1b_Ga=q,U=1,i={},s=1,v=1,f=24,t=f;{}\x1b\\\x1b[16t\x1b[c", pane.number, base64(test.to_string_lossy().as_bytes())))?;
        Ok(pane)
    }

    /// The size of the picture: as wide and high as the room for it, and no larger than was asked for.
    fn picture_size(&self, most: (usize, usize)) -> (usize, usize) {
        let (columns, rows) = (self.size.0, self.size.1 - 1);
        if !self.pictures {
            return (columns, rows * 2);
        }
        let (wide, high) = ((columns * self.cell.0) as f64, (rows * self.cell.1) as f64);
        let share = (most.0 as f64 / wide).min(most.1 as f64 / high).min(1.0);
        ((wide * share).round().max(1.0) as usize, (high * share).round().max(1.0) as usize)
    }

    /// What makes the terminal show this picture.
    fn picture(&mut self, options: &Options, pixels: &[u8]) -> Result<String, String> {
        let (columns, rows) = (self.size.0, self.size.1 - 1);
        if !self.pictures {
            return Ok(self.halves(columns, pixels));
        }
        let file = self.folder.join(format!("{}.rgb", self.sent % FILES));
        let shared = match &mut self.files[self.sent % FILES] {
            Some(shared) => Ok(shared),
            none => Shared::new(&file).map(|new| none.insert(new)),
        };
        shared.and_then(|s| s.put(pixels)).map_err(|e| format!("cannot keep a picture of {} bytes in {}: {e}", pixels.len(), self.folder.display()))?;
        self.sent += 1;
        let name = base64(file.to_string_lossy().as_bytes());
        Ok(format!("\x1b_Ga=T,U=1,q=2,i={},f=24,s={},v={},c={columns},r={rows},S={},t=f;{name}\x1b\\", self.number, options.width, options.height, pixels.len()))
    }

    /// The cells that stand for the picture. They stay when the next one comes.
    fn places(&self) -> String {
        let [_, r, g, b] = self.number.to_be_bytes();
        let marks = ROWS.iter().flat_map(|(a, b)| *a..=*b).filter_map(char::from_u32);
        let row = |(y, mark): (usize, char)| format!("\x1b[{};1H\x1b[38;2;{r};{g};{b}m{PLACE}{mark}\u{305}{}\x1b[0m", y + 1, PLACE.to_string().repeat(self.size.0 - 1));
        marks.take(self.size.1 - 1).enumerate().map(row).collect()
    }

    /// Two points in each cell. Only cells that change are sent.
    fn halves(&mut self, columns: usize, pixels: &[u8]) -> String {
        let point = |x: usize, y: usize| <Rgb>::try_from(&pixels[(y * columns + x) * 3..][..3]).unwrap_or_default();
        let cells: Vec<[Rgb; 2]> = (0..pixels.len() / 6).map(|i| [0, 1].map(|half| point(i % columns, i / columns * 2 + half))).collect();
        let (mut out, mut at, mut colours) = (String::new(), usize::MAX, None);
        for (i, cell) in cells.iter().enumerate().filter(|(i, cell)| self.shown.get(*i) != Some(cell)) {
            if at != i || i % columns == 0 {
                out += &format!("\x1b[{};{}H", i / columns + 1, i % columns + 1);
            }
            if colours != Some(cell) {
                let [[r, g, b], [x, y, z]] = cell;
                out += &format!("\x1b[38;2;{r};{g};{b};48;2;{x};{y};{z}m");
            }
            out.push('▀');
            (at, colours) = (i + 1, Some(cell));
        }
        self.shown = cells;
        out + "\x1b[0m"
    }
}

/// The line under the picture: the mark, the name, the time as a bar, and the keys as far as there is room.
struct Line {
    look: Look,
    name: String,
    /// The mark that was there before, and since when there is another.
    state: State,
    changed: Option<Instant>,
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
        // The bar is worth more than the last keys.
        let bar = clock.is_some() && take(11);
        // How to get out is the last to go.
        let fits: Vec<bool> = keys.iter().rev().map(|(key, what)| (time.is_some() || *key != "space") && take(key.chars().count() + what.len() + 3)).collect();
        let shown = keys.iter().zip(fits.iter().rev()).filter(|(_, fits)| **fits);
        let shown: String = shown.map(|((key, what), _)| format!("  {} {}", look.paint(look.glow(0), key), look.paint(DIM, what))).collect();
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
pub fn view(mut stage: Stage, name: &str, look: Look) -> Result<(), String> {
    let most = (stage.options.width, stage.options.height);
    let mut pane = Pane::open()?;
    let said_by = listen();
    let (mut held, start) = (vec![], Instant::now());
    // The questions are answered first, so that the first picture is of the right kind. Who says nothing within a second gets half blocks.
    let mut early = vec![];
    while let Ok(heard) = said_by.recv_timeout(Duration::from_secs(1).saturating_sub(start.elapsed())) {
        match heard {
            Heard::Typed(bytes) if bytes.is_empty() => return Ok(()),
            Heard::Typed(bytes) => held.extend(bytes),
            Heard::Size(size) => pane.size = size,
        }
        early.extend(std::iter::from_fn(|| said(&mut held)));
        if early.iter().any(|s| matches!(s, Said::Done)) {
            break;
        }
    }

    let mut now = Instant::now();
    let mut camera = Moving { from: [0.0; 3], to: [0.0; 3], since: None };
    let mut bar = Moving { from: [0.0], to: [0.0], since: None };
    let state = if stage.lives() { State::Working(0) } else { State::Done };
    let mut line = Line { look, name: clean(name), state, changed: None };
    // The seconds until the last stop, and since when time goes on again.
    let (mut clock, mut since) = (0.0, Some(now));
    let mut beat = now;
    let (mut fresh, mut last, mut last_line, mut at_before) = (true, None, String::new(), 0.0);
    loop {
        for said in early.drain(..) {
            match said {
                Said::Turn(way) => {
                    let to = camera.to;
                    camera.go(now, std::array::from_fn(|i| to[i] + way[i]));
                }
                // A scene in which nothing moves has no time to stop.
                Said::Space if !stage.lives() => {}
                Said::Space => {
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
                Said::Quit => return Ok(()),
                Said::Pictures => (pane.pictures, fresh) = (true, true),
                Said::Cell(wide, high) => {
                    fresh |= pane.cell != (wide, high);
                    pane.cell = (wide, high);
                }
                Said::Done => {}
            }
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
        let mut out = String::new();
        if fresh {
            out += "\x1b[0m\x1b[2J";
            pane.shown.clear();
            (last, last_line) = (None, String::new());
        }
        let wanted = Some((stage.options.turned, at));
        if room && (last != wanted || crate::fault("view_rest")) {
            let pixels = stage.picture()?;
            out += &pane.picture(&stage.options, &pixels)?;
            last = wanted;
        }
        if fresh && pane.pictures {
            out += &pane.places();
        }
        let drawn = line.draw(pane.size.0, now, (at * 6.0) as usize, time);
        if drawn != last_line {
            out += &format!("\x1b[{};1H{drawn}", pane.size.1);
            last_line = drawn;
        }
        if !out.is_empty() {
            // Held back until it is whole, so nothing flickers.
            write(&format!("\x1b[?2026h{out}\x1b[?2026l"))?;
        }
        fresh = false;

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
        let next = if moves { beat } else { now + LOOK_AT_SIZE };
        match said_by.recv_timeout(next.saturating_duration_since(Instant::now())) {
            // The terminal is gone.
            Ok(Heard::Typed(bytes)) if bytes.is_empty() => return Ok(()),
            Ok(Heard::Typed(bytes)) => held.extend(bytes),
            Ok(Heard::Size(size)) if size != pane.size => {
                (pane.size, fresh) = (size, true);
                // Another size of the letters gives another number of cells.
                write("\x1b[16t")?;
            }
            Ok(Heard::Size(_)) => {}
            Err(RecvTimeoutError::Timeout) => {}
            Err(RecvTimeoutError::Disconnected) => return Ok(()),
        }
        early.extend(std::iter::from_fn(|| said(&mut held)));
        now = Instant::now();
    }
}

/// What the program hears of: what is typed, which is empty when the terminal is gone, and how large the terminal is.
enum Heard {
    Typed(Vec<u8>),
    Size((usize, usize)),
}

/// Listens beside the pictures, since to ask for the size starts a program, and that can take longer than a picture has. The threads end with the program.
fn listen() -> Receiver<Heard> {
    let (send, receive) = channel();
    let sizes = send.clone();
    std::thread::spawn(move || {
        let mut bytes = [0; 1024];
        while let Ok(n @ 1..) = std::io::stdin().read(&mut bytes) {
            if send.send(Heard::Typed(bytes[..n].to_vec())).is_err() {
                return;
            }
        }
        let _ = send.send(Heard::Typed(vec![]));
    });
    std::thread::spawn(move || {
        // Only a new size is told, since whatever is heard is followed by a picture.
        let mut last = None;
        loop {
            std::thread::sleep(LOOK_AT_SIZE);
            let now = size();
            if now != last
                && let Some(size) = now
            {
                last = now;
                if sizes.send(Heard::Size(size)).is_err() {
                    return;
                }
            }
        }
    });
    receive
}

fn base64(bytes: &[u8]) -> String {
    const LETTERS: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let four = |three: &[u8]| {
        let n = three.iter().fold(0u32, |n, b| n << 8 | *b as u32) << (8 * (3 - three.len()));
        (0..4).map(|i| if i > three.len() { '=' } else { LETTERS[(n >> (18 - 6 * i)) as usize & 63] as char }).collect::<String>()
    };
    bytes.chunks(3).map(four).collect()
}
