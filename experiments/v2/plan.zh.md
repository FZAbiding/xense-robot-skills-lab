# v2 环境交互实验计划

先用 G1-D + Dex1 抓起一个自由圆柱、松爪并观察它落稳。这一步把夹爪接触、物体运动与任务结果串起来。随后把 v1.2 的 XENSE 笔画接到笔纸接触，再逐步引入容器、堆叠和活动关节。v2.1–v2.3 已在 MuJoCo 接触仿真中完成，v2.4–v2.6 已接入在线视觉闭环。所有回放都可从[版本索引](demo/index.html#versions)打开。

## 控制方式与结果入口

[在线 Astra 运行记录](demo/closed-loop/index.html)展示从相机图像和机器人自身传感读数生成动作的实验。每次调用有输入、模型原始响应、实际动作和实测等待。双版本录像来自同一次运行。

以下四摆位结果属于**控制基线**。抓放控制器使用已知物体起点与目标；书写控制器使用既定轨迹和纸面坐标。可用来验证物理接触、工作空间和阈值。实验间的通过次数须按各自控制方式解读。

## v2.1–v2.3 基线执行结果

每个实验包含一个基准摆位和三个已知偏移摆位。圆柱和方块都是自由刚体，模拟器按重力、夹爪法向力和摩擦更新其位姿。右臂跟踪关节目标，指端使用与 Dex1 滑动关节相连的接触代理。桌面外观来自官方 USD，抓放回放使用桌面碰撞代理；本次验收未包含整机自碰撞。下表为 MuJoCo 4.1.0 的测量。

| 结果 | 通过次数 | 关键测量 |
| --- | --- | --- |
| [v2.1 圆柱抓放回放](demo/v2/cylinder/index.html) | 4/4 | 抬高 77.1 毫米左右，末态中心距目标 1.1–2.8 毫米。撤手后连续稳定 1.25 秒。 |
| [v2.2 接触写 XENSE 回放](demo/v2/contact-writing/index.html) | 4/4 | 每次实际接触形成 8 段笔迹。28 次空中移笔均无墨点。四次运行的双向轨迹误差上界均低于 0.337 毫米。 |
| [v2.3 红块入盒回放](demo/v2/box/index.html) | 4/4 | 在盒壁高度修正场景中，方块抬高约 128.2–128.4 毫米，越过盒沿。撤手后全部角点在盒内，盒底连续支撑 1.25 秒。 |

**黄盒几何修正。** 在官方黄盒中央对桌面三角网格求交，原始桌面和四面盒壁上沿在米制场景中的高度分别约为 0.994051 米和 0.994100 米。仅约 0.05 毫米的高差无法容纳 60 毫米方块。为保留原资产，另生成了一份独立 USD 层，将四面墙的下沿移到桌面；MuJoCo 验收采用相同高度修正、简化壁面和 4 毫米厚的盒底。[坐标与源文件摘要](demo/v2/box/usd-geometry.json) · [高度修正层](demo/v2/box/table-with-raised-walls.usda)

### 官方 Isaac Lab 的独立对照

原始圆柱和红块场景均用官方入口、G1-D + Dex1、回环 DDS 启动并从 tick 0 推进到 tick 1，步长为两个 5 毫秒 PhysX 子步。已缓存 NVIDIA 仓库环境及其引用。两个任务各记录到 8 条关节摩擦参数赋值被 PhysX 拒绝；实际采用的关节摩擦值未独立测定。[启动和步进证据](demo/v2/official/result.json) · [启动脚本](demo/v2/official/launch-env.sh)

原始 Isaac 圆柱场景另用真实物体状态反馈做了确定性抓放。圆柱底面离桌最高 80.2–81.6 毫米。四个种子中有三个在 1.2 秒观测内达到稳定阈值。种子 0 延长静置到 5.45 秒后通过。位姿和夹爪读数来自原生接口，桌面支撑由位姿推断。[成功与失败记录及复跑说明](demo/v2/official/cylinder/README.md)

Isaac 原版红块场景只完成加载和步进。另试了抬高盒壁的物理场景，重置后机器人底座异常抬高，该抓取尝试抬升为零。单独固定底座的诊断变体未能完成场景初始化。红块入盒的成功视频使用 MuJoCo 修正场景。[原始场景](demo/v2/official/redblock/step.json) · [抬高盒壁的抓取记录](artifacts/isaac-preflight/v2-official/box-trial-01/result.json)

v2.4–v2.6 的三个官方注册任务也已分别启动、返回正确的机型和 Dex1 配置，并从 tick 0 推进到 tick 1（10 毫秒）。G1-D 堆叠和抽屉任务各记录到 8 条 PhysX 关节摩擦设置错误。厨房场景内一个清洁喷瓶的物理材质引用外部 Nucleus 地址。其余 Unitree 厨房文件已校验，原环境完成了本次 CPU 物理步进，材质解析和完整操作性能尚未验收。厨房原版首次启动超出 150 秒，第二次已启动，旧检查脚本仍强制要求 G1-D；脚本改为按任务校验机型后，第三次完成步进。下表中的完整视觉操作录像都来自 MuJoCo。[堆叠原场景步进](artifacts/isaac-preflight/v2-official/stack-stock-01/step.json) · [抽屉原场景步进](artifacts/isaac-preflight/v2-official/drawer-stock-01/step.json) · [厨房原场景步进](artifacts/isaac-preflight/v2-official/sandwich-stock-03/step.json)

## 各版本做什么

### v2.4–v2.6 在线 Astra 实测

下表是三个通过试次。每轮将俯视与侧视 RGB、关节和夹爪编码器读数交给 Astra，模型按图选择像素和高度，本地 IK 和关节伺服在 MuJoCo 中执行。模型已知尺寸、标定和动作接口。物体、抽屉、接触和速度真值用于独立验收。每页可逐条检查提示、原始回答、动作和推理计时。

| 实验、机器人 | 决策次数 | 快速 / 带等待回放 | 物理验收 |
| --- | ---: | ---: | --- |
| [v2.4 三色堆叠 · G1-D](demo/closed-loop/runs/stack-03/index.html) | 8 | 25.20 / 106.88 秒 | 红、绿、黄由下到上。相邻水平中心偏差 2.05、0.43 毫米，各层均有支撑接触。夹爪至少撤离 62.25 毫米，连续稳定 2.938 秒。 |
| [v2.5 红块入抽屉 · G1-D](demo/closed-loop/runs/drawer-02/index.html) | 10 | 24.68 / 128.76 秒 | 从关闭位置拉开 129.40 毫米，红块抬升 139.82 毫米，放入后由底板支撑。推回后开距小于 0.001 毫米，方块各角深入内壁至少 33.54 毫米，撤手后稳定 3.168 秒。 |
| [v2.6 三明治装盘 · R1-A7-D](demo/closed-loop/runs/sandwich-01/index.html) | 8 | 30.68 / 128.60 秒 | 夹爪分别夹起两片面包和一片菜叶。盘托住底层面包，面包托住菜叶，菜叶托住顶层面包。三件物体全部角点在盘内，撤手后稳定 3.716 秒。 |

三个通过试次均使用种子 42，各验证一个最终摆位。堆叠在早期试次中出现指尖距塔仅 8.99 毫米的问题；第二次试验有方块跌出工作台，本地场景没有外围地板碰撞体。最终场景将初态限制到手臂可达区域，调整了夹爪开合目标，松手后先垂直撤离再移回固定位置。抽屉首试最大开距 89.964 毫米，原验收要求 90 毫米。后续将把手套延长 26 毫米，并分别记录打开、投放和关闭。试次采用的场景版本、通过和失败记录均可在索引查看。同一随机种子在不同场景配置下可以产生不同物理摆位。[全部试次](demo/closed-loop/index.html#v2-4) · [抽屉首试与撤离复核](demo/closed-loop/runs/drawer-01/index.html)

**场景范围。** 堆叠保留官方工作台外观和三个 50 毫米、1 千克的自由方块。抽屉使用官方柜子网格和上抽屉的滑轨结构，在右臂工作空间内缩放柜体，采用被动滑轨、加装把手套和 0.55 千克的红块。厨房使用官方机器人和桌面、盘、菜叶、面包的网格，工作台和食材按夹爪尺寸缩放。盘有固定的圆形支撑面，食材按刚体接触求解。三组实验均使用固定底座和指端碰撞代理。[堆叠参数](demo/closed-loop/runs/stack-03/setup.json) · [抽屉参数与物理记录](demo/closed-loop/runs/drawer-02/result.json) · [厨房资产与材料](demo/closed-loop/sandwich-assets.json)

包含三次失败试次，本批共 6 次在线运行、74 次 Astra 决策。按每轮 CLI 返回的 usage 求和，输入 643,921 tokens（其中缓存命中 387,968），输出 2,431 tokens。每个试次均保留两段视频，动作视频包哈希相同，视频时长差与对应实测推理等待相差不超过 0.02 秒。

### 目标与多摆位计划

下表的尺寸、公差和稳定时间是本项目拟定的验收值。以仿真时间计，每个任务先在固定初态跑通，再用 3 个记录在案的初始摆位复跑并报告成功次数。

| 版本 | 操作 | 怎样判断成功 |
| --- | --- | --- |
| v2.1 抓放圆柱 | G1-D 在官方桌上夹住圆柱，抬高，移到标记区并松爪。目标区用本地标记生成。 | 圆柱离开支撑面至少 50 毫米。松爪后夹爪撤离，圆柱由桌面支撑，中心落在目标半径 50 毫米内并稳定 1 秒。记录夹爪接触对和圆柱轨迹。 |
| v2.2 接触写 XENSE | 复用 v1.2 的八笔输入，给桌上的纸和刚性固定在末端的笔尖添加碰撞体。仅在求解器报告笔尖接触纸面时采样留墨。 | 纸面有 8 段笔迹，依次组成 X、E、N、S、E。7 次空中移笔均无墨点，笔迹中心线到计划线的双向最大距离目标为 1 毫米。另存笔尖高度、接触和法向力曲线。 |
| v2.3 红块入盒 | G1-D 在官方带黄盒的桌上抓起红块、越过盒沿、松爪。首次加载时核对盒内壁、底面碰撞体和盒内坐标。 | 松爪并撤手后，方块各角投影都在盒内，方块由盒底支撑，持续 1 秒。 |
| v2.4 三色堆叠 | 复用 v2.3 的仓库和桌子，将三个 50 毫米方块按红、绿、黄从下到上堆好。 | 相邻两层水平中心偏差不超过 10 毫米，层间接触成立。撤手后保持顺序 2 秒。 |
| v2.5 方块入抽屉 | 使用带滑轨的柜子。先在官方预开的上抽屉内放入红块，再增加从关到开、投放、推回的动作。 | 分别报告“投放”和“开合全程”。全程要求记录上抽屉关节位移，最终回到距关闭位置 10 毫米内，方块留在抽屉内部。 |
| v2.6 三明治装盘 | 切换到官方 R1-A7-D + Dex1 厨房。先夹一片面包到盘，再依次摆底层面包、菜叶、顶层面包。 | 先验收单件抓放，再验收三层顺序、盘内位置、松爪后稳定 2 秒。第一版使用简化碰撞体，单独记录材料模型。 |

v2.1、v2.3、v2.4、v2.5 对应的官方任务 ID 依次为 `Isaac-PickPlace-Cylinder-G1D-Dex1-Joint`、`Isaac-PickPlace-RedBlock-G1D-Dex1-Joint`、`Isaac-Stack-RgyBlock-G1D-Dex1-Joint`、`Isaac-Pick-Redblock-Into-Drawer-G1D-Dex1-Joint`。v2.2 是本项目扩展。v2.6 从 `Isaac-Make-Sandwich-R1A7D-Dex1-Joint` 开始。[G1-D 任务](https://github.com/unitreerobotics/unitree_sim_isaaclab/tree/bd3c1c4ec20128c6f8de85f74e8fbe05307aea12/tasks/g1d_tasks) · [厨房任务](https://github.com/unitreerobotics/unitree_sim_isaaclab/tree/bd3c1c4ec20128c6f8de85f74e8fbe05307aea12/tasks/usd_tasks/make_sandwich_r1a7d_dex1)

## 分批拿哪些资产

官方源码固定为 `bd3c1c4ec20128c6f8de85f74e8fbe05307aea12`，数据集固定为 `7df6282bb9524d1bf2f846636e6e9d2f684bbbed`。下表来自这次对远端文件清单和本机文件哈希的核对，容量为十进制 MB。路径均相对于仿真仓库的 `assets/`。[固定版本数据集](https://huggingface.co/datasets/unitreerobotics/unitree_sim_isaaclab_usds/tree/7df6282bb9524d1bf2f846636e6e9d2f684bbbed/assets) · [官方按目录下载脚本](https://github.com/unitreerobotics/unitree_sim_isaaclab/blob/bd3c1c4ec20128c6f8de85f74e8fbe05307aea12/fetch_assets.sh)

| 首次使用 | 拉取或复用的目录 | 核对结果与用途 |
| --- | --- | --- |
| v2.1 | `urdf/g1_d_description/`、`objects/PackingTable/` | 机器人 94/94、工作台 44/44 个文件均已校验；复用本机副本。 |
| v2.1 | `urdf/r1_d_description/`、`urdf/h2d_description/`、`urdf/r1_7a_description/` | 已下载并逐文件校验 99.70、24.43、100.71 MB，共约 225 MB。官方入口曾因预载 R1-A7-D 配置停止。后两组按多机型注册路径预备，是否为该任务的最小依赖仍需启动验证。 |
| v2.1 | NVIDIA `Environments/Simple_Warehouse/warehouse.usd` | 官方圆柱场景从 Isaac 资产根地址引用。需在 Isaac 内解析仓库及子层；远端依赖和缓存大小单独计算。圆柱由任务生成，半径 18 毫米、高 350 毫米。[场景源码](https://github.com/unitreerobotics/unitree_sim_isaaclab/blob/bd3c1c4ec20128c6f8de85f74e8fbe05307aea12/tasks/common_scene/base_scene_pickplace_cylindercfg.py) |
| v2.2 | 复用工作台，本地生成笔身、笔尖、纸面与接触材质 | 新增官方资产下载量为零。纸面 60 × 40 毫米，笔宽 1 毫米；笔尖碰撞形状、接触偏移和物理步长需要单独标定。 |
| v2.3、v2.4 | `objects/small_warehouse_digital_twin/`、`objects/table_with_yellowbox.usd` | 已下载并校验 440.23 + 11.21 MB。红块与堆叠用的三色方块由任务生成，v2.4 复用整个环境包。[红块场景](https://github.com/unitreerobotics/unitree_sim_isaaclab/blob/bd3c1c4ec20128c6f8de85f74e8fbe05307aea12/tasks/common_scene/base_scene_pickplace_redblock.py) |
| v2.5 | `objects/small_warehouse/`、`objects/drawers/` | 新增 263.26 + 0.57 MB。这是抽屉场景实际引用的另一套仓库路径；柜子的入口为 `cabinet_collider.usd`，读取 `drawer_top_joint`。[抽屉场景](https://github.com/unitreerobotics/unitree_sim_isaaclab/blob/bd3c1c4ec20128c6f8de85f74e8fbe05307aea12/tasks/common_scene/base_scene_pick_redblock_into_drawer.py) |
| v2.6 | `scenes/make_sandwich/` | 整目录 841 个文件，约 2.53 GB，包括厨房模型、USD 子层和纹理。R1-A7-D 机型包沿用第一批。 |

## 本机怎样拉取和验收

已实现[按版本盘点与下载工具](demo/v2/assets.py)。默认只取远端清单，再比较本机文件大小和摘要。大文件用 LFS SHA-256，普通文件用 Git blob 哈希。运行下载时保留原目录结构，逐文件验证；中断后重跑会跳过已核对的文件。本轮 v2.4–v2.6 也已按固定版本逐文件复核，仓库、抽屉、厨房及所列机型包均为零缺失。[v2.4 盘点](artifacts/v2-assets/v24-hashes.txt) · [v2.5 盘点](artifacts/v2-assets/v25-hashes.txt) · [v2.6 盘点](artifacts/v2-assets/v26-hashes.txt)。v2.1、v2.3 的历史记录如下。[v2.1 盘点](artifacts/v2-assets/v21-hashes.txt) · [v2.3 盘点](artifacts/v2-assets/v23-hashes.txt)。默认落盘位置是仿真仓库的 `assets` 链接指向的 KINGSTON 外接盘。

从项目根目录运行。第一条只盘点；第二条供执行 v2.1 时使用。后续把版本号换成对应版本即可。

```bash
.venv/bin/python demo/v2/assets.py --version v2.1
HF_HOME=/media/xense/KINGSTON/unitree-robotskills-sim/hf-cache \
  .venv/bin/python demo/v2/assets.py --version v2.1 --fetch
```

拉取后分三步验收：

1. 再次盘点，确认所选目录的缺失字节为零。在 Isaac 中打开任务 USD，检查所有引用、材质和碰撞体。若 NVIDIA 仓库未缓存，先用官方路径解析并缓存；若改用本地地面和灯光，在结果中标为简化场景，保留官方场景的验证状态。
2. 激活项目环境并运行下列已有的只读启动检查。它走本机 DDS 回环，要求目标场景在 tick 0 返回任务清单。若任务注册继续报缺项，根据日志中的首个缺失路径，在固定数据集定位对应目录，再更新版本资产清单。
3. 运行物理步、执行操作，保存初始摆位、机型、源码与资产版本、视频、动作时序、物体位姿、接触对和判定结果。由夹爪和环境产生物体位移。验收通过后，将真实回放加入首页版本清单。

```bash
source artifacts/isaac-preflight/activate.sh
python artifacts/isaac-preflight/check-g1d-startup.py
```
