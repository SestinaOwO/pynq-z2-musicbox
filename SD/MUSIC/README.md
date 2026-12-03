# SD 曲库

将自己的标准 MIDI 文件放在此处，再把整个 `MUSIC` 文件夹复制到 FAT16/FAT32 SD 卡根目录。建议英文短文件名，例如 `DEMO.MID`。

可选 `LIST.TXT` 用于标题和排序，每行格式为 `DEMO.MID|My Demo`。未列入清单的曲目仍会被扫描。

可在仓库根目录运行 `python tests/generate_fixtures.py --output SD/MUSIC` 生成四段测试乐谱。生成文件默认不提交到 Git。原实验第三方演示曲目未随包提供。
