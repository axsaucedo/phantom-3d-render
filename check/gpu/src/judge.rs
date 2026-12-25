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

impl Orders<'_> {
    /// Is one surely in front of the other? Of two that are the same in every number the first is.
    fn front(&self, a: usize, b: usize) -> bool {
        let ((a, da, _), (b, db, _)) = (&self.all[a], &self.all[b]);
        if self.scene.faces[a.face].seen == self.scene.faces[b.face].seen { a.face < b.face } else { b.z - a.z > da + db }
    }

    /// Takes one more surface behind those in `list`, in every way that is allowed, until one gives what the GPU has.
    fn pick(&mut self, list: &mut Vec<usize>) -> Option<Mix> {
        let closed = list.last().is_some_and(|l| self.scene.alpha(self.all[*l].0.face) != Alpha::Blend);
        let left: Vec<usize> = if closed { vec![] } else { (0..self.all.len()).filter(|i| !list.contains(i)).collect() };
        // What lies at the near or the far plane may be cut away by it. The rest may only be hidden by a solid surface.
        let done = left.iter().all(|i| self.edge(*i));
        if done {
            self.tried += 1;
            let mut mix = self.ground;
            for (k, i) in list.iter().rev().enumerate() {
                let w = self.want(*i);
                mix = if k == 0 && self.scene.alpha(self.all[*i].0.face) != Alpha::Blend { solid(&w) } else { over(mix, &w) };
            }
            let nothing = list.is_empty() && self.given.nearest(-1, None).1 > 1.0;
            if !nothing && self.given.light(mix).1 <= 1.0 {
                return Some(mix);
            }
        }
        let next: Vec<usize> = left.iter().copied().filter(|i| !left.iter().any(|j| j != i && self.front(*j, *i) && !self.edge(*j))).collect();
        for i in next {
            if self.tried > ORDERS {
                return None;
            }
            if list.is_empty() {
                let node = self.scene.node(self.all[i].0.face);
                if self.given.node.is_some_and(|n| n != node) || self.given.nearest(node, Some(&self.want(i))).1 > 1.0 {
                    continue;
                }
            }
            list.push(i);
            if let Some(mix) = self.pick(list) {
                return Some(mix);
            }
            list.pop();
        }
        None
    }

    fn edge(&self, i: usize) -> bool {
        let ((hit, give, _), view) = (&self.all[i], &self.scene.view);
        hit.z - view.near <= *give || view.far - hit.z <= *give
    }

    /// The numbers inside the triangle. 32 bits may also go on with its plane up to the sample itself.
    fn want(&mut self, i: usize) -> Want {
        if let Some(w) = self.all[i].2 {
            return w;
        }
        let mut w = self.scene.want(&self.all[i].0, self.at);
        let middle = self.at.floor() + 0.5;
        if middle != self.at {
            let there = self.scene.want(&self.scene.on(self.all[i].0.face, middle), middle);
            for (k, (_, from, to)) in TERMS.iter().enumerate() {
                w.limit[k] += (*from..*to).map(|v| (w.value[v] - there.value[v]).abs()).fold(0.0, f64::max);
            }
            w.alpha.1 += (w.alpha.0 - there.alpha.0).abs();
        }
        self.all[i].2 = Some(w);
        w
    }
}

impl Scene {
    /// How much the finished pixel moves, in steps of 8 bits, if it is this light.
    fn moves(&self, Mix { light, off, .. }: Mix) -> f64 {
        let curve = |c: f64| encoded(c.clamp(0.0, 1.0)) * 255.0;
        light.to_array().map(|c| (curve(c + off) - curve(c)).max(curve(c) - curve(c - off))).into_iter().fold(0.0, f64::max)
    }

    /// The light at a sample where nothing is.
    fn nothing(&self, at: DVec2) -> Mix {
        let light = self.ground(at.y.floor() + 0.5);
        Mix { light, off: 8.0 * U * light.max_element() + 1e-30, ground: 1.0 }
    }

    fn orders<'a>(&'a self, given: &'a Given<'a>, hits: Vec<Hit>, at: DVec2) -> Orders<'a> {
        let view = &self.view;
        let all = hits.into_iter().map(|h| (h, self.give(&h), None)).filter(|(h, give, _)| h.z >= view.near - give && h.z <= view.far + give);
        Orders { scene: self, given, at, ground: self.nothing(at), all: all.collect(), tried: 0 }
    }

    pub fn answer(&self, x: usize, y: usize, given: Option<&Given>) -> Answer {
        let at = DVec2::new(x as f64 + 0.5, y as f64 + 0.5);
        let near = self.near(at);
        let hits = self.hits(&near, at, at);
        let last = hits.iter().position(|h| self.within(h.z) && self.alpha(h.face) != Alpha::Blend);
        // What is nearer than the near plane comes first in `hits` and is not in the list.
        let first = hits.iter().position(|h| self.within(h.z)).unwrap_or(0);
        let list: Vec<Hit> = hits.iter().take(last.map_or(hits.len(), |s| s + 1)).copied().filter(|h| self.within(h.z)).collect();
        let wants: Vec<Want> = list.iter().map(|h| self.want(h, at)).collect();
        let mut mix = self.nothing(at);
        for (h, w) in list.iter().zip(&wants).rev() {
            mix = if self.alpha(h.face) == Alpha::Blend { over(mix, w) } else { solid(w) };
        }
        let narrow = |w: &Want| w.limit[..2].iter().all(|l| *l < 0.001 * w.value[0]) && w.limit[2..LIGHT].iter().all(|l| *l < 0.01);
        let judged = self.moves(mix) < 1.0 && wants.first().is_none_or(narrow);
        // Something behind the first solid surface, or of the list itself, that could as well be in front.
        let gives: Vec<f64> = hits.iter().map(|h| self.give(h)).collect();
        let twins = |a: &Hit, b: &Hit| self.faces[a.face].seen == self.faces[b.face].seen;
        let tied = (first..first + list.len()).any(|i| (i + 1..hits.len()).any(|j| hits[j].z - hits[i].z <= gives[i] + gives[j] && !twins(&hits[i], &hits[j])));
        let mut out = Answer { found: Found::Right, seen: !list.is_empty(), judged, tied, mix, worst: ("none", 0.0) };
        let Some(given) = given else { return out };

        let nearest = given.nearest(list.first().map_or(-1, |h| self.node(h.face)), wants.first());
        let light = given.light(mix);
        out.worst = if light.1 > nearest.1 { light } else { nearest };
        if out.worst.1 <= 1.0 {
            return out;
        }
        out.found = Found::Wrong;
        let cut = hits.iter().any(|h| (h.z - self.view.near).abs().min((self.view.far - h.z).abs()) <= self.give(h));
        if let Some(mix) = (tied || cut).then(|| self.orders(given, hits, at).pick(&mut vec![])).flatten() {
            (out.found, out.mix) = (Found::Plane, mix);
        } else if let Some(mix) = self.aside(given, &near, at) {
            (out.found, out.mix) = (Found::Step, mix);
        }
        out
    }

    /// Looks for a place within a step where the software renderer has what the GPU has.
    fn aside(&self, given: &Given, near: &[usize], at: DVec2) -> Option<Mix> {
        if !near.iter().any(|f| self.edgy(*f, at)) {
            return None;
        }
        let into = near.iter().filter_map(|f| self.into(*f, at));
        let round = [1.0, 0.5, 0.25].into_iter().flat_map(|part| (0..32).map(move |i| at + DVec2::from_angle(f64::from(i) / 32.0 * TAU) * part * 0.9999 * self.limits.aside));
        let places: Vec<DVec2> = into.chain(round).collect();
        let mut seen = HashSet::new();
        // A step may move an edge over the sample while the alpha of the surface stays what it is at the sample itself.
        for (place, cut) in places.iter().map(|p| (*p, *p)).chain(places.iter().map(|p| (*p, at))) {
            let hits = self.hits(near, place, cut);
            let faces: Vec<usize> = hits.iter().map(|h| h.face).collect();
            let found = seen.insert(faces).then(|| self.orders(given, hits, place).pick(&mut vec![])).flatten();
            if found.is_some() {
                return found;
            }
        }
        None
    }
}
