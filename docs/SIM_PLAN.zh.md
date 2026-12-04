# 在仿真中复现 Unitree RobotSkills 演示

用 **宇树官方 `unitree_sim_isaaclab` 作为主仿真环境**。先跑通 G1-D + Dex1 的原厂抓圆柱任务，再在相同机型上接本仓库的绘画和棋类。R1-D 三明治优先复用官方厨房场景。已经跑通的 MuJoCo 查看器用于快速检查模型，现有离线测试继续检查算法和工具契约。 [官方仿真仓库](https://github.com/unitreerobotics/unitree_sim_isaaclab)

v2.1–v2.6 的任务、逐批下载目录、本机哈希盘点和验收标准见 [v2 环境交互实验计划](V2_PLAN.zh.md)。

## 环境选型和当前条件

宇树仓库提供 G1-D、R1-A7-D、R1-7A 的机型配置、Dex1 接口、厂方任务、仿真相机和 Sim Launcher。当前主线文档指定 Isaac Sim 6.2 与 Isaac Lab 3.0，已有旧版本时按厂方文档选择对应分支。先锁定仿真仓库、teleimager 子模块和数据集的版本，再运行夹爪和相机检查。 [官方安装与版本](https://github.com/unitreerobotics/unitree_sim_isaaclab#2-environment-setup) · [相机与 DDS](https://github.com/unitreerobotics/unitree_sim_isaaclab/blob/main/doc/command_line.md)

本机有 RTX 4090、约 24 GiB 显存，仓库所在盘剩余空间有限。前置检查找到了现有的 `xensim-bench` 环境，可复用 Isaac Sim 6.2.0 的运行库。另建了 `artifacts/isaac-preflight/.venv` 用于本次项目依赖。G1-D 模型和官方桌面放在有余量的 KINGSTON 盘，仿真仓库的 `assets` 指向该处。用户在本机终端确认 NVIDIA 许可证后，Isaac 无界面启动检查输出了 `ISAAC_HEADLESS_APP_OK`。官方源码快照为 `bd3c1c4ec20128c6f8de85f74e8fbe05307aea12`。 [NVIDIA 系统要求](https://docs.isaacsim.omniverse.nvidia.com/latest/installation/requirements.html)

## 环境和物体资产

| 用途 | 复用的来源 | 本项目要补齐 |
| --- | --- | --- |
| G1-D 抓放基线 | 官方 `Isaac-PickPlace-Cylinder-G1D-Dex1-Joint`。背景引用 NVIDIA Simple Warehouse，桌子是 `objects/PackingTable/PackingTable.usd`，圆柱由任务的 `CylinderCfg` 生成 | 固定种子和初始位姿，记录夹爪开合与圆柱终态。 [场景源码](https://github.com/unitreerobotics/unitree_sim_isaaclab/blob/main/tasks/common_scene/base_scene_pickplace_cylindercfg.py) |
| G1-D、R1-D 绘画和棋类 | 复用桌面和灯光。用 USD 基本几何生成纸、棋盘、棋子、画笔和杯盒 | 按 Skill 文档的尺寸和坐标约定摆放。给棋盘做格线贴图，象棋加棋子文字。用简化碰撞几何和明确的质量、摩擦参数。 |
| R1-D 三明治 | 官方有 `Isaac-Make-Sandwich-R1A7D-Dex1-Joint`，场景在 `scenes/make_sandwich` | 核对面包、菜叶、盘与烤面包机的几何和碰撞，重标场景坐标后接本仓库的末端路点与摆放流程。 [任务注册](https://github.com/unitreerobotics/unitree_sim_isaaclab/blob/main/tasks/usd_tasks/make_sandwich_r1a7d_dex1/__init__.py) |
| R1-D 室内导航 | 官方数据集有 `scenes/fourth_floor_corridor`、`scenes/fourth_floor_pantry`；可用 Launcher 给走廊 USD 生成与机型匹配的任务 | 给现有导航 Skill 接相机、底盘和地图坐标。全流程应增加新版场景对应的模拟雷达或点云，验证前方障碍停车。 [官方任务生成](https://github.com/unitreerobotics/unitree_sim_isaaclab/blob/main/doc/launcher/create_task.md) |
| R1-7a 马克笔和洗漱台 | 马克笔和槽盒用可测量的基本几何。洗漱区可参考官方 `Fourth-Floor-Washroom` 场景所用的 `fourth_floor_pantry` 资产 | 本项目使用桌面右臂与腕部相机。先核对官方单左臂与自定义右臂的安装、手眼与关节映射，再搭建 4×6 槽或杯、牙刷、牙膏等物体。 [官方机型列表](https://github.com/unitreerobotics/unitree_sim_isaaclab) |

官方模型和场景从 Hugging Face 数据集按目录下载。桌子、走廊和三明治场景在当前目录清单中分别约为 **127 MB、102 MB、2.53 GB**，适合按任务逐步取用。保留子层、网格、纹理和材质的相对路径。外部引用如 Simple Warehouse 使用 NVIDIA 的资产路径，或在离线回归任务中换成本地地面、墙体和灯光。 [官方资产库](https://huggingface.co/datasets/unitreerobotics/unitree_sim_isaaclab_usds) · [下载脚本](https://github.com/unitreerobotics/unitree_sim_isaaclab/blob/main/fetch_assets.sh) · [NVIDIA 资产说明](https://docs.isaacsim.omniverse.nvidia.com/6.0.0/installation/install_faq.html)

在官方仿真仓库目录中，按阶段执行需要的命令。本机已有机器人模型供离线实验，官方任务使用其自身约定的 `assets/urdf/` 目录和版本。

```bash
bash fetch_assets.sh urdf/g1_d_description objects/PackingTable
bash fetch_assets.sh urdf/r1_d_description scenes/make_sandwich
bash fetch_assets.sh scenes/fourth_floor_corridor scenes/fourth_floor_pantry
```

## 官方 IK 与控制器怎么拿到

- **纯 IK。** 仿真仓库的 `tools/arm_ik.py` 提供 `ArmKinematics`，从指定 URDF 提取单臂 7 个关节，使用 NumPy 做 FK、Jacobian 和阻尼最小二乘 IK。已用官方 G1-D + Dex1 URDF 对左右臂分别做过一个 FK → IK 回环，位置误差均约 0.059 mm。这是离线数值检查。接绘画时需要把默认抓取 TCP 换成经标定的笔尖。 [官方 IK](https://github.com/unitreerobotics/unitree_sim_isaaclab/blob/main/tools/arm_ik.py)
- **仿真控制。** 由官方 `robots/unitree_g1d.py` 配置 PhysX 执行器，`action_provider/action_provider_g1d_dds.py` 将 Unitree DDS 指令映射到关节和夹爪。先用 `tools/g1d_keyboard_teleop.py` 验证同一台仿真机器人的双臂、升降、腰和夹爪，再用 Launcher 的 `move_ee`、`set_gripper`、`get_camera_image` 验证一轮自动抓放。当前检出的 `move_ee` 使用官方双臂可达策略，纯 IK 入口仍是 `ArmKinematics`。 [执行器配置](https://github.com/unitreerobotics/unitree_sim_isaaclab/blob/main/robots/unitree_g1d.py) · [动作映射](https://github.com/unitreerobotics/unitree_sim_isaaclab/blob/main/action_provider/action_provider_g1d_dds.py) · [Launcher 工具](https://github.com/unitreerobotics/unitree_sim_isaaclab/blob/main/doc/launcher/agent.md)
- **绘画与测量的接口。** 现有 `prepare --simulation` 走合成运动学。接入物理仿真时加独立后端，将编译器用的关节和 TCP 帧映射到仿真同版本模型，底盘和升降先固定。保留原规划、预检、停笔和归位流程。先核对 14 个臂关节、腰俯仰、Dex1 和相机时间戳，仿真测量与接触分别记录来源。 [现有绘画工作流](skills/g1d_draw/src/workflow.py) · [G1-D 关节与话题](https://github.com/unitreerobotics/unitree_sim_isaaclab/blob/main/doc/command_line.md)

官方 Launcher 支持 `dds_iface: lo`。首轮在仿真 DDS 域通过本机回环连接，同一套关节只交给一个控制端。回归测试可使用官方 sim API 固定种子、复位、逐步推进并读取物体状态。进入视觉闭环验收时，Agent 用相机和机器人反馈做判断，仿真真值用于事后评分。 [Sim Control API](https://github.com/unitreerobotics/unitree_sim_isaaclab/blob/main/doc/launcher/sim_control.md)

在有足够空间的卷上，按官方版本配置 Isaac 环境。在已检出的官方仓库中执行 `git submodule update --init --recursive` 取图像服务，按安装说明装好后运行 `python launcher.py --host 127.0.0.1`。在 Launcher 选择 `Isaac-PickPlace-Cylinder-G1D-Dex1-Joint` 和本机回环 DDS 网卡。通过 MCP 启动同一任务时，`launch_sim` 的 `options.dds_iface` 填 `lo`。 [Launcher 启动与选项](https://github.com/unitreerobotics/unitree_sim_isaaclab/blob/main/doc/launcher/launch_sim_zh.md)

## 按这个顺序验收

1. **原厂抓圆柱。** 从 Launcher 启动 `Isaac-PickPlace-Cylinder-G1D-Dex1-Joint`，用键盘和工具完成抓起、搬运、释放。记录头部与腕部画面、反馈、物体是否仍在夹爪内和最终位置。它是接本仓库之前的控制基线。
2. **本仓库第一个闭环做 G1-D 一笔。** 固定底座，加载桌面、纸和笔。用已知标定跑一条线，再用仿真相机与测量复跑。以笔尖经过纸面时的接触生成笔迹，记录落笔和抬笔、轨迹误差、是否归位。确认干笔触和归位后，再加换色与颜料简化模型。
3. **复用桌面和手臂适配。** 五子棋先验收观察、选择、抓放一颗、复查一格。中国象棋先走普通一步，再验证吃子。R1-D 三明治先在官方厨房复现一片面包的抓放，再验收三层顺序。R1-D 五子棋在 RobotSkills 当前版本只有录像，需要在有对应 Skill 时验收其原流程。
4. **扩到移动和单臂。** 导航先完成一段走廊并验证障碍停车，再做地图与回程。R1-7a 先完成一支笔入槽或一件物品入杯，再跑整轮。

每个结果保存场景和资产版本、机型、种子、观测帧、动作与反馈、终态和视频。网页挂接实际仿真结果和验收指标，原仓库录像用于对照任务步骤。首轮的目标是复现任务结果和观测闭环，画面比例、耗时及材料形变按任务需要逐步提高还原度。

## 小测试的结果

G1-D 绘画 Skill 用一条合成笔画完成了 `prepare --simulation` 和 `simulate`，结果为 `job_completed`、`completed_strokes=1`、`parked=true`。这次验证了 Skill 调用和产物链路。Astra 已在新的临时目录重新执行此作业，并将绘画批次的笔尖路径映射到官方 G1-D 模型上，在 MuJoCo 中生成了[首版回放](demo/sim-progress.html)。当前验证覆盖运动学，接触闭环和官方 Isaac 抓放场景仍待验收。

复用的 Isaac Sim 6.2.0 已通过无界面启动检查。项目虚拟环境中的 Isaac Lab 3.0.0、Teleimager JPEG 编解码、Unitree SDK 和 Cyclone DDS 回环域初始化已验证。进入项目环境时从仓库根目录执行 `source artifacts/isaac-preflight/activate.sh`。该脚本选择本机回环网卡，并使用在项目目录编译的 Cyclone DDS 0.10.5。

G1-D + Dex1 的官方 URDF 也已在 Isaac 中转换成 USD 并重新打开，根节点为 `/G1_D_Dex1`。v1 前置试验首次启动抓放任务时停在任务注册。当前官方入口会预载其他机型配置，并要求 R1-A7-D 的 `r1_d_with_dex1_1.urdf`，即使只选择 G1-D。v2.1–v2.3 已补齐机器人和任务资产；最新场景验收见 [v2 执行记录](V2_PLAN.zh.md)。
