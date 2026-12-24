"""A small reading of the glTF 2.0 specification (appendix B, textures, alpha), KHR_lights_punctual and KHR_texture_transform.

Numbers in, numbers out, with numpy arrays of any shape. No renderer code is copied here, and no line of e3d. The parts that Blender Cycles can show were compared with it term by term (light-terms.md), and light.py compares e3d with Cycles on those directly.
"""
import numpy as np


def dot(a, b):
    return (a * b).sum(-1)


def unit(a):
    length = np.linalg.norm(a, axis=-1, keepdims=True)
    return np.divide(a, length, out=np.zeros(np.shape(a)), where=length > 0)


# --- lights (KHR_lights_punctual) -------------------------------------------------

def light_at(light, position):
    """Direction to the light and the light arriving on a surface that faces it, in three colours."""
    color = np.array(light.get("color", [1, 1, 1]), float) * light.get("intensity", 1)
    if light["type"] == "directional":
        return np.broadcast_to(-unit(np.array(light["direction"], float)), position.shape), np.broadcast_to(color, position.shape)
    to_light = np.array(light["position"], float) - position
    distance = np.linalg.norm(to_light, axis=-1)
    power = 1 / distance**2
    if "range" in light:
        power = np.clip(1 - (distance / light["range"]) ** 4, 0, 1) * power
    L = unit(to_light)
    if light["type"] == "spot":
        power = power * spot_ramp(light, L) ** 2
    return L, power[..., None] * color


def spot_ramp(light, L):
    """0 at the outer cone, 1 at the inner cone. The extension squares it, and calls the curve a common choice, not a rule."""
    inner, outer = np.cos(light.get("inner", 0)), np.cos(light.get("outer", np.pi / 4))
    axis = unit(np.array(light["direction"], float))
    return np.clip((dot(-L, axis) - outer) / max(0.001, inner - outer), 0, 1)


# --- the surface (appendix B) -----------------------------------------------------

def surface(base, metal, rough, N, V, L):
    """The two parts of the material: what the diffuse term gives, and what the specular one gives."""
    H = unit(L + V)
    a2 = np.maximum(rough, 0.045) ** 4
    nl, nv, nh = np.abs(dot(N, L)), np.abs(dot(N, V)), dot(N, H)
    with np.errstate(divide="ignore", invalid="ignore"):
        D = a2 * (nh > 0) / (np.pi * (nh**2 * (a2 - 1) + 1) ** 2)
        G = 2 * nl * (dot(H, L) > 0) / (nl + np.sqrt(a2 + (1 - a2) * nl**2)) * 2 * nv * (dot(H, V) > 0) / (nv + np.sqrt(a2 + (1 - a2) * nv**2))
        spec = np.nan_to_num(D * G / (4 * nl * nv))[..., None]
    schlick = ((1 - np.abs(dot(V, H))) ** 5)[..., None]
    metal, dielectric = metal[..., None], 0.04 + 0.96 * schlick
    return (1 - metal) * (1 - dielectric) * base / np.pi, spec * ((1 - metal) * dielectric + metal * (base + (1 - base) * schlick))


def shade(base, metal, rough, N, V, position, lights):
    diffuse, specular = np.zeros(position.shape), np.zeros(position.shape)
    for light in lights:
        L, arriving = light_at(light, position)
        arriving = arriving * np.clip(dot(N, L), 0, None)[..., None]
        d, s = surface(base, metal, rough, N, V, L)
        diffuse, specular = diffuse + d * arriving, specular + s * arriving
    return diffuse, specular


# --- colour before light ----------------------------------------------------------

def srgb_decode(c):
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def srgb_encode(c):
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * np.maximum(c, 1e-9) ** (1 / 2.4) - 0.055)


def move_uv(uv, t):
    """KHR_texture_transform: translation * rotation * scale."""
    if not t:
        return uv
    s, r, o = np.array(t.get("scale", [1, 1])), t.get("rotation", 0), np.array(t.get("offset", [0, 0]))
    c, n = np.cos(r), np.sin(r)
    # The GLSL snippet in the extension, read as GLSL reads it (column by column), turns the other way.
    # The table ("counter-clockwise", with v pointing down) and the worked example (offset [0, 1],
    # rotation 90 degrees, scale 0.5 shows the lower left quarter) agree with this one.
    u, v = uv[..., 0] * s[0], uv[..., 1] * s[1]
    return np.stack([c * u + n * v, -n * u + c * v], -1) + o


def wrap(i, n, mode):
    if mode == "clamp":
        return np.clip(i, 0, n - 1)
    if mode == "mirror":
        i = np.mod(i, 2 * n)
        return np.where(i < n, i, 2 * n - 1 - i)
    return np.mod(i, n)


def sample(texels, uv, s, decode=True):
    """texels: h x w x 1 to 4, 0..1, row 0 is the top. (0,0) is the corner of the first texel. Alpha is never decoded."""
    h, w, channels = texels.shape
    if decode:
        colors = channels - (channels in (2, 4))
        texels = np.concatenate([srgb_decode(texels[..., :colors]), texels[..., colors:]], -1)
    x, y = uv[..., 0] * w, uv[..., 1] * h
    ws, wt = s.get("wrapS", "repeat"), s.get("wrapT", "repeat")
    if s.get("filter") == "nearest":
        return texels[wrap(np.floor(y).astype(int), h, wt), wrap(np.floor(x).astype(int), w, ws)]
    x, y = x - 0.5, y - 0.5
    x0, y0 = np.floor(x).astype(int), np.floor(y).astype(int)
    fx, fy = (x - x0)[..., None], (y - y0)[..., None]
    at = lambda j, i: texels[wrap(j, h, wt), wrap(i, w, ws)]
    return (at(y0, x0) * (1 - fx) + at(y0, x0 + 1) * fx) * (1 - fy) + (at(y0 + 1, x0) * (1 - fx) + at(y0 + 1, x0 + 1) * fx) * fy


def normal_from_map(rgb, N, T, w, scale=1):
    """Tangent space to world: bitangent = cross(N, T) * w, green points to the top of the picture."""
    n = unit((rgb * 2 - 1) * [scale, scale, 1])
    return unit(n[..., :1] * T + n[..., 1:2] * np.cross(N, T) * w + n[..., 2:] * N)
