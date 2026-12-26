//! How e3d looks on a screen: the numbers of LOOK.md. Nothing else names a colour.
//!
//! `Look::new(json, terminal)` chooses between plain output, a terminal, and a terminal inside ph, whose shader lights the neon.
//! A report is `title`, then rows that start with two blanks and are made of `paint` and `mark`.

use std::io::IsTerminal;

pub type Rgb = [u8; 3];

const NEON: Rgb = [184, 44, 255];
const NEON_DEEP: Rgb = [55, 13, 77];
/// Purple, blue and hot pink. A line turns through them and back in `SPAN` cells.
const THREE: [Rgb; 3] = [[168, 112, 255], [0, 176, 255], [255, 94, 135]];
pub const SPAN: usize = 56;
pub const GROUND: Rgb = [16, 8, 26];
/// Where nothing is in a picture: from the first at the top to the second at the bottom, in linear light.
pub const GROUND_TOP: Rgb = [14, 10, 28];
pub const GROUND_BOTTOM: Rgb = [38, 24, 72];
pub const BRIGHT: Rgb = [230, 230, 230];
pub const DIM: Rgb = [150, 150, 150];

/// How different two pixels are, from 0 to 1, as a colour: from the ground through ph's deep neon, purple and pink to white.
pub fn difference(value: f64) -> Rgb {
    const STEPS: [Rgb; 5] = [GROUND, NEON_DEEP, THREE[0], THREE[2], [255; 3]];
    let at = value.clamp(0.0, 1.0) * 4.0;
    let step = (at as usize).min(3);
    let mix = |a: u8, b: u8| {
        let (a, b, share) = (f64::from(a), f64::from(b), at - step as f64);
        let straight = a + (b - a) * share;
        (if crate::fault("flip_steps") { (a * a + (b * b - a * a) * share).sqrt() } else { straight }).round() as u8
    };
    std::array::from_fn(|i| mix(STEPS[step][i], STEPS[step + 1][i]))
}

/// Whatever moves takes this many milliseconds, along `ease`.
pub const MOVE: u32 = 200;

/// How far something has come when the share `u` of its time is over: fast, then settling.
pub fn ease(u: f32) -> f32 {
    1.0 - (1.0 - u.clamp(0.0, 1.0)).powi(4)
}

#[derive(Clone, Copy, PartialEq)]
pub enum State {
    Done,
    /// The mark turns: this is its step, from 0.
    Working(usize),
    Blocked,
    Error,
    Idle,
}

impl State {
    fn mark(self) -> (Rgb, char) {
        match self {
            State::Done => ([41, 201, 121], '●'),
            State::Working(step) => ([79, 163, 255], ['◐', '◓', '◑', '◒'][step % 4]),
            State::Blocked => ([251, 183, 41], '▲'),
            State::Error => ([255, 92, 92], '✕'),
            State::Idle => ([138, 138, 138], '○'),
        }
    }
}

#[derive(Clone, Copy, PartialEq)]
pub enum Look {
    Plain,
    Terminal,
    Ph,
}

impl Look {
    /// `terminal` says whether the output that this is for goes to one.
    pub fn new(json: bool, terminal: bool) -> Look {
        let set = |name| std::env::var_os(name).is_some_and(|v| !v.is_empty());
        let dumb = std::env::var_os("TERM").is_some_and(|t| t == "dumb");
        if (!terminal && !crate::fault("pipe")) || json || set("NO_COLOR") || dumb {
            Look::Plain
        } else if set("PH_PANE") != crate::fault("neon") {
            Look::Ph
        } else {
            Look::Terminal
        }
    }

    pub fn paint(self, colour: Rgb, text: &str) -> String {
        let [r, g, b] = colour;
        if self == Look::Plain { text.into() } else { format!("\x1b[38;2;{r};{g};{b}m{text}\x1b[0m") }
    }

    /// The colour of what glows, at a cell of a line. In ph it is one neon, and the shader turns it.
    pub fn glow(self, cell: usize) -> Rgb {
        if self == Look::Ph {
            return NEON;
        }
        let at = (cell % SPAN) as f32 / SPAN as f32 * 3.0;
        let (from, to) = (THREE[at as usize], THREE[(at as usize + 1) % 3]);
        std::array::from_fn(|i| (from[i] as f32 + (to[i] as f32 - from[i] as f32) * at.fract()).round() as u8)
    }

    /// A line of `cells` that glows.
    pub fn line(self, cells: usize) -> String {
        (0..cells).map(|i| self.paint(self.glow(i), "━")).collect()
    }

    /// A bar of `cells` that is full up to `share`. What is full glows.
    pub fn bar(self, share: f32, cells: usize) -> String {
        let full = (share.clamp(0.0, 1.0) * cells as f32).round() as usize;
        self.line(full) + &self.paint(DIM, &"─".repeat(cells - full))
    }

    /// The mark of a state on its way there: it turns.
    pub fn turning(self, state: State, step: usize) -> String {
        self.paint(state.mark().0, &State::Working(step).mark().1.to_string())
    }

    pub fn mark(self, state: State) -> String {
        let (colour, mark) = state.mark();
        self.paint(colour, &mark.to_string())
    }

    /// A name that glows on a ground of its own.
    pub fn segment(self, name: &str) -> String {
        let [r, g, b] = if self == Look::Ph { NEON_DEEP } else { GROUND };
        let ground = if self == Look::Plain { String::new() } else { format!("\x1b[48;2;{r};{g};{b}m") };
        ground + &self.paint(self.glow(0), &format!(" {name} "))
    }

    /// The first row of a report: its name in a lit segment, a line across, and `right` at the end.
    pub fn title(self, name: &str, right: &str) -> String {
        let cells = width().saturating_sub(name.chars().count() + right.chars().count() + 8);
        format!("  {} {} {}", self.segment(name), self.line(cells), self.paint(DIM, right))
    }

    /// `text` in rows that fit the terminal, each `indent` blanks from the left.
    pub fn wrap(self, colour: Rgb, indent: usize, text: &str) -> String {
        let room = width().saturating_sub(indent + 2);
        let mut rows = vec![String::new()];
        for word in clean(text).split_whitespace() {
            let row = rows.last_mut().unwrap();
            if row.is_empty() {
                row.push_str(word);
            } else if row.chars().count() + 1 + word.chars().count() <= room {
                row.push(' ');
                row.push_str(word);
            } else {
                rows.push(word.into());
            }
        }
        let rows: Vec<String> = rows.iter().map(|row| format!("{:indent$}{}", "", self.paint(colour, row))).collect();
        rows.join("\n")
    }
}

/// Text from a file, safe to put on a screen: it cannot move the cursor, change a colour or turn the direction of a line round.
pub fn clean(text: &str) -> String {
    let turns = |c| matches!(c, '\u{61C}' | '\u{200E}' | '\u{200F}' | '\u{202A}'..='\u{202E}' | '\u{2066}'..='\u{2069}');
    text.chars().map(|c| if c.is_control() || turns(c) { '\u{FFFD}' } else { c }).collect()
}

/// An error that quotes no word of a file at any length: what is too long loses its middle, since the end of a path says the most.
pub fn short(text: &str) -> String {
    let cut = |text: &str, most: usize| {
        let count = text.chars().count();
        if count <= most {
            return text.to_string();
        }
        let half = most / 2;
        text.chars().take(half).chain("...".chars()).chain(text.chars().skip(count - half)).collect()
    };
    cut(&text.split_inclusive(char::is_whitespace).map(|word| cut(word, 200)).collect::<String>(), 2000)
}

/// The name that this program was started with, since it is installed under two.
pub fn me() -> &'static str {
    static ME: std::sync::LazyLock<String> = std::sync::LazyLock::new(|| {
        let start = std::env::args_os().next().unwrap_or_default();
        std::path::Path::new(&start).file_name().map_or("e3d".into(), |name| clean(&name.to_string_lossy()))
    });
    &ME
}

/// Says on stderr, in one line, why a command failed.
pub fn fail(json: bool, why: &str) {
    tell(json, State::Error, why);
}

/// Says something on stderr, in one line with the mark of a state.
pub fn tell(json: bool, state: State, what: &str) {
    let what = &short(what);
    match Look::new(json, std::io::stderr().is_terminal()) {
        Look::Plain => eprintln!("{}: {}", me(), clean(what)),
        look => eprintln!("  {} {}", look.mark(state), look.paint(BRIGHT, &clean(what))),
    }
}

/// Asks and sets the terminal. On a Mac the one of the system, since another of that name may stand before it. Linux systems have it in different places.
pub const STTY: &str = if cfg!(target_os = "macos") { "/bin/stty" } else { "stty" };

/// The columns a report may use: those of the terminal, at most 100. stty asks for them, so that nothing here needs unsafe code.
pub fn width() -> usize {
    static WIDTH: std::sync::OnceLock<usize> = std::sync::OnceLock::new();
    *WIDTH.get_or_init(|| {
        let ask = || {
            let terminal = std::fs::File::open("/dev/tty").ok()?;
            let out = std::process::Command::new(STTY).arg("size").stdin(terminal).stderr(std::process::Stdio::null()).output().ok()?;
            String::from_utf8(out.stdout).ok()?.split_whitespace().nth(1)?.parse().ok()
        };
        ask().filter(|n| *n > 0).unwrap_or(80).clamp(40, 100)
    })
}
