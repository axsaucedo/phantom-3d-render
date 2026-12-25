//! The terminal while the scene is in it: what is sent to it, what it says, and how it is left.

use super::look::Rgb;
use super::map::Shared;
use crate::scene::commands::Options;
use signal_hook::consts::{SIGCONT, SIGHUP, SIGINT, SIGQUIT, SIGSTOP, SIGTERM, SIGTSTP, SIGWINCH};
use signal_hook::low_level::emulate_default_handler;
use std::fs::File;
use std::io::{IsTerminal, Read, Write};
use std::os::unix::fs::{DirBuilderExt, MetadataExt};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::atomic::{AtomicBool, Ordering::SeqCst};
use std::sync::mpsc::{Receiver, RecvTimeoutError, Sender, channel};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

/// How long the terminal may take to answer, and to take what is on its way to it.
const PATIENCE: Duration = Duration::from_secs(1);
/// After this long a program that was told to end does so, whatever it waits for.
const END: Duration = Duration::from_secs(3);
/// What the terminal is told at the start: another screen, no cursor, nothing on it.
const ENTER: &str = "\x1b[?1049h\x1b[?25l\x1b[2J";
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

/// What came from the terminal: a key, or an answer.
pub enum Said {
    /// How far it turns the camera: steps to the right, up and nearer.
    Turn([f64; 3]),
    Space,
    /// To the background, as ctrl-z asks.
    Stop,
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
            [0x1b, b'P', rest @ ..] => (rest.windows(2).position(|w| w == b"\x1b\\")? + 4, None),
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
                    0x1a => Some(Said::Stop),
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

/// The folder of the pictures. Its lock says that it is in use, and the system opens that however a program ends.
struct Folder {
    path: PathBuf,
    _lock: File,
}

/// What is removed if the program has to end while it still waits for something.
static LEFT: Mutex<Option<PathBuf>> = Mutex::new(None);

impl Folder {
    fn new() -> Result<Folder, String> {
        let above = std::env::temp_dir();
        for _ in 0..10 {
            // Nobody else can prepare it: a name that is taken is left alone, and only its owner may enter it.
            let time = std::time::UNIX_EPOCH.elapsed().map_or(0, |t| t.as_nanos());
            let path = above.join(format!("e3d-view-{}-{time:x}", std::process::id()));
            match std::fs::DirBuilder::new().mode(0o700).create(&path) {
                Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => continue,
                made => made.map_err(|e| format!("cannot make {}: {e}", path.display()))?,
            }
            // Another view may take it for a left one before it is locked. Then there is a new one.
            if let Ok(lock) = File::open(&path)
                && lock.try_lock().is_ok()
                && let Ok(ours) = path.metadata()
            {
                tidy(&above, ours.uid());
                *LEFT.lock().unwrap_or_else(|e| e.into_inner()) = Some(path.clone());
                return Ok(Folder { path, _lock: lock });
            }
        }
        Err(format!("cannot keep a folder in {}", above.display()))
    }
}

impl Drop for Folder {
    fn drop(&mut self) {
        if !crate::fault("view_files") {
            let _ = std::fs::remove_dir_all(&self.path);
        }
    }
}

/// Removes the folders of views that were killed. Whoever still runs, or is only stopped, holds the lock of its own.
fn tidy(above: &Path, user: u32) {
    let ours = |name: &str| {
        name.strip_prefix("e3d-view-")
            .and_then(|n| n.split_once('-'))
            .is_some_and(|(id, time)| [id, time].iter().all(|n| !n.is_empty() && n.bytes().all(|b| b.is_ascii_hexdigit())))
    };
    for entry in std::fs::read_dir(above).into_iter().flatten().flatten() {
        // The kind of the entry itself: a link is not followed.
        if ours(&entry.file_name().to_string_lossy())
            && entry.path().symlink_metadata().is_ok_and(|m| m.is_dir() && m.uid() == user)
            && let Ok(lock) = File::open(entry.path())
            && lock.try_lock().is_ok()
        {
            let _ = std::fs::remove_dir_all(entry.path());
        }
    }
}

/// The terminal while the scene is in it. It is put back when this goes away.
pub struct Pane {
    before: String,
    /// The number of our picture in the terminal. ph gives it one of its own.
    number: u32,
    folder: Folder,
    files: [Option<Shared>; FILES],
    /// Pictures sent so far.
    sent: usize,
    pub pictures: bool,
    pub cell: (usize, usize),
    pub size: (usize, usize),
    /// The two colours of each half-block cell that is on the screen now. Empty if none is.
    pub shown: Vec<[Rgb; 2]>,
    heard: Receiver<Heard>,
    /// What came from the terminal and is not whole yet, and since when.
    held: Vec<u8>,
    held_since: Instant,
    out: Sender<Vec<String>>,
    /// What is on its way to the terminal, and that the rest of it is not wanted any more.
    writing: usize,
    cut: Arc<AtomicBool>,
    /// Does it answer the question that every terminal answers, and has it answered the last one?
    talks: bool,
    done: bool,
    /// The terminal belongs to the shell again.
    left: bool,
    resumed: Arc<AtomicBool>,
    /// What the scene has to act on.
    pub keys: Vec<Said>,
    pub fresh: bool,
    pub signal: Option<i32>,
    pub gone: bool,
}

impl Drop for Pane {
    fn drop(&mut self) {
        if !crate::fault("view_left") {
            self.leave();
        }
    }
}

impl Pane {
    pub fn open() -> Result<Pane, String> {
        let dumb = std::env::var_os("TERM").is_none_or(|t| t.is_empty() || t == "dumb");
        if dumb || !std::io::stdin().is_terminal() || !std::io::stdout().is_terminal() {
            return Err("view needs a terminal that can show it".into());
        }
        let ask = || Some((stty(&["-g"])?, size()?));
        let (before, size) = ask().ok_or("view cannot ask the terminal for its size")?;
        let folder = Folder::new()?;
        let (hear, heard) = channel();
        let (cut, resumed) = (Arc::new(AtomicBool::new(false)), Arc::new(AtomicBool::new(false)));
        listen(&hear, &before, &resumed).map_err(|e| format!("view cannot listen for signals: {e}"))?;
        let out = writer(hear, cut.clone());
        let mut pane = Pane {
            before,
            number: 0x0e_3000 | (std::process::id() & 0xfff),
            folder,
            files: Default::default(),
            sent: 0,
            pictures: false,
            // A cell is about twice as high as wide, if the terminal does not say.
            cell: (10, 20),
            size,
            shown: vec![],
            heard,
            held: vec![],
            held_since: Instant::now(),
            out,
            writing: 0,
            cut,
            talks: false,
            done: false,
            left: false,
            resumed,
            keys: vec![],
            fresh: true,
            signal: None,
            gone: false,
        };
        stty(&["raw", "-echo"]).ok_or("view cannot set the terminal")?;
        // The last question is one that every terminal answers, so nobody waits long for one that shows no pictures.
        let test = pane.folder.path.join("test");
        std::fs::write(&test, [0; 3]).map_err(|e| format!("cannot write {}: {e}", test.display()))?;
        pane.send(vec![format!("{ENTER}\x1b_Ga=q,U=1,i={},s=1,v=1,f=24,t=f;{}\x1b\\\x1b[16t\x1b[c", pane.number, base64(test.to_string_lossy().as_bytes()))]);
        // The questions are answered first, so that the first picture is of the right kind.
        pane.talks = pane.until(PATIENCE, |p| p.done);
        Ok(pane)
    }

    /// Has the terminal told all this, in these pieces. It is written beside the pictures, since a terminal that is behind does not take it at once.
    pub fn send(&mut self, pieces: Vec<String>) {
        self.writing += 1;
        self.gone |= self.out.send(pieces).is_err();
    }

    /// May something be sent, or is the last still on its way?
    pub fn free(&self) -> bool {
        self.writing == 0
    }

    /// Takes the next that is heard until then. False if there was nothing.
    pub fn hear(&mut self, until: Instant) -> bool {
        match self.heard.recv_timeout(until.saturating_duration_since(Instant::now())) {
            Ok(Heard::Typed(bytes)) if bytes.is_empty() => self.gone = true,
            Ok(Heard::Typed(bytes)) => {
                // The rest of an answer that was cut off does not come any more, and must not swallow the keys.
                if self.held.len() > 1 && self.held_since.elapsed() > 2 * PATIENCE {
                    self.held.clear();
                }
                self.held.extend(bytes);
                self.held_since = Instant::now();
                while let Some(said) = said(&mut self.held) {
                    match said {
                        Said::Pictures => (self.pictures, self.fresh) = (true, true),
                        Said::Cell(wide, high) => {
                            self.fresh |= self.cell != (wide, high);
                            self.cell = (wide, high);
                        }
                        Said::Done => self.done = true,
                        key => self.keys.push(key),
                    }
                }
            }
            Ok(Heard::Size(size)) if size != self.size => {
                (self.size, self.fresh) = (size, true);
                // Another size of the letters gives another number of cells.
                self.send(vec!["\x1b[16t".into()]);
            }
            Ok(Heard::Size(_)) => {}
            // Whoever is told to end does not go on for anything else.
            Ok(Heard::Signal(signal)) => self.signal = self.ends().or(Some(signal)),
            Ok(Heard::Written) => self.writing -= 1,
            Err(RecvTimeoutError::Timeout) => return false,
            Err(RecvTimeoutError::Disconnected) => self.gone = true,
        }
        true
    }

    /// Hears until something is so, or the terminal is gone, or the time is over.
    pub fn until(&mut self, most: Duration, so: impl Fn(&Pane) -> bool) -> bool {
        let end = Instant::now() + most;
        while !so(self) && !self.gone && self.hear(end) {}
        so(self)
    }

    /// The signal that ends the program, if one came.
    pub fn ends(&self) -> Option<i32> {
        self.signal.filter(|s| *s != SIGTSTP)
    }

    /// Has the scene something to act on?
    pub fn wants(&self) -> bool {
        self.fresh || self.gone || !self.keys.is_empty() || self.signal.is_some() || self.resumed.load(SeqCst)
    }

    /// Gives the terminal back as it was.
    fn leave(&mut self) {
        if std::mem::replace(&mut self.left, true) {
            return;
        }
        // What is on its way comes to its end first, without the rest of a long picture.
        self.cut.store(true, SeqCst);
        self.until(PATIENCE, Pane::free);
        self.cut.store(false, SeqCst);
        let picture = if self.pictures { format!("\x1b_Ga=d,d=I,i={},q=2\x1b\\", self.number) } else { String::new() };
        let back = if crate::fault("view_alternate") { "" } else { "\x1b[?1049l" };
        // Answers that still come belong to us and not to the shell. The one to the last question is the last.
        let ask = if self.talks { "\x1b[c" } else { "" };
        self.done = !self.talks;
        self.send(vec![format!("{picture}\x1b[0m\x1b[?25h{back}{ask}")]);
        self.until(PATIENCE, |p| p.done && p.free());
        stty(&[&self.before]);
        // macOS marks a terminal that takes whole lines again until somebody reads from it. The thread that listens does so, and is given the time.
        for _ in 0..20 {
            if self.gone || stty(&["-g"]).is_none_or(|now| now == self.before) {
                break;
            }
            std::thread::sleep(Duration::from_millis(5));
        }
    }

    /// Takes the terminal again after a stop, if there was one.
    pub fn resume(&mut self) -> bool {
        if !self.resumed.swap(false, SeqCst) {
            return false;
        }
        // Who was told to end while it was stopped does not touch the terminal again.
        if self.until(Duration::from_millis(50), |p| p.ends().is_some()) {
            return true;
        }
        stty(&["raw", "-echo"]);
        self.size = size().unwrap_or(self.size);
        // What was typed or answered before this belongs to the shell, or is half of an answer.
        self.done = !self.talks;
        self.send(vec![format!("{ENTER}{}", if self.talks { "\x1b[c" } else { "" })]);
        self.until(PATIENCE / 2, |p| p.done);
        self.keys.clear();
        self.held.clear();
        (self.left, self.fresh) = (false, true);
        true
    }

    /// Stops the program, as ctrl-z does with others, and comes back when it goes on.
    pub fn stop(&mut self, typed: bool) {
        self.leave();
        if typed {
            // The keys of the terminal are off, so nobody else has heard of it: all that the shell has started together has to stop.
            let _ = Command::new("/bin/kill").args(["-TSTP", "0"]).stdin(Stdio::null()).stderr(Stdio::null()).spawn();
            self.until(PATIENCE, |p| p.signal.is_some());
        }
        if self.ends().is_some() {
            return;
        }
        self.signal = None;
        // Without a shell to go back to, a stopped program could never go on. The system knows: it stops no other program of ours then.
        let other = Command::new("/bin/sh").args(["-c", "kill -TSTP $$"]).stdin(Stdio::null()).stdout(Stdio::null()).spawn();
        if let Ok(mut other) = other {
            let stopped = |id: u32| Command::new("/bin/ps").args(["-o", "stat=", "-p", &id.to_string()]).output().is_ok_and(|o| o.stdout.starts_with(b"T"));
            let end = Instant::now() + 2 * PATIENCE;
            while other.try_wait().is_ok_and(|ended| ended.is_none()) {
                // On a busy machine it may not have come that far. Then there most likely is a shell.
                if stopped(other.id()) || Instant::now() > end {
                    let _ = emulate_default_handler(SIGSTOP);
                    let _ = other.kill();
                    break;
                }
                std::thread::sleep(Duration::from_millis(5));
            }
            let _ = other.wait();
        }
        self.resumed.store(true, SeqCst);
    }

    /// The size of the picture: as wide and high as the room for it, and no larger than was asked for.
    pub fn picture_size(&self, most: (usize, usize)) -> (usize, usize) {
        let (columns, rows) = (self.size.0, self.size.1 - 1);
        if !self.pictures {
            return (columns, rows * 2);
        }
        let (wide, high) = ((columns * self.cell.0) as f64, (rows * self.cell.1) as f64);
        let share = (most.0 as f64 / wide).min(most.1 as f64 / high).min(1.0);
        ((wide * share).round().max(1.0) as usize, (high * share).round().max(1.0) as usize)
    }

    /// What makes the terminal show this picture.
    pub fn picture(&mut self, options: &Options, pixels: &[u8]) -> Result<String, String> {
        let (columns, rows) = (self.size.0, self.size.1 - 1);
        if !self.pictures {
            return Ok(self.halves(columns, pixels));
        }
        let file = self.folder.path.join(format!("{}.rgb", self.sent % FILES));
        let shared = match &mut self.files[self.sent % FILES] {
            Some(shared) => Ok(shared),
            none => Shared::new(&file).map(|new| none.insert(new)),
        };
        shared.and_then(|s| s.put(pixels)).map_err(|e| format!("cannot keep a picture of {} bytes in {}: {e}", pixels.len(), self.folder.path.display()))?;
        self.sent += 1;
        let name = base64(file.to_string_lossy().as_bytes());
        Ok(format!("\x1b_Ga=T,U=1,q=2,i={},f=24,s={},v={},c={columns},r={rows},S={},t=f;{name}\x1b\\", self.number, options.width, options.height, pixels.len()))
    }

    /// The cells that stand for the picture. They stay when the next one comes.
    pub fn places(&self) -> String {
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

/// What the program hears of.
enum Heard {
    /// Empty when the terminal is gone.
    Typed(Vec<u8>),
    Size((usize, usize)),
    Signal(i32),
    /// The terminal has taken what was sent.
    Written,
}

/// Writes beside the pictures, since a terminal that does not read holds up whoever writes.
fn writer(hear: Sender<Heard>, cut: Arc<AtomicBool>) -> Sender<Vec<String>> {
    let (out, pieces) = channel::<Vec<String>>();
    std::thread::spawn(move || {
        for pieces in pieces {
            let mut out = std::io::stdout().lock();
            let done = pieces.iter().take_while(|_| !cut.load(SeqCst)).try_for_each(|p| out.write_all(p.as_bytes())).and_then(|()| out.flush());
            if hear.send(if done.is_ok() { Heard::Written } else { Heard::Typed(vec![]) }).is_err() {
                return;
            }
        }
    });
    out
}

/// Listens to the keys and to the signals. The threads end with the program.
fn listen(hear: &Sender<Heard>, before: &str, resumed: &Arc<AtomicBool>) -> std::io::Result<()> {
    // Set before anything else runs again, so that no picture sees the time that has gone by.
    signal_hook::flag::register(SIGCONT, resumed.clone())?;
    let mut signals = signal_hook::iterator::Signals::new([SIGTERM, SIGINT, SIGHUP, SIGQUIT, SIGTSTP, SIGCONT, SIGWINCH])?;
    let (typed, hear, before) = (hear.clone(), hear.clone(), before.to_string());
    std::thread::spawn(move || {
        let mut bytes = [0; 1024];
        loop {
            let read = match std::io::stdin().read(&mut bytes) {
                // After a stop.
                Err(e) if e.kind() == std::io::ErrorKind::Interrupted => continue,
                read => read.unwrap_or(0),
            };
            if typed.send(Heard::Typed(bytes[..read].to_vec())).is_err() || read == 0 {
                return;
            }
        }
    });
    std::thread::spawn(move || {
        for signal in signals.forever() {
            let _ = match signal {
                SIGWINCH | SIGCONT => size().map_or(Ok(()), |s| hear.send(Heard::Size(s))),
                signal => hear.send(Heard::Signal(signal)),
            };
            if ![SIGWINCH, SIGCONT, SIGTSTP].contains(&signal) {
                // The scene has its time to end well. A terminal that does not read, or a picture that takes minutes, must not keep it.
                std::thread::sleep(END);
                stty(&[&before]);
                if let Some(folder) = LEFT.lock().unwrap_or_else(|e| e.into_inner()).take() {
                    let _ = std::fs::remove_dir_all(folder);
                }
                let _ = emulate_default_handler(signal);
            }
        }
    });
    Ok(())
}

fn base64(bytes: &[u8]) -> String {
    const LETTERS: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let four = |three: &[u8]| {
        let n = three.iter().fold(0u32, |n, b| n << 8 | *b as u32) << (8 * (3 - three.len()));
        (0..4).map(|i| if i > three.len() { '=' } else { LETTERS[(n >> (18 - 6 * i)) as usize & 63] as char }).collect::<String>()
    };
    bytes.chunks(3).map(four).collect()
}
