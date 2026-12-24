//! The command line of COMMANDS.md.

use e3d::load::{check::check, open};
use e3d::show::look::{BRIGHT, DIM, Look, State, clean, fail};
use serde_json::Value;
use std::io::{IsTerminal, Write};
use std::path::Path;
use std::process::ExitCode;

const COMMANDS: [(&str, &str, &str); 9] = [
    ("check", "FILE...", "what is wrong with glTF files"),
    ("draw", "SCENE -o OUT.png", "one picture"),
    ("raw", "SCENE -o DIR --show A,B", "numbers for each pixel"),
    ("at", "SCENE X Y", "what is at a pixel"),
    ("tree", "SCENE", "every node and every animation"),
    ("run", "[SCENE]", "one-line commands, one JSON line back for each"),
    ("film", "SCENE -o OUT.mp4 --fps N --seconds S", "a film"),
    ("view", "SCENE", "the scene in a pane, turned with the keys"),
    ("compare", "A.png B.png [-o DIFF.png]", "how different two pictures are"),
];

fn main() -> ExitCode {
    let mut args: Vec<String> = std::env::args_os().skip(1).map(|a| a.to_string_lossy().into_owned()).collect();
    let json = args.iter().any(|a| a == "--json");
    args.retain(|a| a != "--json");
    let look = Look::new(json, std::io::stdout().is_terminal());
    let Some(command) = args.first() else {
        help(look);
        return ExitCode::FAILURE;
    };
    let done = match command.as_str() {
        "help" | "--help" | "-h" => {
            help(look);
            Ok(true)
        }
        "check" => check_files(look, &args[1..]),
        name if COMMANDS.iter().any(|c| c.0 == name) => scene(name, &args[1..]),
        name => Err(format!("there is no command {name}; e3d help lists them")),
    };
    match done {
        Ok(true) => ExitCode::SUCCESS,
        Ok(false) => ExitCode::FAILURE,
        Err(why) => {
            fail(json, &why);
            ExitCode::FAILURE
        }
    }
}

/// Prints a line. When nobody reads any more, as in `e3d check * | head`, there is no reason to go on.
fn say(line: &str) {
    if writeln!(std::io::stdout(), "{line}").is_err() {
        std::process::exit(1);
    }
}

fn help(look: Look) {
    if look != Look::Plain {
        say(&format!("{}\n", look.title("e3d", "a 3D engine for a pane")));
    }
    let wide = COMMANDS.iter().map(|c| c.1.len()).max().unwrap_or(0);
    for (name, takes, what) in COMMANDS {
        let name = look.paint(look.glow(0), &format!("{name:<8}"));
        say(&format!("  {name} {} {}", look.paint(BRIGHT, &format!("{takes:<wide$}")), look.paint(DIM, what)));
    }
}

/// The commands that need a scene. None is built yet, but a file that they will never take is refused already.
fn scene(command: &str, args: &[String]) -> Result<bool, String> {
    if let Some(name) = args.first().filter(|a| a.ends_with(".gltf") || a.ends_with(".glb")) {
        let opened = check(Path::new(name));
        if let Some(error) = opened.errors.first() {
            return Err(format!("{name} is broken: {} {}: {}", error.code, error.at, error.message));
        }
        let refused = opened.file.as_ref().map(|f| f.refused()).unwrap_or_default();
        if !refused.is_empty() && !e3d::fault("refuse") {
            return Err(format!("{name} requires {}, which e3d does not support", refused.join(", ")));
        }
    }
    Err(format!("{command} is not built yet"))
}

fn check_files(look: Look, files: &[String]) -> Result<bool, String> {
    if let Some(option) = files.iter().find(|f| f.starts_with('-')) {
        return Err(format!("check has no option {option}"));
    }
    if files.is_empty() {
        return Err("check needs a file: e3d check FILE...".into());
    }
    let count = |n: usize, what: &str| format!("{n} {what}{}", if n == 1 { "" } else { "s" });
    if look != Look::Plain {
        say(&format!("{}\n", look.title("e3d check", &count(files.len(), "file"))));
    }
    // One long name must not push the answers of all others to the edge.
    let wide = files.iter().map(|f| clean(f).chars().count()).filter(|n| *n <= 60).max().unwrap_or(0);
    let mut sums = [0; 3];
    for name in files {
        let found = check(Path::new(name));
        let (errors, warnings) = (found.errors.len(), found.warnings.len());
        let (sum, state, words) = match (errors, warnings) {
            (0, 0) => (0, State::Done, "good".into()),
            (0, n) => (1, State::Blocked, count(n, "warning")),
            (n, 0) => (2, State::Error, count(n, "error")),
            (n, m) => (2, State::Error, format!("{}, {}", count(n, "error"), count(m, "warning"))),
        };
        sums[sum] += 1;
        if look == Look::Plain {
            say(&format!(r#"{{"file":{},"errors":{},"warnings":{}}}"#, Value::from(name.as_str()), issues(&found.errors), issues(&found.warnings)));
            continue;
        }
        say(&format!("  {} {} {}", look.mark(state), look.paint(BRIGHT, &format!("{:<wide$}", clean(name))), look.paint(DIM, &words)));
        let code = found.errors.iter().chain(&found.warnings).map(|i| i.code.len()).max().unwrap_or(0);
        for (state, issue) in found.errors.iter().map(|i| (State::Error, i)).chain(found.warnings.iter().map(|i| (State::Blocked, i))) {
            let name = look.paint(BRIGHT, &format!("{:<code$}", issue.code));
            say(&format!("    {} {name} {}", look.mark(state), look.paint(DIM, &clean(&issue.at))));
            say(&look.wrap(DIM, 6, &issue.message));
        }
    }
    if look != Look::Plain {
        let all = [(State::Done, "good"), (State::Blocked, "with warnings"), (State::Error, "broken")];
        let parts = sums.iter().zip(all).filter(|(n, _)| **n > 0);
        let parts: Vec<String> = parts.map(|(n, (state, what))| format!("{} {} {}", look.mark(state), look.paint(BRIGHT, &n.to_string()), look.paint(DIM, what))).collect();
        say(&format!("\n  {}", parts.join("  ")));
    }
    Ok(sums[2] == 0)
}

/// A list of issues in JSON, with the keys in the order of COMMANDS.md.
fn issues(all: &[open::Issue]) -> String {
    let one = |i: &open::Issue| format!(r#"{{"code":"{}","at":{},"message":{}}}"#, i.code, Value::from(i.at.as_str()), Value::from(i.message.as_str()));
    format!("[{}]", all.iter().map(one).collect::<Vec<_>>().join(","))
}
