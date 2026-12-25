//! A scene as the shader reads it, see draw.metal. All that needs 64 bits is worked out here.

use crate::draw::light::{Lamp, Lights};
use crate::draw::shapes::{Drawn, Shapes, Triangle};
use crate::draw::texture::{Texture, Wrap};
use crate::draw::view::View;
use crate::load::read::{Alpha, Kind, Material};
use glam::{DVec2, DVec3, DVec4, Vec2};

pub type Four = [f32; 4];

/// The part of the picture that is packed at once. Samples and tiles are counted from its first one.
#[derive(Clone, Copy)]
pub struct Block {
    pub from: [usize; 2],
    pub size: [usize; 2],
    /// Samples of the whole picture.
    pub whole: [usize; 2],
}

#[derive(Clone, Copy)]
#[repr(C)]
pub struct Tri {
    planes: [Four; 4],
    face: Four,
    right: Four,
    top: Four,
    corners: [u32; 3],
    part: u32,
}

#[derive(Clone, Copy, Default)]
#[repr(C)]
pub struct Tex {
    place: [u32; 4],
    kind: [u32; 4],
    turn: Four,
    offset: Four,
}

#[derive(Clone, Copy)]
#[repr(C)]
pub struct Part {
    /// As two numbers, which together have the digits of 64 bits.
    alpha: [f32; 2],
    least: f32,
    bumps: f32,
    first: [u32; 4],
    base: Four,
    emit: Four,
    more: Four,
    tex: [Tex; 5],
}

/// The triangles of a block that may be seen.
#[derive(Default)]
pub struct Faces {
    pub tris: Vec<Tri>,
    /// The number of each in `Shapes`, and whether its front looks away.
    pub from: Vec<(usize, bool)>,
    /// All of them, and once more those that are see-through.
    pub strips: [Strip; 2],
}

/// What is filled: three corners for each piece of a triangle, in the clip space of the block, and the number of the triangle.
#[derive(Default)]
pub struct Strip {
    pub corners: Vec<[f32; 2]>,
    pub numbers: Vec<u32>,
    /// How many samples each piece may cover.
    pub samples: Vec<f64>,
}

pub fn four(v: DVec3, w: f64) -> Four {
    v.extend(w).as_vec4().to_array()
}

/// The depth of the GPU as 32 bits hold it best: near / z, so that nothing is too far away. A flat view may start at 0 and always ends, so it takes z
/// times a power of two, which loses nothing. Gives that power, or 0.
pub fn flat_scale(view: &View) -> f64 {
    if view.flat { (-view.far.clamp(1e-30, 1e30).log2().ceil()).exp2() } else { 0.0 }
}

impl Block {
    /// The middle of the block and half its size, in the units of `View::tall`.
    fn window(&self, view: &View) -> (DVec2, DVec2) {
        let [from, size, whole] = [self.from, self.size, self.whole].map(|s| DVec2::new(s[0] as f64, s[1] as f64));
        let half = DVec2::new(view.tall * whole.x / whole.y, view.tall);
        (((from * 2.0 + size) / whole - 1.0) * half * DVec2::new(1.0, -1.0), half * size / whole)
    }

    pub fn faces(&self, shapes: &Shapes, view: &View) -> Faces {
        // The grid is that of src/draw/fill.rs, so that corners that a file writes twice become one here too.
        let far = shapes.points.iter().map(|p| p.distance(view.eye) + view.eye.length()).filter(|d| d.is_finite()).fold(1e-100, f64::max);
        let grid = if crate::fault("gpu_grid") { f64::INFINITY } else { (40.0 - far.log2().ceil()).exp2() };
        let pixel = 2.0 * view.tall / self.whole[1] as f64;
        let mut out = Faces::default();
        let (near, wide) = (self.sides(view, 1.01), self.sides(view, 2.0));
        let outside = |sides: &[DVec4; 5], p: DVec4| sides.iter().fold(0u8, |bits, side| bits << 1 | u8::from(side.dot(p) < 0.0));
        // Most triangles share their points, and most of a large scene is out of sight, so each point is looked at once: which sides of the block it is
        // beyond, and which of twice the block.
        let point = |(i, p): (usize, &DVec3)| {
            let at = view.seen(*p);
            let mut at = if grid.is_finite() { (at * grid).round() / grid } else { at };
            if crate::fault("gpu_corner") && i % 100 == 0 {
                at.x += 0.1 * pixel * if view.flat { 1.0 } else { at.z };
            }
            (at, outside(&near, at.extend(1.0)), outside(&wide, at.extend(1.0)))
        };
        let points: Vec<(DVec3, u8, u8)> = shapes.points.iter().enumerate().map(point).collect();
        for (number, triangle) in shapes.triangles.iter().enumerate() {
            let [a, b, c] = triangle.points.map(|p| &points[p as usize]);
            if a.1 & b.1 & c.1 != 0 {
                continue;
            }
            let (seen, whole) = ([a.0, b.0, c.0], a.2 | b.2 | c.2 == 0);
            let [a, b, c] = if view.flat { seen.map(|p| p.truncate().extend(1.0)) } else { seen };
            let edges = [b.cross(c), c.cross(a), a.cross(b)];
            let side = a.dot(edges[0]);
            let part = &shapes.parts[triangle.part as usize];
            let away = (side < 0.0) != crate::fault("gpu_sides");
            if !(side.abs() > 0.0 && side.is_finite()) || away && !part.material.double_sided {
                continue;
            }
            let cut = if whole { vec![] } else { self.clipped(view, &wide, seen) };
            let points = if whole { &seen.map(|p| self.place(view, p))[..] } else { &cut };
            if points.len() < 3 {
                continue;
            }
            let (low, high) = points.iter().fold((DVec2::INFINITY, DVec2::NEG_INFINITY), |(low, high), p| (low.min(*p), high.max(*p)));
            let samples = (high.min(DVec2::ONE) - low.max(DVec2::NEG_ONE)).max(DVec2::ZERO).element_product() / 4.0 * (self.size[0] * self.size[1]) as f64;
            for strip in &mut out.strips[..if part.material.alpha == Alpha::Blend { 2 } else { 1 }] {
                for k in 2..points.len() {
                    strip.corners.extend([points[0], points[k - 1], points[k]].map(|p| p.as_vec2().to_array()));
                    strip.numbers.push(out.tris.len() as u32);
                    strip.samples.push(samples);
                }
            }
            out.tris.push(self.tri(view, shapes, triangle, seen, edges, side));
            out.from.push((number, side < 0.0));
        }
        out
    }

    /// The part of a triangle in and round the block, in its clip space. In 32 bits a corner far outside has too few digits for the edge that crosses it.
    fn clipped(&self, view: &View, sides: &[DVec4; 5], seen: [DVec3; 3]) -> Vec<DVec2> {
        let mut points = seen.to_vec();
        for side in sides {
            let inside = |p: DVec3| side.dot(p.extend(1.0));
            if points.iter().all(|p| inside(*p) >= 0.0) {
                continue;
            }
            let mut out = vec![];
            for (i, a) in points.iter().enumerate() {
                let b = points[(i + 1) % points.len()];
                if inside(*a) >= 0.0 {
                    out.push(*a);
                }
                if (inside(*a) >= 0.0) != (inside(b) >= 0.0) {
                    // Always from the same end, so that the triangle across the edge gets the same point.
                    let (p, q) = if a.to_array() < b.to_array() { (*a, b) } else { (b, *a) };
                    out.push(p.lerp(q, inside(p) / (inside(p) - inside(q))));
                }
            }
            points = out;
        }
        points.into_iter().map(|p| self.place(view, p)).collect()
    }

    /// Where a point is in the clip space of the block.
    fn place(&self, view: &View, p: DVec3) -> DVec2 {
        let (middle, half) = self.window(view);
        (p.truncate() / if view.flat { 1.0 } else { p.z } - middle) / half
    }

    /// The near side and the four round the block, which is taken so many times as large. Each gives less than 0 for what is beyond it.
    fn sides(&self, view: &View, times: f64) -> [DVec4; 5] {
        let ((middle, half), flat) = (self.window(view), view.flat);
        // Nearer than half the near plane nothing is drawn.
        let near = if flat { DVec4::W } else { DVec4::new(0.0, 0.0, 1.0, -view.near / 2.0) };
        // Beyond the end `to` of an axis. How wide the block is grows with the depth, but not in a flat view.
        let beyond = |axis: DVec3, sign: f64, to: f64| (axis * -sign).extend(0.0) + if flat { DVec4::W } else { DVec4::Z } * sign * to;
        let (low, high) = (middle - half * times, middle + half * times);
        [near, beyond(DVec3::X, 1.0, high.x), beyond(DVec3::X, -1.0, low.x), beyond(DVec3::Y, 1.0, high.y), beyond(DVec3::Y, -1.0, low.y)]
    }

    fn tri(&self, view: &View, shapes: &Shapes, triangle: &Triangle, seen: [DVec3; 3], edges: [DVec3; 3], side: f64) -> Tri {
        let ((middle, half), size) = (self.window(view), DVec2::new(self.size[0] as f64, self.size[1] as f64));
        // Samples are counted from one near the triangle. Counted from the corner of the picture, a thin one loses digits.
        let first = seen[0].truncate() / if view.flat { 1.0 } else { seen[0].z };
        let near = view.flat || seen[0].z > view.near;
        let from = if near { (((first - middle) / half * DVec2::new(1.0, -1.0) + 1.0) * size / 2.0).round().clamp(DVec2::ZERO, size) } else { DVec2::ZERO };
        // A plane that takes a direction from the eye, as one that takes a sample.
        let plane = |e: DVec3| {
            let (across, down) = (e.x * 2.0 * half.x / size.x, -e.y * 2.0 * half.y / size.y);
            DVec3::new(across, down, e.x * (middle.x - half.x) + e.y * (middle.y + half.y) + e.z + across * from.x + down * from.y)
        };
        let mix = |v: [f64; 3]| (edges[0] * v[0] + edges[1] * v[1] + edges[2] * v[2]) / side;
        let depth = if view.flat { mix(seen.map(|p| p.z)) * flat_scale(view) } else { mix([1.0; 3]) * view.near };
        // Only what part of the sum each is counts, so they get a size that 32 bits hold.
        let shares = edges.map(plane);
        let size = side.signum() / shares.iter().map(|p| p.abs().max_element()).fold(1e-300, f64::max);
        let [a, b, c] = triangle.points.map(|p| shapes.points[p as usize]);
        let (right, top) = along(&shapes.parts[triangle.part as usize], triangle, b - a, c - a).unwrap_or_default();
        Tri {
            planes: [four(plane(depth), from.x), four(shares[0] * size, from.y), four(shares[1] * size, 0.0), four(shares[2] * size, 0.0)],
            face: four((b - a).cross(c - a).normalize_or_zero(), side.signum()),
            right: four(right, 0.0),
            top: four(top, 0.0),
            corners: triangle.points,
            part: triangle.part,
        }
    }
}

/// Where u grows on a triangle with a normal map and where the top of the picture is, as in `Place::tangent`.
fn along(part: &Drawn, triangle: &Triangle, e: DVec3, f: DVec3) -> Option<(DVec3, DVec3)> {
    let uv = part.uv.get(part.material.normal_texture.as_ref()?.set)?;
    let [a, b, c] = triangle.points.map(|p| Vec2::from(uv[(p - part.first) as usize]).as_dvec2());
    let (g, h) = (b - a, c - a);
    let sign = Some(g.perp_dot(h)).filter(|s| *s != 0.0)?.signum();
    Some((((e * h.y - f * g.y) * sign).normalize_or_zero(), ((e * h.x - f * g.x) * sign).normalize_or_zero()))
}

impl Part {
    /// `textures` are those of `wanted`. `uv` and `color` say where its own start in the buffers, and `place` where a picture is: its first number, width, height and flags, and which it is.
    pub fn new(part: &Drawn, textures: [Option<&Texture>; 5], uv: &[usize], color: usize, place: impl Fn(&Texture) -> ([u32; 4], usize)) -> Part {
        let tex = |texture: Option<&Texture>| {
            let Some(t) = texture else { return Tex::default() };
            let ([first, width, height, flags], number) = place(t);
            let set = uv.get(if crate::fault("gpu_second_uv") { 0 } else { t.set });
            let way = t.wrap.map(|w| match w {
                Wrap::Repeat => 0,
                Wrap::Mirror => 1,
                Wrap::Clamp => 2,
            });
            let ((sin, cos), [u, v]) = (if crate::fault("gpu_uv_turn") { -t.turn } else { t.turn }.sin_cos(), t.scale);
            let turn = if crate::fault("gpu_uv_order") { [cos * u, sin * u, -sin * v, cos * v] } else { [cos * u, sin * v, -sin * u, cos * v] };
            // Whole turns of a picture that repeats change nothing, and in 64 bits they go without a loss.
            let offset = [0, 1].map(|i| if way[i] == 2 { t.offset[i] } else { t.offset[i].rem_euclid(2.0) } as f32);
            Tex {
                place: [first, width, height, set.map_or(0, |s| *s as u32)],
                kind: [1 | flags | u32::from(t.nearest) << 2 | u32::from(set.is_some()) << 3, way[0], way[1], number as u32],
                turn: turn.map(|x| x as f32),
                offset: [offset[0], offset[1], 0.0, 0.0],
            }
        };
        let m = &part.material;
        Part {
            alpha: [m.base[3] as f32, (m.base[3] - f64::from(m.base[3] as f32)) as f32],
            least: if let Alpha::Mask(least) = m.alpha { least as f32 } else { -1.0 },
            bumps: m.normal_scale as f32,
            first: [color as u32, u32::from(!part.colors.is_empty()), part.first, u32::from(m.unlit) | u32::from(m.alpha == Alpha::Blend) << 1],
            base: four(DVec3::new(m.base[0], m.base[1], m.base[2]), 0.0),
            emit: four(if m.unlit { DVec3::ZERO } else { m.emit }, 0.0),
            more: [m.rough, m.metal, m.occlusion, 0.0].map(|x| x as f32),
            tex: textures.map(tex),
        }
    }
}

/// The textures that a picture may need, in the order of `Material::textures`: `painted` for the colours and what goes with them, `bent` for the direction.
pub fn wanted(material: &Material, painted: bool, bent: bool) -> [Option<&Texture>; 5] {
    let m = material;
    let some = [painted || matches!(m.alpha, Alpha::Mask(_)), painted, bent, painted, painted && !m.unlit];
    let all = [&m.base_texture, &m.rough_texture, &m.normal_texture, &m.occlusion_texture, &m.emit_texture];
    std::array::from_fn(|i| all[i].as_ref().filter(|_| some[i]))
}

/// The lamps, seen from the eye. A range is passed as one over it, and an angle as one less its cosine, which keeps the digits of a narrow one.
pub fn lamps(lights: &Lights, view: &View) -> Vec<[Four; 4]> {
    let one = |lamp: &Lamp| {
        let half = |cos: f64| if crate::fault("gpu_cone") { (cos.acos() / 2.0).cos() } else { cos };
        let (inner, outer) = (half(lamp.inner), half(lamp.outer));
        let kind = match lamp.kind {
            Kind::Sun => 0.0,
            Kind::Lamp => 1.0,
            Kind::Spot => 2.0,
        };
        let forward = if lamp.kind == Kind::Spot && crate::fault("gpu_spot_way") { -lamp.forward } else { lamp.forward };
        let cone = DVec3::new(kind, 1.0 - outer, 1.0 / (inner - outer).max(0.001));
        [four(lamp.place - view.eye, 1.0 / lamp.range), four(forward, 0.0), four(lamp.power, 0.0), four(cone, 0.0)]
    };
    lights.lamps.iter().map(one).collect()
}
