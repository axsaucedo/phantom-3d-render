//! The pose of an animation at one moment, by appendix C of the glTF specification.

use crate::load::read::{Animation, Channel, Curve, Target};
use crate::scene::tree::{Place, Tree, unit};
use glam::{DQuat, DVec3};

/// The animation of this name, the first that fits, or else of this number.
pub fn find<'a>(tree: &'a Tree, name: &str) -> Result<&'a Animation, String> {
    let order = tree.order();
    let all = || order.iter().flat_map(|i| tree.nodes[*i].animations.iter().flat_map(|a| a.iter().enumerate()));
    let named = all().find(|(_, a)| a.name.as_deref() == Some(name));
    let numbered = || all().find(|(k, _)| name.parse() == Ok(*k));
    if let Some((_, found)) = named.or_else(numbered) {
        return Ok(found);
    }
    let names: Vec<String> = all().map(|(k, a)| a.name.clone().map_or(format!("{k}"), |name| format!("{k} '{name}'"))).collect();
    let root = tree.roots.first().map_or("the scene", |r| &tree.nodes[*r].name);
    Err(if names.is_empty() { format!("no animation '{name}': {root} has none") } else { format!("no animation '{name}'; there are {}", names.join(", ")) })
}

/// Moves what the animation moves. Everything else stays as it is in `tree`.
pub fn pose(tree: &mut Tree, animation: &Animation, time: f64) {
    // Keys are 32 bit numbers. The end that `tree` names has to be the last key when it is typed back.
    let time = time as f32 as f64;
    let time = if crate::fault("again") && animation.seconds > 0.0 { time % animation.seconds as f64 } else { time };
    for channel in &animation.channels {
        let node = &mut tree.nodes[channel.node];
        let value = value(channel, time);
        match (channel.target, &mut node.place) {
            (Target::Weights, _) if !crate::fault("still_shapes") => node.weights = value,
            (Target::Pos, Place::Parts { pos, .. }) => *pos = DVec3::from_slice(&value),
            (Target::Turn, Place::Parts { turn, .. }) => *turn = unit(DQuat::from_slice(&value)),
            (Target::Scale, Place::Parts { scale, .. }) => *scale = DVec3::from_slice(&value),
            _ => {}
        }
    }
}

/// The numbers of a channel at a time. Before the first key and after the last they hold.
fn value(channel: &Channel, time: f64) -> Vec<f64> {
    let times = &channel.times;
    let cubic = channel.curve == Curve::Cubic;
    let size = channel.values.len() / times.len() / if cubic { 3 } else { 1 };
    // Each key of a cubic curve has the tangent in, the value and the tangent out.
    let part = |key: usize, part: usize| channel.values[(if cubic { key * 3 + part } else { key }) * size..][..size].iter().map(|v| *v as f64);
    let after = times.partition_point(|t| *t as f64 <= time);
    let key = after.saturating_sub(1);
    if after == 0 || after == times.len() || (channel.curve == Curve::Step && !crate::fault("no_step")) {
        return part(key, 1).collect();
    }
    let (start, end) = (times[key] as f64, times[after] as f64);
    let (long, s) = (end - start, (time - start) / (end - start));
    if cubic {
        let (s2, s3) = (s * s, s * s * s);
        let reach = if crate::fault("tangents") {
            0.0
        } else if crate::fault("unscaled") {
            1.0
        } else {
            long
        };
        let ends = part(key, 1).zip(part(after, 1));
        let tangents = part(key, 2).zip(part(after, 0));
        let curve = |((p, q), (out, into)): ((f64, f64), (f64, f64))| {
            (2.0 * s3 - 3.0 * s2 + 1.0) * p + reach * (s3 - 2.0 * s2 + s) * out + (3.0 * s2 - 2.0 * s3) * q + reach * (s3 - s2) * into
        };
        return ends.zip(tangents).map(curve).collect();
    }
    let (from, to): (Vec<f64>, Vec<f64>) = (part(key, 1).collect(), part(after, 1).collect());
    let (a, b) = if channel.target == Target::Turn { shares(&from, &to, s) } else { (1.0 - s, s) };
    from.iter().zip(&to).map(|(p, q)| a * p + b * q).collect()
}

/// How much of two turns is in the one between them, so that it moves at an even speed and by the shorter way.
fn shares(from: &[f64], to: &[f64], s: f64) -> (f64, f64) {
    // Files round their turns, and only turns of length 1 have the angle of their product.
    let [p, q] = [from, to].map(|t| 1.0 / DQuat::from_slice(t).length());
    let dot = DQuat::from_slice(from).dot(DQuat::from_slice(to)) * p * q;
    let q = if dot < 0.0 && !crate::fault("longer") { -q } else { q };
    let angle = if crate::fault("longer") { dot } else { dot.abs() }.clamp(-1.0, 1.0).acos();
    // So close together the straight line is the same, and the formula would divide by nothing.
    if angle < 1e-6 || crate::fault("straight") {
        return ((1.0 - s) * p, s * q);
    }
    (((1.0 - s) * angle).sin() / angle.sin() * p, (s * angle).sin() / angle.sin() * q)
}
