# 运行与操作说明

本说明对应最终提交的八音盒工程。建议把工程放在较短的英文路径，例如 `D:/musicbox`，再使用 Vivado/Vitis，避免 Windows 下生成目录过深。

## 连接开发板

准备 PYNQ-Z2、USB-JTAG 与串口连接、HDMI 显示器、HP/MIC 耳机或音箱，以及 FAT16/FAT32 SD 卡。串口参数为 115200、8N1。

将自己的标准 MIDI 放入 SD 卡根目录的 `MUSIC` 文件夹，建议使用英文 8.3 短文件名。最多扫描 64 首；可选的 `LIST.TXT` 每行写 `文件名|显示标题`，目录中未列入清单的 MIDI 也会补入曲库。

没有现成曲目时，在仓库根目录运行：

```bash
python tests/generate_fixtures.py --output SD/MUSIC
```

再将生成的 `MUSIC` 文件夹复制到卡根目录。这些乐谱是程序生成的琶音、和弦、长音和速度变化测试，不包含原实验演示曲目。

## 恢复 Vivado 工程

1. 使用 Vivado **2025.2** 打开 `Vivado/project_5/project_5.xpr`。
2. 工程目标为 `xc7z020clg400-1`，板卡配置位于同目录 `project_5.board`；Block Design 为 `design_1`，顶层为 `design_1_wrapper`。
3. 如需重新构建，对 Block Design 生成 Output Products，再运行综合、实现与 Generate Bitstream。
4. 重新构建后导出包含比特流的固定 XSA，用它更新 Vitis 硬件平台。仓库 `Vitis/hw/musicbox_rhythm_v13.xsa` 是最终提交版的现成硬件导出。

音频控制器地址为 `0x43C00000`，HDMI 控制器为 `0x43C10000`。不要将旧版硬件和本版应用混用。

## 恢复 Vitis 应用

在已配置 Vitis Unified **2025.2** 的命令行进入 `Vitis` 目录，运行：

```bat
vitis -s build.py D:/mb5_ws
```

末尾参数是新的空工作区。脚本使用包内 XSA 创建 `musicbox_platform` 和 `musicbox_app`，复制应用源文件并编译。它会拒绝覆盖非空工作区；已有工作区请直接在 Vitis 打开。

通过 USB-JTAG 将配套硬件和应用加载到 `ps7_cortexa9_0`。冷启动需正确执行 PS 初始化；在 Vitis 的运行配置中选用与当前 XSA 对应的比特流，再下载并运行 ELF。启动画面依次检查 Codec、AXI、SD。遇到 I²C 音频初始化问题，可结合串口日志检查初始化状态与硬件/软件版本。

本次归档以原实验的 JTAG 方式为准。此前 V13 目录存在另一个比特流版本的 SD 启动文件，未纳入此包。

## 启动电脑端

在 Windows x64、Python 3.12 环境中进入 `PC` 目录，首次执行：

```bat
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
start.cmd
```

以后运行 `start.cmd` 即可。网页仅监听本机 `127.0.0.1`；串口由 Windows 原生接口访问。Basic Pitch ONNX 模型已位于 `PC/audio_engine/vendor/basic_pitch/saved_models/icassp_2022/nmp.onnx`，无需另行下载模型。

先让板卡运行应用、拨 `SW0=0`，再从网页“连接与设置”选择串口。导入 MIDI 或音频后上传并播放。音频转谱可以选择丰富伴奏或旋律优先，并可导出 MIDI 放到 SD 卡。网页沿用 V8 协议名称，板端 V13.1 保留兼容性。

## 板端按键

| 操作 | 播放器 SW0=0 | 音游 SW0=1 |
| --- | --- | --- |
| BTN0 | mode1 刷新 SD；mode2 切换播放方式 | 开始、暂停、继续 |
| BTN1 | 切换 mode1/mode2 | 右判定；暂停/结算时返回选关 |
| BTN2 | mode1 播放/暂停；mode2 ×1/×2 增益 | 左判定；暂停/结算时重开 |
| BTN3 | mode1 下一首；mode2 调耳机音量 | 菜单/暂停/结算时下一首 |
| SW1 | 静音，曲目时间继续 | 静音，曲目及计分时间继续 |
| SW0 | 切入音游选关 | 返回播放器并停止当前曲目 |

mode2 播放方式依次为播完停止、顺序播放、单曲循环。板端耳机音量在 −30 至 −12 dB 之间往返，每次 3 dB。

音游使用左侧青色对应 BTN2、右侧粉色对应 BTN1，四列共用判定线。开始后有约 2 秒准备时间；PERFECT 为 ±80 ms、GOOD 为 ±160 ms，满分 1,000,000。长按需保持到末端；漏按不会提前终止整曲。暂停会冻结音乐与判定时间。

最高分按 MIDI 内容与谱面规则识别，保存在卡根目录 `RG13.DAT`。请保留该文件，并在结算与保存完成后取卡或断电。

## 已知限制

- MIDI 支持 SMF 0/1、PPQN、速度变化和延音踏板；不支持 SMPTE 与格式 2。
- 单文件最大 1 MiB、8192 个音符，时长约 30 分钟，音游还需预留准备时间。
- 音频转谱不是对原音频的无损还原，复杂混音可能产生错音、漏音或额外音符。
- 八声部音源遇到密集配器会受到同时发声数量限制。
- 电脑端串口仅按 Windows 设计；Linux 的软件测试通过不代表 Linux 上位机串口支持。
- 显示器延迟、耳机听感和按键手感取决于实际设备。整理过程未再次连接实体板卡。
