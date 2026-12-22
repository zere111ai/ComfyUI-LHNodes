# GNM Studio 512p

Track a single face in a video and render an animated blue 3D head on a black background. The node returns an IMAGE batch matching the input dimensions and frame count. Use the video subject’s face shape or fit the shape of a reference portrait while following the driver’s expressions, gaze and head motion.

## 安装与模型

使用运行 ComfyUI 的 Python 安装此节点的依赖。Windows 便携版在含有 python_embeded 和 ComfyUI 的目录执行：

```powershell
.\python_embeded\python.exe -m pip install --target .\ComfyUI\custom_nodes\ComfyUI-LHNodes\gnm_studio\deps -r .\ComfyUI\custom_nodes\ComfyUI-LHNodes\gnm_studio\requirements.txt
```

普通环境在 ComfyUI 根目录执行 `python -m pip install --target custom_nodes/ComfyUI-LHNodes/gnm_studio/deps -r custom_nodes/ComfyUI-LHNodes/gnm_studio/requirements.txt`。LiteRT 需要当前平台和 Python 版本对应的 wheel。本机测试环境为 Windows、Python 3.13 和 NVIDIA CUDA。节点用独立子进程执行，LiteRT 在 CPU 上跟踪，PyTorch 使用 ComfyUI 选择的设备渲染。

从 Google 的 [GLR v4](https://huggingface.co/google/glr-v4)、[GMR v4](https://huggingface.co/google/gmr-v4) 和 [GNM v4](https://huggingface.co/google/gnm-v4) 获取以下文件。前两项分别选取 `v4_0/tflite/glr_head_small` 和 `v4_0/tflite/gmr_head` 中配套的模型和元数据。节点从本地读取权重。

```text
ComfyUI/models/gnm/
  glr-v4/metadata.json
  glr-v4/model.tflite
  gmr-v4/metadata.json
  gmr-v4/model.tflite
  gnm-v4/gnm_head.npz
```

重启 ComfyUI，在 video/GNM 下搜索 **GNM Studio · Face Motion 512p**。已安装独立版 ComfyUI-GNM-Studio 的用户可在节点管理器中禁用旧副本；两者共用节点 ID `GNMStudio512`，便于打开已有工作流。

## 使用工作流

| 模式 | 示例 | 输入与效果 |
|---|---|---|
| 按视频提取 | [GNM_video.json](../example_workflows/GNM_video.json) | 选择单人驱动视频，使用原人物脸型。 |
| 匹配参考图 | [GNM_reference.json](../example_workflows/GNM_reference.json) | 再选择一张无遮挡的目标人物近照，接到 reference_image。整段共用目标脸型和固定比例，并按双眼中心对齐。单张照片估计的侧脸为近似值。 |

导入示例后选择自己的视频和参考图。建议先把驱动视频的短边缩至 512 像素，导出时沿用输入帧率。两个模式默认开启 `stabilize_head`，按连续跟踪区间平滑头颈旋转、位移并固定脸型。眼球旋转和表情参数沿用驱动视频。节点一次处理一张脸，参考图批次取第一张。短跟踪缺口用相邻有效帧补齐，较长缺口输出黑帧。

## GNM · 双轮廓遮罩合成（LHGNMHeadCut）

这个节点为 H3 人物替换制作引导画面。它合并原人物与目标头模的轮廓，向发际线和脸部边缘扩展遮罩，结合相邻帧平滑边缘，再用灰色遮住原片头部并叠上目标蓝色头模。遮罩外保留原场景，可减少脸型不同时露出旧脸的问题。

| 输入 | 接线 |
|---|---|
| `frames` | 原视频的 IMAGE 帧序列，来自 Get Video Components。 |
| `source_mesh` | GNM Studio「按视频提取」输出的黑底头模，用于定位原人物。 |
| `target_mesh` | 使用原人物脸型时接同一套头模；匹配目标脸型时接 GNM Studio「匹配参考图」的头模输出。 |

三路输入应逐帧对齐，尺寸和帧数相同。人物参考照片接到 GNM Studio 的 `reference_image`。合成节点使用 OpenCV，可用运行 ComfyUI 的 Python 安装节点包根目录的 [requirements.txt](../requirements.txt)。

**人物替换**使用合成后的 `headcut_guide`，**动作迁移**使用黑底 `mesh_only`。两种引导都是 IMAGE 帧序列，可接 MiniMaxH3AddGuide 的 image，或接 Create Video 按原片帧率保存。H3 生成人物所用的照片接 MiniMaxH3ReferenceToVideo。[H3 Face Motion 使用说明](https://huggingface.co/Alissonerdx/Minimax-H3-ComfyUI/blob/main/docs/face-motion.md)

## 来源与许可

LHNodes 集成负责节点接口、视频处理、参考脸型对齐和源头防抖。随附预测及头模代码节选自 [Google GNM](https://github.com/google/GNM/tree/b8c06e83e537fc54154d9115c84761638fea72ea)。本地推理路径使用 LiteRT 和 PyTorch。渲染代码来自 [ComfyUI-MFM](https://github.com/alisson-anjos/ComfyUI-MFM/blob/56c0f1cf10391b6d25de03afb9220235114470d3/mfm_render.py)。上述第三方源码依 Apache-2.0 分发，保留原版权声明和[许可证](runtime/LICENSE)。模型适用各自发布页列出的条款。
