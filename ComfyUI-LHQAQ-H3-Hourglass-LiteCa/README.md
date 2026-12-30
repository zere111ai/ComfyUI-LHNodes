# LHQAQ H3 Hourglass / LiteCa Bridge — v0.2 experimental

此包针对 **LHQAQ-H3 Director LiteCa DeRope V5.2 Hourglass EXP - Real.json**，不是 LiteCa 或 Hourglass 官方插件。
原工作流 #258 的 WAS LiteCa 版本为 `511ca8dc2724b7faf4abea230f5999841fdca179`。
Hourglass 对照版本：1.2.1 / `a94542eee3a100af80f7464b906404650aec1a33`。

## 安装（你的 Windows Portable ComfyUI）

**不要将桥接包解压进 ComfyUI-H3-Hourglass，覆盖 __init__.py 会让原生节点消失。** 两个插件必须在 custom_nodes 下并列。

1. 关闭 ComfyUI。若还没有 Hourglass，在 PowerShell 执行：

    ```powershell
    cd C:\ComfyUI_windows_portable\ComfyUI\custom_nodes
    git clone https://github.com/alisson-anjos/ComfyUI-H3-Hourglass.git
    cd ComfyUI-H3-Hourglass
    git checkout a94542eee3a100af80f7464b906404650aec1a33
    ```

    如果已经安装，先核对版本，不必重复 clone 或覆盖原本自定义修改。
2. 从 ComfyUI-LHNodes 仓库根目录复制整个 `ComfyUI-LHQAQ-H3-Hourglass-LiteCa` 文件夹放到 `ComfyUI/custom_nodes/`。无额外 pip 依赖；使用 ComfyUI 本身的 PyTorch。
3. LiteCa 使用原流程的 WASasquatch/liteca-comfyui，不是官方 LiteCa 的 FLUX 节点。保持已安装的 V4 版本，不要盲目更新。
4. 重启 ComfyUI 并刷新网页。搜索 LHQAQ H3 Hourglass，将桥接节点接在 SigmaShift 之后、LiteCaFeatureCache 之前。下文编号来自本地 V5.2 示例，仓库不含该私人工作流。
5. 如果出现缺失自定义节点，检查文件夹是否多嵌套了一层，并核对控制台导入日志。

## 改造

一采模型路径：#127 Base → #220（原 LoRA，不打开 Turbo）→ #174 SigmaShift → #292 Hourglass Bridge → #258 WAS LiteCa → #175 Preview → #229 Guider → #228 Sampler。#156 的 13 步、#123 的 res_multistep、#174 的 video=12/audio=3 保留。
二采模型、Turbo、TimeSmear/ExactRecover、Director、Bunny、原种子和自动分窗逻辑都保留；不使用 Grow。

#292 直接调用上游 Hourglass 的实现，运行 6 个前置、24 个中间块中的 token 压缩、20 个收尾原生块。
在 LiteCa 的 full/capture step，桥接读取当前 Hourglass 的真实 4/2/1 分组索引，把 Attention/MLP 输出按原位置分批投回 native grid。数据采集完成后恢复 LiteCa 原 collector，保持其 token count/correction 检查。原始 text/audio/reference prefix 不受重排影响；LiteCa 的 residual 仍从进出完整原生序列计算。Skip step 仍由 LiteCa 管理，无额外模型计算。

限制：门控的真实有效性、TTC 校正效果、误差与速度必须实测。在压缩层中每个组的更新是共享的，原本的差异由 Hourglass 保留到 split。为了让模块输出与 residual 对得上，v0.2 锁定 native_every=0、detail_gain=1、keep_norm=false、dynamic=false、early_exit=false、light_blocks=0、preserve_audio=0。当前不允许先前的 DiT block replacement（例如 BSA），也不支持原始输入中带视频 denoise mask；不合格分辨率/视频 mask 自动对该 forward 使用 native。既往缓存或未知版本不保证兼容；遇到 capture/shape/模块输出校验报错，先关闭 #292，勿禁用 LiteCa 的内部完整性检查。

## 默认参数

- first_blocks 6 / last_blocks 20；face_percent 10 / adaptive_percent 20；hierarchical on。
- temporal_protection 0.2 / temporal_consistency 0.3。
- 第 1 步和最后 2 步不压缩；如果没有可读 schedule，为避免错误地压缩保护步骤，桥接会回退 native 并提示。
- capture_chunk_rows=4096：分批展开，控制一次性临时张量；仍可能有较大的 RAM / VRAM 占用。
- #258 原 K3、TTC、balanced、system memory capture/cache 保留，end_percent 从 1 改为 0.85。
  对 13 步的计划通常要求末尾 2 步全运行；实际调度可能被 sampler/noise 自动调整。
- #115 multiple 从 32 改为 64；对比时原生与各加速方案使用相同实际分辨率。
- V5.2 的 #272 和 #280 使用本机 LH4 允许的 H3_V4/latents 与 H3_V4/Stable。#270 使用独立 take 和 variant。#271 和视频输出仍在 V5 目录。

## A/B 对比（先只测第一采）

关闭左侧「二采精修」。使用同一 prompt、参考图、分辨率、实际一采 seed、采样器及 13 步。区别各组 take/variant，检查 #284 确保没有旧 Latent 命中（包括不同开关组合）。
注意 #270 新版本生成会更换种子；固定 **实际传给 #230 的 noise_seed**，而非只看 #270 的 base_seed；必要时仅在测试副本暂时断开 #230 的 seed 输入并固定同值，测完恢复。对比同一场景至少运行三次，记中位采样耗时和峰值显存/RAM。

| 模式 | #292 enabled | #258 LiteCa |
|---|---|---|
| Native | false | Bypass |
| LiteCa | false | enabled |
| Hourglass | true | Bypass |
| 联合 | true | enabled |

V5 #258 默认 end_percent=0.85。若要和原 V4 LiteCa 完全相同的缓存调度对比，先统一两份 workflow 的 end_percent；不要将分辨率或调度差异误算成加速比。

检查控制台日志：`H3 Hourglass bridge: eligible forwards=..., native guarded forwards=..., LiteCa remapped blocks=...`；LiteCa 面板记录 full/cached pattern、耗时和 off 原因。联合模式如果 remapped blocks=0，不能证明联合缓存已生效。细查脸、手、复杂动作/运动连贯性、口型与音频、背景纹理。
第一轮 2–5 秒短片优先，确认运行并至少验证一次带多参考的视频，再尝试 V4 原始 15 秒。短片数据不能外推到 15 秒。V4 原版文件未更改。

## 实现与验证

- 只在既有 ComfyUI 模型 patcher 的局部 block closure 和 LiteCa 当前 capture holder 的生命周期中适配，无全局 monkeypatch。
- 保留原 LiteCa 捕获完整性验证，异常时恢复原 capture；不隐藏错误。
- 启动每个采样 run 时清理 Hourglass 历史；结束也清理。
- RTX 5090、PyTorch 2.14.1、SageAttention 实测 320×576 一采。联合模式每次 8 步完整计算、5 步缓存，120 次块重映射。13 项 PyTorch CPU 测试通过。v0.2 更新安装诊断，支持 H3 长序列 MLP 分段输出。仅分段时临时分配一个紧凑特征缓冲区，收齐后按原生顺序回传。缺段和超长仍报错。
- 用户本机可在 ComfyUI Python 环境里运行：`python tests/test_bridge.py`（从节点目录执行，优先真实 CPU PyTorch）。

上游项目：
- https://github.com/alisson-anjos/ComfyUI-H3-Hourglass
- https://github.com/WASasquatch/liteca-comfyui

桥接源代码为独立实现，实验用途；按 GPL-3.0-or-later 提供，尊重上游各自的许可证。

## 1 MP 一采对照

RTX 5090，SageAttention，H3 Hybrid INT8，768×1344，362 帧，24 fps。四组使用同一张参考图、提示词、种子和 LoRA，res_multistep，simple，15 步，无 Turbo 和二采。每组仅运行一次，原生组最先执行，后续组可复用相同条件。总耗时包含解码和导出。

| 模式 | 采样 | 总耗时 | 缓存步数 |
|---|---:|---:|---:|
| 原生 | 10:34 | 11:39 | 0 |
| Hourglass | 07:17 | 08:23 | 0 |
| LiteCa | 08:38 | 09:31 | 6 |
| Hourglass + LiteCa | 06:57 | 07:59 | 6 |

本次联合运行记录到 144 次块重映射，采样时间比原生减少约 34%。在另一次 320×576、13 步的短片测试中，联合模式反而慢于原生。请按实际分辨率和片长复测。
