from comfy_api.latest import io


class LHMAGI2LiteCa(io.ComfyNode):
    PRESETS = {
        name: dict(start=0.15, end=0.85, candidates="3,5,7", anchors="", limit=3, gap=1,
                   strength=0.5, correct=True, ridge=0.1, ema=0.5, error_limit=threshold)
        for name, threshold in (("极速 3/5/7", 0.0), ("保护 3/5/7", 0.5))
    }

    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="LHMAGI2LiteCa", display_name="LH · MAGI-2 LiteCa 预测", category="LH/MAGI-2",
            description="连接后接管采样器的预测开关。按实际采样步数运行，步号从 1 开始。基于音视频速度外推，不使用 K3 特征缓存。",
            inputs=[
                io.Combo.Input("mode", display_name="预测模式", options=[*cls.PRESETS, "关闭", "固定", "自适应"],
                               default="自适应", extra_dict={"lh_presets": cls.PRESETS},
                               tooltip="极速和保护按 10 步设计。固定、自适应可手动修改参数。关闭时全部实算。"),
                io.Float.Input("start", display_name="开始比例", default=0.15, min=0, max=1, step=0.01,
                               tooltip="开头保留的完整计算比例，至少完整计算两步。"),
                io.Float.Input("end", display_name="结束比例", default=0.85, min=0, max=1, step=0.01,
                               tooltip="超过该比例后完整计算，最后一步始终完整。"),
                io.String.Input("candidates", display_name="候选预测步", default="",
                                tooltip="例如 3,5,7。留空按区间和间隔自动安排。"),
                io.String.Input("anchors", display_name="强制完整步", default="", tooltip="例如 4,7。优先于候选预测步。"),
                io.Int.Input("limit", display_name="最多预测步数", default=2, min=0, max=50),
                io.Int.Input("gap", display_name="相隔完整步数", default=2, min=1, max=100,
                             tooltip="两次预测之间至少完整计算几步。8 步预测 3、5、7 时设为 1。"),
                io.Float.Input("strength", display_name="外推强度", default=0.5, min=0, max=2, step=0.01),
                io.Float.Input("video_limit", display_name="自适应 · 视频阈值", default=0.30, min=0, max=5, step=0.01),
                io.Float.Input("audio_limit", display_name="自适应 · 音频阈值", default=0.45, min=0, max=5, step=0.01),
                io.Boolean.Input("correct", display_name="TTC 式速度校正", default=True,
                                 tooltip="每次完整计算后分别拟合视频和音频的外推系数。"),
                io.Float.Input("ridge", display_name="校正 · 正则强度", default=0.1, min=0, max=10, step=0.01),
                io.Float.Input("ema", display_name="校正 · 新值权重", default=0.5, min=0, max=1, step=0.01),
                io.Float.Input("error_limit", display_name="校正 · 误差保护", default=0.5, min=0, max=5, step=0.01,
                               tooltip="完整步回测时任一相对误差超限，下一步强制完整计算。0 关闭保护。"),
            ],
            outputs=[io.Custom("LH_MAGI2_LITECA").Output(display_name="LiteCa")],
        )

    @classmethod
    def execute(cls, candidates, anchors, **settings):
        def indices(text):
            steps = frozenset(int(s) for s in text.replace("，", ",").replace(",", " ").split())
            if any(i < 1 for i in steps):
                raise ValueError("LiteCa 步号从 1 开始。")
            return steps

        if settings["mode"] == "关闭":
            return io.NodeOutput({"mode": "关闭"})
        preset = cls.PRESETS.get(settings["mode"])
        if preset:
            settings.update(preset, mode="固定")
            candidates = settings.pop("candidates")
            anchors = settings.pop("anchors")
        if settings["start"] > settings["end"]:
            raise ValueError("LiteCa 开始比例不能大于结束比例。")
        return io.NodeOutput(dict(settings, candidates=indices(candidates), anchors=indices(anchors)))
