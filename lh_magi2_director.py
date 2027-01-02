import json
import re
from importlib import import_module

import nodes
from comfy_api.latest import io


def _backend():
    # Use the exact ReferenceBundle class loaded by the installed encoder.
    package = nodes.NODE_CLASS_MAPPINGS["WFMAGI2EncodeReferences"].__module__.rsplit(".", 1)[0]
    return import_module(".backend.materials", package), import_module(".backend.references", package)


def _compile(project):
    data = json.loads(project)
    prompt = data.get("prompt", "")
    seconds = data.get("seconds", 10)
    assets = data.get("assets", [])
    if "segments" in data:
        ticks = 0
        for segment in data["segments"]:
            end = ticks + round(float(segment["seconds"]) * 10)
            if segment["text"].strip():
                prompt += f"\n\n{ticks/10:g}–{end/10:g} seconds:\n{segment['text'].strip()}"
            ticks = end
        seconds = ticks / 10
        images = [a for a in assets if a["type"] == "image"]
        if len(images) == 1:
            images[0]["role"] = data.get("mode", "reference")
    if not 0.1 <= seconds <= 30:
        raise ValueError("MAGI-2 单次生成时长应为 0.1–30 秒。")

    names = [a["name"] for a in assets]
    if len(set(names)) != len(names) or any(not re.fullmatch(r"[\w.-]+", n) for n in names):
        raise ValueError("请检查素材别名，别名不可重复。")
    pattern = re.compile(r"(?<![\w.@])@(" + "|".join(map(re.escape, sorted(names, key=len, reverse=True))) + r")(?![\w-])", re.ASCII)
    mentioned = set(pattern.findall(prompt)) if names else set()
    inputs, aliases = [], {}
    slot = 1
    first = False
    for kind, key in (("image", "images"), ("video", "video"), ("audio", "audio")):
        for asset in assets:
            if asset["type"] != kind:
                continue
            name = asset["name"]
            role = asset.get("role", "reference")
            if role == "library" and name not in mentioned:
                continue
            item = {key: [asset["sourcePath"]]}
            if role in ("first", "board"):
                if first or kind != "image":
                    raise ValueError("只能指定一张图片作为首帧或四宫格。")
                first = True
                aliases[name] = "the opening frame"
                if role == "board":
                    item["storyboard_2x2"] = True
                    aliases[name] += " and " + ", ".join(f"ref_{i}" for i in range(slot, slot + 3))
                    slot += 3
            else:
                if kind == "image":
                    item["single_reference"] = True
                if kind == "video":
                    item["sound"] = asset.get("sound", True)
                aliases[name] = f"ref_{slot}"
                slot += 1
            inputs.append(json.dumps(item, ensure_ascii=False))
    if mentioned:
        prompt = pattern.sub(lambda m: aliases[m[1]], prompt)
    return inputs, prompt.strip(), float(seconds)


def _paths(project):
    inputs, _, _ = _compile(project)
    media, refs = _backend()
    paths = []
    images = videos = audios = 0
    for item in inputs:
        pics, clips, tracks, _ = media.files_in_input(item)
        paths.extend(pics + clips + tracks)
        record = json.loads(item)
        images += 3 if record.get("storyboard_2x2") else int(record.get("single_reference", False))
        videos += len(clips)
        audios += len(tracks)
    if images > refs.MAX_REFERENCE_IMAGES or videos > refs.MAX_REFERENCE_VIDEOS or audios > refs.MAX_REFERENCE_AUDIOS:
        raise ValueError("参考图最多 50 张，视频与独立音频各最多 10 段。")
    return paths


class LHMAGI2Director(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="LHMAGI2Director", display_name="LH · MAGI-2 导演台", category="LH/MAGI-2",
            inputs=[io.Custom("LH_MAGI2_PROJECT").Input("project", extra_dict={"default": "{}"})],
            outputs=[io.Custom("WFMAGI2_MATERIALS").Output(display_name="素材"),
                     io.String.Output(display_name="提示词"), io.Float.Output(display_name="总时长（秒）")],
        )

    @classmethod
    def validate_inputs(cls, project):
        if "WFMAGI2EncodeReferences" not in nodes.NODE_CLASS_MAPPINGS:
            return "请先安装并启用 WF-MAGI2。"
        try:
            _paths(project)
        except (KeyError, ValueError, TypeError, OSError) as exc:
            return f"请检查 MAGI-2 导演台数据：{exc}"
        return True

    @classmethod
    def fingerprint_inputs(cls, project):
        return tuple((st.st_size, st.st_mtime_ns) for path in _paths(project) for st in (path.stat(),))

    @classmethod
    def execute(cls, project):
        inputs, prompt, seconds = _compile(project)
        media, refs = _backend()
        first, groups = None, []
        for item in inputs:
            material = media.read_materials(item)
            if material.first is not None:
                first = material.first
            if material.references:
                groups.extend(material.references.groups)
        refs.check_limits(groups)
        bundle = refs.ReferenceBundle(tuple(groups)) if groups else None
        return io.NodeOutput(media.Materials(first, bundle), prompt, seconds)
