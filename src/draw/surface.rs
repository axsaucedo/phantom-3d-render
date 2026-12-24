//! A place on a triangle: its colour, its direction and the rest of its material there.

use crate::draw::shapes::{Drawn, Shapes};
use crate::draw::texture::Texture;
use glam::{DVec3, DVec4, Vec4Swizzles};

#[derive(Clone, Copy)]
pub struct Place<'a> {
    pub shapes: &'a Shapes,
    pub drawn: &'a Drawn,
    pub corners: [u32; 3],
    /// How much of each corner is in it.
    pub share: [f64; 3],
}

/// The material at a place, after its textures.
pub struct Paint {
    pub base: DVec3,
    pub alpha: f64,
    pub metal: f64,
    pub rough: f64,
    pub emit: DVec3,
    /// How much of the ambient light arrives.
    pub open: f64,
}

impl Place<'_> {
    /// Mixes values of the file, which has them for each point of the mesh.
    fn mix<const N: usize>(&self, values: &[[f32; N]]) -> [f64; N] {
        let of = self.corners.map(|c| &values[(c - self.drawn.first) as usize]);
        std::array::from_fn(|i| of[0][i] as f64 * self.share[0] + of[1][i] as f64 * self.share[1] + of[2][i] as f64 * self.share[2])
    }

    /// Mixes values that are worked out for the picture.
    fn mix_out(&self, values: &[DVec3]) -> DVec3 {
        let [a, b, c] = self.corners.map(|c| values[c as usize].normalize_or_zero());
        a * self.share[0] + b * self.share[1] + c * self.share[2]
    }

    fn uv(&self, texture: &Texture) -> Option<&[[f32; 2]]> {
        self.drawn.uv.get(if crate::fault("second_uv") { 0 } else { texture.set }).map(Vec::as_slice)
    }

    fn texel(&self, texture: &Option<Texture>, color: bool) -> DVec4 {
        let Some(texture) = texture else { return DVec4::ONE };
        texture.at(self.uv(texture).map_or([0.0; 2], |uv| self.mix(uv)), color)
    }

    /// The base colour, with its alpha.
    pub fn base(&self) -> DVec4 {
        let material = &self.drawn.material;
        let corners = if self.drawn.colors.is_empty() { DVec4::ONE } else { self.mix(&self.drawn.colors).into() };
        DVec4::from(material.base) * corners * self.texel(&material.base_texture, true)
    }

    pub fn paint(&self) -> Paint {
        let material = &self.drawn.material;
        let (base, both) = (self.base(), self.texel(&material.rough_texture, false));
        let glows = !material.unlit && !crate::fault("emission");
        Paint {
            base: base.xyz(),
            alpha: base.w,
            metal: material.metal * both.z,
            rough: material.rough * both.y,
            emit: if glows { material.emit * self.texel(&material.emit_texture, true).xyz() } else { DVec3::ZERO },
            open: 1.0 + material.occlusion * (self.texel(&material.occlusion_texture, false).x - 1.0),
        }
    }

    /// The direction after smoothing and normal map, on the front. `flat` is that of the triangle.
    pub fn normal(&self, flat: DVec3) -> DVec3 {
        let smooth = self.mix_out(&self.shapes.normals).try_normalize();
        let up = smooth.unwrap_or(flat);
        let Some(map) = &self.drawn.material.normal_texture else { return up };
        // Without normals in the file, its tangents do not count either.
        let stored = smooth.and_then(|_| self.mix_out(&self.shapes.tangents).try_normalize());
        let stored = stored.map(|t| (t, self.shapes.hands[self.corners[0] as usize]));
        let Some((right, hand)) = stored.or_else(|| self.tangent(map, up)) else { return up };
        let hand = if crate::fault("tangent") { 1.0 } else { hand };
        let scale = self.drawn.material.normal_scale;
        let there = (self.texel(&self.drawn.material.normal_texture, false).xyz() * 2.0 - 1.0) * DVec3::new(scale, if crate::fault("green") { -scale } else { scale }, 1.0);
        (right * there.x + up.cross(right) * hand * there.y + up * there.z).try_normalize().unwrap_or(up)
    }

    /// Where u grows on this triangle, at a right angle to `up`, and on which side of it the top of the picture is.
    fn tangent(&self, map: &Texture, up: DVec3) -> Option<(DVec3, f64)> {
        let uv = self.uv(map)?;
        let [a, b, c] = self.corners.map(|p| (self.shapes.points[p as usize], uv[(p - self.drawn.first) as usize].map(f64::from)));
        let (e, f) = (b.0 - a.0, c.0 - a.0);
        let ([eu, ev], [fu, fv]) = ([b.1[0] - a.1[0], b.1[1] - a.1[1]], [c.1[0] - a.1[0], c.1[1] - a.1[1]]);
        // Both are only needed up to a length, and the sign of this is what a mirrored picture turns round.
        let sign = Some(eu * fv - fu * ev).filter(|s| *s != 0.0)?.signum();
        let (right, top) = ((e * fv - f * ev) * sign, (e * fu - f * eu) * sign);
        let right = (right - up * up.dot(right)).try_normalize()?;
        Some((right, up.cross(right).dot(top).signum()))
    }
}
