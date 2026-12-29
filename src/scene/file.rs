//! The words of a line, the keys of a node, and both written back: what `add`, `set` and `save` share.

use crate::draw::view::{Camera, Lens, upright};
use crate::load::read::{Kind, Light};
use crate::scene::commands::kinds;
use crate::scene::tree::{Node, Place, degrees_of, turn_of};
use glam::{DMat3, DQuat, DVec3};
use std::path::{Component, Path, PathBuf};
use std::sync::Arc;

/// Every key of a node: its name, the kinds that have it, and what it takes. With no kinds, all have it.
const KEYS: [(&str, &[&str], &str); 11] = [
    ("file", &["model"], "a glTF file or a scene file"),
    ("pos", &[], "X,Y,Z"),
    ("turn", &[], "X,Y,Z in degrees"),
    ("scale", &[], "N or X,Y,Z"),
    ("look", &["camera"], "X,Y,Z"),
    ("color", &["sun", "lamp", "spot"], "R,G,B, each from 0"),
    ("power", &["sun", "lamp", "spot"], "a number from 0"),
    ("range", &["lamp", "spot"], "metres above 0"),
    ("inner", &["spot"], "degrees from 0 to below outer"),
    ("outer", &["spot"], "degrees above inner, at most 90"),
    ("fov", &["camera"], "degrees between 0 and 180"),
];

/// Splits at blanks, but not between double quotes, which may also start inside a word.
pub fn words(line: &str) -> Result<Vec<String>, String> {
    let (mut out, mut word, mut quoted) = (vec![], None::<String>, false);
    let mut chars = line.chars().peekable();
    while let Some(c) = chars.next() {
        if c == '"' {
            quoted = !quoted;
            word.get_or_insert_default();
        } else if c.is_whitespace() && !quoted {
            out.extend(word.take());
        } else {
            let c = if c == '\\' && quoted { chars.next_if(|n| matches!(n, '"' | '\\')).unwrap_or(c) } else { c };
            word.get_or_insert_default().push(c);
        }
    }
    out.extend(word);
    if quoted { Err("a double quote is not closed".into()) } else { Ok(out) }
}

/// A word so that `words` gives it back.
pub fn quote(word: &str) -> String {
    if !word.is_empty() && !word.contains(|c: char| c.is_whitespace() || c == '"') {
        return word.into();
    }
    format!("\"{}\"", word.replace('\\', "\\\\").replace('"', "\\\""))
}

/// The words `KEY=VALUE` of a line. None may come twice.
pub fn pairs(words: &[String]) -> Result<Vec<(String, String)>, String> {
    let mut out: Vec<(String, String)> = vec![];
    for word in words {
        let (key, value) = word.split_once('=').ok_or(format!("'{word}' is no KEY=VALUE"))?;
        if out.iter().any(|(k, _)| k == key) {
            return Err(format!("{key} is given twice"));
        }
        out.push((key.into(), value.into()));
    }
    Ok(out)
}

/// Numbers with commas between them. One that 32 bits cannot hold would be infinite in every answer.
pub fn numbers(text: &str) -> Option<Vec<f64>> {
    text.split(',').map(|p| p.trim().parse().ok().filter(|n: &f64| n.abs() <= f32::MAX as f64)).collect()
}

/// A new node of a kind, with the defaults of COMMANDS.md.
pub fn new(kind: &str, name: &str) -> Result<Node, String> {
    let light = |kind| Some(Light { kind, color: DVec3::ONE, power: 1.0, range: f64::INFINITY, inner: 0.0, outer: 45f64.to_radians() });
    let mut node = Node { name: name.into(), ..Node::default() };
    match kind {
        "node" => {}
        "model" => node.animations = Some(Arc::new(vec![])),
        "sun" => node.light = light(Kind::Sun),
        "lamp" => node.light = light(Kind::Lamp),
        "spot" => node.light = light(Kind::Spot),
        "camera" => node.camera = Some(Camera { lens: Lens::Angle(45f64.to_radians()), near: 0.001, far: f64::INFINITY }),
        _ => return Err(format!("there is no kind {kind}; there are node, model, sun, lamp, spot and camera")),
    }
    Ok(node)
}

/// Gives a node the values of keys. After an error it is half changed, so the caller works on a copy.
pub fn set(node: &mut Node, degrees: &mut DVec3, keys: &[(String, String)]) -> Result<(), String> {
    let has = kinds(node);
    let mut look = None;
    for (name, value) in keys {
        let (_, of, wants) = KEYS.iter().find(|k| k.0 == name).ok_or(format!("there is no key {name}"))?;
        if !of.is_empty() && !of.iter().any(|k| has.contains(k)) {
            return Err(format!("a {} has no {name}", has.first().unwrap_or(&"node")));
        }
        let given = numbers(value).unwrap_or_default();
        let one = |fits: fn(f64) -> bool| if let [n] = given[..] { Some(n).filter(|n| fits(*n)) } else { None };
        let three = || <[f64; 3]>::try_from(&given[..]).ok().map(DVec3::from);
        let bad = || format!("{name} takes {wants}, not '{value}'");
        match (name.as_str(), &mut node.light, &mut node.camera) {
            ("file", ..) => return Err("file is only given when a model is added: remove it and add it again".into()),
            ("pos", ..) => match &mut node.place {
                Place::Parts { pos, .. } => *pos = three().ok_or_else(bad)?,
                Place::Matrix { all, .. } => all.w_axis = three().ok_or_else(bad)?.extend(1.0),
            },
            ("turn", ..) => {
                *degrees = three().ok_or_else(bad)?;
                let (pos, _, scale) = node.place.parts();
                node.place = Place::Parts { pos, turn: turn_of(*degrees), scale };
            }
            ("scale", ..) => {
                let scale = one(|_| true).map(DVec3::splat).or(three()).ok_or_else(bad)?;
                if let Place::Matrix { .. } = node.place {
                    *degrees = degrees_of(node.place.parts().1);
                    node.place = Place::Parts { pos: node.place.parts().0, turn: turn_of(*degrees), scale };
                } else if let Place::Parts { scale: s, .. } = &mut node.place {
                    *s = scale;
                }
            }
            ("look", ..) => look = Some(three().ok_or_else(bad)?),
            ("color", Some(light), _) => light.color = three().filter(|c| c.min_element() >= 0.0).ok_or_else(bad)?,
            ("power", Some(light), _) => light.power = one(|n| n >= 0.0).ok_or_else(bad)?,
            ("range", Some(light), _) => light.range = one(|n| n > 0.0).ok_or_else(bad)?,
            ("inner", Some(light), _) => light.inner = one(|n| (0.0..90.0).contains(&n)).ok_or_else(bad)?.to_radians(),
            ("outer", Some(light), _) => light.outer = one(|n| n > 0.0 && n <= 90.0).ok_or_else(bad)?.to_radians(),
            ("fov", _, Some(camera)) => camera.lens = Lens::Angle(one(|n| n > 0.0 && n < 180.0).ok_or_else(bad)?.to_radians()),
            _ => return Err(bad()),
        }
    }
    if keys.iter().any(|(k, _)| k == "inner" || k == "outer") && node.light.is_some_and(|l| l.inner >= l.outer) {
        return Err("inner has to be smaller than outer".into());
    }
    if let Some(target) = look {
        if keys.iter().any(|(k, _)| k == "turn") {
            return Err("look takes the place of turn: give one of them".into());
        }
        let (pos, _, scale) = node.place.parts();
        let forward = (target - pos).try_normalize().ok_or("look is where the camera stands")?;
        let right = forward.cross(upright(forward)).normalize();
        *degrees = degrees_of(DQuat::from_mat3(&DMat3::from_cols(right, right.cross(forward), -forward)));
        node.place = Place::Parts { pos, turn: turn_of(*degrees), scale };
    }
    Ok(())
}

/// The kind and the keys of a node, as `add` takes them. What is as usual is left out, and so is the file of a model.
pub fn written(node: &Node, degrees: DVec3) -> String {
    let kind = kinds(node).first().copied().unwrap_or("node");
    let usual = new(kind, "").unwrap_or_default();
    let mut out = kind.to_string();
    for (key, ..) in KEYS {
        if let Some(value) = value(node, degrees, key).filter(|v| Some(v) != value(&usual, DVec3::ZERO, key).as_ref() && !(key == "range" && crate::fault("forgets_range"))) {
            out += &format!(" {key}={value}");
        }
    }
    out
}

fn value(node: &Node, degrees: DVec3, key: &str) -> Option<String> {
    let three = |v: DVec3| format!("{},{},{}", v.x + 0.0, v.y + 0.0, v.z + 0.0);
    let (pos, _, scale) = node.place.parts();
    let angle = match node.camera.map(|c| c.lens) {
        Some(Lens::Angle(angle)) => Some(angle),
        _ => None,
    };
    match (key, node.light) {
        ("pos", _) => Some(three(pos)),
        ("turn", _) => Some(three(degrees)),
        ("scale", _) => Some(if scale == DVec3::splat(scale.x) { (scale.x + 0.0).to_string() } else { three(scale) }),
        ("color", Some(light)) => Some(three(light.color)),
        ("power", Some(light)) => Some(light.power.to_string()),
        ("range", Some(light)) => Some(light.range.to_string()),
        ("inner", Some(light)) => Some(exact(light.inner)),
        ("outer", Some(light)) => Some(exact(light.outer)),
        ("fov", _) => angle.map(exact),
        _ => None,
    }
}

/// The degrees that give back these very radians. The plain way there and back may be off by the last bit, and then a pixel may change.
fn exact(radians: f64) -> String {
    let near = radians.to_degrees();
    let all = [near, near.next_up(), near.next_down(), near.next_up().next_up(), near.next_down().next_down()];
    all.into_iter().find(|d| d.to_radians() == radians).unwrap_or(near).to_string()
}

/// How `file` is called from `folder`, which has no links in it.
pub fn relative(file: &Path, folder: &Path) -> Result<String, String> {
    let above = file.parent().filter(|p| !p.as_os_str().is_empty()).unwrap_or(Path::new("."));
    // A link to the file itself stays, since a glTF file looks for its pictures beside its own name.
    let above = above.canonicalize().or_else(|_| std::path::absolute(above)).map_err(|e| format!("cannot find {}: {e}", above.display()))?;
    let whole = above.join(file.file_name().ok_or(format!("{} is no file", file.display()))?);
    let same = whole.components().zip(folder.components()).take_while(|(a, b)| a == b).count();
    let mut out: PathBuf = folder.components().skip(same).map(|_| Component::ParentDir).collect();
    out.extend(whole.components().skip(same));
    out.to_str().map(String::from).ok_or(format!("{} has a name that no line can hold", file.display()))
}

/// A line that a script runs, for a scene file in another folder: the files in it are found from there.
pub fn carried(line: &str, from: &Path, to: &Path) -> Result<String, String> {
    // A scene may hold any number of `later` in a row, so they all go at once and not one inside the other.
    let (mut line, mut row) = (line.trim(), 0);
    while let Some((_, rest)) = line.split_once(char::is_whitespace).filter(|(first, _)| *first == "later") {
        (line, row) = (rest.trim_start(), row + 1);
    }
    if row > 0 {
        return Ok("later ".repeat(row) + &carried(line, from, to)?);
    }
    // A line that cannot be read fails there as it does here.
    let Ok(mut all) = words(line) else { return Ok(line.into()) };
    let found = |file: &str| if Path::new(file).is_absolute() { Ok(file.to_string()) } else { relative(&from.join(file), to) };
    match all.first().map_or("", |w| w) {
        "add" | "script" => {
            for word in &mut all[1..] {
                if let Some(file) = word.strip_prefix("file=") {
                    *word = format!("file={}", found(file)?);
                } else if let Some(line) = word.strip_prefix("do=") {
                    *word = format!("do={}", carried(line, from, to)?);
                }
            }
        }
        "draw" | "raw" | "save" if all.len() > 1 => all[1] = found(&all[1])?,
        _ => return Ok(line.into()),
    }
    Ok(all.iter().map(|w| quote(w)).collect::<Vec<_>>().join(" "))
}
