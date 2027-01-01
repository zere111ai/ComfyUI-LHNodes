from pathlib import Path

import torch
from safetensors.torch import load_file

from comfy_api.latest import ComfyExtension, io


Text = io.Custom("WFMAGI2_TEXT")


class MAGI2MotionSlider(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        slider = dict(default=0.0, min=-3.0, max=3.0, step=0.1, display_mode=io.NumberDisplay.slider)
        return io.Schema(
            node_id="MAGI2MotionSlider",
            display_name="MAGI-2 Motion Slider 动态调节",
            category="WF-MAGI2 加速节点/生成",
            description="实验版 v0.1。接在提示词编码和采样器之间。正值增强，负值减弱，全部为零时原样输出。三个方向可能相互影响。",
            inputs=[
                Text.Input("text"),
                io.Float.Input("speed", display_name="运动速度", **slider),
                io.Float.Input("amplitude", display_name="动作幅度", **slider),
                io.Float.Input("camera", display_name="镜头运动", **slider),
            ],
            outputs=[Text.Output(display_name="text")],
        )

    @classmethod
    def execute(cls, text, speed, amplitude, camera):
        if speed == amplitude == camera == 0:
            return io.NodeOutput(text)

        directions = load_file(str(Path(__file__).with_name("motion_v01.safetensors")))
        delta = speed * directions["speed"] + amplitude * directions["amplitude"] + camera * directions["camera"]
        features = text.float()
        scale = torch.linalg.vector_norm(features, dim=-1, keepdim=True).median()
        return io.NodeOutput((features + scale * delta.to(text.device)).to(text.dtype))


class MotionExtension(ComfyExtension):
    async def get_node_list(self):
        return [MAGI2MotionSlider]


async def comfy_entrypoint():
    return MotionExtension()
