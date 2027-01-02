# LH MAGI-2 · 导演台 v2.1

[下载导演台 v2.1](../example_workflows/LH-MAGI2-Director-v2.1.json) · [旧版 v1.0](../example_workflows/LH-MAGI2-v1.0.json) · [WF-MAGI2 v4.1.0](https://github.com/Work-Fisher/WF-MAGI2/releases/tag/v4.1.0) · [模型部署指南](https://github.com/Work-Fisher/WF-MAGI2/blob/v4.1.0/docs/install.md)

> 基于 MAGI-2 的非官方修改，免费供非商业使用。Copyright © 2026 SANDAI PTE. LIMITED. All rights reserved.
> 本目录中的 MAGI 相关材料适用 [MAGI Model Community License Agreement v1.0](LICENSE) 和 [NOTICE](NOTICE)。请遵守附录 1、第三节商业授权要求、第四节分发要求和第五节第 2 款模型训练限制。商业使用须事先取得单独书面授权。请勿用相关材料或输出训练或改进其他模型，例外以协议原文为准。

## Ludicrous Preview · 6 步工作流

[下载 6 步工作流](../example_workflows/LH-MAGI2-Director-v2.1-Ludicrous-6step-SAGE-SOL.json) · [下载 RadixArk LoRA](https://huggingface.co/RadixArk/MAGI-2-Ludicrous-Preview) · [英文对比视频，8 秒，四条音轨](https://raw.githubusercontent.com/zere111ai/ComfyUI-LHNodes/main/MAGI2/media/ink-slash-en.mp4)

[![点击观看 720p 墨刃四版本对比](media/ink-slash-en.jpg)](https://raw.githubusercontent.com/zere111ai/ComfyUI-LHNodes/main/MAGI2/media/ink-slash-en.mp4)

1. 按下方安装说明更新 WF-MAGI2。在 ComfyUI 的 `models/loras/mg2` 目录放入 `magi2_ludicrous_preview_lora_bf16.safetensors`，保留原文件名。权重另行下载，遵守发布者的非商业使用许可。
2. 重启 ComfyUI，刷新浏览器并打开 6 步示例。在 DMD2 / Ludicrous LoRA 节点选择文件，强度 1.0。节点保留原 ID。加载器按 36 层、288 组投影验证本版权重，兼容旧 DMD2 工作流。
3. 模型加载 → LoRA → SAGE → SOL → 手动 Euler 6 步。保持跨片缓存关闭。视频和音频 shift 为 7 和 3。独立 LiteCa 节点固定预测第 4 步，最多 1 次，TTC 校正开启，误差保护 0。关闭 LiteCa 即可对照 6 步实算。3/5/7 预设用于 10 步。
4. SAGE 负责第 1、6 步。SOL 负责其余实算步。预测步不执行注意力。仅在节点模式下对 Ludicrous 开放此组合，旧 DMD2 和跨片缓存继续使用原生注意力。少于 12,288 个 token 或设备不支持时请检查实际回退日志。

### 720p 墨刃测试

RTX 5090、INT4 ConvRot、1280 × 720、25 fps、8 秒、种子 42。四版均用 SAGE 和 SOL。表中为单次采样各步计时之和，不含编码、解码和保存。公开工作流使用可替换的文生视频示例，不含测试参考图。

| 画面 | 配置 | 采样时间 | 相对基准节省 |
| --- | --- | ---: | ---: |
| 左上 | Euler 10 步实算 | 1136.3 s | — |
| 右上 | Ludicrous 6 步，预测第 4 步 | 654.6 s | 42.4% |
| 左下 | Euler 10 步，预测第 3、5、7 步 | 825.9 s | 27.3% |
| 右下 | 同左下，另在第 2、4 步使用分层 Hourglass 和 x₀ 运动保护 | 796.8 s | 29.9% |

42.4% 是整套配置相对 10 步基准的收益。手势、墨流形状和细节会变化，长片和其他硬件需另测。小尺寸对照中，512 × 288、12.5 fps、8 秒、同一 LoRA 的原生 6 步用时 254.3 秒，启用 SAGE 和 SOL 后为 240.3 秒，叠加 LiteCa 后为 203.6 秒。

## 导演台与独立预测节点

左侧加载模型、设置采样并选择「LH · MAGI-2 LiteCa 预测」，中间编辑整条视频，右侧解码保存。示例使用 960 × 544、25 fps、10 秒、Euler 10 步、种子 42，关闭 Hourglass。示例不带私人素材，可直接文生视频。

- 拖动时间线设定单次生成总时长（0.1–30 秒）。分镜描述写在同一个提示词框。参考轨道显示整片参与的素材，不控制出场时间。
- 从右侧导入图片、视频或音频，或打开 H3 共用的全局素材库。仅入库的素材不会发送。双击插入 `@别名`、点「加入参考」或设置首帧。项目 JSON 记录本机素材路径，不打包原文件。
- 可搭配一张首帧和多张参考图。四宫格的左上为首帧，其余三格为参考。参考图最多 50 张，视频和独立音频各最多 10 段，每段 2–30 秒，每类合计不超过 60 秒。实际可用数量受内存和显存限制。

保持采样器「手动」10 步。连接独立节点后，预测由它接管，断开则恢复采样器的原预测控件。SAGE 和 SOL 显示总步数计划，采样结束可看实际预测步及按层统计的注意力调用。

| 独立节点模式 | 10 步时的行为 |
| --- | --- |
| 极速 3/5/7（示例默认） | 预测第 3、5、7 步，7 次完整计算。保留 TTC 式校正，关闭误差保护。 |
| 保护 3/5/7 | 同一组候选步。完整步回测时任一模态相对误差超过 0.50，下一步强制完整计算。 |
| 关闭 | 全部实算，适合同种子对照。 |
| 固定 / 自适应 | 解锁参数。固定按区间、候选步和间隔调度，自适应另需音视频变化均低于各自阈值。 |

步号从 1 开始。预测步保留采样更新，使用前两次完整计算的速度外推。TTC 式校正用后续完整步分别拟合音视频系数，未使用 H3 K3 内部低秩特征缓存。

### 同种子对照

RTX 5090、INT4、Euler 10 步、25 fps、10 秒，按日志逐步求和，不含编码、解码和保存。两组保护版都在第 5 步恢复完整计算。

| 场景 | 基准 | 保护 | 极速 | 极速节省 |
| --- | ---: | ---: | ---: | ---: |
| 慢动作，544 × 960 | 778.1 s | 635.9 s | 558.1 s | 28.27% |
| 对白，960 × 544 | 827.9 s | 671.7 s | 601.4 s | 27.36% |

快速运动可能发虚，对白口型、眨眼和声音可能变化。建议先对照检查，必要时改用保护或关闭。速度受硬件、素材和读盘影响。

## 安装

先安装或更新 ComfyUI-LHNodes。仅更新 LHNodes 不会自动修改 WF-MAGI2。**全新安装使用完整补丁。已有 v2.1 的用户直接看下方增量升级，v1.0 用户先升级到 v2.1。**

### 全新安装

已有 WF-MAGI2 v4.1.0 及模型的用户只需安装增量补丁和动态调节节点。补丁以 Work-Fisher 的 d9bd40f 为基线。先备份本机修改，关闭 ComfyUI。在 ComfyUI 根目录运行以下 PowerShell 命令，检查通过才应用。需要 Git。

~~~powershell
$patch = "custom_nodes/ComfyUI-LHNodes/MAGI2/wf-magi2-v4.1.0.patch"
git apply --directory=custom_nodes/WF-MAGI2 --check $patch
if ($LASTEXITCODE -eq 0) {
    git apply --directory=custom_nodes/WF-MAGI2 $patch
    if ($LASTEXITCODE -eq 0 -and !(Test-Path custom_nodes/magi2_motion_slider)) {
        Copy-Item custom_nodes/ComfyUI-LHNodes/MAGI2/magi2_motion_slider custom_nodes/magi2_motion_slider -Recurse
    }
}
~~~

已有动态调节节点时保留一份即可。若检查失败，请确认版本和文件夹名，已安装的补丁无需重复应用。恢复原版可在同一目录运行 `git apply -R --directory=custom_nodes/WF-MAGI2 custom_nodes/ComfyUI-LHNodes/MAGI2/wf-magi2-v4.1.0.patch`。本包不包含 MAGI-2 基础模型，不自动下载。

### 从 LH v1.0 升级

已安装上版 LH 完整补丁时，在 ComfyUI 根目录执行以下命令。若仍在使用手动模式无法解锁的最早版本，先检查并应用同目录的 `manual-preset-fix.patch`。已应用手动模式修复的用户跳过该修复。

~~~powershell
$patch = "custom_nodes/ComfyUI-LHNodes/MAGI2/upgrade-v1-to-v2.1.patch"
git apply --directory=custom_nodes/WF-MAGI2 --check $patch
if ($LASTEXITCODE -eq 0) {
    git apply --directory=custom_nodes/WF-MAGI2 $patch
}
~~~

### 已有 LH v2.1，添加 Ludicrous 支持

仅适用于已应用旧 v2.1 补丁的 WF-MAGI2。全新安装已包含本次修改，跳过此步骤。

~~~powershell
$patch = "custom_nodes/ComfyUI-LHNodes/MAGI2/upgrade-v2.1-ludicrous.patch"
git apply --directory=custom_nodes/WF-MAGI2 --check $patch
if ($LASTEXITCODE -eq 0) {
    git apply --directory=custom_nodes/WF-MAGI2 $patch
}
~~~

### 可选实验 · x₀ 运动保护

6 步工作流不需要此补丁。若要复现视频右下角的算法，在完成上述安装后单独应用此补丁。它会将分层 Hourglass 的运动评分替换为上一次实算的干净样本估计帧差。按 10 步工作流设置，启用 token_hourglass 和 tiered_hourglass，hourglass_end 设为 5，LiteCa 选择极速 3/5/7。撤销实验时先对这个补丁执行反向应用。

~~~powershell
$patch = "custom_nodes/ComfyUI-LHNodes/MAGI2/optional-x0-hourglass.patch"
git apply --directory=custom_nodes/WF-MAGI2 --check $patch
if ($LASTEXITCODE -eq 0) {
    git apply --directory=custom_nodes/WF-MAGI2 $patch
}
~~~

安装后需要重启 ComfyUI，按 Ctrl+F5 刷新，再导入所选工作流。若采样器没有「LiteCa 独立预测」接口，请检查补丁是否应用到了当前运行的 WF-MAGI2 目录。

## 旧版 v1.0 与断开独立节点时的采样器预设

| 生成预设 | 步数 | LiteCa 类跨步预测 | 建议场景 |
| --- | ---: | --- | --- |
| 极速模式 | 8 | 固定替代第 4、7 步，实际前向 6 次 | 低至中动态人像、口播 |
| 均衡模式（工作流默认） | 8 | 普通，视频 < 0.30 且音频 < 0.45，最多 1 次 | 日常动作、初次试片 |
| 质量模式 | 10 | 保守，视频 < 0.24 且音频 < 0.35，最多 2 次 | 快速动作、复杂运镜、转场 |

三档均使用 Euler，关闭 Hourglass。手动模式保留旧工作流设置，可独立调整采样和加速选项。需要基准时选手动，关闭三个预测开关和 Hourglass。选择固定预测时不会检查阈值。

## 旧版测速和画质

LiteCa 的跨步预测思路已成功迁移到 MAGI-2。此实现分别缓存音视频速度，用前两次输出做阻尼外推，保留当前采样更新。自动模式保留最初三步和最后两步，两次预测间至少完整计算两步。两种变化量均低于阈值才触发。

**条件合适时以节省 20%–30% 采样时间为目标。** 以下为 RTX 5090、INT4、25 fps、Euler 同素材成对测试，按日志逐步求和，不含编码、解码和保存。已测两组约省 19%–20%，尚未验证 30%。8 步固定预测两次减少 25% 的模型前向次数，实际用时受首尾步、读盘和硬件影响。

| 测试 | 原版采样 | 开启预测 | 节省 |
| --- | ---: | ---: | ---: |
| 576 × 1024，15 秒，10 步，固定第 4、7 步 | 1539.2 s | 1237.7 s | 19.6% |
| 1280 × 720，10 秒，10 步，自动第 5、8 步（原版阈值 0.24 / 0.24） | 1817.6 s | 1466.3 s | 19.3% |

合适的中低动态样片中，主观观感基本无损。快速转身、手部和对白建议同种子对照检查，不能保证每个镜头都无损。以上为预测机制的测试，三档新组合未逐一重新渲染。

**Hourglass 仍需优化。** 544 × 720 的分级合并测试中，第 2–5 步中间 16 层的视频 Token 减少 53.73%，这四步从 232.2 秒降至 209.2 秒，整单仅从 624 秒降至 603 秒。细发和刺绣可能变软。较轻的人像保护方案也没有稳定提速，因此默认关闭。

## 修改范围

补丁修改 WF-MAGI2 的 nodes.py、backend/auto_accel.py、backend/dmd2.py、backend/sampler.py、backend/stream.py、backend/clip_attention.py、backend/materials.py、web/materials.js、web/controls.js 和 web/wf_magi2.js，新增 backend/hourglass.py 和 backend/liteca.py。另附独立的 magi2_motion_slider 节点及运动方向文件。手动模式保留实验性 UniPC2，依赖支持自定义 flow sigmas 的 diffusers，三档预设均不需要它。
