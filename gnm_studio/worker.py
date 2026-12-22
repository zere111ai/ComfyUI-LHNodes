import os
import sys
from pathlib import Path

import numpy as np
import torch
from PIL import Image
from scipy.ndimage import gaussian_filter1d
from scipy.spatial.transform import Rotation

sys.path.insert(0, str(Path(__file__).parent / "deps"))
sys.path.insert(0, str(Path(__file__).parent / "runtime"))
from gnm.prediction.predictors import gmr, landmarks
from gnm.prediction.predictors.backends import tflite
from gnm.prediction.predictors.core import camera
from gnm.prediction.predictors.detectors import sliding_window_detector
from gnm.prediction.predictors.trackers import landmark_tracker
from gnm.shape import gnm_pytorch
from mfm_render import GNMRenderer, MeshTopology, RenderOptions


def stabilize_head(indices, identity, rotations, translation):
    # GNM v4 orders the joints as neck, head, left eye, right eye.
    for run in np.split(np.arange(len(indices)), np.flatnonzero(np.diff(indices) > 1) + 1):
        if len(run) < 3:
            continue
        span = slice(run[0], run[-1] + 1)
        identity[span] = np.median(identity[span], axis=0)
        translation[span] = gaussian_filter1d(translation[span], 1.2, axis=0, mode="nearest")
        for joint in (0, 1):
            q = Rotation.from_rotvec(rotations[span, joint]).as_quat()
            # Adjacent quaternions must be on the same hemisphere before averaging.
            flip = (q[1:] * q[:-1]).sum(axis=1) < 0
            q[1:] *= np.cumprod(np.where(flip, -1, 1))[:, None]
            q = gaussian_filter1d(q, 1.2, axis=0, mode="nearest")
            rotations[span, joint] = Rotation.from_quat(q).as_rotvec()


def reference_identity(path, glr, detector, model):
    image = Image.fromarray(np.load(path))
    image.thumbnail((1024, 1024), Image.Resampling.LANCZOS)
    frame = np.asarray(image)
    tracker = landmark_tracker.LandmarkTracker(model=glr, detector=detector, refinement_steps=1,
                                               percentile_change_threshold=300.0, verbose=False)
    tubes = tracker.track_in_video(frame[None])
    if not tubes or tubes[0].boxes[0] is None:
        raise ValueError("No face detected in reference_image. Use a clear single-person portrait.")
    roi = model.roi_from_box(tubes[0].boxes[0])
    intrinsics = camera.PinholeIntrinsics.from_image_sizes([image.size])
    return model.predict_from_rois([frame], [roi], camera_to_image=intrinsics.crop([roi])).identity


def extract(root, work, device, stabilize):
    frames = np.load(work / "frames.npy", mmap_mode="r")
    count, height, width, _ = frames.shape
    options = tflite.TFLiteOptions(num_threads=min(os.cpu_count() or 1, 8))
    glr = landmarks.LandmarkModel.from_custom_dir(root / "glr-v4", backend_options=options)
    detector = sliding_window_detector.SlidingWindowDetector(model=glr, overlap=0.5)
    tracker = landmark_tracker.LandmarkTracker(model=glr, detector=detector, refinement_steps=1,
                                               percentile_change_threshold=300.0, verbose=False)
    tubes = tracker.track_in_video(frames)
    tracked = [(i, box) for i, box in enumerate(tubes[0].boxes) if box is not None] if tubes else []
    if not tracked:
        raise ValueError("GNM could not track a face in this clip.")
    print(f"Tracked {len(tracked)}/{count} frames", flush=True)
    model = gmr.GMRModel.from_custom_dir(root / "gmr-v4", signature="inference_with_camera_to_image", backend_options=options)
    batches = []
    for start in range(0, len(tracked), 8):
        indices, boxes = zip(*tracked[start:start + 8])
        rois = [model.roi_from_box(box) for box in boxes]
        intrinsics = camera.PinholeIntrinsics.from_image_sizes([(width, height)] * len(rois))
        pred = model.predict_from_rois([frames[i] for i in indices], rois, camera_to_image=intrinsics.crop(rois))
        batches.append((pred.identity, pred.expression, pred.rotations, pred.translation))
        (work / "progress").write_text(str((indices[-1] + 1) * 3 // 4))
    indices = [i for i, _ in tracked]
    params = [np.concatenate(parts) for parts in zip(*batches)]
    if stabilize:
        stabilize_head(indices, params[0], params[2], params[3])

    head = gnm_pytorch.GNM.from_custom_file(root / "gnm-v4" / "gnm_head.npz")
    topology = MeshTopology(head.triangles.numpy(), head.template_vertex_positions.numpy(),
                            {name: group.numpy() > 0 for name, group in zip(head.vertex_group_names, head.vertex_groups)})
    renderer = GNMRenderer(topology, RenderOptions(color_mode="gnm_studio"), device)
    head.to(device)
    reference = work / "reference.npy"
    match = reference.exists()
    if match:
        target = torch.as_tensor(reference_identity(reference, glr, detector, model), device=device)
        eyes = torch.as_tensor(topology.groups["eyes"], device=device)
        skin = torch.as_tensor(topology.groups["skin_exterior"], device=device)
        # Set one scale for the clip using neutral geometry, independent of expression.
        source = torch.as_tensor(np.median(params[0], axis=0, keepdims=True), device=device)
        neutral = head(torch.cat((source, target)), *(torch.zeros((2, *a.shape[1:]), device=device) for a in params[1:]))
        sizes = neutral[:, skin].std(dim=1).norm(dim=1)
        scale = sizes[0] / sizes[1]
    output = np.lib.format.open_memmap(work / "mesh.npy", mode="w+", dtype=np.uint8, shape=frames.shape)
    for start in range(0, len(indices), 8):
        batch = indices[start:start + 8]
        inputs = [torch.as_tensor(a[start:start + 8], device=device) for a in params]
        vertices = head(*inputs)
        if match:
            anchor = vertices[:, eyes].mean(dim=1, keepdim=True)
            matched = head(target.expand_as(inputs[0]), *inputs[1:])
            vertices = (matched - matched[:, eyes].mean(dim=1, keepdim=True)) * scale + anchor
        mesh, _ = renderer.render(vertices, float(intrinsics.camera_to_image[0, 0, 0]), width, height)
        output[batch] = mesh.numpy()
        (work / "progress").write_text(str((3 * count + batch[-1] + 1) // 4))

    # Only bridge brief tracking losses. Keep longer absences black.
    for (left, _), (right, _) in zip(tracked, tracked[1:]):
        if 1 < right - left <= 4:
            for i in range(left + 1, right):
                output[i] = output[left if i - left <= right - i else right]


if __name__ == "__main__":
    extract(Path(sys.argv[1]), Path(sys.argv[2]), torch.device(sys.argv[3]), sys.argv[4] == "1")
