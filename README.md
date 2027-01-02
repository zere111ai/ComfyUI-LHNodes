# ComfyUI-LHNodes

[简体中文](README_CN.md) · [Example workflows](example_workflows/) · [H3 Director guide](MINIMAX_H3_DIRECTOR.md) · [Changelog](CHANGELOG.md)

## MAGI-2 Director · 6-step sampling

[6-step workflow](example_workflows/LH-MAGI2-Director-v2.1-Ludicrous-6step-SAGE-SOL.json) · [10-step workflow](example_workflows/LH-MAGI2-Director-v2.1.json) · [Setup and upgrade](MAGI2/README.md) · [Watch the 8-second comparison in English · 37 MB](https://raw.githubusercontent.com/zere111ai/ComfyUI-LHNodes/main/MAGI2/media/ink-slash-en.mp4)

On an RTX 5090, sampling this 720p action shot took **42.4% less time** with Ludicrous LoRA and LiteCa, down from 1,136.3 to 654.6 seconds. The top-right run uses SAGE and SOL with six Euler steps. LiteCa predicts step 4. All four runs share the same image, prompt and seed.

[![Ink Slash comparison. Top row shows the baseline and Ludicrous with LiteCa. Bottom row shows LiteCa alone and with Hourglass.](MAGI2/media/ink-slash-en.jpg)](https://raw.githubusercontent.com/zere111ai/ComfyUI-LHNodes/main/MAGI2/media/ink-slash-en.mp4)

> The unofficial MAGI-2 modification is for non-commercial use. Copyright © 2026 SANDAI PTE. LIMITED. All rights reserved. The [full MAGI agreement](MAGI2/LICENSE) and [NOTICE](MAGI2/NOTICE) apply to MAGI materials, including Annex 1, prior written commercial authorization, redistribution conditions in Section IV and model training restrictions in Section V.2.

Plan shots, reuse characters and render video in ComfyUI. LHNodes brings together **MiniMax H3 Director**, **WAN animation and long-video queues**, **GNM face guides**, and image and video editing tools. The project started as ComfyUI-WanAni-SQR.

**New · [Global asset library and shot queue](CHANGELOG.md)** — Save a character once with its image, alias and description. In another workflow, type `@` in a Shot field and choose the character. Queue only the shots you want to test.

## Choose a starting point

| I want to… | Search for this node | What it does |
| --- | --- | --- |
| Direct a reference video | MiniMax H3 Director Timeline v3 | Combine images, video and audio with shot timing, camera direction, dialogue and sound. Preview the compiled prompt before sampling. |
| Animate or replace a performer | WAN ANI DIRECTOR / WAN ANI 2 DIRECTOR | Set frame ranges, references and prompts for individual segments. |
| Finish a long render | WanAni SQR | Preview a segment plan, resume an interrupted queue, stitch clips and align source audio. Includes WanAnimate and SCAIL2 transition nodes. |
| Plan continuation shots | LH WAN SVI Director Timeline / LH WAN CW Director Timeline | Plan prompt changes and pass timing to continuation or context-window workflows. |
| Drive a face from video | [GNM Studio · Face Motion 512p](gnm_studio/README.md) | Generate a stabilized 3D head guide with optional portrait matching. Use the GNM dual-contour tool for head masks. |
| Prepare references | LH Image Editor / LH Video Cutter | Composite layers, refine cutouts, inspect waveforms and export selected ranges. |

## Install or update

Run these commands from the **ComfyUI** directory using the Python environment that starts ComfyUI:

```shell
git clone https://github.com/zere111ai/ComfyUI-LHNodes.git custom_nodes/ComfyUI-LHNodes
python -m pip install -r custom_nodes/ComfyUI-LHNodes/requirements.txt
```

For Windows Portable, replace `python` with `..\python_embeded\python.exe`. For an existing Git installation, use `git -C custom_nodes/ComfyUI-LHNodes pull --ff-only` instead of cloning again. Restart ComfyUI and hard-refresh the browser.

- Use a ComfyUI build with native MiniMax H3 support for H3 workflows. Models are not included. [GNM has separate setup instructions](gnm_studio/README.md).
- Put FFmpeg on PATH for video cutting and merging. Queue workflows may also require VideoHelperSuite (`VHS_VideoCombine`).
- Keep only one copy of LHNodes enabled. Disable the old standalone `SQR-WAN-Transition` plugin to avoid duplicate nodes.

## Try H3 Director

1. Open the [compiler demo](example_workflows/minimax_h3_director_compiler_demo.json) to inspect prompts, or add **MiniMax H3 Director Timeline v3** to an H3 graph. For direct sampling, connect CLIP, video VAE and audio VAE; use the Director’s `positive` and `latent` outputs.
2. Upload a portrait and a setting. Name them `aki` and `station`. In the Shot description, try: **At @station, @aki folds the ticket, looks up and takes one step back.**
3. Preview `compiled_prompt` and check `reference_report`. In reference generation, only references named in active prompt fields are passed to H3. Placing a block on the timeline alone does not activate it.
4. Choose **Save to library** in asset details to reuse a reference. Choose **Save version** to keep the current project’s shots, settings, media and prompt history together.

**Three ways to render:** Run submits one job. **Queue separately** creates one job per checked shot. **Segment all** groups whole shots around 15 seconds, allowing up to 18 seconds to finish a shot. Split longer shots first. H3 batches produce independent clips without automatic stitching; use the WAN queue for its own resume and merge workflow.

[Library storage, backups and reference rules](MINIMAX_H3_DIRECTOR.md#global-asset-library) · [All examples](example_workflows/)

## Credits

FX-FeiHou, XueZi and wuwukaka · [MIT license](LICENSE). Bundled third-party components retain their [own terms](gnm_studio/runtime/LICENSE).
