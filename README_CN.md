# ComfyUI-LHNodes

[English](README.md) · [示例工作流](example_workflows/) · [H3 导演台指南](MINIMAX_H3_DIRECTOR.md) · [更新日志](CHANGELOG_CN.md)

## MAGI-2 导演台 · 6 步加速

[6 步工作流](example_workflows/LH-MAGI2-Director-v2.1-Ludicrous-6step-SAGE-SOL.json) · [10 步工作流](example_workflows/LH-MAGI2-Director-v2.1.json) · [安装与升级](MAGI2/README.md) · [观看英文四宫格视频 · 8 秒，37 MB](https://raw.githubusercontent.com/zere111ai/ComfyUI-LHNodes/main/MAGI2/media/ink-slash-en.mp4)

同一段 720p 墨刃镜头，RTX 5090 上的采样时间从 1136.3 秒降至 654.6 秒，**节省 42.4%**。右上角使用 Ludicrous LoRA、SAGE 和 SOL，Euler 6 步中由 LiteCa 预测第 4 步。四版使用相同的参考图、提示词和种子。

[![墨刃四版对比，左上为基准，右上为 6 步加速，左下为 LiteCa，右下为 LiteCa 加 Hourglass](MAGI2/media/ink-slash-en.jpg)](https://raw.githubusercontent.com/zere111ai/ComfyUI-LHNodes/main/MAGI2/media/ink-slash-en.mp4)

> MAGI-2 非官方修改版仅供非商业用途。Copyright © 2026 SANDAI PTE. LIMITED. All rights reserved. 使用及分发须遵守 [MAGI 完整协议](MAGI2/LICENSE) 和 [NOTICE](MAGI2/NOTICE)，包括附录 1、商业使用须事先书面授权、第四节分发条件及第五节第 2 款模型训练限制。

在 ComfyUI 里管理角色、编排分镜、分段生成视频。LHNodes 从早期的 ComfyUI-WanAni-SQR 扩展而来，包含 **MiniMax H3 导演台、WAN 动画与长视频队列、GNM 面部动作引导**，以及图像和视频编辑工具。

**本次更新 · [全局素材库与逐镜排队](CHANGELOG_CN.md)**：把角色图、@别名和外观描述一起保存。在另一个工作流的镜头提示词里输入 `@` 就能选用同一角色。只想重做几个镜头时，勾选它们单独排队即可。

## 按任务选择节点

| 想做什么 | 在 ComfyUI 中搜索 | 主要功能 |
| --- | --- | --- |
| 用参考素材导演短片 | MiniMax H3 Director Timeline v3 | 在时间轴编排图片、视频、音频与镜头，设置运镜、对白、旁白和音效，采样前预览提示词。 |
| 人物动作迁移与替换 | WAN ANI DIRECTOR / WAN ANI 2 DIRECTOR | 按帧划分片段，为每段指定参考图和提示词。 |
| 分段生成长视频 | WanAni SQR | 预览分段、断点续跑、合并成片、对齐原声。内置 WanAnimate 和 SCAIL2 过渡节点。 |
| 视频续写与提示词接力 | LH WAN SVI Director Timeline / LH WAN CW Director Timeline | 规划提示词的时间范围，配合续写或上下文窗口工作流。 |
| 提取面部动作 | [GNM Studio · Face Motion 512p](gnm_studio/README.md) | 从视频提取防抖 3D 头模，可匹配参考人像脸型；搭配 GNM 双轮廓工具处理头部遮罩。 |
| 准备参考素材 | LH Image Editor / LH Video Cutter | 多图层合成、抠图、调色、波形时间线、按片段导出。 |

## 安装与更新

在 **ComfyUI 根目录**打开终端，使用启动 ComfyUI 的 Python 环境执行：

```shell
git clone https://github.com/zere111ai/ComfyUI-LHNodes.git custom_nodes/ComfyUI-LHNodes
python -m pip install -r custom_nodes/ComfyUI-LHNodes/requirements.txt
```

Windows 便携版请将第二行的 `python` 换成 `..\python_embeded\python.exe`。已经通过 Git 安装的用户，在原目录更新即可：`git -C custom_nodes/ComfyUI-LHNodes pull --ff-only`。更新后重启 ComfyUI，再按 Ctrl+F5 刷新页面。

- H3 工作流需要原生支持 MiniMax H3 的 ComfyUI 版本。仓库不包含模型权重。[GNM 依赖与模型单独安装](gnm_studio/README.md)。
- 视频裁切与合并需要 FFmpeg，并加入 PATH。部分队列工作流还依赖 VideoHelperSuite 的 `VHS_VideoCombine`。
- 同一环境只启用一份 LHNodes。旧版独立插件 `SQR-WAN-Transition` 请停用，避免重复注册节点。

## 第一次使用 H3 导演台

1. 打开[提示词编译示例](example_workflows/minimax_h3_director_compiler_demo.json)检查提示词，或在 H3 工作流中添加 **MiniMax H3 Director Timeline v3**。直接采样时接入 CLIP、视频 VAE 和音频 VAE，使用导演台输出的 `positive` 和 `latent`。
2. 上传一张角色图和一张场景图，分别命名为 `aki` 和 `station`。在镜头提示词中写：**在 @station，@aki 折好车票，抬起头，向后退了一步。**
3. 预览 `compiled_prompt`，检查 `reference_report`。参考生成模式只把生效提示词中通过 @ 引用的素材送给模型。仅拖进时间轴，不会让素材参与生成。
4. 在素材详情点「保存到素材库」，以后换工作流也能调用。要一起保存当前项目的镜头、设定、素材和提示词记录，请点「保存版本」。

**三种运行方式**：普通 Run 提交一次；「逐镜排队」为每个勾选镜头单独生成片段；「全片分段」以 15 秒为目标，允许延至 18 秒以保留完整镜头。超过 18 秒的单镜头请先拆分。H3 分段结果独立输出，不自动拼接；WAN 队列的续跑和合并是另一套功能。

[素材库存储与备份](CHANGELOG_CN.md) · [全部示例](example_workflows/)

## 作者与许可

FX-FeiHou、XueZi、wuwukaka · [MIT 许可证](LICENSE)。随附第三方组件适用[各自的许可条款](gnm_studio/runtime/LICENSE)。

