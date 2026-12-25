//! May a sample be as the GPU has it? The rules 1 to 6 of ADR-002.

use crate::limit::{LIGHT, TERMS, U, Want};
use crate::scene::{Hit, Scene};
use e3d::draw::texture::encoded;
use e3d::load::read::Alpha;
use glam::{DVec2, DVec3};
use std::collections::HashSet;
use std::f64::consts::TAU;

/// The most orders of surfaces in one plane that are tried at one place.
const ORDERS: usize = 5000;

/// What the GPU has at a sample. A term that was not shown is `None`.
pub struct Given<'a> {
    pub node: Option<i32>,
    pub terms: [Option<&'a [f32]>; 11],
}

#[derive(Clone, Copy, PartialEq, Debug)]
pub enum Found {
    /// The software renderer says the same.
    Right,
    /// Another order of surfaces that are as deep as each other.
    Plane,
    /// What the software renderer has a small step away.
    Step,
    Wrong,
}

pub struct Answer {
    pub found: Found,
    /// The software renderer sees a surface here.
    pub seen: bool,
    /// Limits narrow enough to judge by.
    pub judged: bool,
    /// Another order would be allowed here.
    pub tied: bool,
    /// How far the light may be off, and how much of the ground is in it.
    pub mix: Mix,
    /// The term that is the farthest off, and by how many of its limits, against what the software renderer has here.
    pub worst: (&'static str, f64),
}

/// Light that is mixed from back to front, how far it may be off, and how much of it is that of the ground.
#[derive(Clone, Copy)]
pub struct Mix {
    light: DVec3,
    pub off: f64,
    pub ground: f64,
}

/// The limit is the sum of those of the surfaces, each times what still shines through, and of what a wrong alpha shows too much of.
fn over(Mix { light: below, off, ground }: Mix, w: &Want) -> Mix {
    let (light, (alpha, alpha_off)) = (w.light(), w.alpha);
    let most = below.abs().max(light.abs()).max_element();
    // An alpha over 1 is not kept out of a file, and then less than nothing shines through.
    let through = (1.0 - alpha).abs();
    let off = off * through + w.limit[LIGHT] * alpha.abs() + alpha_off * (light - below).abs().max_element() + 4.0 * U * most;
    Mix { light: below.lerp(light, alpha), off, ground: ground * (1.0 - alpha) }
}

/// What lies at the bottom: the surface that hides all others.
fn solid(w: &Want) -> Mix {
    Mix { light: w.light(), off: w.limit[LIGHT], ground: 0.0 }
}

fn differs(given: &[f32], want: &[f64], limit: f64) -> f64 {
    let off = given.iter().zip(want).map(|(g, w)| if f64::from(*g) == *w { 0.0 } else { (f64::from(*g) - w).abs() });
    // A number that is none is off by any limit.
    off.map(|d| if d.is_nan() { f64::INFINITY } else { d / limit }).fold(0.0, f64::max)
}

impl Given<'_> {
    /// The worst of the terms of the nearest surface, or of what is written where nothing is.
    fn nearest(&self, node: i32, want: Option<&Want>) -> (&'static str, f64) {
        if self.node.is_some_and(|n| n != node) {
            return ("node", f64::INFINITY);
        }
        let mut worst = ("none", 0.0);
        for (i, (name, from, to)) in TERMS.iter().enumerate().take(LIGHT) {
            let Some(given) = self.terms[i] else { continue };
            let nothing = [if i == 0 { f64::INFINITY } else { 0.0 }; 3];
            let off = want.map_or_else(|| differs(given, &nothing, 1e-30), |w| differs(given, &w.value[*from..*to], w.limit[i]));
            if off > worst.1 {
                worst = (name, off);
            }
        }
        worst
    }

    fn light(&self, mix: Mix) -> (&'static str, f64) {
        ("light", self.terms[LIGHT].map_or(0.0, |given| differs(given, &mix.light.to_array(), mix.off)))
    }
}

/// A search for an order of surfaces that gives what the GPU has.
struct Orders<'a> {
    scene: &'a Scene,
    given: &'a Given<'a>,
    at: DVec2,
    ground: Mix,
    /// Everything that may be seen, how much its depth may be off, and what it has once somebody asks.
    all: Vec<(Hit, f64, Option<Want>)>,
    tried: usize,
}
