# 影像整理器 / Media Sorter

**不分析画面，主题完全取自原文件夹名，不接入 Lightroom。** 日期和器材可从元数据读取。

把照片和视频**复制**到新的项目目录。原位置、文件名和文件内容都不改。默认只预览，必须加 `--apply` 才会写目标。

```text
影像整理/
├── 图像/2025-10-02-Nikon Zf-示例晚霞/
└── 视频/2025-10-02-Nikon Zf-示例晚霞/
```

## 用 pip 安装

需要 Python 3.10+。在虚拟环境中从 GitHub 安装（需要 Git，无需 PyPI 同名包）。

```bash
python -m pip install "markusrushb-media-sorter[metadata] @ git+https://github.com/MarkusRushB/media-sorter.git"
media-sorter --help
```

已下载源码时，在仓库根目录运行 `python -m pip install ".[metadata]"`。只按目录整理可改用 `python -m pip install .`。安装后在任意目录都能使用以下命令。

```powershell
media-sorter 'D:\照片源' --output 'D:\影像整理' --manifest
# 核对预览后再执行复制
media-sorter 'D:\照片源' --output 'D:\影像整理' --apply
```

## 直接运行源码

需要 Python 3.10+。建议在虚拟环境安装可选的照片元数据依赖；不装也能按文件夹整理，但识别不到照片内的相机和拍摄日期。视频元数据可用 PATH 中的 FFmpeg/ffprobe，或用 `--ffprobe` 指定路径。

```powershell
python -m pip install -r requirements.txt
python media_sorter.py 'D:\照片源' --output 'D:\影像整理' --manifest
python media_sorter.py 'D:\照片源' --output 'D:\影像整理' --apply
```

日常先挑一个明确的源目录，预览后确认目标空间，再执行复制。源和目标必须分开；不要传入整盘或仓库根目录。可用 `--exclude 目录名` 排除不想处理的子目录，可重复传入。

## 规则

- 日期和器材优先使用照片 EXIF 或视频元数据；缺少时参考源文件夹日期、同一目录内一致的元数据。不把修改时间冒充拍摄时间。视频时间取元数据中的日历日期，不转换时区。
- 主题用原文件夹名，不分析画面；无法确定的字段标为「待确认」。同一天、同器材、同主题的素材可能进入同一个项目。输入目录名相同但代表不同事件时，请先分批预览。
- 仅在同一源目录中能唯一判定目标项目时配对 XMP、MODD、LRF；未配对的文件留在原处，最终报告会计数。识别扩展名不等于一定能解析其元数据。
- SHA-256 核验通过后才落盘；目标中路径和内容完全相同则跳过，遇到不同内容则另作区分，不覆盖现有文件。跳过符号链接和 Windows 重解析点。不要同时运行两个整理进程或在复制期间改动源目录。
- JSON 摘要输出到终端；`--manifest` 可附相对路径清单。日志与清单可能暴露私人活动，不要提交到仓库。没有内置网络上传。不管理 Lightroom 目录，不删除原件；同盘的两个目录不是独立备份。

## 测试

```bash
python -B -m unittest -v
```

测试数据由测试代码临时生成，不包含任何真实媒体。当前测试覆盖执行入口、预览、复制与重跑、同名保护、源目标重叠保护；实际相机格式、盘符权限和 Windows 文件系统仍应先用几张副本试跑。

代码采用 [MIT 许可](LICENSE)。
