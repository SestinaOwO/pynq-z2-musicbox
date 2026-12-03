# 仓库整理与后续发布

建议仓库名：`pynq-z2-musicbox`。

建议简介：

> 基于 PYNQ-Z2 的八声部数字八音盒，支持 MIDI 点播、SD 离线播放、HDMI 可视化与双键节奏游戏。

可选主题：`fpga`、`zynq`、`pynq-z2`、`verilog`、`midi`、`musicbox`、`rhythm-game`、`embedded-c`。

## 这份归档包含什么

最终提交版的 Vivado 工程、Vitis 应用和配套 XSA、电脑端及转谱模型；另补入上板照片、操作说明、第三方声明、原有测试的独立入口和软件回归配置。

核心文件的摘要记录在 `source-manifest.json`；整理时未修改最终提交包的硬件、应用和电脑端源码。源文件夹仍保留在原位置，本目录是独立副本。

原始课程报告包含学号、联系电话、邮箱等信息，未随包复制。历史备份、编译缓存、约 933 MiB 的原视频、第三方音乐文件，以及与最终硬件不同的旧启动文件也未纳入。

## 上传为公开仓库

已决定使用 Public 公开归档；本地整理完成，尚未创建远程仓库或上传。项目自有代码的开源许可证仍待选择。

1. 在 GitHub 右上角点击 `+` → `New repository`，或者打开 `https://github.com/new`。
2. 仓库名填 `pynq-z2-musicbox`，填写上方简介，选择 `Public`。README、.gitignore、License 的自动添加选项均保持关闭，本包已提供前两项。
3. 点击 `Create repository`。在空仓库页面选择 `uploading an existing file`。
4. 解压整理好的 ZIP，进入其中的 `pynq-z2-musicbox` 文件夹。网页上传分两批进行：第一批拖入 `PC`、`Vitis`、`Vivado` 三个文件夹，共 91 个文件；上传完成后填写提交说明 `Add final musicbox project`，点击 `Commit changes`。
5. 在仓库点击 `Add file` → `Upload files`，拖入剩余所有文件和文件夹，共 39 个文件；填写 `Add documentation and tests` 并提交。第二批包含以点开头的 `.github`、`.gitignore`、`.gitattributes`，请一起保留。
6. 最终首页应直接显示 `README.md`，同级可见 `PC`、`Vitis`、`Vivado`、`docs` 等文件夹，下面显示项目介绍和照片。不要把外层文件夹或整个 ZIP 当作唯一文件上传。

网页上传使用从 ZIP 解压的内容即可，ZIP 内没有本地 `.git` 数据。分两批可控制每次上传文件数量。希望他人自由复用自有代码时，再选定许可证并明确第三方例外。

`.gitignore` 会排除生成文件、运行环境、个人导入的曲目与 SD 成绩。`Vitis/hw/musicbox_rhythm_v13.xsa` 和转谱 ONNX 模型是刻意保留的复现材料，可直接存入普通 Git，当前文件大小无需 Git LFS。

项目文件夹已初始化本地 Git，文件已暂存，尚未写入首次提交，避免替本人设定提交者姓名和邮箱。也可使用 GitHub Desktop 的“Add local repository”完成首次提交和发布，或按空仓库页面给出的 Git 指令推送。若选择网页上传，日后改用 Git 或 GitHub Desktop 时，从 GitHub 克隆仓库即可接续网页创建的提交历史。

本地文件夹和压缩包中的项目文件一致；压缩包不包含 Git 元数据和本次测试生成物。原始项目目录设置为保留字节，防止 Git 自动转换换行影响来源摘要。
