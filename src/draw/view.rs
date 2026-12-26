//! Where a picture is seen from.

use crate::draw::shapes::Shapes;
use crate::scene::tree::Tree;
use glam::{DMat4, DQuat, DVec3};

/// A camera of a node. Its place and direction are those of the node.
#[derive(Clone, Copy)]
pub struct Camera {
    pub lens: Lens,
    pub near: f64,
    pub far: f64,
}

#[derive(Clone, Copy)]
pub enum Lens {
    /// Perspective, with the whole vertical angle in radians.
    Angle(f64),
    /// Orthographic, with half the height in metres.
    Flat(f64),
}

/// An eye in the world. `right`, `up` and `forward` are at right angles and have length 1.
#[derive(Clone, Copy)]
pub struct View {
    pub eye: DVec3,
    pub right: DVec3,
    pub up: DVec3,
    pub forward: DVec3,
    /// All rays go forward, and do not start at one point.
    pub flat: bool,
    /// Half the height of the picture, at 1 metre if it is not flat.
    pub tall: f64,
    pub near: f64,
    pub far: f64,
}

/// What is up for somebody who looks along `forward`. Straight up or down there is no Y to see, and -Z takes its place.
pub fn upright(forward: DVec3) -> DVec3 {
    if forward.cross(DVec3::Y).length() < 1e-9 { DVec3::NEG_Z } else { DVec3::Y }
}

impl View {
    fn new(eye: DVec3, forward: DVec3, up: DVec3, camera: Camera) -> View {
        let right = forward.cross(up).normalize();
        let (flat, tall) = match camera.lens {
            Lens::Angle(angle) => (false, (angle * if crate::fault("angle") { 1.01 } else { 1.0 } / 2.0).tan()),
            Lens::Flat(tall) => (true, tall),
        };
        let near = if crate::fault("near") { 0.0 } else { camera.near };
        // Seen from one point, what has no distance has no place in the picture.
        let near = if flat { near } else { near.max(1e-9) };
        View { eye, right, up: right.cross(forward), forward, flat, tall, near, far: camera.far }
    }

    /// From a camera node. No scale changes its direction, not even a negative one.
    pub fn of_node(tree: &Tree, globals: &[DMat4], node: usize) -> Option<View> {
        // First of all, since every node is asked, and how one is turned takes a walk up to its root.
        let camera = tree.nodes[node].camera?;
        let turn = tree.turned(node);
        Some(View::new(globals[node].w_axis.truncate(), turn * DVec3::NEG_Z, turn * DVec3::Y, camera))
    }

    /// `fov` in degrees.
    pub fn looking(eye: DVec3, target: DVec3, fov: f64) -> Result<View, String> {
        let same = "eye and look are the same point";
        let none = "there is no direction from eye to look: they are too far apart, or too near for the digits of a number";
        let forward = (target - eye).try_normalize().ok_or(if eye == target { same } else { none })?;
        Ok(View::new(eye, forward, upright(forward), Camera { lens: Lens::Angle(fov.to_radians()), near: 0.001, far: f64::INFINITY }))
    }

    /// The middle of the box round all that is drawn, and the radius of the ball round that box.
    fn ball(shapes: &Shapes) -> (DVec3, f64) {
        let corners = shapes.triangles.iter().flat_map(|t| t.points).map(|p| shapes.points[p as usize]);
        let (low, high) = corners.fold((DVec3::INFINITY, DVec3::NEG_INFINITY), |(low, high), p| (low.min(p), high.max(p)));
        let (middle, ball) = if low.x <= high.x { ((low + high) / 2.0, low.distance(high) / 2.0) } else { (DVec3::ZERO, 0.0) };
        (middle, if ball > 0.0 { ball } else { 1.0 })
    }

    /// Turned with the keys about the middle of the scene: steps of 10 degrees to the right and up, and steps nearer.
    pub fn turned(self, shapes: &Shapes, [side, up, nearer]: [f64; 3]) -> View {
        if [side, up, nearer] == [0.0; 3] {
            return self;
        }
        let middle = View::ball(shapes).0;
        let angle = |steps: f64| (steps * 10.0).rem_euclid(360.0).to_radians();
        // Up and down is about its own right side, which the other turn then takes along. So the order of the keys does not matter.
        let turn = DQuat::from_axis_angle(DVec3::Y, angle(side)) * DQuat::from_axis_angle(self.right, -angle(up));
        let eye = middle + turn * (self.eye - middle) * 0.8f64.powf(nearer);
        View { eye, right: turn * self.right, up: turn * self.up, forward: turn * self.forward, ..self }
    }

    /// The view that fits the whole scene, as COMMANDS.md gives it. `shape` is width by height.
    pub fn fit(shapes: &Shapes, shape: f64) -> View {
        let (middle, ball) = View::ball(shapes);
        let half = (22.5f64.to_radians().tan() * shape.min(1.0)).atan();
        let away = DVec3::new(0.5, 0.4, 1.0).normalize() * ball / half.sin();
        let camera = Camera { lens: Lens::Angle(45f64.to_radians()), near: ball * 1e-6, far: f64::INFINITY };
        View::new(middle + away, -away.normalize(), DVec3::Y, camera)
    }

    /// A point of the world as x to the right, y up and z forward from the eye.
    pub fn seen(&self, point: DVec3) -> DVec3 {
        let p = point - self.eye;
        DVec3::new(p.dot(self.right), p.dot(self.up), p.dot(self.forward))
    }

    /// Where the middle of a pixel is in a picture of this size: x to the right and y up, in the units of `tall`.
    pub fn at(&self, width: usize, height: usize, x: usize, y: usize) -> (f64, f64) {
        let half = if crate::fault("half_pixel") { 1.0 } else { 0.5 };
        let (w, h) = (width as f64, height as f64);
        (((x as f64 + half) / w * 2.0 - 1.0) * self.tall * w / h, (1.0 - (y as f64 + half) / h * 2.0) * self.tall)
    }

    /// The place in the world that is `depth` forward in the direction x, y of the picture.
    pub fn place(&self, x: f64, y: f64, depth: f64) -> DVec3 {
        let side = self.right * x + self.up * y;
        self.eye + self.forward * depth + if self.flat { side } else { side * depth }
    }

    /// The direction from a place to the eye.
    pub fn towards_eye(&self, place: DVec3) -> DVec3 {
        if self.flat { -self.forward } else { (self.eye - place).normalize_or_zero() }
    }

    /// How far that place is: from the eye, or from the plane of a flat view.
    pub fn distance(&self, x: f64, y: f64, depth: f64) -> f64 {
        if self.flat { depth } else { depth * (1.0 + x * x + y * y).sqrt() }
    }
}
