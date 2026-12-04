# Unitree RobotSkills 初学者指南

从仓库根目录开始。打开 [演示网页](demo/index.html)，选择一台机器人和一个任务。每项都有原仓库录像。有本地代码的项目会显示实际验证结果、日志和技能文档。录像中的动作经过剪辑或加速。

双击 `demo/index.html` 就能浏览。也可以从仓库根目录启动本地服务器，然后访问 [http://127.0.0.1:8765/demo/](http://127.0.0.1:8765/demo/)。

```bash
python3 -m http.server 8765 --bind 127.0.0.1
```

下一阶段从 G1-D 五子棋自主落一子开始，随后验证连续回合、象棋走子与吃子，以及参考图绘画。[任务计划与验收](G1D_NEXT_PLAN.zh.md)

## 在线 Astra 视觉闭环与两种视频

打开[闭环实验索引](demo/closed-loop/index.html)，选择版本，再选择「不含推理等待」或「保留真实等待」。两段视频共用同一条动作轨迹。带等待版冻结送给模型的画面，显示「Astra 推理中」和本次调用的耗时。机器人在等待动作的间隙暂停物理步进，等待耗时按单调时钟计量，包含客户端、网络和模型生成。

v1、v2、v3 的在线闭环实验统一使用 `gpt-6.2-astra / low`。首页的「查看各任务的模型、推理强度和 token 用量」汇总同版本所有已归档试次。打开任一试次可读到本次输入、输出、缓存命中和推理 token；总量按输入加输出计算。历史试次强度取自当时运行器配置，新试次将请求设置直接写入记录。[网页用量表](demo/index.html#task-usage)

首轮在线验收覆盖六个版本，每版一个摆位，共 43 次模型决策。v2.1 与 v2.3 分别以种子 23 和 31 随机化物体和目标。v2.2 的 8 笔分别由 Astra 提交，7 次移笔没有墨点，最大双向轨迹误差上界低于 0.49 毫米。四摆位的旧控制基线另在各任务页面保存。

每轮由指定的 `gpt-6.2-astra` 读取 RGB 与机器人传感读数，经本地 Codex 客户端返回一条 JSON 动作。只允许无工具调用的响应进入执行器。写字时还有一张公开的目标字样图片，模型自己给出本笔折线；固定相机标定和纸角的可见标记用于定位，控制器完成逆运动学、触笔和抬笔。抓放时模型从顶视和侧视画面选点，以夹爪运动、开闭、等待为动作。编码器和正运动学提供夹爪位置。每步后重新取像，保留历史动作，直到模型发出结束指令或达到步数上限。

对象真值只参与场景生成、物理求解和评分。评分与成功标签不返给在线策略。每个运行目录的 `input-*.txt`、`obs-*.png`、`steps.json`、`result.json`、`timing-audit.json` 可用来核对输入、输出、计时和评分。系统验收的是仿真中的视觉动作策略，机器人关节伺服由现有控制器完成。早期演示归为基线，沿用单视频。

本机复跑示例（从仓库根目录，在新的输出目录进行真实模型调用）：

```bash
.venv/bin/python demo/closed-loop/run.py v2.1 demo/closed-loop/runs/my-cylinder-test --seed 24
.venv/bin/python demo/closed-loop/build_index.py
```

## v3 · 五子棋、象棋和双色绘画

在 [v3 执行记录](demo/v3/status.html) 选择版本，先看种子 42 的初版，再对照同一配置下三个新种子的结果。棋类页面的逐轮记录能对照模型声明的棋局、选择的着法、实际抓放和末态读盘。绘画页面同时提供注册到纸面的参考图、真实接触墨迹、独立评分标注与叠图。评分门槛和场景适配见[任务说明](G1D_NEXT_PLAN.zh.md)。

**怎样核对推理用量。** 点击「逐轮回执」，每次动作请求对应一个 `steps.json` 条目。读取该条目的 `usage.input_tokens` 与 `usage.output_tokens`，两项相加即该轮用量。一个任务的全部在线试次（包括失败）的逐轮用量之和，就是该任务的推理用量。缓存命中及推理输出分别已包含在输入和输出内。客户端未返回回执时显示为未知。两版视频共享同一次策略运行。[下载本批逐试次统计](demo/v3/policy-usage.json)

从仓库根目录复跑一个新摆位。两个发布命令只读本地试次并生成网页。象棋评分使用本机项目环境的 pyffish 象棋合法着接口。需要本机已挂载的官方 G1-D 资产以及可调用 Astra 的 Codex 客户端。

```bash
.venv/bin/python demo/closed-loop/run.py v3.1 demo/closed-loop/runs/my-gomoku-46 --seed 46 --max-decisions 12 --max-seconds 600
.venv/bin/python demo/closed-loop/build_index.py
.venv/bin/python demo/v3/report.py
```

## v2.4–v2.6 · 读图操作物体

从[版本索引](demo/index.html#versions)选实验。打开「逐步观测与动作」，先看一轮的「观测图」和「输入文本」，再把模型给出的像素与下一轮的夹爪位置对照。u 向右、v 向下，俯视图每像素代表 1 毫米。青色十字标出由关节编码器计算的夹爪中心。右图可以看出物体是被夹起来、放在目标上，还是从夹爪中滑走。

| 实验 | Astra 决定什么 | 在回放中看什么 |
| --- | --- | --- |
| [v2.4 三色堆叠](demo/closed-loop/index.html#v2-4) | 从图中选取抓点、落点和高度，分别发出抓起、对齐、松爪撤手。 | 绿块放在红块上，黄块放在绿块上。两层水平偏差分别核对，撤手后计时 2 秒。 |
| [v2.5 红块入抽屉](demo/closed-loop/index.html#v2-5) | 从图中找把手和方块，可把最多 8 个移动、开爪、闭爪、等待指令合成一轮。 | 看夹爪拉开被动滑轨、方块落到抽屉底板、夹爪再推回抽屉。评分分别给出打开、投放、关闭和最终开距。 |
| [v2.6 三明治装盘](demo/closed-loop/index.html#v2-6) | 根据图像和已知材料厚度，为每次抓取、放置选择像素和高度。 | 看底层面包是否由盘面支撑，菜叶和顶层面包是否分别受下一层支撑，三件物体在撤手后是否都留在盘内。 |

三个版本各有一个通过试次。堆叠另外有两次失败，抽屉有一次失败，都保留双视频。点击首页版本号会打开最终结果，在「全部试次」可比较早期尝试。

三组视觉实验在 MuJoCo 中运行。G1-D 和 R1-A7-D 的右臂通过本地逆运动学和关节位置伺服执行动作。模型在抓放或一小段运动结束后看新图，伺服运行期间由底层控制器跟踪关节目标。模型已知相机标定、几何尺寸和操作说明。物体实际位置、接触与评分保存在评估端。官方 Isaac Lab 原场景的启动和步进另行记录。[场景简化、评分和资产记录](V2_PLAN.zh.md)

从仓库根目录复跑，预先挂载官方资产，并使用已登录 Codex 的本机环境。每条运行命令使用一个新目录并产生真实模型调用，最后一条重新生成网页入口。

```bash
.venv/bin/python demo/closed-loop/run.py v2.4 demo/closed-loop/runs/my-stack --seed 42 --max-decisions 34
.venv/bin/python demo/closed-loop/run.py v2.5 demo/closed-loop/runs/my-drawer --seed 42 --max-decisions 34
.venv/bin/python demo/closed-loop/run.py v2.6 demo/closed-loop/runs/my-sandwich --seed 42 --max-decisions 34
.venv/bin/python demo/closed-loop/build_index.py
```

## v2.1–v2.3 控制基线 · 观察物体和纸面如何响应

打开[实验索引](demo/index.html#versions)。在[圆柱抓放](demo/v2/cylinder/index.html)中观察松爪后的圆柱和桌面目标区。在[接触写 XENSE](demo/v2/contact-writing/index.html)中观察墨迹何时出现，对照笔尖高度和法向力图。在[红块入盒](demo/v2/box/index.html)中观察方块越过盒沿并落稳。每页下方都有四个摆位的结果，轨迹文件可解压后用电子表格打开。

复跑时使用本机项目虚拟环境、已下载的机型与桌面资产、FFmpeg。以下命令会更新对应回放与测量。每条默认都验证四个摆位。圆柱和方块的位姿由物理引擎推进，书写回放只在笔纸实际接触时留墨。

```bash
.venv/bin/python demo/v2/manipulation/replay.py cylinder
.venv/bin/python demo/v2/contact-writing/run.py
.venv/bin/python demo/v2/manipulation/replay.py box
.venv/bin/python demo/v2/build_results.py cylinder contact-writing box
```

v2.3 的本地 USD 修正层可用 `.venv/bin/python demo/v2/box_table.py` 重新生成。具体模型简化、资产来源和判定标准见 [v2 实验记录](V2_PLAN.zh.md)。

## v1.2 实验 · 写 XENSE

打开[绘画实验版本索引](demo/index.html#versions)，选择[写 XENSE](demo/g1d-xense/index.html)。约 23 秒的画面同时展示 G1-D 右臂和模型笔尖的书写轨迹。笔画数依次为 X 两笔、E 两笔、N 一笔、S 一笔、E 两笔；Skill 共完成 12 个批次并归位。回放展示其中的 8 个绘画批次。

继续使用 60 × 40 毫米的纸面，把虚拟笔宽设成 1 毫米。7 次换笔均有抬笔采样，相邻字母的墨迹边缘最小间隔约 2 毫米。本实验验证运动学；笔纸接触实验安排在 v2.2。[笔画输入](demo/g1d-xense/strokes.json) · [Skill 记录](demo/g1d-xense/skill-result.json) · [轨迹测量](demo/g1d-xense/metrics.json)

从本机仓库根目录复跑：

```bash
.venv/bin/python demo/g1d-xense/run_skill.py
.venv/bin/python demo/g1d-xense/render.py
```

首页用[版本清单](demo/versions.json)维护版本号、标题和基线路径。闭环运行结束后执行 `.venv/bin/python demo/closed-loop/build_index.py`，即可把两种回放挂到对应版本。v2 的资产批次、下载命令和成功标准见 [v2 环境交互实验计划](V2_PLAN.zh.md)。

## v1.1 实验 · 写大写 X

打开[本机实验页](demo/g1d-x/index.html)，播放约 7 秒的右臂回放。第一笔和第二笔在纸面中心交叉，换笔时在空中移动。左下角放大显示两段独立的模型笔尖轨迹。

本次沿用 v1.0 的模型、纸面标定和合成后端，只修改笔画输入。在 60 × 40 毫米纸面上，第一笔从 (17, 6) 到 (43, 34)，第二笔从 (43, 6) 到 (17, 34)，理论交点为 (30, 20)。Skill 完成 2 笔并归位。MuJoCo 重放绘画阶段，在两笔之间的移笔中点采得笔尖高于规划接触平面约 129 毫米。两段笔尖轨迹在纸面投影上的交点距目标中心约 0.013 毫米。两个数值均为运动学仿真结果。[笔画输入](demo/g1d-x/strokes.json) · [Skill 结果](demo/g1d-x/skill-result.json) · [回放测量](demo/g1d-x/metrics.json)

在本机仓库根目录运行以下命令可重新生成计划、执行记录和回放。第二条命令复用已下载的 G1-D 模型与 FFmpeg。

```bash
.venv/bin/python demo/g1d-x/run_skill.py
.venv/bin/python demo/g1d-x/render.py
```

## v1.0 实验 · 画一条直线

打开[绘画回放](demo/sim-progress.html)，按播放键可暂停或拖动。约 5 秒内可以看到右臂落笔、沿直线移动并抬笔。画面左下角显示虚拟笔尖的俯视轨迹。也可直接打开 [MP4](demo/g1d-first/drawing.mp4) 或 [GIF](demo/g1d-first/drawing.gif)。

Astra 调用绘画 Skill 的 `simulate`，合成后端完成 3 个批次、1 笔并归位。视频只展示绘画批次。渲染脚本在官方 G1-D + Dex1 模型上用逆运动学计算笔尖位置，纸面位置和播放速度为演示设置。此次未验证笔纸接触力、碰撞或实机跟踪精度。[Skill 运行结果](demo/g1d-first/skill-result.json) · [模型、输入哈希与轨迹误差](demo/g1d-first/result.json)

本机复跑时，从仓库根目录执行以下命令。它复用已下载的 G1-D 模型、已生成的一笔计划和项目虚拟环境，在临时目录运行 Skill，并更新 `demo/g1d-first/` 中的 GIF 和 JSON。

```bash
.venv/bin/python demo/g1d-first/render.py
```

## 先跑一次绘画

以下命令在 Linux 上以 Python 3.12 验证。它们使用合成数据和软件模拟器，无需机器人、摄像头或模型 API 密钥。

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -e . 'numpy==2.2.6' scipy
python -m skills.g1d_draw.src.main demo-workflow --output artifacts/g1d-draw
python -m skills.r1d_draw.src.main demo-workflow --output artifacts/r1d-draw
```

每次重跑换一个新的输出目录。成功时，G1-D 的 `painting_state` 和 R1-D 的 `state` 会显示为 `job_completed`。

1. 打开输出里的 `ready/preview.svg`，查看画面和笔画布局。
2. 打开 `inputs/strokes.json` 和 `inputs/measurements.json`，查看笔画坐标和纸面测量输入。
3. 对照 `ready/plan.json`、`ready/job.json` 和 `demo_report.json`，追踪输入怎样变成执行计划和结果。

要快速体验导航的同类入口，执行下面一行。`home` 必须精确匹配 `config/default.yaml` 里的航点。返回的 `hardware_commands_sent` 应为 `0`。

```bash
python -m skills.g1d_r1d_navigation.src.main --instruction home --mode preview
```

## 没有机器人也能做的练习

先选一个输入能自己改的技能。绘画练习从输入一直走到模拟执行，五子棋练习聚焦决策，导航 stub 可以练习调用工具和读取反馈。

### 把绘画示例改成自己的图

用上节 G1-D 的输出，复制笔画文件，在副本里修改 `strokes` 中的 `points_uv_m`。坐标单位是米，示例纸面为 0.060 × 0.040 m。每条笔画至少留两个点，颜色沿用 `palette` 中的名字。比如一条折线画屋顶，一条闭合折线画墙。

```bash
base=artifacts/g1d-draw
cp "$base/inputs/strokes.json" "$base/my-strokes.json"
# 编辑 my-strokes.json 后执行下面两条命令
python -m skills.g1d_draw.src.main prepare --simulation \
  --config "$base/inputs/device.json" --measurements "$base/inputs/measurements.json" \
  --strokes "$base/my-strokes.json" --job-id my-drawing-1 --output "$base/my-drawing-1"
python -m skills.g1d_draw.src.main simulate \
  --config "$base/my-drawing-1/device.json" --job "$base/my-drawing-1/job.json"
```

打开 `my-drawing-1/preview.svg`，再看模拟输出的 `state`、`completed_strokes` 和 `parked`。试跑的小房子有两条输入笔画，编译器按笔画长度上限分成三段执行。下一次换一个输出目录和作业 ID。也可以让 Agent 改笔画，例如「用一条折线画屋顶，用另一条折线画墙，输出预览 SVG 和模拟结果」。

### 让五子棋对自己的局面做选择

从根目录执行以下代码。空棋盘会选第 10 行、第 10 列。第二个棋局里白棋下一手就能成五，选点会变成第 10 行、第 7 列，原因字段会显示「阻挡白方下一手成五」。

```bash
python - <<'PY'
from skills.g1d_gomoku.src.gomoku_engine import choose_move

board = [[0] * 19 for _ in range(19)]
print(choose_move(board).to_dict())
for i, column in enumerate([5, 6, 8, 9]):
    board[9][column - 1] = 2
    board[i * 2][0] = 1
print(choose_move(board).to_dict())
PY
```

试着改白棋的位置，比较返回的坐标和 `reason`。棋盘用 `0` 表示空格，`1` 表示黑棋，`2` 表示白棋。黑白数量相等时轮到黑棋。这一步给程序的是理解后的棋盘，相当于从摄像头识别之后开始。

### 用导航 stub 练习观察和调用工具

导航预览只查航点。进阶时可以让 MCP 宿主启动仓库的 `src/navi_agent/tools/stub_mcp_server.py`，调用 `observe` 读合成画面，调用 `move` 和 `turn` 更新模拟里程计，再用 `get_odometry` 核对结果。直接用 MCP 客户端调用工具无需模型密钥。通过聊天指挥时，由你选的宿主提供视觉模型和配置。 [离线 stub 接入说明](skills/g1d_r1d_navigation/README.zh.md#2-快速开始离线-stub)

## 用官方 G1 模型体验三维仿真

要复现绘画、棋类或三明治的物理与视觉闭环，参见[官方仿真复现方案](SIM_PLAN.zh.md)。

本机已下载宇树的 G1 与 G1-D 资产，目录为 `artifacts/unitree-official/`。普通 G1 是双足机器人，G1-D + Dex1 则是这个项目的绘画、五子棋和象棋所对应的轮式机型。两个浏览器查看器已经启动，支持旋转和缩放观察。

- 普通 G1 29 自由度，使用官方 MuJoCo 场景。验证了模型加载、渲染和 200 个物理步。这一场景未加载步态控制器。 [打开 G1](http://127.0.0.1:8766/) · [官方 MuJoCo 仓库](https://github.com/unitreerobotics/unitree_mujoco)
- G1-D + Dex1，从官方 URDF 转换为固定底座的模型预览，加载了 40 个网格。转换只修正网格路径，模型没有配置执行器。 [打开 G1-D](http://127.0.0.1:8767/) · [官方 URDF 仓库](https://github.com/unitreerobotics/unitree_ros)
- G1 的 USD 已通过 OpenUSD 读入。单独使用 `usd-core` 时，Omniverse 的 `OmniPBR.mdl` 材质还需要由对应运行环境解析。 [官方 USD 仓库](https://github.com/unitreerobotics/unitree_model)

### 在另一台机器复现

在仓库根目录拉取对应子目录。三份资产保留各自的 `LICENSE`，本次使用的版本依次是 `de7f712a`、`b6a8942b`、`1eb6642e`。下载过的目录可以跳过对应的克隆命令。

```bash
mkdir -p artifacts/unitree-official
git clone --depth 1 --filter=blob:none --sparse https://github.com/unitreerobotics/unitree_ros.git artifacts/unitree-official/unitree_ros
git -C artifacts/unitree-official/unitree_ros sparse-checkout set robots/g1_description robots/g1_d_description
git clone --depth 1 --filter=blob:none --sparse https://github.com/unitreerobotics/unitree_model.git artifacts/unitree-official/unitree_model
git -C artifacts/unitree-official/unitree_model sparse-checkout set G1
git clone --depth 1 --filter=blob:none --sparse https://github.com/unitreerobotics/unitree_mujoco.git artifacts/unitree-official/unitree_mujoco
git -C artifacts/unitree-official/unitree_mujoco sparse-checkout set unitree_robots/g1
python -m pip install 'mujoco==4.1.0' 'usd-core==26.11'
```

普通 G1 可以直接打开官方场景。当前查看器运行在本机回环地址。

```bash
python -m mujoco.studio.viewer \
  --model artifacts/unitree-official/unitree_mujoco/unitree_robots/g1/scene_29dof.xml \
  --gfx web --port 8766 --private
```

G1-D 的 URDF 网格文件名已包含 `meshes/`。转换时将 MuJoCo 的网格根指到 URDF 所在目录，可以避免重复拼接目录。以下命令生成独立的预览文件，官方文件留在原位置。

```bash
python - <<'PY'
from pathlib import Path
import mujoco

root = Path("artifacts/unitree-official").resolve()
urdf = root / "unitree_ros/robots/g1_d_description/g1_d_with_dex1_1.urdf"
spec = mujoco.MjSpec.from_file(str(urdf))
spec.meshdir = str(urdf.parent)
spec.compile()
(root / "g1d-dex1-preview.xml").write_text(spec.to_xml(), encoding="utf-8")
PY
python -m mujoco.studio.viewer --model artifacts/unitree-official/g1d-dex1-preview.xml \
  --gfx web --port 8767 --private
```

### 模型怎样接到 Skill

本次用标准 G1 + Dex1 的官方 URDF 和绘画 Skill 自带的 Pinocchio 运动学跑了一个右臂正逆解回环。目标由模型生成，解回去的末端位置误差约为 `1.2e-9 m`，左臂关节保持原位。这是在模型内核对数学结果。完整 G1-D URDF 含连续轮关节，原绘画 Skill 的模型接口目前要求固定基座和标量关节，直接导入会报错。

要用真实几何跑完整虚拟任务，还需要匹配 G1-D 的控制与状态接口、Dex1 夹爪、相机和带标定的桌面场景。宇树的 IsaacLab 仓库已经提供 G1-D + Dex1 的仿真环境和 DDS 接口，本次在本机验证到查看器与运动学阶段。 [官方 IsaacLab 仿真环境](https://github.com/unitreerobotics/unitree_sim_isaaclab)

## Skill 和普通代码项目有何区别

| 看哪一层 | 常见代码项目 | 本仓库的一项 Robot Skill |
| --- | --- | --- |
| 从哪里开始 | 开发者读 README，调用 CLI 或 API | Agent 先读 `SKILL.md`，再调用任务工具。人可以先读中文版 `SKILL.zh.md` |
| 谁决定下一步 | 程序按预先写好的控制流运行 | 代码完成确定性计算和工具调用，Agent 根据现场图像、状态和任务说明选择下一步 |
| 带了哪些内容 | 源码、依赖、配置、测试 | 这些仍然需要，另有任务步骤、经验、标定约定、复盘材料与停止条件 |
| 如何判断完成 | 看程序结果和测试断言 | 离线看断言和报告。真机还要观察动作后画面或反馈，例如棋子是否放在指定格 |

例如五子棋需要从画面读棋盘，棋力模块选择落点，机器人适配器处理相机和夹爪；`SKILL.md` 描述什么时候采图、何时停下来确认，以及走后要验证什么。第一次可以直接把任务和文件路径告诉 Agent：

> 请阅读 `skills/g1d_draw/SKILL.zh.md` 和 `skills/g1d_draw/README.zh.md`，跑一次 `demo-workflow`。用合成输入，在新的输出目录生成 `preview.svg` 和报告，并解释它们有什么区别。

建议按 `README.zh.md` → `SKILL.zh.md` → `src/` → `tests/` 的顺序读。需要接硬件时再看该技能的 `config/` 和原操作手册。

## 逐项查看结果

| 录像 | 已执行的本地验证 | 从哪里读 |
| --- | --- | --- |
| [G1-D 绘画](assets/demo_draw.mp4) | 合成测量、5 笔编译与模拟绘制，导出 [SVG](demo/results/g1d_draw.svg) | [日志](demo/results/g1d_draw.txt) · [说明](skills/g1d_draw/README.zh.md) |
| [G1-D 五子棋](assets/demo_gomoku.mp4) | 棋局决策、模拟轮次与松爪确认 | [日志](demo/results/g1d_gomoku.txt) · [说明](skills/g1d_gomoku/README.zh.md) |
| [G1-D 中国象棋](assets/demo_chess.mp4) | 技能包、合成棋盘与模拟执行 | [日志](demo/results/g1d_chess.txt) · [说明](skills/g1d_chess/README.zh.md) |
| [R1-D 导航](assets/demo_navigation.mp4) | `home` 航点无动作预览与测试 | [日志](demo/results/g1d_r1d_navigation.txt) · [说明](skills/g1d_r1d_navigation/README.zh.md) |
| [R1-D 绘画](assets/demo_draw_r1d.mp4) | 4 笔模拟绘制并归位、正逆运动学测试，导出 [SVG](demo/results/r1d_draw.svg) | [日志](demo/results/r1d_draw.txt) · [说明](skills/r1d_draw/README.zh.md) |
| [R1-D 五子棋](assets/demo_gomuku_r1d.mp4) | 当前版本只有录像，暂无对应的技能目录 | [G1-D 五子棋流程](skills/g1d_gomoku/README.zh.md) |
| [R1-D 中国象棋](assets/demo_chess_r1d.mp4) | 棋盘、规则、运动规划与模拟 transport | [日志](demo/results/r1d_chess.txt) · [说明](skills/r1d_chess/README.zh.md) |
| [R1-D 三明治](assets/demo_sandwich_r1d.mp4) | 合成夹爪状态完成 [三层堆叠](demo/results/r1d_sandwich.png)，另外用原 planner 预演一个短路点 | [日志](demo/results/r1d_sandwich.txt) · [说明](skills/r1d_sandwich/README.zh.md) |
| [R1-7a 马克笔整理](assets/demo_marker_sort.mp4) | 官方 URDF 的正逆运动学往返 | [日志](demo/results/r17a_marker_sort.txt) · [说明](skills/r17a_marker_sort/README.zh.md) |
| [R1-7a 洗漱台整理](assets/demo_bathroom_tidy.mp4) | 原仓库 `check.sh`，检查工作流、场景、规划与碰撞 | [日志](demo/results/r17a_bathroom_tidy.txt) · [说明](skills/r17a_bathroom_tidy/README.zh.md) |

## 复跑整套离线检查

沿用上文的 `.venv`。额外依赖用于棋盘图像处理、棋规和运动规划，其中两个象棋测试套件会导入 SDK。

```bash
python -m pip install 'opencv-python==4.12.0.88' pyffish msgspec pyzmq \
  'pin==4.0.0' 'robokit==1.0.0' 'warp-lang==1.11.0' 'langgraph>=1.2,<2'
```

在 Linux x86_64 上，如果 Cyclone DDS 已安装，令 `CYCLONEDDS_HOME` 指向其安装目录，然后运行下面的 SDK 安装命令。本机用官方 0.10.2 源码构建，所需工具为 Git、CMake 和 C/C++ 编译器。

```bash
dds_build="$(mktemp -d)"
git clone --depth 1 --branch 0.10.2 https://github.com/eclipse-cyclonedds/cyclonedds.git "$dds_build/src"
cmake -S "$dds_build/src" -B "$dds_build/build" -DCMAKE_INSTALL_PREFIX="$PWD/.venv/cyclonedds" \
  -DBUILD_EXAMPLES=OFF -DBUILD_TESTING=OFF -DENABLE_SECURITY=OFF
cmake --build "$dds_build/build" --parallel
cmake --install "$dds_build/build"
export CYCLONEDDS_HOME="$PWD/.venv/cyclonedds"
python -m pip install 'cyclonedds==0.10.2' \
  'unitree_sdk2py @ git+https://github.com/unitreerobotics/unitree_sdk2_python.git@65691c8a8bc53b98d3976dba4dbf9d5d20b2e7f5'
```

马克笔整理的运动学使用 [官方 R1-7a SDK 里的 URDF](https://github.com/unitreerobotics/r1-7a_sdk/tree/11b1c5f0f286cc70990517516dbc0b3ce5e888db/urdf)。目录已经存在时，可以跳过克隆，直接确认里面有 `urdf/URDF_R1-7A.tar.gz`。

```bash
git clone https://github.com/unitreerobotics/r1-7a_sdk.git skills/r17a_marker_sort/r1-7a_sdk
git -C skills/r17a_marker_sort/r1-7a_sdk checkout --detach 11b1c5f0f286cc70990517516dbc0b3ce5e888db
python demo/run_offline.py
```

整套运行约三分钟，R1-D 象棋和首次三明治 planner 的耗时较长。脚本更新 `demo/results/`，刷新网页即可看本次结果。每项日志含执行命令、测试数、跳过项计数和退出码。浏览已有结果只需浏览器。想保留绘画的完整中间产物，可用前面的独立命令指定输出目录。

本次 G1-D 五子棋跳过了需要 CasADi 绑定的运动学测试组。想补跑该组，可按 [G1-D 五子棋依赖说明](skills/g1d_gomoku/README.zh.md) 准备带 CasADi 绑定的 Pinocchio 环境，再跑该技能的单元测试。

## 哪些部分要在现场验收

本次验证在本机离线完成。导航是符号预览，两套绘画使用模拟后端，象棋和五子棋主要验证棋局与工具接口，三明治验证简化场景和单个路点，马克笔验证模型求解，洗漱台使用仓库的离线检查。连接真机之前按对应 README 配好机型、SDK、网络或串口、夹爪、相机和现场标定，再按现场流程逐项验收。先完成只读检查与预演，再在现场值守和硬件急停就绪时逐步试动。三明治和洗漱台的完整流程还依赖视觉输入与相应的 Agent 配置。 [真机安全说明](docs/safety.zh.md)
