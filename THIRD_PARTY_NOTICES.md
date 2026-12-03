# 第三方来源与分发说明

本项目的个人实验代码与第三方组件具有不同的来源。原有版权头和许可文件均保留；此文不替代各组件的完整许可，也不向它们重新授予许可。

| 组件 | 用途与位置 | 声明 |
| --- | --- | --- |
| Spotify Basic Pitch | `PC/audio_engine/vendor/basic_pitch/` 的 ONNX 模型 | 同目录 `LICENSE`（Apache 2.0）与 `NOTICE` |
| DejaVu Sans Mono | 内嵌 FPGA 点阵字库中的 ASCII 和音乐符号 | `Vivado/project_5/rtl/font_licenses/LICENSE_DEJAVU.txt` |
| Noto Sans SC | 内嵌 FPGA 中文点阵子集 | 同目录 `LICENSE_NOTO.txt` 与 `OFL.txt` |
| FatFs R0.15a，ChaN | `Vitis/musicbox_app/src/v11_ff.c`、`ff.h` 等 | 保留文件头中的分发条件和免责声明 |
| AMD/Xilinx 嵌入式代码与模板 | FatFs SD glue、Vitis CMake 模板及相关头文件 | 原文件版权头、SPDX 标记；附本机 2025.2 发行包的 `docs/licenses/AMD-embeddedsw.txt` 完整声明汇总 |
| TUL PYNQ-Z2 板卡定义 | `Vivado/project_5/project_5.board/pynq-z2/` | 保留原始厂商元数据，用于还原工程的板卡配置 |
| AMD 硬件导出 | `Vitis/hw/musicbox_rhythm_v13.xsa` | 包含生成硬件及 PS 初始化文件；内部原有声明保留 |

Python 运行依赖通过 `PC/requirements.txt` 安装，不在本仓库打包它们的安装环境。Vivado/Vitis 工具及其 IP、BSP 依照厂商条款使用，不作为本人的原创软件分发。

## 音乐与影像

原实验使用过第三方 MIDI 与音频进行试听和验证。整理版不分发这些音乐文件；图片中出现的曲名仅为原实验状态记录。`tests/generate_fixtures.py` 可生成不依赖原演示曲目的测试乐谱。

照片、截图和系统示意图摘自本人的实验材料。原始课程报告含个人联系信息，未加入此仓库；大体积演示视频也未加入。

## 项目自有内容

本项目作为公开的个人实验归档，尚未选择项目自有内容的开源许可证。保留现有权利，后续如决定允许他人复用，再明确添加适用范围清楚的许可证。第三方组件继续适用其各自条款。
