# LH MAGI-2 · 三档视频工作流 v1.0

[下载工作流](../example_workflows/LH-MAGI2-v1.0.json) · [WF-MAGI2 v4.1.0](https://github.com/Work-Fisher/WF-MAGI2/releases/tag/v4.1.0) · [模型部署指南](https://github.com/Work-Fisher/WF-MAGI2/blob/v4.1.0/docs/install.md)

> 基于 MAGI-2 的非官方修改，免费供非商业使用。Copyright © 2026 SANDAI PTE. LIMITED. All rights reserved.
> 本目录中的 MAGI 相关材料适用 [MAGI Model Community License Agreement v1.0](LICENSE) 和 [NOTICE](NOTICE)。请遵守附录 1、第三节商业授权要求、第四节分发要求和第五节第 2 款模型训练限制。商业使用须事先取得单独书面授权。请勿用相关材料或输出训练或改进其他模型，例外以协议原文为准。

## 安装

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

重启 ComfyUI，强制刷新网页，拖入工作流。从「视频采样」底部选择「生成预设」。示例默认 544 × 720、10 秒、25 fps、种子 42。可直接文生视频。单图默认锁定首帧，点「改作参考」可自由构图。四宫格模式取左上为首帧，另三格作参考。动态调节的速度、幅度、镜头运动初始均为零。

### 已安装首版的用户

若切到「手动」后步数、预测或 Hourglass 仍无法编辑，更新 LHNodes 后，在 ComfyUI 根目录执行一次以下命令，再按 Ctrl+F5 强制刷新。此修复只更新 web/wf_magi2.js，保留现有工作流。新版完整补丁已包含修复，新装无需执行。

~~~powershell
git apply --directory=custom_nodes/WF-MAGI2 custom_nodes/ComfyUI-LHNodes/MAGI2/manual-preset-fix.patch
~~~

## 如何选

| 生成预设 | 步数 | LiteCa 类跨步预测 | 建议场景 |
| --- | ---: | --- | --- |
| 极速模式 | 8 | 固定替代第 4、7 步，实际前向 6 次 | 低至中动态人像、口播 |
| 均衡模式（工作流默认） | 8 | 普通，视频 < 0.30 且音频 < 0.45，最多 1 次 | 日常动作、初次试片 |
| 质量模式 | 10 | 保守，视频 < 0.24 且音频 < 0.35，最多 2 次 | 快速动作、复杂运镜、转场 |

三档均使用 Euler，关闭 Hourglass。手动模式保留旧工作流设置，可独立调整采样和加速选项。需要基准时选手动，关闭三个预测开关和 Hourglass。选择固定预测时不会检查阈值。

## 测速和画质

LiteCa 的跨步预测思路已成功迁移到 MAGI-2。此实现分别缓存音视频速度，用前两次输出做阻尼外推，保留当前采样更新。自动模式保留最初三步和最后两步，两次预测间至少完整计算两步。两种变化量均低于阈值才触发。

**条件合适时以节省 20%–30% 采样时间为目标。** 以下为 RTX 5090、INT4、25 fps、Euler 同素材成对测试，按日志逐步求和，不含编码、解码和保存。已测两组约省 19%–20%，尚未验证 30%。8 步固定预测两次减少 25% 的模型前向次数，实际用时受首尾步、读盘和硬件影响。

| 测试 | 原版采样 | 开启预测 | 节省 |
| --- | ---: | ---: | ---: |
| 576 × 1024，15 秒，10 步，固定第 4、7 步 | 1539.2 s | 1237.7 s | 19.6% |
| 1280 × 720，10 秒，10 步，自动第 5、8 步（原版阈值 0.24 / 0.24） | 1817.6 s | 1466.3 s | 19.3% |

合适的中低动态样片中，主观观感基本无损。快速转身、手部和对白建议同种子对照检查，不能保证每个镜头都无损。以上为预测机制的测试，三档新组合未逐一重新渲染。

**Hourglass 仍需优化。** 544 × 720 的分级合并测试中，第 2–5 步中间 16 层的视频 Token 减少 53.73%，这四步从 232.2 秒降至 209.2 秒，整单仅从 624 秒降至 603 秒。细发和刺绣可能变软。较轻的人像保护方案也没有稳定提速，因此默认关闭。

## 修改范围

补丁修改 WF-MAGI2 的 nodes.py、backend/sampler.py、backend/stream.py、backend/clip_attention.py、backend/materials.py、web/materials.js 和 web/wf_magi2.js，新增 backend/hourglass.py。另附独立的 magi2_motion_slider 节点及运动方向文件。手动模式保留实验性 UniPC2，依赖支持自定义 flow sigmas 的 diffusers，三档预设均不需要它。
