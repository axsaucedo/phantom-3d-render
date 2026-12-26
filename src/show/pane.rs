//! The terminal while the scene is in it: what is sent to it, what it says, and how it is left.

use super::look::{Rgb, STTY, fail};
use super::map::Shared;
use crate::scene::commands::Options;
use signal_hook::consts::{SIGCONT, SIGHUP, SIGINT, SIGQUIT, SIGSTOP, SIGTERM, SIGTSTP, SIGUSR1, SIGWINCH};
use signal_hook::low_level::emulate_default_handler;
use std::collections::VecDeque;
use std::fs::File;
use std::io::{IsTerminal, Read, Write};
use std::os::unix::fs::{DirBuilderExt, MetadataExt};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::atomic::{AtomicBool, Ordering::SeqCst};
use std::sync::mpsc::{Receiver, RecvTimeoutError, Sender, channel};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

/// The numbers of the three questions: is a picture taken from a file, from a file that is not there, and from the stream? No picture has them.
const FILE: usize = 31;
const NO_FILE: usize = 32;
const DATA: usize = 33;
/// Pictures that may be on their way without an answer, and how long an answer takes if that is too many.
const AHEAD: usize = 3;
const SLOW: Duration = Duration::from_millis(200);
/// The most that a command of the kitty protocol may carry.
const PIECE: usize = 4096;
/// How long the terminal may take to answer, and to take what is on its way to it.
const PATIENCE: Duration = Duration::from_secs(1);
/// How long the rest of an answer may take.
const MOMENT: Duration = Duration::from_millis(500);
/// After this long a program that was told to end does so in the middle of a picture, and after the second in the middle of putting the terminal back.
const SOON: Duration = Duration::from_millis(700);
const END: Duration = Duration::from_secs(3);
/// Ends a picture that was cut off on its way through the stream.
const HALF: &str = "\x1b_Gm=0,q=2\x1b\\";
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

/// The way in which a picture is shown, as COMMANDS.md says.
#[derive(Clone, Copy, PartialEq)]
pub enum Way {
    File,
    Stream,
    Cells,
}

/// What came from the terminal: a key, or an answer.
pub enum Said {
    /// How far it turns the camera: steps to the right, up and nearer.
    Turn([f64; 3]),
    Space,
    /// To the background, as ctrl-z asks.
    Stop,
    Quit,
    /// A key without a meaning.
    Other,
    /// About the picture or the question with this number: is it good?
    Answer(usize, bool),
    /// What the terminal calls itself.
    Name(String),
    Cell(usize, usize),
    /// It has answered all it was asked before this.
    Done,
}

/// Where a string from the terminal ends, and whether it is whole. No string has a ctrl-c in it, or an escape without its backslash: then the rest of it does not come.
fn ended(rest: &[u8]) -> Option<(usize, bool)> {
    let end = rest.iter().position(|b| [0x1b, 3].contains(b))?;
    match rest[end..] {
        [0x1b] => None,
        [0x1b, b'\\', ..] => Some((end + 4, true)),
        _ => Some((end + 2, false)),
    }
}

/// Takes what is whole from the front of `held`.
fn said(held: &mut Vec<u8>) -> Option<Said> {
    loop {
        let (used, said) = match held.as_slice() {
            [] | [0x1b] => return None,
            [0x1b, b'_', rest @ ..] => {
                let (used, whole) = ended(rest)?;
                let text = String::from_utf8_lossy(&rest[..used - if whole { 4 } else { 2 }]);
                let id = text.split([',', ';', 'G']).find_map(|key| key.strip_prefix("i=")?.parse().ok());
                (used, id.filter(|_| whole).map(|id| Said::Answer(id, text.ends_with(";OK"))))
            }
            [0x1b, b'P', rest @ ..] => {
                let (used, whole) = ended(rest)?;
                let name = rest[..used - if whole { 4 } else { 2 }].strip_prefix(b">|").filter(|_| whole);
                (used, name.map(|name| Said::Name(String::from_utf8_lossy(name).into())))
            }
            [0x1b, kind @ (b'[' | b'O'), rest @ ..] => {
                let end = rest.iter().position(|b| (0x40..=0x7e).contains(b) || [0x1b, 3].contains(b))?;
                let numbers: Vec<usize> = rest[..end].split(|b| *b == b';').filter_map(|n| std::str::from_utf8(n).ok()?.parse().ok()).collect();
                let turn = if crate::fault("view_keys") { -1.0 } else { 1.0 };
                let said = match (rest[end], &numbers[..]) {
                    (b'C', _) => Some(Said::Turn([turn, 0.0, 0.0])),
                    (b'D', _) => Some(Said::Turn([-turn, 0.0, 0.0])),
                    (b'A', _) => Some(Said::Turn([0.0, turn, 0.0])),
                    (b'B', _) => Some(Said::Turn([0.0, -turn, 0.0])),
                    (b't', [6, high, wide]) if high * wide > 0 => Some(Said::Cell(*wide, *high)),
                    (b'c', _) => Some(Said::Done),
                    // No terminal ends an answer so, but a cut one may stand before a key.
                    (b'q', _) if *kind == b'[' => Some(Said::Quit),
                    _ => None,
                };
                (end + if [0x1b, 3].contains(&rest[end]) { 2 } else { 3 }, said)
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
                    _ => Some(Said::Other),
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
    let out = Command::new(STTY).args(args).stdin(Stdio::inherit()).stderr(Stdio::null()).output().ok()?;
    out.status.success().then(|| String::from_utf8_lossy(&out.stdout).trim().to_string())
}

/// Gives the terminal the modes that it had.
fn restore(before: &str) {
    stty(&[before]);
    // macOS marks a terminal that takes whole lines again until somebody reads from it. The thread that listens does so, and is given the time.
    for _ in 0..20 {
        if stty(&["-g"]).is_none_or(|now| now == before) {
            break;
        }
        std::thread::sleep(Duration::from_millis(5));
    }
}

/// Ends a program that was told to, by a signal or a key, unless the scene does so by itself before: it may be at a picture that takes minutes, or wait
/// for a terminal that does not read.
fn end(signal: Option<i32>, before: &str, cut: &AtomicBool) {
    std::thread::sleep(SOON);
    give_back(before, cut, END - SOON);
    match signal {
        Some(signal) => drop(emulate_default_handler(signal)),
        None => std::process::exit(0),
    }
}

/// Gives the terminal back and removes the files, from beside the scene. Whoever has begun to already is given `time` for it.
fn give_back(before: &str, cut: &AtomicBool, time: Duration) {
    let text = back().take();
    if let Some(text) = text {
        cut.store(true, SeqCst);
        let (tell, told) = channel();
        // Beside this, since the terminal may not take it.
        std::thread::spawn(move || {
            let mut out = std::io::stdout().lock();
            let _ = out.write_all(text.as_bytes()).and_then(|()| out.flush());
            let _ = tell.send(());
        });
        let _ = told.recv_timeout(PATIENCE / 2);
    } else {
        std::thread::sleep(time);
    }
    restore(before);
    if let Some(folder) = LEFT.lock().unwrap_or_else(|e| e.into_inner()).take() {
        clear(&folder);
    }
}

/// Lets no fault of the program itself leave the terminal as it is. Nothing is dropped after a panic, since the program ends without going back up.
fn guard(before: &str, cut: &Arc<AtomicBool>) {
    let (before, cut, first) = (before.to_string(), cut.clone(), Mutex::new(()));
    std::panic::set_hook(Box::new(move |fault| {
        // Several threads that draw may fail together. The first ends the program, and the others wait here for that.
        let _first = first.lock();
        give_back(&before, &cut, PATIENCE);
        fail(false, &format!("a fault in e3d itself: {}", fault.to_string().replace('\n', " ")));
        std::process::exit(1);
    }));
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

/// Why the terminal cannot get a file. src/help.rs says what to do about it.
fn nowhere(folder: &Path, why: &dyn std::fmt::Display) -> String {
    format!("there is no place for pictures in {}: {why}", folder.display())
}

/// What puts the screen back, as long as nobody has begun to. Whoever takes it does it.
static BACK: Mutex<Option<String>> = Mutex::new(None);

fn back() -> std::sync::MutexGuard<'static, Option<String>> {
    BACK.lock().unwrap_or_else(|e| e.into_inner())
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
                made => made.map_err(|e| nowhere(&path, &e))?,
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
        Err(nowhere(&above, &"its folders are taken"))
    }
}

/// The one file that only the question about files is for.
const TEST: &str = "test";

/// Removes the files that a view makes, and the folder if nothing else is in it. Somebody may have put something there.
fn clear(folder: &Path) {
    for name in (0..FILES).map(|n| format!("{n}.rgb")).chain([TEST.into()]) {
        let _ = std::fs::remove_file(folder.join(name));
    }
    let _ = std::fs::remove_dir(folder);
}

impl Drop for Folder {
    fn drop(&mut self) {
        if !crate::fault("view_files") {
            clear(&self.path);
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
            clear(&entry.path());
        }
    }
}

/// The terminal while the scene is in it. It is put back when this goes away.
pub struct Pane {
    before: String,
    /// The number of our picture in the terminal. ph gives it one of its own.
    number: u32,
    /// The way that was asked for, and the one that is used.
    chosen: Option<Way>,
    way: Way,
    /// Inside tmux, which hands on only what is wrapped. In screen, which knows only 256 colours.
    pub tmux: bool,
    screen: bool,
    /// What the three questions were answered with, and that they were asked.
    oks: [Option<bool>; 3],
    judged: bool,
    /// Since when pictures wait for an answer. Did one ever come, and has nobody ever answered in time?
    asked: VecDeque<Instant>,
    heeds: bool,
    deaf: bool,
    /// The last answer took long, so only one picture is on its way, and this is how long the next may take.
    slow: bool,
    patience: Duration,
    /// The last picture, and when it is sent again if it was lost.
    still: Vec<String>,
    again: Option<Instant>,
    folder: Option<Folder>,
    files: [Option<Shared>; FILES],
    /// Pictures sent so far.
    sent: usize,
    pub cell: (usize, usize),
    pub size: (usize, usize),
    /// The two colours of each half-block cell that is on the screen now. Empty if none is.
    pub shown: Vec<[Rgb; 2]>,
    heard: Receiver<Heard>,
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
    pub fn open(chosen: Option<Way>) -> Result<Pane, String> {
        let dumb = std::env::var_os("TERM").is_none_or(|t| t.is_empty() || t == "dumb");
        if dumb || !std::io::stdin().is_terminal() || !std::io::stdout().is_terminal() {
            return Err("view needs a terminal that can show it".into());
        }
        let ask = || Some((stty(&["-g"])?, size()?));
        let (before, size) = ask().ok_or("view cannot ask the terminal for its size")?;
        let (hear, heard) = channel();
        let (cut, resumed) = (Arc::new(AtomicBool::new(false)), Arc::new(AtomicBool::new(false)));
        listen(&hear, &before, &resumed, &cut).map_err(|e| format!("view cannot listen for signals: {e}"))?;
        let out = writer(hear, cut.clone());
        let mut pane = Pane {
            before,
            // Two programs that run have different numbers, so their pictures do not meet.
            number: 0x40_0000 | std::process::id(),
            chosen,
            way: chosen.unwrap_or(Way::Cells),
            tmux: false,
            screen: false,
            oks: [None; 3],
            judged: false,
            asked: VecDeque::new(),
            heeds: false,
            deaf: false,
            slow: false,
            patience: PATIENCE,
            still: vec![],
            again: None,
            folder: None,
            files: Default::default(),
            sent: 0,
            // A cell is about twice as high as wide, if the terminal does not say.
            cell: (10, 20),
            size,
            shown: vec![],
            heard,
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
        *back() = Some(String::new());
        pane.remember();
        guard(&pane.before, &pane.cut);
        stty(&["raw", "-echo"]).ok_or("view cannot set the terminal")?;
        // The last question is one that every terminal answers, so nobody waits long for one that does not know the others.
        pane.screen = std::env::var_os("TERM").is_some_and(|t| t.to_string_lossy().starts_with("screen"));
        pane.send(vec![format!("{ENTER}\x1b[>q\x1b[16t\x1b[c")]);
        pane.talks = pane.until(PATIENCE, |p| p.done);
        if pane.tmux {
            // The cells take their number from the colour, and only the 256 come through as they are. Two views have the same in one of 222 cases.
            pane.number = 34 + std::process::id() % 222;
        }
        pane.remember();
        if pane.talks {
            pane.ask()?;
        }
        Ok(pane)
    }

    /// The first answer came after all, but late: then the other questions have their turn.
    pub fn wakened(&mut self) -> Result<(), String> {
        if self.done && !self.talks {
            self.talks = true;
            self.ask()?;
        }
        Ok(())
    }

    /// Asks which way of showing a picture works. A terminal that says yes to a file that is not there has not looked.
    fn ask(&mut self) -> Result<(), String> {
        if self.chosen.is_some() || self.screen {
            return Ok(());
        }
        let folder = Folder::new()?;
        let (test, none) = (folder.path.join(TEST), folder.path.join("none"));
        std::fs::write(&test, [0; 3]).map_err(|e| nowhere(&folder.path, &e))?;
        self.folder = Some(folder);
        let name = |path: &Path| base64(path.to_string_lossy().as_bytes());
        let questions = [(FILE, 'f', name(&test)), (NO_FILE, 'f', name(&none)), (DATA, 'd', "AAAA".into())];
        let mut all: Vec<String> = questions.iter().map(|(id, from, what)| self.wrap(&format!("\x1b_Ga=q,U=1,i={id},s=1,v=1,f=24,t={from};{what}\x1b\\"))).collect();
        all.push(self.wrap("\x1b[c"));
        self.done = false;
        self.send(all);
        // tmux says nothing if it does not hand on the questions.
        self.until(if self.tmux { PATIENCE / 2 } else { PATIENCE }, |p| p.done || p.oks[2].is_some());
        self.judged = true;
        self.judge();
        if self.way != Way::File && self.oks[2].is_some() {
            self.folder = None;
        }
        Ok(())
    }

    /// Takes the best way that the answers allow.
    fn judge(&mut self) {
        let [file, none, data] = self.oks.map(|ok| ok == Some(true));
        let far = ["SSH_CONNECTION", "SSH_TTY"].iter().any(|name| std::env::var_os(name).is_some());
        let way = match (file, none, data) {
            (true, false, _) => Way::File,
            (true, true, _) if !far => Way::File,
            (true, true, _) | (_, _, true) => Way::Stream,
            _ => Way::Cells,
        };
        if way != self.way {
            (self.way, self.fresh) = (way, true);
            self.asked.clear();
            self.remember();
        }
    }

    /// Keeps what puts the screen back up to date, for the case that this thread is not there to do it.
    fn remember(&self) {
        let text = self.farewell(if self.way == Way::Stream { HALF } else { "" });
        if let Some(back) = &mut *back() {
            *back = text;
        }
    }

    /// The end of the picture, the usual colours, the cursor and the screen from before.
    fn farewell(&self, half: &str) -> String {
        let picture = if self.placed() { self.wrap(&format!("{half}\x1b[?2026l\x1b_Ga=d,d=I,i={},q=2\x1b\\", self.number)) } else { String::new() };
        let back = if crate::fault("view_alternate") { "" } else { "\x1b[?1049l" };
        format!("{picture}\x1b[?2026l\x1b[0m\x1b[?25h{back}")
    }

    /// What the terminal around tmux is told, and not tmux itself.
    fn wrap(&self, text: &str) -> String {
        if self.tmux { format!("\x1bPtmux;{}\x1b\\", text.replace('\x1b', "\x1b\x1b")) } else { text.into() }
    }

    /// Are half blocks what is left, and not what was asked for?
    pub fn fell(&self) -> bool {
        self.chosen.is_none() && self.way == Way::Cells
    }

    /// Do cells stand for the picture?
    pub fn placed(&self) -> bool {
        self.way != Way::Cells
    }

    /// Has the terminal told all this, in these pieces. It is written beside the pictures, since a terminal that is behind does not take it at once.
    pub fn send(&mut self, pieces: Vec<String>) {
        let pieces = if self.screen { pieces.iter().map(|p| few(p)).collect() } else { pieces };
        self.writing += 1;
        self.gone |= self.out.send(pieces).is_err();
    }

    /// May the next picture be sent? Not as long as the terminal is behind with those before it.
    pub fn free(&mut self, now: Instant) -> bool {
        if self.asked.front().is_some_and(|since| now.duration_since(*since) > self.patience) {
            // Lost, as in a tmux window that is not in front. Or nobody ever answers here, and then nobody waits.
            self.asked.clear();
            self.deaf = !self.heeds;
            self.again = self.heeds.then_some(now + PATIENCE);
        }
        self.writing == 0 && (self.deaf || self.asked.len() < if self.slow { 1 } else { AHEAD })
    }

    /// When the scene has to look again though nothing moves: a picture that was lost is sent once more.
    pub fn wakes(&self) -> Option<Instant> {
        self.again.or(self.asked.front().filter(|_| self.heeds).map(|since| *since + self.patience))
    }

    /// The last picture once more, if it was lost.
    pub fn lost(&mut self, now: Instant) -> Vec<String> {
        if self.again.is_none_or(|at| at > now) {
            return vec![];
        }
        self.again = None;
        if !self.still.is_empty() {
            self.asked.push_back(now);
        }
        self.still.clone()
    }

    fn answered(&mut self) {
        if let Some(since) = self.asked.pop_front() {
            let took = since.elapsed();
            (self.heeds, self.deaf, self.slow) = (true, false, took > SLOW);
            self.patience = (took * 4).clamp(PATIENCE, 10 * PATIENCE);
        }
    }

    /// Takes the next that is heard until then. False if there was nothing.
    pub fn hear(&mut self, until: Instant) -> bool {
        match self.heard.recv_timeout(until.saturating_duration_since(Instant::now())) {
            Ok(Heard::Gone) => self.gone = true,
            Ok(Heard::Said(said)) => match said {
                Said::Answer(id @ FILE..=DATA, ok) => {
                    self.oks[id - FILE] = Some(ok);
                    // One that comes late still counts.
                    if self.judged {
                        self.judge();
                    }
                }
                Said::Answer(..) => self.answered(),
                Said::Name(name) => (self.tmux, self.screen) = (name.starts_with("tmux"), false),
                Said::Cell(wide, high) => {
                    self.fresh |= self.cell != (wide, high);
                    self.cell = (wide, high);
                }
                Said::Done => {
                    self.done = true;
                    if self.way == Way::Cells {
                        self.answered();
                    }
                }
                key => self.keys.push(key),
            },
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
        self.fresh || self.gone || (self.done && !self.talks) || !self.keys.is_empty() || self.signal.is_some() || self.resumed.load(SeqCst)
    }

    /// Gives the terminal back as it was.
    fn leave(&mut self) {
        if std::mem::replace(&mut self.left, true) {
            return;
        }
        if back().take().is_none() {
            // The thread that listens is at it already, and ends the program.
            loop {
                std::thread::sleep(END);
            }
        }
        // What is on its way comes to its end first, but on a slow line without the rest of the picture.
        self.until(PATIENCE / 4, |p| p.writing == 0);
        self.cut.store(true, SeqCst);
        let half = if self.way == Way::Stream && self.writing > 0 { HALF } else { "" };
        self.until(PATIENCE, |p| p.writing == 0);
        self.cut.store(false, SeqCst);
        // Answers that still come belong to us and not to the shell. The one to the last question is the last. In tmux the terminal around it answers later
        // than tmux does.
        let ask = match (self.talks, self.placed()) {
            (true, true) => self.wrap("\x1b[c"),
            (true, false) => "\x1b[c".into(),
            _ => String::new(),
        };
        self.done = !self.talks;
        self.send(vec![self.farewell(half) + &ask]);
        self.until(PATIENCE, |p| p.done && p.writing == 0);
        restore(&self.before);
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
        *back() = Some(String::new());
        self.remember();
        stty(&["raw", "-echo"]);
        self.size = size().unwrap_or(self.size);
        // What was typed or answered before this belongs to the shell.
        self.done = !self.talks;
        self.send(vec![format!("{ENTER}{}", if self.talks { "\x1b[c" } else { "" })]);
        self.until(PATIENCE / 2, |p| p.done);
        self.keys.clear();
        self.asked.clear();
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

    /// Rows for the picture. In a very high terminal the marks run out, and the rest stays empty.
    fn rows(&self) -> usize {
        let marks: u32 = ROWS.iter().map(|(a, b)| b - a + 1).sum();
        (self.size.1 - 1).min(if self.placed() { marks as usize } else { usize::MAX })
    }

    /// The size of the picture: as wide and high as the room for it, and no larger than was asked for.
    pub fn picture_size(&self, most: (usize, usize)) -> (usize, usize) {
        let (columns, rows) = (self.size.0, self.rows());
        if !self.placed() {
            return (columns, rows * 2);
        }
        let (wide, high) = ((columns * self.cell.0) as f64, (rows * self.cell.1) as f64);
        let share = (most.0 as f64 / wide).min(most.1 as f64 / high).min(1.0);
        ((wide * share).round().max(1.0) as usize, (high * share).round().max(1.0) as usize)
    }

    /// What makes the terminal show this picture, and say so. A long one is in pieces, so that the last can be left out.
    pub fn picture(&mut self, options: &Options, pixels: &[u8]) -> Result<Vec<String>, String> {
        let head = format!("a=T,U=1,i={},c={},r={}", self.number, self.size.0, self.rows());
        let pieces = match self.way {
            Way::Cells => vec![self.halves(self.size.0, pixels) + if self.talks { "\x1b[c" } else { "" }],
            Way::File => {
                let name = base64(self.keep(pixels)?.to_string_lossy().as_bytes());
                vec![self.wrap(&format!("\x1b_G{head},f=24,s={},v={},S={},t=f;{name}\x1b\\", options.width, options.height, pixels.len()))]
            }
            Way::Stream => {
                let data = base64(&packed(options.width, options.height, pixels)?);
                let count = data.len().div_ceil(PIECE);
                let piece = |(i, part): (usize, &[u8])| {
                    let head = if i == 0 { format!("{head},f=100,t=d,") } else { String::new() };
                    self.wrap(&format!("\x1b_G{head}m={};{}\x1b\\", u8::from(i + 1 < count), String::from_utf8_lossy(part)))
                };
                let pieces = data.as_bytes().chunks(PIECE).enumerate().map(piece);
                // The old picture goes when the new one begins, so the terminal around tmux has to hold its screen too.
                [self.wrap("\x1b[?2026h")].into_iter().chain(pieces).chain([self.wrap("\x1b[?2026l")]).collect()
            }
        };
        if self.placed() || self.talks {
            self.asked.push_back(Instant::now());
        }
        self.again = None;
        self.still = if self.placed() { pieces.clone() } else { vec![] };
        Ok(pieces)
    }

    /// Puts a picture into the next file, where the terminal reads it.
    fn keep(&mut self, pixels: &[u8]) -> Result<PathBuf, String> {
        let folder = match &mut self.folder {
            Some(folder) => folder,
            none => none.insert(Folder::new()?),
        };
        let file = folder.path.join(format!("{}.rgb", self.sent % FILES));
        let shared = match &mut self.files[self.sent % FILES] {
            Some(shared) => Ok(shared),
            none => Shared::new(&file).map(|new| none.insert(new)),
        };
        shared.and_then(|s| s.put(pixels)).map_err(|e| nowhere(&folder.path, &e))?;
        self.sent += 1;
        Ok(file)
    }

    /// The cells that stand for the picture. They stay when the next one comes.
    pub fn places(&self) -> String {
        let [_, r, g, b] = self.number.to_be_bytes();
        let colour = if self.tmux { format!("5;{}", self.number) } else { format!("2;{r};{g};{b}") };
        let marks = ROWS.iter().flat_map(|(a, b)| *a..=*b).filter_map(char::from_u32);
        let row = |(y, mark): (usize, char)| format!("\x1b[{};1H\x1b[38;{colour}m{PLACE}{mark}\u{305}{}\x1b[0m", y + 1, PLACE.to_string().repeat(self.size.0 - 1));
        marks.take(self.rows()).enumerate().map(row).collect()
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
    Said(Said),
    /// The terminal has.
    Gone,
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
            if hear.send(if done.is_ok() { Heard::Written } else { Heard::Gone }).is_err() {
                return;
            }
        }
    });
    out
}

/// Makes keys and answers of the bytes from the terminal. An answer without an end is given up after a moment, and must not swallow the keys.
fn understand(typed: &Receiver<Vec<u8>>, hear: &Sender<Heard>, before: &str, cut: &Arc<AtomicBool>) {
    let (mut held, mut since, mut quit): (Vec<u8>, _, _) = (vec![], Instant::now(), false);
    loop {
        let bytes = if held.is_empty() { typed.recv().map_err(RecvTimeoutError::from) } else { typed.recv_timeout((since + MOMENT).saturating_duration_since(Instant::now())) };
        match bytes {
            Ok(bytes) => {
                if held.is_empty() {
                    (since, quit) = (Instant::now(), false);
                }
                quit |= bytes == b"q";
                held.extend(bytes);
            }
            // A q that came alone was a key after all, and so was an escape with nothing behind it.
            Err(RecvTimeoutError::Timeout) if quit => held = vec![b'q'],
            Err(RecvTimeoutError::Timeout) => held = if held == [0x1b] { vec![0] } else { vec![] },
            Err(RecvTimeoutError::Disconnected) => {
                let _ = hear.send(Heard::Gone);
                return;
            }
        }
        let long = held.len();
        while let Some(said) = said(&mut held) {
            assert!(!(crate::fault("panic_key") && matches!(said, Said::Turn(_))), "planted");
            if let Said::Quit = said {
                let (before, cut) = (before.to_string(), cut.clone());
                std::thread::spawn(move || end(None, &before, &cut));
            }
            if hear.send(Heard::Said(said)).is_err() {
                return;
            }
        }
        if held.len() < long {
            (since, quit) = (Instant::now(), false);
        }
    }
}

/// Listens to the keys and to the signals. The threads end with the program.
fn listen(hear: &Sender<Heard>, before: &str, resumed: &Arc<AtomicBool>, cut: &Arc<AtomicBool>) -> std::io::Result<()> {
    // Set before anything else runs again, so that no picture sees the time that has gone by.
    signal_hook::flag::register(SIGCONT, resumed.clone())?;
    let mut signals = signal_hook::iterator::Signals::new([SIGTERM, SIGINT, SIGHUP, SIGQUIT, SIGUSR1, SIGTSTP, SIGCONT, SIGWINCH])?;
    let (typed, bytes) = channel();
    let (keys, hear) = (hear.clone(), hear.clone());
    let ([before, was], [cut, off]) = ([before.to_string(), before.to_string()], [cut.clone(), cut.clone()]);
    std::thread::spawn(move || understand(&bytes, &keys, &was, &off));
    std::thread::spawn(move || {
        let mut bytes = [0; 1024];
        loop {
            let read = match std::io::stdin().read(&mut bytes) {
                // After a stop.
                Err(e) if e.kind() == std::io::ErrorKind::Interrupted => continue,
                read => read.unwrap_or(0),
            };
            if read == 0 || typed.send(bytes[..read].to_vec()).is_err() {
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
                end(Some(signal), &before, &cut);
            }
        }
    });
    Ok(())
}

/// The picture as a PNG, packed fast rather than small: at 30 a second most of the time belongs to the picture.
fn packed(width: usize, height: usize, pixels: &[u8]) -> Result<Vec<u8>, String> {
    let mut out = vec![];
    let mut encoder = png::Encoder::new(&mut out, width as u32, height as u32);
    encoder.set_color(png::ColorType::Rgb);
    encoder.set_compression(png::Compression::Fast);
    encoder.write_header().and_then(|mut w| w.write_image_data(pixels)).map_err(|e| format!("cannot pack a picture: {e}"))?;
    Ok(out)
}

fn base64(bytes: &[u8]) -> String {
    const LETTERS: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let mut out = String::with_capacity(bytes.len().div_ceil(3) * 4);
    for three in bytes.chunks(3) {
        let n = three.iter().fold(0u32, |n, b| n << 8 | *b as u32) << (8 * (3 - three.len()));
        out.extend((0..4).map(|i| if i > three.len() { '=' } else { LETTERS[(n >> (18 - 6 * i)) as usize & 63] as char }));
    }
    out
}

/// The same text with each colour as the nearest of the 256 that screen knows.
fn few(text: &str) -> String {
    let mut parts = text.split("\x1b[");
    let mut out = parts.next().unwrap_or_default().to_string();
    for part in parts {
        let (numbers, rest) = part.split_at(part.find(|c: char| !c.is_ascii_digit() && c != ';').unwrap_or(part.len()));
        let (numbers, mut kept) = (numbers.split(';').collect::<Vec<_>>(), vec![]);
        let mut left = &numbers[..];
        // From the front, since the numbers of a colour may be 38 and 2 themselves.
        while let [first, more @ ..] = left {
            left = more;
            kept.push(first.to_string());
            if let ("38" | "48", ["2", r, g, b, more @ ..], true) = (*first, more, rest.starts_with('m')) {
                kept.push(format!("5;{}", nearest([r, g, b].map(|n| n.parse().unwrap_or(0)))));
                left = more;
            }
        }
        out += &format!("\x1b[{}{rest}", kept.join(";"));
    }
    out
}

/// Of a cube of six steps and a row of greys. The first 16 are left out, since every terminal has its own.
fn nearest(colour: Rgb) -> u8 {
    const STEPS: [i32; 6] = [0, 95, 135, 175, 215, 255];
    let of = |i: usize| if i < 216 { [i / 36, i / 6 % 6, i % 6].map(|s| STEPS[s]) } else { [8 + 10 * (i as i32 - 216); 3] };
    let away = |i: &usize| of(*i).iter().zip(colour).map(|(a, b)| (a - i32::from(b)).pow(2)).sum::<i32>();
    16 + (0..240).min_by_key(away).unwrap_or(0) as u8
}
