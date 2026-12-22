"""GPU mesh renderer for ComfyUI-MFM (pure PyTorch, no extra dependencies).

Reproduces the look of the original Mitsuba `SilkyHeadRenderer` (diffuse
vertex colors, one directional key light with cast shadows, Gaussian pixel
filter, the same tint and gamma) but rasterizes every frame on the GPU in
batches. It runs inside the ComfyUI process and falls back to the CPU only when
the GPU has no room.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import torch
import torch.nn.functional as F

# Light and tint of the original renderer, in its (x, y negated) frame. The
# renderer works in OpenCV camera space, so x and y flip back here.
_KEY_DIR_MITSUBA = np.array([0.35, -0.45, 0.82], dtype=np.float64)
_KEY_DIR_CV = _KEY_DIR_MITSUBA * np.array([-1.0, -1.0, 1.0])
_KEY_DIR_CV /= np.linalg.norm(_KEY_DIR_CV)
_KEY_IRRADIANCE = 2.9
_TINT = np.array([0.22, 0.38, 0.74], dtype=np.float32)
_INT64_MAX = torch.iinfo(torch.int64).max

# Silky-blue palette of the original renderer (linear RGB), by vertex group.
SILKY_BASE = (0.26, 0.44, 0.78)
SILKY_GROUP_COLORS: tuple[tuple[str, tuple[float, float, float]], ...] = (
    ("left_brow_region", (0.10, 0.19, 0.38)),
    ("right_brow_region", (0.10, 0.19, 0.38)),
    ("eyelid_thickness", (0.07, 0.12, 0.24)),
    ("eyelid_shrinkwrap", (0.07, 0.12, 0.24)),
    ("upper_lip", (0.16, 0.28, 0.56)),
    ("lower_lip", (0.16, 0.28, 0.56)),
    ("scleras", (0.92, 0.94, 0.98)),
    ("irises", (0.08, 0.16, 0.32)),
    ("pupils", (0.005, 0.005, 0.005)),
    ("mouth_sock", (0.03, 0.05, 0.10)),
    ("gums", (0.14, 0.20, 0.36)),
    ("tongue", (0.20, 0.26, 0.48)),
    ("teeth", (0.88, 0.90, 0.94)),
)

# "gnm_studio": saturated cyan of Google's GNM demo renders (linear RGB), soft studio lighting.
STUDIO_BASE = (0.06, 0.36, 0.53)
STUDIO_GROUP_COLORS: tuple[tuple[str, tuple[float, float, float]], ...] = (
    ("left_brow_region", (0.05, 0.25, 0.40)),
    ("right_brow_region", (0.05, 0.25, 0.40)),
    ("eyelid_thickness", (0.03, 0.15, 0.26)),
    ("eyelid_shrinkwrap", (0.03, 0.15, 0.26)),
    ("upper_lip", (0.08, 0.33, 0.50)),
    ("lower_lip", (0.08, 0.33, 0.50)),
    ("scleras", (0.80, 0.88, 0.92)),
    ("irises", (0.03, 0.12, 0.22)),
    ("pupils", (0.005, 0.005, 0.005)),
    ("mouth_sock", (0.02, 0.06, 0.10)),
    ("gums", (0.07, 0.22, 0.34)),
    ("tongue", (0.10, 0.30, 0.45)),
    ("teeth", (0.80, 0.86, 0.90)),
)

# Distinct colors for the "regions" color mode (linear RGB).
REGION_COLORS: tuple[tuple[str, tuple[float, float, float]], ...] = (
    ("forehead_region", (0.55, 0.45, 0.80)),
    ("nose_region", (0.85, 0.55, 0.25)),
    ("left_cheek_region", (0.30, 0.70, 0.45)),
    ("right_cheek_region", (0.20, 0.55, 0.70)),
    ("chin_region", (0.75, 0.70, 0.30)),
    ("upper_lip_region", (0.80, 0.35, 0.40)),
    ("lower_lip_region", (0.70, 0.25, 0.35)),
    ("left_orbital_region", (0.35, 0.45, 0.85)),
    ("right_orbital_region", (0.25, 0.65, 0.85)),
    ("left_brow_region", (0.15, 0.20, 0.45)),
    ("right_brow_region", (0.15, 0.20, 0.45)),
    ("ears", (0.65, 0.50, 0.60)),
    ("scleras", (0.92, 0.94, 0.98)),
    ("irises", (0.10, 0.35, 0.20)),
    ("pupils", (0.005, 0.005, 0.005)),
    ("mouth_sock", (0.05, 0.03, 0.04)),
    ("gums", (0.60, 0.25, 0.30)),
    ("tongue", (0.80, 0.30, 0.35)),
    ("teeth", (0.90, 0.90, 0.88)),
)

# Per-person palettes of the multi-person training guides (linear RGB): person k in left-to-right order.
PERSON_PALETTES: tuple[dict, ...] = (
    {"name": "blue", "skin": (0.24, 0.44, 0.80), "brow": (0.09, 0.18, 0.38), "lid": (0.06, 0.11, 0.24),
     "lip": (0.15, 0.27, 0.56), "iris": (0.08, 0.16, 0.32)},
    {"name": "red", "skin": (0.80, 0.24, 0.26), "brow": (0.38, 0.08, 0.10), "lid": (0.24, 0.05, 0.06),
     "lip": (0.56, 0.12, 0.16), "iris": (0.30, 0.08, 0.10)},
    {"name": "green", "skin": (0.22, 0.72, 0.38), "brow": (0.08, 0.34, 0.15), "lid": (0.05, 0.20, 0.09),
     "lip": (0.13, 0.48, 0.24), "iris": (0.08, 0.28, 0.14)},
    {"name": "gold", "skin": (0.86, 0.62, 0.16), "brow": (0.42, 0.28, 0.06), "lid": (0.26, 0.16, 0.04),
     "lip": (0.62, 0.40, 0.10), "iris": (0.32, 0.20, 0.06)},
)

MOUTH_INTERIOR_GROUPS = ("mouth_sock", "teeth", "gums", "tongue")
EYE_GROUPS = ("eye_interiors", "scleras", "irises", "pupils", "eye_sockets")

HEAD_CUTS = ("head", "head_and_neck", "face_only", "jaw")
COLOR_MODES = ("silky_blue", "regions", "normals", "flat_gray", "gnm_studio")


@dataclass(frozen=True)
class RenderOptions:
    """What part of the GNM mesh to draw and how. Defaults match the original look."""

    head_cut: str = "head"
    show_eyes: bool = True
    show_eye_shells: bool = False
    show_mouth_interior: bool = True
    show_ears: bool = True
    color_mode: str = "silky_blue"
    shadows: bool = True
    supersample: int = 3
    two_sided: bool = False  # shade back faces too (open meshes, e.g. a body with its head removed)

    mesh_background: str = "black"
    identity_marker: str = "off"
    marker_slots: tuple = ()

    @classmethod
    def from_dict(cls, data: dict | None) -> "RenderOptions":
        if not data:
            return cls()
        known = {f for f in cls.__dataclass_fields__}
        if data.get("color_mode") == "per_person":  # the multi-person training look: palettes under the soft key light
            data = {**data, "color_mode": "silky_blue"}
        return cls(**{k: v for k, v in data.items() if k in known})

    def key(self) -> str:
        return (
            f"{self.head_cut}-{int(self.show_eyes)}{int(self.show_eye_shells)}"
            f"{int(self.show_mouth_interior)}{int(self.show_ears)}-{self.color_mode}-"
            f"{int(self.shadows)}-{self.supersample}{'-2s' if self.two_sided else ''}"
        )


@dataclass
class MeshTopology:
    """Static mesh data sent by the worker once per model (`topology.npz`)."""

    triangles: np.ndarray  # (F, 3) int
    template: np.ndarray  # (V, 3) float, template vertex positions
    groups: dict[str, np.ndarray] = field(default_factory=dict)  # name -> (V,) bool
    triangle_uvs: np.ndarray | None = None  # (F, 3, 2) per-corner UVs (texture baking)
    triangle_udims: np.ndarray | None = None  # (F,) UDIM tile per triangle (1001 = skin)

    @classmethod
    def load(cls, path: str) -> "MeshTopology":
        data = np.load(path)
        names = [str(n) for n in data["group_names"]]
        groups = {n: data["groups"][i].astype(bool) for i, n in enumerate(names)}
        uvs = data["triangle_uvs"].astype(np.float32) if "triangle_uvs" in data.files else None
        udims = data["triangle_udims"].astype(np.int32) if "triangle_udims" in data.files else None
        return cls(triangles=data["triangles"].astype(np.int64), template=data["template"].astype(np.float32),
                   groups=groups, triangle_uvs=uvs, triangle_udims=udims)

    def _group(self, name: str) -> np.ndarray:
        g = self.groups.get(name)
        return g if g is not None else np.zeros(len(self.template), dtype=bool)

    def select_triangles(self, opts: RenderOptions) -> np.ndarray:
        return self.triangles[self.select_triangle_ids(opts)]

    def select_triangle_ids(self, opts: RenderOptions) -> np.ndarray:
        v = self.template
        keep = np.ones(len(v), dtype=bool)
        if not opts.show_eye_shells:
            keep &= ~self._group("eye_exteriors")
        if opts.head_cut == "head":
            y_cut = 0.176 + 0.28 * np.maximum(0.0, 0.015 - v[:, 2])
            keep &= v[:, 1] >= y_cut
        elif opts.head_cut == "jaw":  # no neck: cut under the chin and along the jaw line (for body merges)
            y_cut = 0.180 + 0.6 * np.clip(0.10 - v[:, 2], 0.0, 0.08)
            keep &= v[:, 1] >= y_cut
        elif opts.head_cut == "face_only":
            face = self._group("hockey_mask") | self._group("eyes") | self._group("upper_lip") | self._group("lower_lip")
            face |= self._group("mouth_sock") | self._group("teeth") | self._group("gums") | self._group("tongue")
            keep &= face
        if not opts.show_eyes:
            for n in EYE_GROUPS:
                keep &= ~self._group(n)
        if not opts.show_mouth_interior:
            for n in MOUTH_INTERIOR_GROUPS:
                keep &= ~self._group(n)
        if not opts.show_ears:
            keep &= ~self._group("ears")
        return np.nonzero(keep[self.triangles].all(axis=1))[0]

    def vertex_colors(self, opts: RenderOptions) -> np.ndarray:
        n = len(self.template)
        if opts.color_mode == "regions":
            col = np.tile(np.array([0.45, 0.45, 0.50], dtype=np.float32), (n, 1))
            table = REGION_COLORS
        elif opts.color_mode == "flat_gray":
            return np.tile(np.array([0.60, 0.60, 0.60], dtype=np.float32), (n, 1))
        elif opts.color_mode == "gnm_studio":
            col = np.tile(np.array(STUDIO_BASE, dtype=np.float32), (n, 1))
            table = STUDIO_GROUP_COLORS
        else:
            col = np.tile(np.array(SILKY_BASE, dtype=np.float32), (n, 1))
            table = SILKY_GROUP_COLORS
        for name, rgb in table:
            if name in self.groups:
                col[self.groups[name]] = np.array(rgb, dtype=np.float32)
        return col


def person_vertex_colors(topology: "MeshTopology", k: int) -> np.ndarray:
    """Linear vertex colors for person k of a multi-person guide (same layout as the training renders)."""
    pal = PERSON_PALETTES[k % len(PERSON_PALETTES)]
    g = topology.groups
    col = np.tile(np.array(pal["skin"], np.float32), (len(topology.template), 1))
    for names, rgb in ((("left_brow_region", "right_brow_region"), pal["brow"]),
                       (("eyelid_thickness", "eyelid_shrinkwrap"), pal["lid"]),
                       (("upper_lip", "lower_lip"), pal["lip"]),
                       (("scleras",), (0.92, 0.94, 0.98)), (("irises",), pal["iris"]),
                       (("pupils",), (0.005, 0.005, 0.005)), (("mouth_sock",), (0.03, 0.04, 0.06)),
                       (("teeth",), (0.88, 0.90, 0.94))):
        for n in names:
            if n in g:
                col[g[n]] = rgb
    return col


def _hue(rgb) -> float:
    import colorsys

    srgb = [c ** (1 / 2.2) for c in rgb]
    return colorsys.rgb_to_hsv(*srgb)[0]


def person_look_colors(topology: "MeshTopology", k: int, opts: "RenderOptions") -> np.ndarray:
    """Person k in the chosen look with that person's own hue: the look's shading and lightness stay, the hue turns
    to the person's (person 1 keeps the original look). Neutral parts (teeth, scleras,
    pupils) keep their colors. flat_gray takes a light tint of the person's color; gnm_studio, regions and normals stay as they
    are (their colors already mean something)."""
    import colorsys

    base = topology.vertex_colors(opts).astype(np.float32)
    if opts.color_mode in ("regions", "normals", "gnm_studio"):
        return base
    pal = PERSON_PALETTES[k % len(PERSON_PALETTES)]
    if opts.color_mode == "flat_gray":
        return (0.6 * base + 0.4 * np.array(pal["skin"], np.float32)).astype(np.float32)
    if k == 0:
        return base
    target = _hue(pal["skin"])
    out = base.copy()
    uniq, inv = np.unique(base.round(5), axis=0, return_inverse=True)
    for i, rgb in enumerate(uniq):
        srgb = np.clip(rgb, 0, 1) ** (1 / 2.2)
        h, sat, v = colorsys.rgb_to_hsv(*srgb)
        if sat < 0.25:  # teeth, scleras, pupils, the dark mouth
            continue
        r, g, b = colorsys.hsv_to_rgb(target, sat, v)
        out[inv.reshape(-1) == i] = np.array([r, g, b], np.float32) ** 2.2
    return out


def repeat_topology(topology: "MeshTopology", n: int) -> "MeshTopology":
    """n independent copies of a mesh in one topology (one draw call, one depth buffer)."""
    V = len(topology.template)
    tris = np.concatenate([topology.triangles + V * k for k in range(n)])
    groups = {name: np.tile(m, n) for name, m in topology.groups.items()}
    uvs = np.tile(topology.triangle_uvs, (n, 1, 1)) if topology.triangle_uvs is not None else None
    udims = np.tile(topology.triangle_udims, n) if topology.triangle_udims is not None else None
    return MeshTopology(triangles=tris, template=np.tile(topology.template, (n, 1)), groups=groups,
                        triangle_uvs=uvs, triangle_udims=udims)


def _vertex_normals(v: torch.Tensor, tris: torch.Tensor) -> torch.Tensor:
    """Area-weighted vertex normals. v: (B, V, 3), tris: (F, 3)."""
    v0, v1, v2 = v[:, tris[:, 0]], v[:, tris[:, 1]], v[:, tris[:, 2]]
    fn = torch.cross(v1 - v0, v2 - v0, dim=-1)
    vn = torch.zeros_like(v)
    for k in range(3):
        vn.index_add_(1, tris[:, k], fn)
    return vn / (vn.norm(dim=-1, keepdim=True) + 1e-9)


def _rasterize(
    xy: torch.Tensor,
    depth: torch.Tensor,
    tris: torch.Tensor,
    height: int,
    width: int,
    budget: int,
) -> torch.Tensor:
    """Z-buffer rasterization of a batch of meshes.

    xy: (B, V, 2) pixel coordinates (pixel centers at i + 0.5), depth: (B, V)
    positive values (nearest wins). Returns (B, H*W) int64 keys: high 32 bits
    hold the depth bits, low 32 bits the global triangle id (b * F + f);
    `_INT64_MAX` marks empty pixels.
    """
    dev = xy.device
    B, _, _ = xy.shape
    nF = tris.shape[0]
    buf = torch.full((B * height * width,), _INT64_MAX, dtype=torch.int64, device=dev)

    p = xy[:, tris]  # (B, F, 3, 2)
    d = depth[:, tris]  # (B, F, 3)
    p = p.reshape(B * nF, 3, 2)
    d = d.reshape(B * nF, 3)
    x0 = torch.ceil(p[..., 0].amin(1) - 0.5).clamp(0, width)
    x1 = torch.floor(p[..., 0].amax(1) - 0.5).clamp(-1, width - 1)
    y0 = torch.ceil(p[..., 1].amin(1) - 0.5).clamp(0, height)
    y1 = torch.floor(p[..., 1].amax(1) - 0.5).clamp(-1, height - 1)
    nx = (x1 - x0 + 1).clamp(min=0).long()
    ny = (y1 - y0 + 1).clamp(min=0).long()
    valid = (d > 0).all(1) & torch.isfinite(p).all(2).all(1)
    count = torch.where(valid, nx * ny, torch.zeros_like(nx))

    live = torch.nonzero(count > 0).squeeze(1)
    if live.numel() == 0:
        return buf
    cum = torch.cumsum(count[live], 0)
    # Split the live triangles into slices of at most `budget` candidate pixels.
    starts = [0]
    total = int(cum[-1])
    if total > budget:
        cuts = torch.searchsorted(cum, torch.arange(budget, total, budget, device=dev))
        starts += sorted(set(int(c) for c in cuts.tolist()))
    starts.append(live.numel())
    for a, b in zip(starts[:-1], starts[1:]):
        if b <= a:
            continue
        ids = live[a:b]
        cnt = count[ids]
        tri = torch.repeat_interleave(torch.arange(ids.numel(), device=dev), cnt)
        offs = torch.arange(tri.numel(), device=dev) - (torch.cumsum(cnt, 0) - cnt)[tri]
        g = ids[tri]
        px = x0[g].long() + offs % nx[g]
        py = y0[g].long() + offs // nx[g]
        cx = px.to(p.dtype) + 0.5
        cy = py.to(p.dtype) + 0.5
        q = p[g]
        e0 = (q[:, 2, 0] - q[:, 1, 0]) * (cy - q[:, 1, 1]) - (q[:, 2, 1] - q[:, 1, 1]) * (cx - q[:, 1, 0])
        e1 = (q[:, 0, 0] - q[:, 2, 0]) * (cy - q[:, 2, 1]) - (q[:, 0, 1] - q[:, 2, 1]) * (cx - q[:, 2, 0])
        e2 = (q[:, 1, 0] - q[:, 0, 0]) * (cy - q[:, 0, 1]) - (q[:, 1, 1] - q[:, 0, 1]) * (cx - q[:, 0, 0])
        area = e0 + e1 + e2
        inside = ((e0 >= 0) & (e1 >= 0) & (e2 >= 0)) | ((e0 <= 0) & (e1 <= 0) & (e2 <= 0))
        inside &= area.abs() > 1e-12
        if not bool(inside.any()):
            continue
        g, px, py = g[inside], px[inside], py[inside]
        e0, e1, e2, area = e0[inside], e1[inside], e2[inside], area[inside]
        dd = d[g]
        inv_z = (e0 / dd[:, 0] + e1 / dd[:, 1] + e2 / dd[:, 2]) / area
        z = (1.0 / inv_z).float()
        key = (z.view(torch.int32).to(torch.int64) << 32) | g
        bidx = g // nF
        pix = (bidx * height + py) * width + px
        buf.scatter_reduce_(0, pix, key, reduce="amin")
    return buf


def _decode(buf: torch.Tensor, nF: int):
    hit = buf != _INT64_MAX
    gid = (buf & 0xFFFFFFFF).masked_fill(~hit, 0)
    return hit, gid


def _barycentric(q: torch.Tensor, cx: torch.Tensor, cy: torch.Tensor) -> torch.Tensor:
    e0 = (q[:, 2, 0] - q[:, 1, 0]) * (cy - q[:, 1, 1]) - (q[:, 2, 1] - q[:, 1, 1]) * (cx - q[:, 1, 0])
    e1 = (q[:, 0, 0] - q[:, 2, 0]) * (cy - q[:, 2, 1]) - (q[:, 0, 1] - q[:, 2, 1]) * (cx - q[:, 2, 0])
    e2 = (q[:, 1, 0] - q[:, 0, 0]) * (cy - q[:, 0, 1]) - (q[:, 1, 1] - q[:, 0, 1]) * (cx - q[:, 0, 0])
    b = torch.stack([e0, e1, e2], -1)
    return b / b.sum(-1, keepdim=True).where(b.sum(-1, keepdim=True).abs() > 1e-20, torch.ones_like(b[:, :1]))


def _gaussian_kernel(s: int, device, dtype) -> torch.Tensor:
    # Mitsuba gaussian rfilter: stddev 0.5 px, radius 4 * stddev, edge value subtracted.
    sigma = 0.5 * s
    radius = int(math.ceil(2.0 * s))
    x = torch.arange(-radius, radius + 1, device=device, dtype=dtype)
    k = torch.exp(-0.5 * (x / sigma) ** 2) - math.exp(-0.5 * ((2.0 * s) / sigma) ** 2)
    k = k.clamp(min=0)
    return k / k.sum()


def _mark_heads(image, owners, slots, mode):
    import cv2
    for i, slot in enumerate(slots, 1):
        mask = (owners == i).astype(np.uint8)
        x, y, w, h = cv2.boundingRect(mask)
        if min(w, h) < 6:
            continue
        if mode == "edge":
            radius = max(1, min(6, round(min(w, h) * .022)))
            inside = cv2.erode(mask, np.ones((2*radius+1, 2*radius+1), np.uint8))
            image[mask != inside] = (255, 215, 0) if slot == 1 else (255, 45, 45)
        elif mode == "numbering":
            # Keep the digit inside the visible upper head, even during overlap.
            region = mask[y:y+h, x:x+w]
            dist = cv2.distanceTransform(np.pad(region, 1), cv2.DIST_L2, 3)[1:-1, 1:-1]
            row = int(h * .24)
            col = int(np.argmax(dist[row]))
            size = int(min(dist[row, col] * 1.45, min(w,h) * .19, 84))
            if size < 7:
                continue
            font = cv2.FONT_HERSHEY_SIMPLEX
            stroke = max(1, size // 7)
            scale = cv2.getFontScaleFromHeight(font, size, stroke)
            (tw, th), _ = cv2.getTextSize(str(slot), font, scale, stroke)
            pt = (col - tw//2, row + th//2)
            tile = image[y:y+h, x:x+w]
            tmp = tile.copy()
            for color, thickness in [((0,0,0), stroke+max(2,stroke)), ((255,255,255), stroke)]:
                cv2.putText(tmp, str(slot), pt, font, scale, color, thickness, cv2.LINE_AA)
            np.copyto(tile, tmp, where=region[...,None].astype(bool))


class GNMRenderer:
    """Batched GPU renderer for posed GNM meshes in OpenCV camera space."""

    def __init__(self, topology: MeshTopology, opts: RenderOptions, device: torch.device, texture: dict | None = None,
                 vertex_colors: np.ndarray | None = None):
        """texture: optional {"uv": (S, S, 3) uint8 sRGB UDIM-1001 map, "vcol": (V, 3) sRGB floats} from a bake;
        skin triangles sample the map, the rest (eyes, teeth, mouth) use the baked vertex colors."""
        self.opts = opts
        self.device = device
        ids = topology.select_triangle_ids(opts)
        self.tris = torch.as_tensor(topology.triangles[ids], dtype=torch.int64, device=device)
        self.vcol = torch.as_tensor(topology.vertex_colors(opts), dtype=torch.float32, device=device)
        self.tex = None
        # Explicit linear vertex colors (multi-person palettes): a small ambient term replaces the blue screen tint.
        self.ambient = 0.0
        if vertex_colors is not None:
            self.vcol = torch.as_tensor(np.asarray(vertex_colors, np.float32), device=device)
            if opts.color_mode != "gnm_studio":
                self.ambient = 0.085
        if texture is not None:
            if topology.triangle_uvs is None:
                raise RuntimeError("MFM: topology.npz has no UVs; run any GNM node once to refresh it.")
            uv = torch.as_tensor(np.ascontiguousarray(texture["uv"]), device=device).float().div(255.0).pow(2.2)
            self.tex = uv.permute(2, 0, 1)[None]  # (1, 3, S, S) linear
            self.tri_uv = torch.as_tensor(topology.triangle_uvs[ids], dtype=torch.float32, device=device)
            self.tri_skin = torch.as_tensor(topology.triangle_udims[ids] == 1001, device=device)
            self.vcol = torch.as_tensor(np.asarray(texture["vcol"], np.float32), device=device).clamp(0, 1).pow(2.2)
        self.light = torch.as_tensor(_KEY_DIR_CV, dtype=torch.float32, device=device)
        self.budget = 1 << 24 if device.type == "cuda" else 1 << 22

    def _shadow_factor(self, verts: torch.Tensor, P: torch.Tensor, N: torch.Tensor, frame: torch.Tensor) -> torch.Tensor:
        """Fraction of the key light reaching each shaded point (2x2 PCF shadow map)."""
        L = self.light
        up = torch.tensor([0.0, 1.0, 0.0], device=L.device)
        u = torch.cross(up, L, dim=0)
        u = u / u.norm()
        v = torch.cross(L, u, dim=0)
        B = verts.shape[0]
        res = 1024 * max(1, self.opts.supersample // 2)
        used = torch.zeros(verts.shape[1], dtype=torch.bool, device=verts.device)
        used[self.tris.reshape(-1)] = True
        vu = verts[:, used]
        a = verts @ u
        b = verts @ v
        dep = verts @ L
        amin, amax = (vu @ u).amin(1), (vu @ u).amax(1)
        bmin, bmax = (vu @ v).amin(1), (vu @ v).amax(1)
        dmin = (vu @ L).amin(1)
        span = torch.maximum(amax - amin, bmax - bmin).clamp(min=1e-6) * 1.02
        scale = (res - 2) / span  # texels per meter
        xy = torch.stack([(a - amin[:, None]) * scale[:, None] + 1.0, (b - bmin[:, None]) * scale[:, None] + 1.0], -1)
        dpos = dep - dmin[:, None] + 1.0
        # The rasterizer interpolates 1/depth; with depths offset to ~1 the error
        # against linear (orthographic) interpolation is far below the bias.
        sm = _rasterize(xy, dpos, self.tris, res, res, self.budget)
        hit = sm != _INT64_MAX
        smz = (sm >> 32).to(torch.int32).view(torch.float32)
        smz = torch.where(hit, smz, torch.full_like(smz, 1e9)).view(B, res, res)
        # Normal offset against acne.
        texel = 1.0 / scale[frame]
        Pn = P + N * (1.5 * texel)[:, None]
        pa = (Pn @ u - amin[frame]) * scale[frame] + 1.0
        pb = (Pn @ v - bmin[frame]) * scale[frame] + 1.0
        pd = Pn @ L - dmin[frame] + 1.0
        bias = 2.0 * texel
        lit = torch.zeros_like(pd)
        fx, fy = pa - 0.5, pb - 0.5
        ix, iy = torch.floor(fx), torch.floor(fy)
        wx, wy = fx - ix, fy - iy
        for dx, dy, wgt in ((0, 0, (1 - wx) * (1 - wy)), (1, 0, wx * (1 - wy)), (0, 1, (1 - wx) * wy), (1, 1, wx * wy)):
            xx = (ix.long() + dx).clamp(0, res - 1)
            yy = (iy.long() + dy).clamp(0, res - 1)
            occ = smz[frame, yy, xx]
            lit = lit + wgt * (pd <= occ + bias).float()
        return lit

    @torch.no_grad()
    def render(
        self,
        verts_cam: torch.Tensor,
        fx: float,
        width: int,
        height: int,
        background: torch.Tensor | None = None,
        progress=None,
        chunk: int | None = None,
        principal: tuple[float, float] | None = None,
        vertices_per_head: int = 0,
    ) -> tuple[torch.Tensor, torch.Tensor]:
        """Renders (T, V, 3) camera-space vertices to uint8 (mesh_only, overlay).

        background: optional (T, H, W, 3) uint8 frames for the overlay output.
        Returns two (T, H, W, 3) uint8 CPU tensors.
        """
        T = verts_cam.shape[0]
        s = max(1, int(self.opts.supersample))
        Hs, Ws = height * s, width * s
        if chunk is None:
            per_frame = Hs * Ws * 8 * 6
            chunk = max(1, min(32, int((256 << 20) // per_frame)))
        mesh_out = torch.empty((T, height, width, 3), dtype=torch.uint8)
        over_out = torch.empty((T, height, width, 3), dtype=torch.uint8) if background is not None else None
        k = _gaussian_kernel(s, self.device, torch.float32)
        cx_off = (s - 1) // 2
        tint = torch.as_tensor(_TINT, device=self.device)
        light_scale = _KEY_IRRADIANCE / math.pi
        nF = self.tris.shape[0]
        for t0 in range(0, T, chunk):
            v = verts_cam[t0:t0 + chunk].to(self.device, torch.float32)
            B = v.shape[0]
            z = v[..., 2]
            pcx, pcy = principal if principal is not None else (width / 2.0, height / 2.0)
            xy = torch.stack([fx * v[..., 0] / z + pcx, fx * v[..., 1] / z + pcy], -1) * s
            buf = _rasterize(xy, z, self.tris, Hs, Ws, self.budget)
            hit, gid = _decode(buf, nF)
            pix = torch.nonzero(hit).squeeze(1)
            img = torch.zeros((B * Hs * Ws, 4), device=self.device)
            if pix.numel():
                g = gid[pix]
                frame = g // nF
                tri = self.tris[g % nF]  # (N, 3)
                py = (pix // Ws) % Hs
                px = pix % Ws
                q = xy[frame[:, None], tri]  # (N, 3, 2)
                bs = _barycentric(q, px.float() + 0.5, py.float() + 0.5)
                zt = z[frame[:, None], tri]
                bp = bs / zt
                bp = bp / bp.sum(-1, keepdim=True)
                vt = v[frame[:, None], tri]  # (N, 3, 3)
                P = (bp[..., None] * vt).sum(1)
                vn = _vertex_normals(v, self.tris)
                N = (bp[..., None] * vn[frame[:, None], tri]).sum(1)
                N = N / (N.norm(dim=-1, keepdim=True) + 1e-9)
                if self.opts.two_sided:
                    vdir = -P / (P.norm(dim=-1, keepdim=True) + 1e-9)
                    N = torch.where(((N * vdir).sum(-1, keepdim=True) < 0), -N, N)
                if self.opts.color_mode == "normals":
                    view = -P / (P.norm(dim=-1, keepdim=True) + 1e-9)
                    facing = ((N * view).sum(-1, keepdim=True) > 0).float()
                    rgb = (N * torch.tensor([0.5, -0.5, -0.5], device=self.device) + 0.5).clamp(0, 1) ** 2.2 * facing
                elif self.tex is not None:
                    col = (bp[..., None] * self.vcol[tri]).sum(1)
                    fi = g % nF
                    uvp = (bp[..., None] * self.tri_uv[fi]).sum(1)
                    grid = torch.stack([uvp[:, 0] * 2 - 1, (1 - uvp[:, 1]) * 2 - 1], -1).view(1, 1, -1, 2)
                    texel = F.grid_sample(self.tex, grid, mode="bilinear", align_corners=True)[0, :, 0].T
                    col = torch.where(self.tri_skin[fi][:, None], texel, col)
                    view = -P / (P.norm(dim=-1, keepdim=True) + 1e-9)
                    lit = (N @ -self.light).clamp(min=0) * ((N * view).sum(-1) > 0).float()
                    if self.opts.shadows:
                        lit = lit * self._shadow_factor(v, P, N, frame)
                    rgb = col * (0.45 + 0.75 * lit)[:, None]  # soft fill so the baked photo shading reads
                else:
                    col = (bp[..., None] * self.vcol[tri]).sum(1)
                    view = -P / (P.norm(dim=-1, keepdim=True) + 1e-9)
                    cos_l = (N @ -self.light).clamp(min=0)
                    facing = ((N * view).sum(-1) > 0).float()
                    lit = cos_l * facing
                    if self.opts.shadows:
                        lit = lit * self._shadow_factor(v, P, N, frame)
                    if self.opts.color_mode == "gnm_studio" and self.ambient == 0:
                        # soft studio look: wrapped key, camera fill, sky ambient and a faint sheen
                        nl = (N @ -self.light)
                        wrap = ((nl + 0.35) / 1.35).clamp(min=0) * facing
                        if self.opts.shadows:
                            wrap = wrap * (0.35 + 0.65 * self._shadow_factor(v, P, N, frame))
                        nv = (N * view).sum(-1).clamp(min=0)
                        sky = 0.5 + 0.5 * (-N[:, 1])
                        h = -self.light + view
                        h = h / (h.norm(dim=-1, keepdim=True) + 1e-9)
                        spec = ((N * h).sum(-1).clamp(min=0) ** 40) * 0.10 * facing
                        rgb = col * (1.00 * wrap + 0.16 * nv + 0.06 * sky)[:, None] + spec[:, None]
                    else:
                        rgb = col * (light_scale * lit + self.ambient)[:, None]
                img[pix, :3] = rgb
                img[pix, 3] = 1.0
            img = img.view(B, Hs, Ws, 4).permute(0, 3, 1, 2)
            if True:  # Gaussian pixel filter (also anti-aliases at s == 1)
                C = img.shape[1]
                kh = k.view(1, 1, 1, -1).repeat(C, 1, 1, 1)
                kv = k.view(1, 1, -1, 1).repeat(C, 1, 1, 1)
                r = k.numel() // 2
                img = F.conv2d(F.pad(img, (r, r, 0, 0)), kh, groups=C)
                img = F.conv2d(F.pad(img, (0, 0, r, r)), kv, groups=C)
                img = img[:, :, cx_off::s, cx_off::s][:, :, :height, :width]
            img = img.permute(0, 2, 3, 1)
            alpha = img[..., 3:4].clamp(0, 1)
            tint_k = 0.0 if (self.opts.color_mode in ("normals", "gnm_studio") or self.tex is not None or self.ambient > 0) else 0.09
            lin = (img[..., :3] + tint_k * alpha * tint).clamp(0, 1)
            rgb8 = (lin.pow(1.0 / 2.2) * 255.0).clamp(0, 255).to(torch.uint8).float()
            mesh_rgb = rgb8 * alpha
            fill = {"white": 255, "gray": 128}.get(self.opts.mesh_background, 0)
            if fill:
                mesh_rgb = mesh_rgb + fill * (1 - alpha)
            mesh_out[t0:t0 + B] = mesh_rgb.clamp(0, 255).to(torch.uint8).cpu()
            if vertices_per_head and self.opts.identity_marker != "off":
                # Sample the depth buffer's visible triangle at each pixel center.
                def centers(t):
                    return t.view(B, Hs, Ws)[:, cx_off::s, cx_off::s][:, :height, :width]
                owners = (self.tris[centers(gid) % nF, 0] // vertices_per_head + 1) * centers(hit)
                slots = self.opts.marker_slots or tuple(range(1, v.shape[1] // vertices_per_head + 1))
                for j, owner in enumerate(owners.byte().cpu().numpy()):
                    _mark_heads(mesh_out[t0+j].numpy(), owner, slots, self.opts.identity_marker)
            if background is not None:
                bg = background[t0:t0 + B].to(self.device).float()
                over_out[t0:t0 + B] = (bg * (1 - alpha) + rgb8 * alpha).clamp(0, 255).to(torch.uint8).cpu()
            if progress:
                progress(min(T, t0 + B), T)
        return mesh_out, over_out
