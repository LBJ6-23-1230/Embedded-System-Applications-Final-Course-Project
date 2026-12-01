# 基于FreeRTOS与机器学习的智能环境监测及异常预警系统

Intelligent Environmental Monitoring and Anomaly Warning System Based on FreeRTOS and Machine Learning.

这是一个运行在 Windows 上的嵌入式仿真项目。Python 上位机模拟温度、相对湿度和光照，经 USART1 送入 QEMU 中的 STM32L475 固件。FreeRTOS 调度采样、滤波、分类、告警与监控任务。处理结果回传到趋势面板，同时由 GPIO 驱动 DM163 彩色点阵。

下图为复合异常场景的实测界面。温度为 38°C、相对湿度为 20%、光照为 500 lx，KNN 分类为高温，告警同时报告高温与干燥。

![上位机实测复合异常界面，显示温湿光曲线、KNN 分类、告警与任务计数](docs/screenshots/dashboard-critical.png)

## 快速运行

### 环境准备

使用 Windows x64 和下列工具。将工具所在目录加入用户 Path，完成后重新打开 PowerShell。工程自带 FreeRTOS Kernel、Cortex-M4F 移植层、合成数据和已生成的模型表。

| 依赖 | 本项目的用法 | 下载 |
| --- | --- | --- |
| Python 3.12 | 运行上位机、模型生成与验收。安装时保留 Tcl/Tk 支持 | [Python Windows 安装包](https://www.python.org/downloads/windows/) |
| Arm GNU Toolchain | 选择 Windows x86_64 主机的 AArch32 裸机目标 arm-none-eabi | [Arm GNU Toolchain](https://developer.arm.com/downloads/-/arm-gnu-toolchain-downloads) |
| CMake 3.20+ 与 Ninja | 配置与构建固件 | [CMake](https://github.com/Kitware/CMake/releases) · [Ninja](https://github.com/ninja-build/ninja/releases) |
| QEMU System ARM | 使用含 b-l475e-iot01a、DM163 和 SDL 显示的 Windows 构建，本项目用 QEMU 11.1.0 实测 | [QEMU Windows 版本](https://www.qemu.org/download/#windows) |

在 PowerShell 检查工具与板型。另可执行 qemu-system-arm.exe -display help 确认有 sdl 后端。

```powershell
python --version
arm-none-eabi-gcc --version
cmake --version
ninja --version
qemu-system-arm.exe --version
qemu-system-arm.exe -machine help | Select-String 'b-l475e-iot01a'
```

### 启动与验收

```powershell
git clone https://github.com/LBJ6-23-1230/Embedded-System-Applications-Final-Course-Project.git
Set-Location .\Embedded-System-Applications-Final-Course-Project

.\project.cmd demo
```

demo 会编译固件，打开监控面板和独立的 QEMU 点阵窗口。将两个窗口并排，等面板显示「USART1 已连接」，点阵出现绿勾。关闭监控面板即可结束本次仿真。也可以双击 project.cmd 打开监控面板，并用「点阵截图」查看当前的虚拟点阵。

| 命令 | 用途 |
| --- | --- |
| `.\project.cmd demo` | 并排展示监控面板和 QEMU 点阵窗口 |
| `.\project.cmd run` | 打开监控面板，QEMU 在后台运行 |
| `.\project.cmd build` | 生成 build\environment_monitor.elf |
| `.\project.cmd verify` | 通过真实 QEMU 串口运行 11 项端到端用例，把结果写入 `evidence/` |
| `.\project.cmd train` | 用固定种子重新生成 data\ 下的合成数据和 src\model_data.h |
| `.\project.cmd capture` | 自动切换场景并捕获监控窗口，需要可见的 Windows 桌面与 Pillow |

日常运行和自动验收使用 Python 标准库。使用 capture 前，请给 project.cmd 所用的 Python 安装 Pillow，比如使用 python -m pip install Pillow。

工具找不到时，先检查上述版本命令和 Path。若 demo 无法显示点阵，检查 QEMU 构建包含 SDL 和 DM163。run 模式仍可通过「点阵截图」检查受支持的点阵模型。构建目录中记录了 CMake 的源目录和构建路径，重新克隆时会为当前目录生成缓存。

## 演示场景

启动后点选一个场景，等读数、告警和点阵更新，再切换下一个。推荐依次演示 T01、T02、T05、T06。异常和正常恢复都经过连续三次确认，切换时可以先观察「当前规则」，再看确认后的告警标题。

| 场景 | 温度 | 相对湿度 | 光照 | 确认后应看到 |
| --- | ---: | ---: | ---: | --- |
| T01 正常 | 25°C | 55% | 500 lx | 正常、绿勾 |
| T02 高温 | 38°C | 55% | 500 lx | 高温预警、黄色叹号 |
| T03 干燥 | 25°C | 20% | 500 lx | 干燥预警、黄色叹号 |
| T04 低光照 | 25°C | 55% | 50 lx | 低光照预警、黄色叹号 |
| T05 复合异常 | 38°C | 20% | 500 lx | 高温和干燥同时触发、红叉 |
| T06 恢复 | 25°C | 55% | 500 lx | 已确认告警解除、绿勾 |
| T07 潮湿 | 25°C | 93% | 500 lx | 潮湿预警、黄色叹号 |

「应用输入」可发送自定义温湿光，例如 25°C、55%、50 lx。「暂停发送」用于模拟断流，等待界面提示并出现蓝色横线后，点击「恢复发送」。界面还提供「串口日志」「任务状态」「点阵截图」和「导出 CSV」。

| 正常 | 单项预警 | 严重异常 | 数据断流 |
| :---: | :---: | :---: | :---: |
| <img src="docs/screenshots/matrix-normal.png" width="128" alt="QEMU 正常绿勾"> | <img src="docs/screenshots/matrix-warning.png" width="128" alt="QEMU 预警黄叹号"> | <img src="docs/screenshots/matrix-critical.png" width="128" alt="QEMU 严重异常红叉"> | <img src="docs/screenshots/matrix-stale.png" width="128" alt="QEMU 断流蓝横线"> |

以上四幅图来自 QEMU 点阵帧缓冲。可查看[正常监控画面](docs/screenshots/dashboard-normal.png)、[高温预警画面](docs/screenshots/dashboard-warning.png)和[实际 QEMU 原生窗口](docs/screenshots/qemu-running-window.png)。

## 功能与实现

### 采样、通信与记录

上位机向 QEMU 串口发送带序号的温湿光数据。温度、相对湿度按十分之一单位编码，照度使用整数 lx。固件校验格式和范围，合格数据进采样队列。序号贯穿输入和输出，便于对应原始值、滤波值、分类和告警。

| 帧 | 方向 | 内容 |
| --- | --- | --- |
| S | PC → STM32 | 序号、温度 × 10、相对湿度 × 10、照度 |
| R | STM32 → PC | 序号、tick、原始与滤波值、类别、当前规则、确认规则和等级 |
| M | STM32 → PC | tick、接收／拒绝／完成计数、确认规则、断流和最小空闲栈 |
| E | STM32 → PC | 非法帧或队列满等处理错误 |

固件逐字节返回 ACK 0x06，PC据此控制发送节奏。界面可查询串口收发和导出 CSV。CSV 包含序号、tick、温湿光原值与滤波值、KNN 类别和告警字段。

![实测 USART1 串口日志，展示输入 S、结果 R 和心跳 M](docs/screenshots/uart-acquisition.png)

### 实时任务与滤波

![采样、FreeRTOS 任务和上位机之间的数据流](docs/screenshots/architecture.png)

| FreeRTOS 任务 | 优先级 | 处理职责 |
| --- | ---: | --- |
| CommTask | 4 | USART1 收发、整帧校验、输入入队与输出回传 |
| SensorTask | 3 | 保存最近三帧，对每项数据取中值，保留原值供对照 |
| AnalysisTask | 2 | 定点归一化、KNN 投票和当前阈值掩码计算 |
| AlarmTask | 3 | 连续确认告警、更新事件组和扫描 GPIO 点阵 |
| MonitorTask | 1 | 响应软件定时器，报告处理计数、断流和栈余量 |

四条主队列依次传递 Frame、FilteredFrame、Decision、Result，各可容纳 8 项。心跳队列保留最新一条 Health。SysTick 提供 1,000 tick/s 的配置节拍，监控任务每 1,000 tick 上报一次心跳后供面板读取。

![实测 FreeRTOS 任务与心跳快照](docs/screenshots/freertos-tasks.png)

### KNN 分类与告警

固件将滤波后的温度、湿度和光照归一化到 0–1024，计算与标注参考样本的平方欧氏距离，取最近 5 条投票。票数相同时选择有更近邻居的类别。类别包括正常、高温、干燥、潮湿及低光照。

数据由固定随机种子生成，训练、验证、独立测试分别是 120、100、200 条。验证集上 K=3、5、7 的准确率分别是 96%、97%、95%。K=5 在独立合成测试集分对 184/200，准确率 92%。结果用于描述本次合成数据实验。 [模型指标](data/model_metrics.json)

![K 值比较和独立测试混淆矩阵](docs/screenshots/knn-results.png)

告警规则独立计算。温度 ≥32°C、相对湿度 ≤30% 或 ≥85%、照度 ≤100 lx 分别命中高温、干燥、潮湿、低光照。连续三个滤波结果命中相同规则后确认。单项命中显示预警，多项同时命中显示严重异常。T05 可看到 KNN 给出高温主类别，而告警同时显示高温与干燥。距离最后有效帧达到 3,000 个固件节拍时，界面提示断流，点阵用蓝色横线区分链路问题。

### 仿真硬件连接

| 资源 | 工程中的连接与用途 |
| --- | --- |
| STM32L475VG／Cortex-M4F | 运行 FreeRTOS、KNN 和告警逻辑。固件使用 1 MiB Flash 与 96 KiB SRAM1 |
| USART1（PB6 TX、PB7 RX，AF7） | QEMU 将串口接到子进程标准输入输出，PC 与 STM32 在此双向传输采样和结果 |
| GPIOA/B/C 与 DM163 | 行信号 ROW0–ROW7 依次为 PB2、PA15、PA2、PA7、PA6、PA5、PB0、PA3。控制信号连接 PA4（SIN）、PB1（DCK）、PC3（RST_B）、PC4（LAT_B）、PC5（SELBK） |
| SysTick | 维护 FreeRTOS 节拍，软件定时器据此触发上报 |
| QEMU QMP | 上位机通过 Windows 命名管道请求点阵帧缓冲截图 |

采样由 PC 模拟。QEMU 的 b-l475e-iot01a 板型承载串口和点阵联调，虚拟板边界见官方说明。 [QEMU B-L475E-IOT01A](https://www.qemu.org/docs/master/system/arm/b-l475e-iot01a.html)

## 自动验收

执行 .\project.cmd verify 后，终端应显示 FreeRTOS 启动行和 PASS 11/11。本项目实测 43 帧有效样本与独立的 Python 参考计算逐帧一致，拒绝 3 条无效帧。T09 中，单次 79.0°C 温度尖峰经过中值滤波后仍为 25.0°C。T10、T11 验证断流及恢复。 [本次结果 JSON](docs/verification/test-results.json) · [逐帧数据 CSV](docs/verification/sample-results.csv)

![Windows 终端实测 11 项验收通过](docs/screenshots/terminal-verification.png)

## 工程目录

```text
src/                    STM32 启动、串口、滤波、KNN、告警与点阵
pc/                     Python 上位机、串口／QMP 连接、模型和自动验收
config/                 FreeRTOS 内核配置
cmake/、linker/         交叉编译配置与 STM32L475 链接脚本
data/                   可复现的合成数据和模型指标
third_party/            FreeRTOS Kernel V11.3.3 及 ARM_CM4F 移植层
docs/screenshots/       随仓库发布的运行截图与示意图
docs/verification/      发布时保存的测试结果
build/、evidence/       本地生成的固件、日志和截图
```

## 许可证

项目使用 [MIT 许可证](LICENSE)。随附 [FreeRTOS Kernel](https://github.com/FreeRTOS/FreeRTOS-Kernel/releases/tag/V11.3.3) 源码遵循其 [MIT 许可证](third_party/FreeRTOS-Kernel/LICENSE.md)。
