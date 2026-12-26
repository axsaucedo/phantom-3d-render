//! The command line of COMMANDS.md.

use crate::help;
use crate::load::{check::check, open};
use crate::scene::commands::{self, Options};
use crate::scene::{tree::Tree, world::World};
use crate::show::look::{BRIGHT, DIM, Look, State, clean, fail, me, tell};
use crate::show::report::{self, count};
use crate::show::{compare, files, film, stage::Stage, view};
use serde_json::Value;
use std::io::{BufRead, IsTerminal, Write};
use std::path::Path;
use std::process::ExitCode;

pub fn main() -> ExitCode {
    let mut args: Vec<String> = std::env::args_os().skip(1).map(|a| a.to_string_lossy().into_owned()).collect();
    let json = args.iter().any(|a| a == "--json");
    args.retain(|a| a != "--json");
    let look = Look::new(json, std::io::stdout().is_terminal());
    let Some(command) = args.first() else {
        say(&help::all(look));
        return ExitCode::FAILURE;
    };
    let asks = |a: &String| a == "--help" || a == "-h";
    // `help draw` and `draw --help` are the same.
    let about = if asks(command) || command == "help" { args.get(1) } else { args[1..].iter().any(asks).then_some(command) };
    let nothing = |name: &str| Err(format!("there is no command {name}; {} help lists them", me()));
    let done = match command.as_str() {
        _ if about.is_some_and(|c| !asks(c)) => match about.and_then(|c| help::command(look, c)) {
            Some(text) => {
                say(&text);
                Ok(true)
            }
            None => nothing(about.map_or("", |c| c)),
        },
        "help" | "--help" | "-h" => {
            say(&help::all(look));
            Ok(true)
        }
        "version" | "--version" | "-V" => {
            say(&format!("{} {}", me(), env!("CARGO_PKG_VERSION")));
            Ok(true)
        }
        "check" => check_files(look, &args[1..]),
        "draw" | "raw" | "at" | "tree" | "run" | "film" | "view" => scene(look, json, command, &args[1..]),
        "compare" => compare(look, &args[1..]),
        name => nothing(name),
    };
    match done {
        Ok(true) => ExitCode::SUCCESS,
        Ok(false) => ExitCode::FAILURE,
        Err(why) => {
            fail(json, &help::advise(command, why));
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

/// The commands that need a scene.
fn scene(look: Look, json: bool, command: &str, args: &[String]) -> Result<bool, String> {
    let (mut names, mut options, mut to) = (vec![], Options::default(), None);
    // It goes first, so that it is never the value of another option, and the rest reads as it does without it.
    let mut args = args.to_vec();
    if !["tree", "run"].contains(&command) {
        options.gpu = args.iter().any(|a| a == "--gpu");
        args.retain(|a| a != "--gpu");
        if args.iter().any(|a| a.starts_with("--gpu=")) {
            return Err("gpu takes no value".into());
        }
    }
    let mut args = args.iter();
    while let Some(arg) = args.next() {
        // A lone minus may start a number, as in `at SCENE -1 5`.
        let Some(option) = arg.strip_prefix("--").or(arg.strip_prefix('-').filter(|o| o.split('=').next() == Some("o"))) else {
            names.push(arg.as_str());
            continue;
        };
        let name = option.split('=').next().unwrap_or(option);
        let Some(written) = help::option(command, name) else {
            return Err(format!("{command} has no option {}", if ["tree", "run"].contains(&command) { arg } else { name }));
        };
        let value = match option.split_once('=') {
            Some((_, value)) => value,
            None => args.next().ok_or(format!("{arg} needs a value, as in {written}"))?.as_str(),
        };
        if name == "o" { to = Some(value) } else { options.set(command, name, value)? }
    }
    let usage = || help::usage(command);
    if command == "run" {
        return if names.len() > 1 { Err(usage()) } else { run(names.first().copied()) };
    }
    if names.len() != if command == "at" { 3 } else { 1 } {
        return Err(usage());
    }
    let to = Path::new(match command {
        "draw" | "raw" | "film" => to.ok_or_else(usage)?,
        _ => "",
    });
    // What is wrong with the words comes before what is wrong with the scene.
    match command {
        "raw" => options.shows()?,
        "at" => drop(options.pixel(names[1], names[2])?),
        "draw" => files::ending(to, "png")?,
        "film" => files::ending(to, "mp4")?,
        _ => {}
    }
    let world = World::open(names[0])?;
    if let Some(path) = options.camera.as_ref().filter(|_| options.eye.is_none() && options.look.is_none()) {
        camera(world.tree(), path)?;
    }
    let empty = commands::empty(world.tree());
    // Told after the answer, since a command that fails says one line and no more.
    let nothing = || {
        if empty {
            tell(json, State::Blocked, &format!("{} has nothing to draw, so there is only the background", names[0]));
        }
    };
    if command == "view" {
        let name = Path::new(names[0]).file_stem().unwrap_or_default().to_string_lossy();
        return view::view(Stage::new(world, options)?, &name, look).map(|()| true);
    }
    if command == "film" {
        return film(look, Stage::new(world, options)?, to).inspect(|_| nothing());
    }
    let tree = world.tree();
    let rows = match command {
        "tree" if look == Look::Plain => vec![commands::tree_json(tree)],
        "tree" => report::tree(look, tree),
        "at" => {
            let at = commands::at(tree, &options, names[1], names[2])?;
            if look == Look::Plain { vec![at.json()] } else { report::at(look, &at) }
        }
        _ => {
            if command == "draw" {
                commands::draw(tree, &options, to)?
            } else {
                commands::raw(tree, &options, to)?
            }
            let (name, size) = (clean(&to.to_string_lossy()), format!("{}x{}", options.width, options.height));
            if look == Look::Plain {
                vec![commands::OK.into()]
            } else {
                vec![format!("  {} {} {}", look.mark(State::Done), look.paint(look.glow(0), &name), look.paint(DIM, &size))]
            }
        }
    };
    say(&rows.join("\n"));
    if ["draw", "raw"].contains(&command) {
        nothing();
    }
    Ok(true)
}

/// Is this a camera? The error names some that are.
fn camera(tree: &Tree, path: &str) -> Result<(), String> {
    let why = match tree.find(path) {
        Some(node) if tree.nodes[node].camera.is_some() => return Ok(()),
        Some(_) => format!("{path} is no camera"),
        None => format!("no node {path}"),
    };
    let mut cameras = tree.order();
    cameras.retain(|i| tree.nodes[*i].camera.is_some());
    Err(if cameras.is_empty() {
        format!("{why}; there are {}, and none is a camera, so give --eye and --look", tree.some(&tree.order()))
    } else {
        format!("{why}; the cameras are {}", tree.some(&cameras))
    })
}

/// In a terminal a bar shows how far it is, and at the end the name of the film stands in its place.
fn film(look: Look, stage: Stage, to: &Path) -> Result<bool, String> {
    let (width, height, fps, cells) = (stage.options.width, stage.options.height, stage.options.fps, 40);
    let count = film::film(stage, to, |done, all| {
        if look != Look::Plain {
            let bar = look.bar(done as f32 / all as f32, cells);
            print!("  {} {bar} {}\r", look.mark(State::Working(done / 3)), look.paint(DIM, &format!("{done} of {all}")));
            let _ = std::io::stdout().flush();
        }
    })?;
    if look == Look::Plain {
        say(commands::OK);
    } else {
        let facts = format!("{width}x{height} {} {:.2} s", report::count(count, "picture"), count as f64 / fps);
        let name = clean(&to.to_string_lossy());
        let rest = (cells + 24).saturating_sub(name.chars().count() + facts.len());
        say(&format!("  {} {} {}{:rest$}", look.mark(State::Done), look.paint(look.glow(0), &name), look.paint(DIM, &facts), ""));
    }
    Ok(true)
}

fn compare(look: Look, args: &[String]) -> Result<bool, String> {
    let (mut names, mut to, mut args) = (vec![], None, args.iter());
    while let Some(arg) = args.next() {
        match arg.strip_prefix("--").or(arg.strip_prefix('-')) {
            None => names.push(arg.as_str()),
            Some("o") => to = Some(args.next().ok_or("-o needs a value")?.as_str()),
            Some(option) => to = Some(option.strip_prefix("o=").ok_or(format!("compare has no option {arg}"))?),
        }
    }
    let [a, b] = names[..] else { return Err(help::usage("compare")) };
    to.map_or(Ok(()), |to| files::ending(Path::new(to), "png"))?;
    let found = compare::compare(a, b, to.map(Path::new))?;
    if look == Look::Plain {
        say(&found.json());
    } else {
        say(&report::compare(look, &found, [a, b], to).join("\n"));
    }
    Ok(true)
}

/// Answers each line of stdin with one line. A scene that does not open is told as the first answer, and the rest goes on without it.
fn run(name: Option<&str>) -> Result<bool, String> {
    let mut world = World::default();
    if let Some(name) = name {
        match World::open(name) {
            Ok(opened) => {
                world = opened;
                say(&world.told(false));
            }
            Err(why) => say(&commands::error(&why)),
        }
    }
    for line in std::io::stdin().lock().split(b'\n') {
        let line = line.map_err(|e| format!("cannot read stdin: {e}"))?;
        if let Some(answer) = world.line(&String::from_utf8_lossy(&line)) {
            say(&answer);
        }
    }
    Ok(true)
}

fn check_files(look: Look, files: &[String]) -> Result<bool, String> {
    if let Some(option) = files.iter().find(|f| f.starts_with('-')) {
        return Err(format!("check has no option {option}"));
    }
    if files.is_empty() {
        return Err(format!("check needs a file: {} check FILE...", me()));
    }
    if look != Look::Plain {
        say(&format!("{}\n", look.title(&format!("{} check", me()), &count(files.len(), "file"))));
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
