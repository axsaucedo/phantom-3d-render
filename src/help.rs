//! What each command takes. The help of the program, the help of a command and the errors about words all come from here.

use crate::show::look::{BRIGHT, DIM, Look, me};

pub struct Command {
    pub name: &'static str,
    pub takes: &'static str,
    what: &'static str,
    more: &'static str,
    /// It runs in a fresh clone. `{}` is the name of the program.
    example: &'static str,
}

const SCENE: &str = "SCENE is a glTF file (.gltf or .glb) or a scene file (any other name).";

pub const COMMANDS: [Command; 9] = [
    Command {
        name: "check",
        takes: "FILE...",
        what: "what is wrong with glTF files",
        more: "FILE is a .gltf or .glb file. Each fault has the code that the Khronos validator uses, and its place. It exits with 1 if a file has an error, and with 0 if there are only warnings.",
        example: "{} check examples/knot.glb examples/stage.glb",
    },
    Command { name: "draw", takes: "SCENE -o OUT.png", what: "one picture", more: "", example: "{} draw examples/deep.scene -o deep.png --size 1280x720" },
    Command {
        name: "raw",
        takes: "SCENE -o DIR --show A,B",
        what: "numbers for each pixel",
        more: "DIR gets A.npy for each name, for numpy, and nodes.json with the paths of the nodes.",
        example: "{} raw examples/knot.glb -o knot-numbers --show depth,normal",
    },
    Command {
        name: "at",
        takes: "SCENE X Y",
        what: "what is at a pixel",
        more: "X counts from the left and Y from the top, both from 0.",
        example: "{} at examples/deep.scene 320 200",
    },
    Command { name: "tree", takes: "SCENE", what: "every node and every animation", more: "", example: "{} tree examples/deep.scene" },
    Command {
        name: "run",
        takes: "[SCENE]",
        what: "one-line commands, one JSON line back for each",
        more: LINES,
        example: "echo 'draw knot.png size=320x200' | {} run examples/knot.glb",
    },
    Command {
        name: "film",
        takes: "SCENE -o OUT.mp4 --fps N --seconds S",
        what: "a film",
        more: "The film is written by ffmpeg, which has to be installed. Both sides of the picture have to be even.",
        example: "{} film examples/deep.scene -o deep.mp4 --seconds 2",
    },
    Command {
        name: "view",
        takes: "SCENE",
        what: "the scene in a pane, turned with the keys",
        more: "The arrow keys turn it, + and - go nearer and farther, space stops and starts time, and q ends it.",
        example: "{} view examples/deep.scene",
    },
    Command {
        name: "compare",
        takes: "A.png B.png [-o DIFF.png]",
        what: "how different two pictures are",
        more: "A.png and B.png have the same size. The answer is the FLIP value, from 0 for no difference to 1. DIFF.png shows where they differ.",
        example: "{} draw examples/knot.glb -o a.png\n{} draw examples/knot.glb -o b.png --exposure 2\n{} compare a.png b.png -o difference.png",
    },
];

const LINES: &str = "Each line of stdin is a command. SCENE is opened first, if there is one.
add PATH node|model|sun|lamp|spot|camera [KEY=VALUE...]
script PATH NAME [KEY=VALUE...]
play PATH NAME [once]
stop PATH
set PATH KEY=VALUE...
move PATH NEW_PARENT [keep]
remove PATH
later LINE
step SECONDS
draw OUT.png [KEY=VALUE...]
raw DIR show=A,B [KEY=VALUE...]
at X Y [KEY=VALUE...]
tree
save FILE
The keys of draw, raw and at are their options without the dashes, as in draw out.png size=320x200. {} help draw lists them.
The keys of a node are pos=X,Y,Z turn=X,Y,Z scale=N, for a model file=FILE, for a light color=R,G,B power=N, for a lamp and a spot also range=N, for a spot inner=D outer=D, for a camera fov=D look=X,Y,Z.
The scripts are spin speed=N, and probe.";

/// Commands, how the option is written, and what it means with its default.
const OPTIONS: [(&str, &str, &str); 23] = [
    (PICTURE, "--size WxH", "pixels (default 640x400)"),
    (PICTURE, "--camera PATH", "a camera of the scene, by its path in tree (default the first, else a view that fits the whole scene)"),
    (PICTURE, "--eye X,Y,Z", "a camera of your own stands here, in place of --camera; it needs --look"),
    (PICTURE, "--look X,Y,Z", "and looks at this point"),
    (PICTURE, "--fov D", "with this vertical angle in degrees (default 45)"),
    (PICTURE, "--play NAME", "an animation, by its name or its number from 0 (default none)"),
    (PICTURE, "--time S", "the second of that animation to show (default 0)"),
    (PICTURE, "--ambient N", "light from all sides (default 0 if the scene has a light, else 0.3)"),
    (PICTURE, "--exposure N", "multiplies the light (default 1)"),
    (PICTURE, "--background R,G,B", "one linear colour where nothing is (default dark purple)"),
    (PICTURE, "--threads N", "threads of the processor (default all cores)"),
    (PICTURE, "--gpu", "draw with the GPU of this Mac, through Metal (default the processor)"),
    ("draw film view", "--smooth N", "each pixel is the average of N x N points, 1 to 16 (default 2)"),
    ("draw", "-o OUT.png", "the picture to write, always needed"),
    ("raw", "-o DIR", "the folder to write to, always needed"),
    ("raw", "--show A,B", "always needed, any of depth, position, face, normal, node, base, metal, rough, diffuse, specular, emit, light"),
    ("film", "-o OUT.mp4", "the film to write, always needed"),
    ("film", "--fps N", "pictures a second (default 30)"),
    ("film", "--seconds S", "how long it is, 24 hours at most (default 5)"),
    (
        "view",
        "--pictures HOW",
        "how the terminal gets pictures: file on this machine, stream over ssh too, cells in any terminal with 24 bit colours (default auto, which asks the terminal)",
    ),
    ("view", "--rest SECONDS", "time stops after so long without a key, 0 for never (default 600)"),
    ("compare", "-o DIFF.png", "a picture of the difference (default none)"),
    ("check draw raw at tree film compare", "--json", "answer in JSON in a terminal too, as in a pipe"),
];
const PICTURE: &str = "draw raw at film view";

fn of(command: &str) -> impl Iterator<Item = &'static (&'static str, &'static str, &'static str)> {
    OPTIONS.iter().filter(move |o| o.0.split(' ').any(|c| c == command))
}

/// How an option of a command is written, by its name without the dashes.
pub fn option(command: &str, name: &str) -> Option<&'static str> {
    of(command).map(|o| o.1).find(|o| o.split(' ').next().is_some_and(|o| o.trim_start_matches('-') == name))
}

/// What to do about an error of the command line: all these words are in it, and this helps. The first that fits counts. The lines of `run` answer
/// without it, since a program reads them.
const ADVICE: [(&[&str], &str); 29] = [
    (&["no place for pictures"], "make room there, set TMPDIR to another folder, or take --pictures cells"),
    (&[" has no option "], "{} help {command} lists them"),
    (&["would be lost"], "give it another name"),
    (&["cannot write ", "No such file"], "make its folder first"),
    (&["cannot write ", "Is a directory"], "give the name of a file"),
    (&["cannot write ", "ermission denied"], "choose a place that you may write to"),
    (&["gives no reason"], ""),
    (&["cannot write "], "make room or choose another place"),
    (&["cannot make "], "-o takes the name of a folder that is there or can be made"),
    (&[" line ", "o such file"], "paths in a scene file are seen from its own folder"),
    (&[" line ", "There is no file"], "paths in a scene file are seen from its own folder"),
    (&["cannot read ", "Is a directory"], "give a .gltf, .glb or scene file in it"),
    (&["cannot read ", "No such file"], "check the name and the folder"),
    (&["There is no file"], "check the name and the folder"),
    (&[" is not a file"], "give a .gltf, .glb or scene file on the disk"),
    (&["ermission denied"], "you may not read it"),
    (&["a scene file has only"], "if it is a model, its name has to end in .gltf or .glb"),
    (&["valid UTF-8"], "a scene file is text, and the name of a model ends in .gltf or .glb"),
    (&[" is broken: "], "{} check FILE lists all that is wrong with it"),
    (&[" requires ", "does not support"], "programs that know it, such as Blender or gltf-transform, can often open the model and save it again without that"),
    (&["the textures take"], "make them smaller in the model"),
    (&["cannot be decoded"], "replace that image in the model"),
    (&["needs ffmpeg"], "install it, as with brew install ffmpeg or apt install ffmpeg"),
    (&["no GPU"], "without --gpu the processor draws the same"),
    (&["view needs a terminal"], "{} draw writes a picture instead"),
    (&["different sizes"], "draw both with the same --size"),
    (&["is no PNG"], "compare takes PNG files, as draw writes them"),
    (&["raw needs show"], "as in --show depth,node"),
    (&["is outside the picture"], "X and Y count from 0, and --size makes it larger"),
];

/// The error with what to do about it, if there is something.
pub fn advise(command: &str, why: String) -> String {
    let fits = ADVICE.iter().find(|(words, _)| words.iter().all(|w| why.contains(w)));
    fits.filter(|(_, advice)| !advice.is_empty()).map_or(why.clone(), |(_, advice)| format!("{why}; {}", advice.replace("{}", me()).replace("{command}", command)))
}

/// What a command takes, for an error.
pub fn usage(command: &str) -> String {
    let takes = COMMANDS.iter().find(|c| c.name == command).map_or("", |c| c.takes);
    format!("{command} takes {takes}; {} help {command} says more", me())
}

/// A row with a name and what it means, which goes on below itself where the terminal ends.
fn row(look: Look, option: &(&str, &str, &str)) -> String {
    let meaning = if look == Look::Plain { option.2.into() } else { look.wrap(DIM, 23, option.2).trim_start().to_string() };
    format!("  {} {meaning}", look.paint(BRIGHT, &format!("{:<20}", option.1)))
}

fn text(look: Look, text: &str) -> String {
    if look == Look::Plain { format!("  {text}") } else { look.wrap(DIM, 2, text) }
}

fn example(look: Look, command: &Command) -> String {
    let lines = command.example.lines().map(|line| format!("  {}", look.paint(look.glow(0), &line.replace("{}", me()))));
    lines.collect::<Vec<_>>().join("\n")
}

/// The help of one command.
pub fn command(look: Look, name: &str) -> Option<String> {
    let command = COMMANDS.iter().find(|c| c.name == name)?;
    let mut out = if look == Look::Plain { vec![text(look, command.what)] } else { vec![look.title(&format!("{} {name}", me()), command.what)] };
    let options = if of(name).next().is_some() { " [OPTIONS]" } else { "" };
    out.extend([String::new(), format!("  {}", look.paint(BRIGHT, &format!("{} {name} {}{options}", me(), command.takes))), String::new()]);
    if command.takes.contains("SCENE") {
        out.push(text(look, SCENE));
    }
    out.extend(command.more.replace("{}", me()).lines().map(|line| text(look, line)));
    if !options.is_empty() {
        out.push(String::new());
        out.extend(of(name).map(|o| row(look, o)));
    }
    out.extend([String::new(), text(look, "For example"), example(look, command)]);
    Some(out.join("\n"))
}

/// The help of the program.
pub fn all(look: Look) -> String {
    let mut out = if look == Look::Plain { vec![] } else { vec![look.title(me(), "glTF scenes in a terminal pane"), String::new()] };
    let wide = COMMANDS.iter().map(|c| c.takes.len()).max().unwrap_or(0);
    for c in &COMMANDS {
        out.push(format!("  {} {} {}", look.paint(look.glow(0), &format!("{:<8}", c.name)), look.paint(BRIGHT, &format!("{:<wide$}", c.takes)), look.paint(DIM, c.what)));
    }
    let mut last = "";
    for option in &OPTIONS {
        if option.0 != last {
            out.extend([String::new(), text(look, &format!("Options of {}", option.0.replace(' ', ", ")))]);
        }
        last = option.0;
        out.push(row(look, option));
    }
    out.extend([String::new(), text(look, "For example")]);
    out.extend(["view", "draw", "film"].iter().filter_map(|name| COMMANDS.iter().find(|c| c.name == *name)).map(|c| example(look, c)));
    out.extend([String::new(), text(look, &format!("{} help COMMAND says all about one of them, and {0} version which one this is", me()))]);
    out.join("\n")
}
