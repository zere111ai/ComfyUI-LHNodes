import cv2
import numpy as np

from comfy_api.latest import io
import torch


def mesh_silhouette(mesh: np.ndarray, threshold: int = 6) -> np.ndarray:
    """(T, H, W, 3) uint8 mesh_only frames (black background) -> (T, H, W) bool, holes filled
    (pupils, mouth interior and shadows can be near black)."""
    raw = (mesh.max(axis=-1) > threshold).astype(np.uint8)
    out = np.zeros(raw.shape, bool)
    for t in range(len(raw)):
        cs, _ = cv2.findContours(raw[t], cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if cs:
            m = np.zeros_like(raw[t])
            cv2.drawContours(m, cs, -1, 1, -1)
            out[t] = m > 0
    return out


def head_masks(sil: np.ndarray, margin: float = 0.06, hair: float = 0.35, below: float = 0.03) -> np.ndarray:
    """Grow each silhouette into a head mask. Sizes are fractions of the silhouette height.

    margin: dilation around the mesh (face contour, beard, ears).
    hair: how far an ellipse grows the mask up and sideways to cover the hair.
    below: how far under the mesh's lowest point the mask may reach (keeps the neck/body).
    """
    T, H, W = sil.shape
    out = np.zeros((T, H, W), np.float32)
    for t in range(T):
        n, lab, stats, _ = cv2.connectedComponentsWithStats(sil[t].astype(np.uint8), connectivity=8)
        for c in range(1, n):  # one head per connected silhouette (multi-person guides)
            if stats[c, cv2.CC_STAT_AREA] >= 20:
                out[t] = np.maximum(out[t], _one_head_mask(lab == c, margin, hair, below))
    return out


def _one_head_mask(s: np.ndarray, margin: float, hair: float, below: float) -> np.ndarray:
    H, W = s.shape
    ys, xs = np.nonzero(s)
    y0, y1, x0, x1 = ys.min(), ys.max(), xs.min(), xs.max()
    h, w = max(1, y1 - y0), max(1, x1 - x0)
    m = s.astype(np.uint8)
    r = max(1, int(round(margin * h)))
    m = cv2.dilate(m, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1)))
    if hair > 0:
        cx, cy = (x0 + x1) / 2.0, y0 + 0.5 * h - 0.5 * hair * h
        ax, ay = 0.5 * w * (1 + hair), 0.5 * h * (1 + hair)
        cv2.ellipse(m, (int(cx), int(cy)), (int(ax), int(ay)), 0, 0, 360, 1, -1)
    cut = min(H, int(y1 + below * h) + 1)
    m[cut:] = np.minimum(m[cut:], cv2.dilate(s.astype(np.uint8), np.ones((3, 3), np.uint8))[cut:])
    return m.astype(np.float32)


def smooth_time(masks: np.ndarray, radius: int) -> np.ndarray:
    """Box-average masks over +-radius frames, then re-threshold (stops flicker)."""
    if radius <= 0 or len(masks) < 2:
        return masks
    c = np.cumsum(np.concatenate([np.zeros_like(masks[:1]), masks]), axis=0)
    T = len(masks)
    out = np.empty_like(masks)
    for t in range(T):
        a, b = max(0, t - radius), min(T, t + radius + 1)
        out[t] = (c[b] - c[a]) / (b - a)
    return (out > 0.35).astype(np.float32)



class GNMHeadCut(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(node_id="LHGNMHeadCut", display_name="GNM · 双轮廓遮罩合成", category="video/GNM",
                         inputs=[io.Image.Input("frames"), io.Image.Input("source_mesh"), io.Image.Input("target_mesh")],
                         outputs=[io.Image.Output(display_name="headcut_guide")])

    @classmethod
    def execute(cls, frames, source_mesh, target_mesh):
        if frames.shape[:3] != source_mesh.shape[:3] or frames.shape[:3] != target_mesh.shape[:3]:
            raise ValueError("原视频和两套头模需要相同的尺寸和帧数。")
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (31, 31))
        result = torch.empty((*frames.shape[:3], 3), dtype=torch.float32)
        for start in range(0, len(frames), 12):
            end = min(start + 12, len(frames))
            left, right = max(0, start - 2), min(len(frames), end + 2)
            def silhouette(batch):
                rgb = batch[left:right, ..., :3].mul(255).round().byte().cpu().numpy()
                return mesh_silhouette(rgb)
            target = silhouette(target_mesh)
            masks = head_masks(target | silhouette(source_mesh), .105, .45, .15)
            masks = np.maximum(masks, smooth_time(masks, 2))
            for i in range(start, end):
                mask = cv2.morphologyEx(masks[i-left], cv2.MORPH_CLOSE, kernel)
                soft = torch.from_numpy(cv2.GaussianBlur(mask, (9, 9), 0))[..., None]
                alpha = target[i-left].astype(np.float32)
                alpha *= np.clip(2 * cv2.GaussianBlur(alpha, (5, 5), 0) - 1, 0, 1)
                background = frames[i, ..., :3].cpu().lerp(torch.full_like(soft, 128 / 255), soft)
                result[i] = background.lerp(target_mesh[i, ..., :3].cpu(), torch.from_numpy(alpha)[..., None])
        return io.NodeOutput(result)
