# PYNQ-Z2 数字八音盒

基于 Zynq-7000 的八声部数字八音盒，支持电脑点播、SD 卡离线 MIDI 播放，以及双键节奏游戏。

这是一个已完成并经过上板测试的个人课程实验。项目将电脑端网页、Cortex-A9 裸机程序、FPGA 音色合成和 HDMI 显示整合在同一套系统中；本仓库用于保存最终工程和复现方法。

![数字八音盒实物演示](docs/images/setup.jpg)

## 能做什么

- **电脑点播**：本地网页导入 MIDI，通过 USB 串口上传乐谱；支持 WAV、FLAC、OGG、MP3 的实验性音频转谱与 MIDI 导出。
- **八声部合成**：FPGA 合成金属音板音色，支持和弦、长音保持和释音，通过 I²S 与板载 ADAU1761 输出 48 kHz 音频。
- **离线播放**：扫描 FAT16/FAT32 SD 卡中的 `MUSIC` 目录，支持播放、暂停、选曲、顺序播放和单曲循环。
- **HDMI 可视化**：1280×720、60 Hz，显示音符、曲名、进度、中文提示和设置弹窗。
- **节奏游戏**：从 MIDI 自动生成舒缓双键谱面，保留完整伴奏；支持短按、长按、双键、暂停、结算和 SD 卡最高分保存。

## 实际画面

以下为实验报告中的板端实测画面。

| MIDI 播放器 | 双键节奏游戏 |
| --- | --- |
| ![板端播放器](docs/images/player-board.jpg) | ![板端音游](docs/images/game-board.jpg) |

电脑端操作界面：

![电脑端网页播放器](docs/images/pc-player.png)

## 系统结构

电脑端负责文件导入、音频转谱和串口上传；PS 负责 MIDI 解析、音符调度、SD 文件系统和游戏计分；PL 负责八声部音色、I²S 发送和 HDMI 画面绘制。

![系统连接关系](docs/images/architecture.png)

## 硬件与环境

| 项目 | 配置 |
| --- | --- |
| 开发板 | PYNQ-Z2，xc7z020clg400-1 |
| FPGA 与嵌入式工具 | Vivado 2025.2、Vitis Unified 2025.2 |
| 板端软件 | Cortex-A9，standalone 裸机 C |
| 电脑端 | Windows x64，Python 3.12，本地网页 |
| 外设 | HDMI 显示器、耳机或音箱、USB-JTAG/串口、FAT16/FAT32 SD 卡 |

声音从开发板 **HP/MIC** 接口输出。HDMI 用于画面显示。

## 从哪里开始

1. 阅读 [运行与操作说明](docs/QUICKSTART.md)，准备开发板和电脑端环境。
2. 用 Vivado 打开 `Vivado/project_5/project_5.xpr`；用 `Vitis/build.py` 在新工作区恢复板端应用。
3. 在 `PC` 目录安装依赖，运行 `start.cmd` 打开本地网页。
4. 将自己的 MIDI 放入 SD 卡根目录 `MUSIC` 文件夹，或运行 `python tests/generate_fixtures.py --output SD/MUSIC` 生成测试音阶。

实测使用 **JTAG 加载硬件和应用，SD 卡保存曲库和成绩**。仓库保留配套 XSA，不混入早期测试包中的 `BOOT.BIN`。独立 SD 上电启动不作为本次整理版的验证结论。

## 文件结构

```text
Vivado/project_5/       最终硬件工程、Block Design、RTL、引脚与时钟约束
Vitis/hw/              最终工程导出的 XSA，内含对应比特流
Vitis/musicbox_app/src/ Cortex-A9 应用、MIDI、SD、音游和显示场景代码
Vitis/build.py         在新工作区创建平台并构建应用
PC/                    本地网页、Python 后端、音频转谱模型及依赖说明
SD/MUSIC/              SD 曲库放置位置与清单示例
tests/                 软件回归测试和自动生成的测试乐谱
sim/                   HDMI 寄存器与画面渲染测试
scripts/               RTL 测试入口
docs/                  上板照片、说明、验证记录与第三方声明
```

## 验证与限制

原实验完成了电脑串口点播、SD 播放和板端音游测试，实际结算数据和时序截图见 [验证记录](docs/VALIDATION.md)。本次整理另提供无需板卡的回归入口：

```bash
python tests/run_host.py
```

需要 Python 3.12 和 GCC；Windows 可用 `--cc` 指定 MinGW GCC。GitHub Actions 配置仅运行软件回归，RTL 仿真需本地 Vivado。

音频转谱属于实验功能，识别结果随原曲配器和录音质量变化。音源最多同时发出八个声部；板端 MIDI 存在文件大小、音符数量和格式限制，具体见运行说明。

## 开发与使用说明

实验由本人独立完成，开发过程使用 Codex 辅助方案整理、代码编写、调试与文档工作；曲目试听、硬件下载、按键操作和整机验证由本人实际完成。项目以完成的学习实验归档，后续更新按个人时间安排。

仓库保留了 Basic Pitch 模型、字体与 AMD/FatFs 代码的原有声明，见 [第三方来源](THIRD_PARTY_NOTICES.md)。原演示音乐及音频文件未随整理版分发。本项目作为公开的个人实验归档；项目自有代码的开源许可证尚未选择。
