//! The scene: nodes in one list, which point to each other by their number in it.

use crate::draw::view::Camera;
use crate::load::read::{Animation, Light, Mesh, Skin};
use glam::{DMat3, DMat4, DQuat, DVec3};
use std::collections::HashSet;
use std::path::PathBuf;
use std::sync::Arc;

#[derive(Clone, Default)]
pub struct Tree {
    pub nodes: Vec<Node>,
    pub roots: Vec<usize>,
    /// How many of the nodes are empty, since they have left. Their numbers are not used again.
    pub gone: usize,
    /// Every file that it was read from.
    pub files: HashSet<PathBuf>,
}

/// The most nodes in a tree. A few short scene files that name each other could ask for more than any memory holds.
pub const MOST: usize = 1_000_000;

#[derive(Clone, Default)]
pub struct Node {
    pub name: String,
    pub parent: Option<usize>,
    pub children: Vec<usize>,
    pub place: Place,
    pub mesh: Option<Arc<Mesh>>,
    /// How far each changing shape of the mesh is in.
    pub weights: Vec<f64>,
    pub skin: Option<Arc<Skin>>,
    pub camera: Option<Camera>,
    pub light: Option<Light>,
    /// Of a `model` node, which has them even when there are none.
    pub animations: Option<Arc<Vec<Animation>>>,
}

/// Where a node is, seen from its parent.
#[derive(Clone, Copy, PartialEq)]
pub enum Place {
    Parts {
        pos: DVec3,
        turn: DQuat,
        scale: DVec3,
    },
    /// `turn` is the part of it that turns, which a camera needs. No matrix says that by itself once it is skewed.
    Matrix {
        all: DMat4,
        turn: DQuat,
    },
}

/// Files round their turns, and some hold ones that are 0.2% too long.
pub fn unit(turn: DQuat) -> DQuat {
    if turn.length_squared() > 0.0 { turn.normalize() } else { DQuat::IDENTITY }
}

/// A turn given in degrees: about Z first, then X, then Y, as in Godot.
pub fn turn_of(degrees: DVec3) -> DQuat {
    let [x, y, z] = degrees.to_array().map(f64::to_radians);
    let [x, y, z] = [DQuat::from_rotation_x(x), DQuat::from_rotation_y(y), DQuat::from_rotation_z(z)];
    if crate::fault("turn_order") { x * y * z } else { y * x * z }
}

/// The degrees of a turn, so that `turn_of` gives it back.
pub fn degrees_of(turn: DQuat) -> DVec3 {
    let m = DMat3::from_quat(turn);
    let y = m.z_axis.x.atan2(m.z_axis.z);
    // With Y taken away, X and Z can be read exactly, also straight up and down, where any Y will do.
    let rest = DMat3::from_rotation_y(-y) * m;
    DVec3::new((-rest.z_axis.y).atan2(rest.z_axis.z), y, (-rest.y_axis.x).atan2(rest.x_axis.x)).to_array().map(f64::to_degrees).into()
}

impl Default for Place {
    fn default() -> Place {
        Place::Parts { pos: DVec3::ZERO, turn: DQuat::IDENTITY, scale: DVec3::ONE }
    }
}

impl Place {
    pub fn matrix(self) -> DMat4 {
        match self {
            Place::Parts { pos, turn, scale } => DMat4::from_scale_rotation_translation(scale, turn, pos),
            Place::Matrix { all, .. } => all,
        }
    }

    /// Position, turn and scale. What is skewed about a matrix gets lost, as in Godot, and a mirror is a scale with three minuses.
    pub fn parts(self) -> (DVec3, DQuat, DVec3) {
        let (all, turn) = match self {
            Place::Parts { pos, turn, scale } => return (pos, turn, scale),
            Place::Matrix { all, turn } => (all, turn),
        };
        let m = DMat3::from_mat4(all);
        let sign = if m.determinant() < 0.0 { -1.0 } else { 1.0 };
        let scale = DVec3::new(m.x_axis.length(), m.y_axis.length(), m.z_axis.length()) * sign;
        let x = (m.x_axis * sign).try_normalize();
        let y = x.and_then(|x| (m.y_axis * sign).reject_from_normalized(x).try_normalize());
        // A flat one has no directions of its own.
        let turn = x.zip(y).map_or(turn, |(x, y)| DQuat::from_mat3(&DMat3::from_cols(x, y, x.cross(y))));
        (all.w_axis.truncate(), turn, scale)
    }

    fn turn(self) -> DQuat {
        match self {
            Place::Parts { turn, .. } => turn,
            Place::Matrix { turn, .. } => turn,
        }
    }
}

impl Tree {
    /// Is there room for so many more nodes?
    pub fn room(&self, more: usize) -> Result<(), String> {
        let all = (self.nodes.len() - self.gone).saturating_add(more);
        if all > MOST { Err(format!("a tree holds at most {MOST} nodes, and this makes it {all} or more")) } else { Ok(()) }
    }

    /// Adds a node as the last child of `parent`, or as a root.
    pub fn add(&mut self, parent: Option<usize>, node: Node) -> usize {
        let number = self.nodes.len();
        self.nodes.push(Node { parent, ..node });
        match parent {
            Some(p) => self.nodes[p].children.push(number),
            None => self.roots.push(number),
        }
        number
    }

    /// Every node that is in the tree: a parent before its children, children in their order.
    pub fn order(&self) -> Vec<usize> {
        // A file may nest deeper than the stack of a thread allows, so nothing here calls itself.
        let (mut out, mut open) = (vec![], self.roots.clone());
        open.reverse();
        while let Some(i) = open.pop() {
            out.push(i);
            open.extend(self.nodes[i].children.iter().rev());
        }
        out
    }

    /// `node` and all above it, up to its root.
    pub fn line(&self, node: usize) -> impl Iterator<Item = usize> + '_ {
        std::iter::successors(Some(node), |i| self.nodes[*i].parent)
    }

    pub fn path(&self, node: usize) -> String {
        let mut names: Vec<&str> = self.line(node).map(|i| self.nodes[i].name.as_str()).collect();
        names.reverse();
        names.join("/")
    }

    /// The paths of the first few of these, for an error.
    pub fn some(&self, nodes: &[usize]) -> String {
        let more = if nodes.len() > 5 { format!(" and {} more", nodes.len() - 5) } else { String::new() };
        nodes.iter().take(5).map(|i| self.path(*i)).collect::<Vec<_>>().join(", ") + &more
    }

    pub fn find(&self, path: &str) -> Option<usize> {
        self.find_from(None, path)
    }

    /// The node of a path that starts below `top`, or at the roots.
    pub fn find_from(&self, top: Option<usize>, path: &str) -> Option<usize> {
        let (mut among, mut found) = (top.map_or(&self.roots, |t| &self.nodes[t].children), None);
        for name in path.split('/') {
            let next = *among.iter().find(|i| self.nodes[**i].name == name)?;
            (among, found) = (&self.nodes[next].children, Some(next));
        }
        found
    }

    /// The transform into the world of every node, by its number.
    pub fn globals(&self) -> Vec<DMat4> {
        let mut out = vec![DMat4::IDENTITY; self.nodes.len()];
        let lost = crate::fault("parent");
        for i in self.order() {
            let above = self.nodes[i].parent.filter(|_| !lost).map_or(DMat4::IDENTITY, |p| out[p]);
            out[i] = above * self.nodes[i].place.matrix();
        }
        out
    }

    /// The transform into the world of one node.
    pub fn global(&self, node: usize) -> DMat4 {
        self.line(node).fold(DMat4::IDENTITY, |below, i| self.nodes[i].place.matrix() * below)
    }

    /// How a node is turned in the world, with every scale left out.
    pub fn turned(&self, node: usize) -> DQuat {
        self.line(node).fold(DQuat::IDENTITY, |turn, i| self.nodes[i].place.turn() * turn)
    }
}
