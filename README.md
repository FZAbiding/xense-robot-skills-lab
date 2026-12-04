# Xense Robot Skills Lab

在独立工程中学习 Unitree RobotSkills，把可复用的观测、动作、控制器和验收方法带到 Xense 的自研机器人平台。

[机器人技能演示](https://fzabiding.github.io/xense-robot-skills-lab/demo/index.html) · [Astra 视觉闭环实验](https://fzabiding.github.io/xense-robot-skills-lab/demo/closed-loop/index.html) · [中文学习文档](LEARNING.zh.md) · [试次归档](https://github.com/FZAbiding/xense-robot-skills-lab/releases/tag/evidence-v1-v3)

## 浏览与构建

GitHub Pages 展示原仓库录像、仿真闭环、逐步动作、评分与双视频。网页可直接分享。构建只读取已录制材料。需要 Python 3.12、Git 和 GitHub CLI，以下命令均从实验仓库根目录运行。

```bash
python3.12 -m venv .venv
. .venv/bin/activate
pip install -r web/requirements.txt
python scripts/deps.py
mkdir -p .cache
gh release download evidence-v1-v3 --pattern recordings.tar.gz --dir .cache
python web/build.py
python web/check.py
python -m http.server 8765 --directory dist --bind 127.0.0.1
```

打开 http://127.0.0.1:8765/demo/index.html 。构建器验证归档和各试次文件的 SHA‑256。公开上游录像来自 manifests/dependencies.json 中固定的检出。main 的推送触发 Pages 构建。

## 运行实验

在同一 Python 环境安装仿真依赖，并准备系统 FFmpeg、中文字体与 EGL。下列烟测只需要 G1-D 网格和绘画工位。在线任务还需要本机可用的 Codex CLI、指定模型访问权限，以及对应物体和场景资产。资产清单与获取方式见 [v2 计划](experiments/v2/plan.zh.md) 和 [资产下载脚本](demo/v2/assets.py)。

```bash
pip install -r requirements-sim.txt
python scripts/deps.py --robot
python scripts/lab.py smoke
python scripts/lab.py run v1.2 runs/my-xense-01 --seed 42 --max-decisions 18 --max-seconds 600
```

全部 14 个简化工位可用 `python scripts/scene_assets.py` 获取约 128 MB 固定版本的机器人和场景文件，再运行 `python scripts/lab.py smoke --all` 核对每项首帧观测。

UNITREE_SKILLS_ROOT 可指向同一提交的干净检出；UNITREE_ASSETS_ROOT 可指向已有的 unitree-official 资产目录。原仓库技能检查还需 Cyclone DDS 0.10.2 的本地库（构建步骤见原始学习笔记）、requirements-upstream.txt 中的 Python 依赖和 `python scripts/deps.py --checks` 下载的机械臂描述。可用 `python scripts/lab.py check-skills` 在临时副本运行，结果写入 artifacts/upstream-check。

## 目录与证据

| 位置 | 用途 |
| --- | --- |
| src/skills_lab/ | 实验决策循环、场景与平台适配、仿真控制器、评分、视频计时 |
| experiments/ | 版本清单、参考图、计划、冻结源码和环境验证证据 |
| demo/ | 历史基线、原录像索引素材和已有的离线技能检查记录 |
| web/ | 共用导航、站点构建器和链接验收 |
| manifests/ | 上游版本、原始试次文件哈希、公开归档哈希 |
| runs/、artifacts/、dist/ | 原始运行、外部资产与本机构建输出 |
| docs/ | 原始学习笔记、环境方案及迁移恢复说明 |

原始试次完整保存。公开归档保留输入、观测、动作、评分、已知用量及两种视频，剔除请求记录中的会话 ID 与客户端诊断。原始证据与公开副本使用各自的校验清单。[迁移与恢复](docs/migration.zh.md)
