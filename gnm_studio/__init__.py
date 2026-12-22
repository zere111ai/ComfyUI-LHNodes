import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
import torch

import comfy.model_management as mm
import comfy.utils
import folder_paths
from comfy_api.latest import ComfyExtension, io

VIDEO = "1 · 按视频提取"
REFERENCE = "2 · 匹配参考图"


class GNMStudio(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="GNMStudio512",
            display_name="GNM Studio · Face Motion 512p",
            category="video/GNM",
            description="Track one face and render a black-background gnm_studio guide. Preserves input size and frame count. Use a 512 px short side for H3.",
            inputs=[
                io.Image.Input("images"),
                io.Boolean.Input("stabilize_head", default=True, optional=True, tooltip="两种模式均可稳定头颈旋转和位移。"),
                io.Combo.Input("face_mode", options=[VIDEO, REFERENCE], default=VIDEO, optional=True),
                io.Image.Input("reference_image", optional=True, tooltip="模式 2 使用第一张图估计脸型。建议使用无遮挡的单人近照。"),
            ],
            outputs=[io.Image.Output(display_name="mesh_only")],
        )

    @classmethod
    def execute(cls, images, stabilize_head=True, face_mode=VIDEO, reference_image=None):
        root = Path(folder_paths.models_dir) / "gnm"
        worker = Path(__file__).with_name("worker.py")
        progress = comfy.utils.ProgressBar(len(images))
        with tempfile.TemporaryDirectory(dir=folder_paths.get_temp_directory()) as directory:
            work = Path(directory)
            if face_mode == REFERENCE:
                if reference_image is None or not len(reference_image):
                    raise ValueError("匹配参考图模式需要连接 reference_image。")
                ref = reference_image[0, ..., :3].mul(255).round_().clamp_(0, 255).byte().cpu().numpy()
                np.save(work / "reference.npy", ref)
            frames = np.lib.format.open_memmap(work / "frames.npy", mode="w+", dtype=np.uint8, shape=(*images.shape[:3], 3))
            for i in range(0, len(images), 16):
                frames[i:i + 16] = images[i:i + 16, ..., :3].mul(255).round_().clamp_(0, 255).byte().cpu().numpy()
            del frames
            cmd = [sys.executable, str(worker), str(root), directory, str(mm.get_torch_device()), str(int(stabilize_head))]
            with (work / "worker.log").open("w+", encoding="utf-8", errors="replace") as log, subprocess.Popen(
                cmd, stdout=log, stderr=subprocess.STDOUT, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
            ) as process:
                try:
                    current = 0
                    while process.poll() is None:
                        mm.throw_exception_if_processing_interrupted()
                        if (work / "progress").exists():
                            completed = int((work / "progress").read_text() or 0)
                            if completed > current:
                                progress.update_absolute(completed)
                                current = completed
                        time.sleep(0.5)
                finally:
                    if process.poll() is None:
                        process.kill()
                if process.returncode:
                    log.seek(0)
                    raise RuntimeError("GNM extraction failed\n" + log.read()[-1800:])
            mesh = torch.from_numpy(np.load(work / "mesh.npy")).float().div_(255)
            progress.update_absolute(len(images))
            return io.NodeOutput(mesh)


class GNMExtension(ComfyExtension):
    async def get_node_list(self):
        return [GNMStudio]


async def comfy_entrypoint():
    return GNMExtension()
