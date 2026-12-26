//! What is wrong with nodes, scenes, skins and animations: who is whose parent, transforms, joints, and what moves what.

use super::check::{Check, UNIT_TURN, format, objects};
use super::check_mesh::{bound, length, targets};
use super::open::{list, whole};
use super::schema::number;
use serde_json::Value;
use std::collections::{HashMap, hash_map::Entry};

const TURNS: &[&str] = &["VEC4 FLOAT", "VEC4 BYTE normalized", "VEC4 UNSIGNED_BYTE normalized", "VEC4 SHORT normalized", "VEC4 UNSIGNED_SHORT normalized"];
const SHARES: &[&str] = &["SCALAR FLOAT", "SCALAR BYTE normalized", "SCALAR UNSIGNED_BYTE normalized", "SCALAR SHORT normalized", "SCALAR UNSIGNED_SHORT normalized"];

impl<'a> Check<'a> {
    pub fn nodes(&mut self) {
        let nodes = list(self.json, "nodes");
        let mut parents = vec![None; nodes.len()];
        for (i, node) in nodes.iter().enumerate() {
            let at = format!("/nodes/{i}");
            for (k, child) in list(node, "children").iter().enumerate() {
                let Some((child, _)) = self.get("nodes", child) else { continue };
                if parents[child].replace(i).is_some() {
                    self.error("NODE_PARENT_OVERRIDE", format!("{at}/children/{k}"), format!("Node {child} has a parent already."));
                }
            }
            self.transform(node, &at);
            self.node_mesh(node, &at);
        }
        for (i, below) in loops(&parents).into_iter().enumerate() {
            if below && !crate::fault("loop") {
                self.error("NODE_LOOP", format!("/nodes/{i}"), "The node is below itself.");
            }
        }
        let roots: Vec<_> = list(self.json, "skins").iter().map(|skin| self.root(skin, &parents)).collect();
        let skinned: Vec<_> = nodes.iter().map(|node| self.get("skins", &node["skin"]).and_then(|(n, _)| roots[n])).collect();
        let mut lost = vec![false; nodes.len()];
        for (s, scene) in list(self.json, "scenes").iter().enumerate() {
            let mut inside = vec![false; nodes.len()];
            for (k, index) in list(scene, "nodes").iter().enumerate() {
                let Some((n, _)) = self.get("nodes", index) else { continue };
                if parents[n].is_some() {
                    self.error("SCENE_NON_ROOT_NODE", format!("/scenes/{s}/nodes/{k}"), format!("Node {n} has a parent."));
                }
                // Down by the lists of children, as a node with two parents only remembers the last one.
                let mut below = vec![n];
                while let Some(n) = below.pop() {
                    if !std::mem::replace(&mut inside[n], true) {
                        below.extend(list(&nodes[n], "children").iter().filter_map(|child| self.get("nodes", child)).map(|(child, _)| child));
                    }
                }
            }
            for n in 0..nodes.len() {
                lost[n] |= inside[n] && nodes[n].get("mesh").is_some() && skinned[n].is_some_and(|root| !inside[root]);
            }
        }
        for n in (0..nodes.len()).filter(|n| lost[*n]) {
            self.error("NODE_SKIN_NO_SCENE", format!("/nodes/{n}"), "Its joints are not in every scene that it is in.");
        }
        for (i, skin) in list(self.json, "skins").iter().enumerate() {
            self.joints(skin, &parents, &format!("/skins/{i}"));
        }
    }

    fn transform(&mut self, node: &Value, at: &str) {
        if let Some(turn) = numbers(&node["rotation"], 4).filter(|t| t.iter().all(|n| n.abs() <= 1.0)) {
            let length = turn.iter().map(|n| n * n).sum::<f64>().sqrt();
            if (length - 1.0).abs() > UNIT_TURN {
                self.error("ROTATION_NON_UNIT", format!("{at}/rotation"), format!("The rotation has length {length}, not 1."));
            }
        }
        let Some(matrix) = numbers(&node["matrix"], 16) else { return };
        let given = |name, count| numbers(&node[name], count).is_some();
        if given("translation", 3) || given("rotation", 4) || given("scale", 3) {
            self.error("NODE_MATRIX_TRS", format!("{at}/matrix"), "A node has either a matrix or translation, rotation and scale.");
        }
        if !is_trs(&matrix) {
            self.error("NODE_MATRIX_NON_TRS", format!("{at}/matrix"), "The matrix is not made of translation, rotation and scale.");
        }
    }

    fn node_mesh(&mut self, node: &Value, at: &str) {
        for name in ["skin", "weights"] {
            if node.get(name).is_some() && whole(&node["mesh"]).is_none() {
                self.error("UNSATISFIED_DEPENDENCY", format!("{at}/{name}"), "This needs a mesh.");
            }
        }
        let Some((_, mesh)) = self.get("meshes", &node["mesh"]) else { return };
        let parts = objects(mesh, "primitives");
        let weights = list(node, "weights");
        let targets = parts.first().map_or(0, targets);
        if !parts.is_empty() && !weights.is_empty() && weights.iter().all(Value::is_number) && weights.len() != targets {
            self.error("NODE_WEIGHTS_INVALID", format!("{at}/weights"), format!("There are {} weights for {targets} morph targets.", weights.len()));
        }
        let bones = |part: &Value| ["JOINTS_0", "WEIGHTS_0"].iter().all(|name| part["attributes"].get(name).is_some());
        if self.get("skins", &node["skin"]).is_some() && !parts.is_empty() && !parts.iter().any(bones) {
            self.error("NODE_SKIN_WITH_NON_SKINNED_MESH", at, "The node has a skin and its mesh has no joints.");
        }
    }

    /// The node at the top of the tree that has all joints. A ring has no top.
    fn root(&self, skin: &Value, parents: &[Option<usize>]) -> Option<usize> {
        self.shared(skin, parents).last().copied().filter(|n| parents[*n].is_none())
    }

    /// The nodes that are above every joint, or are the joint itself, from the lowest up.
    fn shared(&self, skin: &Value, parents: &[Option<usize>]) -> Vec<usize> {
        let mut joints = list(skin, "joints").iter().filter_map(|joint| self.get("nodes", joint)).map(|(n, _)| n);
        let Some(first) = joints.next() else { return vec![] };
        // The way up from the first joint, each node once. Those from `ring` on go round, and so each of them is above all the others.
        let (mut way, mut place, mut ring, mut at) = (vec![], HashMap::new(), usize::MAX, Some(first));
        while let Some(n) = at {
            if let Some(again) = place.get(&n) {
                ring = *again;
                break;
            }
            place.insert(n, way.len());
            way.push(n);
            at = parents[n];
        }
        // What is above the others too begins where their way meets it. A node that an earlier joint has passed says nothing new, but one that this joint
        // has passed itself is in a ring that never meets the way.
        let (mut from, mut passed) = (0, HashMap::new());
        for (k, joint) in joints.enumerate() {
            let mut at = joint;
            while let Entry::Vacant(new) = passed.entry(at) {
                new.insert(k);
                if let Some(meet) = place.get(&at) {
                    from = from.max(ring.min(*meet));
                    break;
                }
                let Some(above) = parents[at].filter(|n| passed.get(n) != Some(&k)) else { return vec![] };
                at = above;
            }
        }
        way.split_off(from)
    }

    fn joints(&mut self, skin: &Value, parents: &[Option<usize>], at: &str) {
        let shared = self.shared(skin, parents);
        if shared.is_empty() && !list(skin, "joints").is_empty() {
            self.error("SKIN_NO_COMMON_ROOT", format!("{at}/joints"), "No node is above all joints.");
        }
        if self.get("nodes", &skin["skeleton"]).is_some_and(|(n, _)| !shared.contains(&n)) {
            self.error("SKIN_SKELETON_INVALID", format!("{at}/skeleton"), "The skeleton is not above all joints.");
        }
    }

    /// The matrices of a skin. Its joints are looked at with the nodes.
    pub fn skins(&mut self) {
        for (i, skin) in list(self.json, "skins").iter().enumerate() {
            let at = format!("/skins/{i}/inverseBindMatrices");
            let Some((n, accessor)) = self.get("accessors", &skin["inverseBindMatrices"]) else { continue };
            self.use_accessor(n, "inverse bind matrices", &at);
            self.use_view(accessor, "inverse bind matrices", &at);
            self.no_stride(accessor, "SKIN_IBM_ACCESSOR_WITH_BYTESTRIDE", &at);
            self.wrong_format(accessor, &["MAT4 FLOAT"], "SKIN_IBM_INVALID_FORMAT", &at);
            let joints = list(skin, "joints").len();
            if whole(&accessor["count"]).unwrap_or(0) < joints {
                self.error("INVALID_IBM_ACCESSOR_COUNT", &at, format!("There are fewer matrices than joints, {joints}."));
            }
            let Some(elements) = self.data(n).filter(|e| e.width == 16) else { continue };
            for (k, value) in elements.raw().enumerate().filter(|(k, _)| k % 4 == 3) {
                let wanted = if k % 16 == 15 { 1.0 } else { 0.0 };
                if value != wanted {
                    self.error("ACCESSOR_INVALID_IBM", &at, format!("Number {k} is in the last row of a matrix. It is {value}, not {wanted}."));
                }
            }
        }
    }

    pub fn animations(&mut self) {
        for (i, animation) in list(self.json, "animations").iter().enumerate() {
            let at = format!("/animations/{i}");
            let samplers = objects(animation, "samplers");
            for (s, sampler) in samplers.iter().enumerate() {
                self.sampler(sampler, &format!("{at}/samplers/{s}"));
            }
            let channels = list(animation, "channels");
            let target = |channel: &'a Value| Some((self.get("nodes", &channel["target"]["node"])?.0, channel["target"]["path"].as_str()?));
            let targets: Vec<_> = channels.iter().map(target).collect();
            // How many channels move the same thing from here on.
            let mut left: HashMap<_, usize> = HashMap::new();
            for target in targets.iter().flatten() {
                *left.entry(target).or_default() += 1;
            }
            for (c, channel) in channels.iter().enumerate().filter(|(_, channel)| channel.is_object()) {
                let at = format!("{at}/channels/{c}");
                let again = targets[c].as_ref().and_then(|t| left.get_mut(t)).map_or(0, |n| {
                    *n -= 1;
                    *n
                });
                for _ in 0..again {
                    self.error("ANIMATION_DUPLICATE_TARGETS", format!("{at}/target"), "A later channel moves the same thing.");
                }
                self.channel(channel, samplers, &at);
            }
        }
    }

    fn sampler(&mut self, sampler: &Value, at: &str) {
        if let Some((n, times)) = self.get("accessors", &sampler["input"]) {
            let at = format!("{at}/input");
            self.use_accessor(n, "times", &at);
            self.use_view(times, "other data", &at);
            self.no_stride(times, "ANIMATION_SAMPLER_ACCESSOR_WITH_BYTESTRIDE", &at);
            self.wrong_format(times, &["SCALAR FLOAT"], "ANIMATION_SAMPLER_INPUT_ACCESSOR_INVALID_FORMAT", &at);
            if ["min", "max"].iter().any(|name| !bound(times, name)) {
                self.error("ANIMATION_SAMPLER_INPUT_ACCESSOR_WITHOUT_BOUNDS", &at, "Times need min and max.");
            }
            if sampler["interpolation"] == "CUBICSPLINE" && whole(&times["count"]).unwrap_or(0) < 2 {
                self.error("ANIMATION_SAMPLER_INPUT_ACCESSOR_TOO_FEW_ELEMENTS", &at, "CUBICSPLINE needs at least two times.");
            }
            let times = self.data(n).filter(|_| format(times) == "SCALAR FLOAT").map_or(vec![], |e| e.floats());
            // A time that is none or below zero does not count for the next one.
            let mut last = 0.0;
            for (k, time) in times.iter().enumerate().filter(|(_, time)| !time.is_nan()) {
                if *time < 0.0 {
                    self.error("ACCESSOR_ANIMATION_INPUT_NEGATIVE", &at, format!("Time {k} is {time}."));
                    continue;
                }
                if k > 0 && *time <= last && !crate::fault("times") {
                    self.error("ACCESSOR_ANIMATION_INPUT_NON_INCREASING", &at, format!("Time {k} is {time}, after {last}."));
                }
                last = *time;
            }
        }
        if let Some((n, values)) = self.get("accessors", &sampler["output"]) {
            let at = format!("{at}/output");
            self.use_accessor(n, "values", &at);
            // The validator looks at a view for values twice and says what is wrong each time.
            self.use_view(values, "other data", &at);
            self.use_view(values, "other data", &at);
            self.no_stride(values, "ANIMATION_SAMPLER_ACCESSOR_WITH_BYTESTRIDE", &at);
        }
    }

    fn channel(&mut self, channel: &Value, samplers: &'a [Value], at: &str) {
        let target = &channel["target"];
        let node = self.get("nodes", &target["node"]).map(|(_, node)| node);
        let path = target["path"].as_str().unwrap_or("");
        let mesh = node.and_then(|node| self.get("meshes", &node["mesh"]));
        let targets = mesh.and_then(|(_, mesh)| objects(mesh, "primitives").first()).map_or(0, targets);
        if node.is_some_and(|node| node.get("matrix").is_some()) && ["translation", "rotation", "scale"].contains(&path) {
            self.error("ANIMATION_CHANNEL_TARGET_NODE_MATRIX", format!("{at}/target"), "A node with a matrix cannot be moved by parts.");
        }
        if node.is_some() && path == "weights" && targets == 0 {
            self.error("ANIMATION_CHANNEL_TARGET_NODE_WEIGHTS_NO_MORPHS", format!("{at}/target"), "The node has no morph targets.");
        }

        let at = format!("{at}/sampler");
        let Some(sampler) = whole(&channel["sampler"]).and_then(|n| samplers.get(n)).filter(|s| s.is_object()) else {
            if let Some(n) = number(&channel["sampler"]).filter(|n| n.fract() == 0.0 && (*n < 0.0 || !samplers.is_empty())) {
                let code = if n < 0.0 { "INVALID_INDEX" } else { "UNRESOLVED_REFERENCE" };
                self.error(code, at, format!("The animation has no sampler {n}."));
            }
            return;
        };
        let Some((n, values)) = self.get("accessors", &sampler["output"]) else { return };
        let allowed = match path {
            "translation" | "scale" => &["VEC3 FLOAT"],
            "rotation" => TURNS,
            "weights" => SHARES,
            _ => return,
        };
        self.wrong_format(values, allowed, "ANIMATION_SAMPLER_OUTPUT_ACCESSOR_INVALID_FORMAT", &at);
        let cubic = sampler["interpolation"] == "CUBICSPLINE";
        let times = self.get("accessors", &sampler["input"]).and_then(|(_, times)| whole(&times["count"]).filter(|n| *n > 0));
        // How many weights a key has is only known from the mesh.
        let each = if path == "weights" { targets } else { 1 };
        if let (Some(times), Some(count)) = (times, whole(&values["count"]).filter(|n| *n > 0)) {
            let wanted = times.saturating_mul(each).saturating_mul(if cubic { 3 } else { 1 });
            // An interpolation that is no text is told already, and could be any.
            if each > 0 && count != wanted && (sampler["interpolation"].is_string() || sampler["interpolation"].is_null()) {
                self.error("ANIMATION_SAMPLER_OUTPUT_ACCESSOR_INVALID_COUNT", &at, format!("There are {count} values where {wanted} are needed."));
            }
        }
        let turns = if path == "rotation" { self.data(n).filter(|e| e.width == 4) } else { None };
        for (k, turn) in turns.map_or(vec![], |e| e.floats()).chunks_exact(4).enumerate() {
            // Of the three values of a cubic key, the middle one is the turn and the others are tangents.
            if (length(turn) - 1.0).abs() > UNIT_TURN && (!cubic || k % 3 == 1) {
                self.error("ACCESSOR_ANIMATION_SAMPLER_OUTPUT_NON_NORMALIZED_QUATERNION", &at, format!("Turn {k} has length {}, not 1.", length(turn)));
            }
        }
    }
}

/// Which nodes are below themselves. Each node is passed once, however deep the tree is.
fn loops(parents: &[Option<usize>]) -> Vec<bool> {
    let (mut out, mut passed) = (vec![false; parents.len()], vec![usize::MAX; parents.len()]);
    for start in 0..parents.len() {
        let mut at = Some(start);
        while let Some(n) = at.filter(|n| passed[*n] == usize::MAX) {
            passed[n] = start;
            at = parents[n];
        }
        // Back at a node of this same way up: from here on it goes round.
        at = at.filter(|n| passed[*n] == start);
        while let Some(n) = at.filter(|n| !out[*n]) {
            out[n] = true;
            at = parents[n];
        }
    }
    out
}

/// So many numbers, all good.
fn numbers(value: &Value, count: usize) -> Option<Vec<f64>> {
    let all: Option<Vec<f64>> = value.as_array()?.iter().map(|v| number(v).filter(|n| n.is_finite())).collect();
    all.filter(|all| all.len() == count)
}

/// Whether a matrix has the last row 0 0 0 1, columns at right angles, and none of length 0.
fn is_trs(m: &[f64]) -> bool {
    let column = |c: usize| glam::DVec3::new(m[c * 4], m[c * 4 + 1], m[c * 4 + 2]);
    let (x, y, z) = (column(0), column(1), column(2));
    let square = |a: glam::DVec3, b: glam::DVec3| a.dot(b).abs() <= 1e-4 * a.length() * b.length();
    [m[3], m[7], m[11], m[15]] == [0.0, 0.0, 0.0, 1.0] && x.cross(y).dot(z) != 0.0 && square(x, y) && square(y, z) && square(x, z)
}
