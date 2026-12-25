//! `tree` and `at` as a person reads them in a terminal. The facts are those of the JSON.

use super::compare::Compared;
use super::look::{BRIGHT, DIM, Look, State, clean, me, width};
use crate::scene::commands::{At, kinds};
use crate::scene::tree::Tree;

fn three(v: [f32; 3]) -> String {
    // Rounded first, so that no zero gets a minus.
    v.map(|n| format!("{:>9.3}", (n * 1000.0).round() / 1000.0 + 0.0)).join(" ")
}

pub fn count(n: usize, what: &str) -> String {
    format!("{n} {what}{}", if n == 1 { "" } else { "s" })
}

/// The nodes below each other, each under its parent, with what it is and where it is in the world.
pub fn tree(look: Look, tree: &Tree) -> Vec<String> {
    let (order, globals) = (tree.order(), tree.globals());
    let mut out = vec![look.title(&format!("{} tree", me()), &count(order.len(), "node")), String::new()];
    // Very deep and very long names must not push the numbers to the edge.
    let room = width().saturating_sub(54).max(12);
    let mut deep = vec![0; tree.nodes.len()];
    let names: Vec<String> = order
        .iter()
        .map(|i| {
            deep[*i] = tree.nodes[*i].parent.map_or(0, |p| deep[p] + 1);
            format!("{:1$}{2}", "", (deep[*i] * 2).min(room / 2), clean(&tree.nodes[*i].name))
        })
        .collect();
    let wide = names.iter().map(|n| n.chars().count()).filter(|n| *n <= room).max().unwrap_or(0);
    for (row, (i, name)) in order.iter().zip(&names).enumerate() {
        let name = look.paint(look.glow(row), &format!("{name:<wide$}"));
        let what = look.paint(DIM, &format!("{:<16}", kinds(&tree.nodes[*i]).join(" ")));
        out.push(format!("  {name}  {what} {}", look.paint(BRIGHT, &three(globals[*i].w_axis.truncate().as_vec3().to_array()))));
    }
    let animations: Vec<_> = order.iter().flat_map(|i| tree.nodes[*i].animations.iter().flat_map(|a| a.iter()).enumerate()).collect();
    if !animations.is_empty() {
        out.push(String::new());
    }
    for (number, a) in animations {
        let name = a.name.as_deref().map_or(format!("animation {number}"), clean);
        out.push(format!("  {} {} {}", look.mark(State::Idle), look.paint(BRIGHT, &name), look.paint(DIM, &format!("{:.2} s", a.seconds))));
    }
    out
}

pub fn at(look: Look, at: &At) -> Vec<String> {
    let mut out = vec![look.title(&format!("{} at", me()), &format!("pixel {},{}", at.x, at.y)), String::new()];
    let Some(seen) = &at.seen else {
        out.push(format!("  {} {}", look.mark(State::Idle), look.paint(DIM, "nothing is there")));
        return out;
    };
    out.push(format!("  {}", look.paint(look.glow(0), &clean(&seen.node))));
    out.push(String::new());
    let mut row = |name: &str, value: String| out.push(format!("  {} {}", look.paint(DIM, &format!("{name:<9}")), look.paint(BRIGHT, &value)));
    row("distance", format!("{:>9.3} m", seen.distance));
    row("position", three(seen.position));
    row("face", three(seen.face));
    row("normal", three(seen.normal));
    if let Some(name) = &seen.material {
        row("material", format!("  {}", clean(name)));
    }
    out
}

/// Two pictures: the verdict, then the mean and the largest value, each with a bar from 0 to 1.
pub fn compare(look: Look, found: &Compared, names: [&str; 2], to: Option<&str>) -> Vec<String> {
    let mut out = vec![look.title(&format!("{} compare", me()), &format!("{}x{}", found.width, found.height)), String::new()];
    let [a, b] = names.map(|n| look.paint(BRIGHT, &clean(n)));
    let (state, verdict) = if found.same { (State::Done, "the same") } else { (State::Blocked, "different") };
    out.push(format!("  {} {}", look.mark(state), look.paint(BRIGHT, verdict)));
    out.push(format!("  {} {a}", look.paint(DIM, "first  ")));
    out.push(format!("  {} {b}", look.paint(DIM, "second ")));
    out.push(String::new());
    for (name, value) in [("mean", found.flip), ("largest", found.max)] {
        out.push(format!("  {} {} {}", look.paint(DIM, &format!("{name:<7}")), look.paint(BRIGHT, &format!("{value:.4}")), look.bar(value as f32, width().saturating_sub(20))));
    }
    if let Some(to) = to {
        out.push(format!("\n  {} {}", look.mark(State::Done), look.paint(look.glow(0), &clean(to))));
    }
    out
}
