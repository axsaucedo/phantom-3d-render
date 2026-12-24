"""A small reading of the glTF 2.0 specification (appendix B, texture sections), KHR_lights_punctual and KHR_texture_transform.

Numbers in, numbers out, with numpy arrays of any shape. No renderer code is copied here. 'fault' plants one known mistake.
"""
import numpy as np

PI = np.pi


def dot(a, b):
    return (a * b).sum(-1)


def unit(a):
    return a / np.linalg.norm(a, axis=-1, keepdims=True)


# --- lights (KHR_lights_punctual) -------------------------------------------------

def light_at(light, position, fault=None):
    """Direction to the light and the light arriving on a surface that faces it (lux)."""
    if light["type"] == "directional":
        L = np.broadcast_to(-unit(np.array(light["direction"], float)), position.shape)
        return L, np.full(position.shape[:-1], light["intensity"], float)
    to_light = np.array(light["position"], float) - position
    distance = np.linalg.norm(to_light, axis=-1)
    L = to_light / distance[..., None]
    E = light["intensity"] / distance ** (1 if fault == "falloff 1/d" else 2)
    if light["type"] == "spot":
        ramp = spot_ramp(light, L, fault)
        E = E * (ramp ** 2 if light.get("curve") != "smoothstep" else ramp ** 2 * (3 - 2 * ramp))
    return L, E


def spot_ramp(light, L, fault=None):
    """0 at the outer cone, 1 at the inner cone. The specification squares it, and calls the curve a common choice, not a rule."""
    inner, outer = np.cos(light["inner"]), np.cos(light["outer"])
    if fault == "spot angle halved":
        inner, outer = np.cos(light["inner"] / 2), np.cos(light["outer"] / 2)
    axis = unit(np.array(light["direction"], float))
    return np.clip((dot(-L, axis) - outer) / max(0.001, inner - outer), 0, 1)


# --- the surface (appendix B) -----------------------------------------------------

def specular(N, L, V, roughness, fault=None):
    H = unit(L + V)
    a2 = (roughness if fault == "alpha = roughness" else roughness ** 2) ** 2
    nl, nv, nh = np.abs(dot(N, L)), np.abs(dot(N, V)), dot(N, H)
    D = a2 * (nh > 0) / (PI * (nh ** 2 * (a2 - 1) + 1) ** 2)
    rl, rv = np.sqrt(a2 + (1 - a2) * nl ** 2), np.sqrt(a2 + (1 - a2) * nv ** 2)
    if fault == "shadowing not correlated":
        return D / ((nl + rl) * (nv + rv))
    return D * (dot(H, L) > 0) * (dot(H, V) > 0) / (2 * (nv * rl + nl * rv))


def schlick(f0, L, V, fault=None):
    f0 = np.asarray(f0, float)
    if fault == "no Fresnel":
        return np.broadcast_to(f0, L.shape)
    VdotH = np.abs(dot(V, unit(L + V)))[..., None]
    return f0 + (1 - f0) * (1 - VdotH) ** 5


def brdf(term, N, L, V, m, fault=None):
    """One term, or the whole material, as RGB."""
    color = np.array(m.get("color", [1, 1, 1]), float)
    diffuse = np.broadcast_to(color * (1 if fault == "no 1/pi" else 1 / PI), L.shape)
    if term == "diffuse":
        return diffuse
    spec = specular(N, L, V, m["roughness"], fault)[..., None]
    if term == "specular":
        return np.broadcast_to(spec, L.shape)
    metal = spec * schlick(color, L, V, fault)
    if term == "metal":
        return metal
    F = schlick([0.04] * 3, L, V, fault)
    if term == "dielectric specular":
        return spec * F
    dielectric = diffuse * (1 if fault == "diffuse not reduced by Fresnel" else 1 - F) + spec * F
    k = m.get("metallic", 0)
    return (1 - k) * dielectric + k * metal


def shade(term, position, N, eye, light, m, fault=None):
    V = unit(np.array(eye, float) - position)
    L, E = light_at(light, position, fault)
    nl = np.clip(dot(N, L), 0, None)
    out = brdf(term, N, L, V, m, fault) * (E * nl * (dot(N, V) > 0))[..., None]
    out = out * np.array(light.get("color", [1, 1, 1]), float)
    return finish(out, fault)


def finish(out, fault):
    if fault == "10% too bright":
        return out * 1.1
    if fault == "wrong gamma":
        return srgb_encode(np.clip(out, 0, None))
    return out


# --- colour before light ----------------------------------------------------------

def srgb_decode(c):
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def srgb_encode(c):
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * np.maximum(c, 1e-9) ** (1 / 2.4) - 0.055)


def move_uv(uv, t, fault=None):
    """KHR_texture_transform: translation * rotation * scale."""
    if not t:
        return uv
    s, r, o = np.array(t.get("scale", [1, 1])), t.get("rotation", 0), np.array(t.get("offset", [0, 0]))
    if fault == "turned the wrong way":
        r = -r
    c, n = np.cos(r), np.sin(r)
    u, v = uv[..., 0], uv[..., 1]
    # The GLSL snippet in the extension, read as GLSL reads it (column by column), turns the other way.
    # The table ("counter-clockwise", with v pointing down) and the worked example (offset [0, 1],
    # rotation 90 degrees, scale 0.5 shows the lower left quarter) agree with this one.
    if fault == "turned before scaled":
        return np.stack([(c * u + n * v) * s[0], (-n * u + c * v) * s[1]], -1) + o
    u, v = u * s[0], v * s[1]
    return np.stack([c * u + n * v, -n * u + c * v], -1) + o


def wrap(i, n, mode):
    if mode == "clamp":
        return np.clip(i, 0, n - 1)
    if mode == "mirror":
        i = np.mod(i, 2 * n)
        return np.where(i < n, i, 2 * n - 1 - i)
    return np.mod(i, n)


def sample(texels, uv, s, decode=True, fault=None):
    """texels: h x w x 3, 0..1, row 0 is the top. (0,0) is the corner of the first texel."""
    h, w = texels.shape[:2]
    ws, wt = s["wrapS"], s["wrapT"]
    if fault == "mirror treated as repeat":
        ws, wt = ws.replace("mirror", "repeat"), wt.replace("mirror", "repeat")
    late = s.get("late") or fault == "filtered before decoded"
    if decode and not late and fault != "texture not decoded":
        texels = srgb_decode(texels)
    x, y = uv[..., 0] * w, uv[..., 1] * h
    if fault == "picture upside down":
        y = h - y
    if s["filter"] == "nearest":
        out = texels[wrap(np.floor(y).astype(int), h, wt), wrap(np.floor(x).astype(int), w, ws)]
    else:
        half = 0 if fault == "no half texel" else 0.5
        x, y = x - half, y - half
        x0, y0 = np.floor(x).astype(int), np.floor(y).astype(int)
        fx, fy = (x - x0)[..., None], (y - y0)[..., None]
        at = lambda j, i: texels[wrap(j, h, wt), wrap(i, w, ws)]
        out = (at(y0, x0) * (1 - fx) + at(y0, x0 + 1) * fx) * (1 - fy) + (at(y0 + 1, x0) * (1 - fx) + at(y0 + 1, x0 + 1) * fx) * fy
    return srgb_decode(out) if decode and late else out


def normal_from_map(rgb, N, T, w, scale=1, fault=None, blend=False):
    """Tangent space to world: bitangent = cross(N, T) * w, green points to the top of the picture."""
    n = (rgb * 2 - 1) * [scale, scale, 1]
    if blend:  # Blender's 'strength': a blend towards the flat normal, not what glTF asks
        n = unit(rgb * 2 - 1) * scale + np.array([0, 0, 1 - scale])
    if fault == "green points down":
        n = n * [1, -1, 1]
    n = unit(n)
    B = np.cross(N, T) * w
    return unit(n[..., :1] * T + n[..., 1:2] * B + n[..., 2:] * N)
