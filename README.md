# Multimodal_HRC

在天花板装配中，MiniCPM-o 5.5 能否看懂人正在做什么、判断何时询问，并根据人的反馈调整 UR10e 仿真动作？

**当前状态**　已准备 V0 视频问答脚本、记录模板和两份毕设参考文档。尚未接入仿真，没有实测结果。

## 开发环境

使用 uv 管理 Python 3.12 和项目依赖。在仓库根目录运行以下命令，无需手动激活虚拟环境。

```powershell
uv sync --locked
uv run v0/minicpm_api.py --help
```

本地抽帧需要系统能找到 `ffmpeg` 和 `ffprobe`。准备好视频后运行 `uv run v0/minicpm_api.py --video "视频路径"` 生成离线预览，默认取前 8 秒。

联网时优先使用环境变量 `MODELBEST_API_KEY`。也可在根目录创建 `.env`，按 [模板](.env.example) 填写密钥。已有 `.env` 时保留原文件。

两个脚本都连接 `api.modelbest.ai`。用 `uv run check_api.py` 查询当前密钥可用的模型。用 `uv run v0/minicpm_api.py --check` 发送一秒静音验证 MiniCPM-o 5.5 实时连接，可能消耗额度。

用 `uv add 包名` 添加运行依赖，用 `uv add --dev 包名` 添加开发工具。将 `pyproject.toml`、`uv.lock` 和 `.python-version` 一起提交，`.venv/` 和 `.env` 仅保留在本地。

## V0 · 第一个样本

1. 按 [毕设数据命名规则](reference/folder_structure.md) 匹配同一机位、参与者和轮次的视频与 ELAN 标注。检查两者的时间起点，尤其是裁剪过的视频。
2. 复制 [单次实验模板](v0/trial.md) 到本地 `v0/runs/`。选定判断时刻，只把截至该时刻的无声画面和提示词交给未经微调的模型。
3. 保存原始回答，再查看 ELAN 对应时刻的标注，分别记录动作、步骤和证据。无法确定时保留不确定性。视频、标注及实验原始记录留在本地。

## 后续计划

- **V1**　用视频回放和现场麦克风测试对话、打断和主动询问。先在终端核对工具调用，再由 Python Task Manager 经 UDP 连接 Grasshopper 和 Rhino 中的 UR10e 仿真。只在明确同意后执行，拒绝、延后和无回应分别记录，均不自动启动。
- **V2**　无论 V0 结果如何都进行领域微调。按参与者划分数据，对比原生模型、微调模型与 LSTM_HRC，并复测语音交互。若比较进度，沿用原分段映射。
- **V3**　研究询问时机和用户改口后的调整，评估误打扰、响应时间与用户自主性。

## 毕设参考资料

| 原仓库中的文件 | 用途 |
| --- | --- |
| [LSTM_HRC/folder_structure.md](reference/folder_structure.md) | 用文件名配对视频与 ELAN 导出文件。文中的仓库目录属于旧项目。 |
| [hrc_communication/docs/task_workflow.md](reference/task_workflow.md) | 查阅人类步骤、机器人任务和问答顺序。原版 later 会在 5 秒后自动执行，本项目延后需重新确认。 |

两份文档均为原样副本。旧版调试命令会使用原执行接口，请勿用于本项目。V1 再从同级仓库 `hrc_communication/2_decision_making/` 选取状态机和任务逻辑，只对接仿真。
