"""Preview and copy media into dated event folders; never modify the source."""
from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import date
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

IMAGE = set(".jpg .jpeg .png .tif .tiff .nef .arw .cr2 .cr3 .dng .raf .heic .webp".split())
VIDEO = set(".mp4 .mov .mts .m2ts .mkv .avi .m4v .mpg .mpeg .vob".split())
SIDE = set(".xmp .modd .lrf".split())
MEDIA = IMAGE | VIDEO
CHUNK = 4 * 1024 * 1024


def is_link(path):
    try:
        s = path.lstat()
        return path.is_symlink() or bool(getattr(s, "st_file_attributes", 0) & 0x400)
    except FileNotFoundError:
        return False


def check_path(path):
    if any(is_link(p) for p in (path, *path.parents)):
        raise ValueError(f"不接受符号链接或重解析点：{path}")


def day(value):
    m = re.search(r"(?<!\d)((?:19|20)\d\d)[:.\-](\d{1,2})[:.\-](\d{1,2})(?!\d)", str(value))
    try:
        return date(*map(int, m.groups())).isoformat() if m else None
    except ValueError:
        return None


def safe_name(value):
    value = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(value)).strip(" .") or "_"
    if re.fullmatch(r"(?i)(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?", value):
        value = "_" + value
    return value[:105].rstrip(" .")


def camera_name(value):
    x = str(value or "").strip()
    x = re.sub(r"(?i)^NIKON CORPORATION\s*", "", x)
    x = re.sub(r"(?i)^NIKON\s+Z\s*F$", "Nikon Zf", x)
    x = re.sub(r"(?i)^(?:SONY\s+)?ILCE-6000$", "Sony a6000", x)
    return safe_name(x) if x else None


def metadata(path, ffprobe=None):
    d = model = None
    if path.suffix.lower() in VIDEO:
        if ffprobe:
            try:
                p = subprocess.run([ffprobe, "-v", "error", "-show_entries",
                     "format_tags=creation_time,make,model,com.apple.quicktime.model,com.apple.quicktime.creationdate",
                     "-of", "json", str(path)], capture_output=True, encoding="utf-8",
                     timeout=15, check=True)
                t = {k.lower(): v for k, v in json.loads(p.stdout).get("format", {}).get("tags", {}).items()}
                d = day(t.get("com.apple.quicktime.creationdate") or t.get("creation_time"))
                model = camera_name(t.get("com.apple.quicktime.model") or t.get("model"))
            except (OSError, ValueError, subprocess.SubprocessError):
                pass
    else:
        try:
            from PIL import Image
            with Image.open(path) as im:
                ex = im.getexif()
                model = camera_name(ex.get(272))
                d = day(ex.get_ifd(34665).get(36867) or ex.get(36867))
        except Exception:
            pass
        if path.suffix.lower() in {".nef", ".tif", ".tiff", ".dng", ".arw", ".cr2"} and not (d and model):
            try:
                import tifffile
                with tifffile.TiffFile(path) as tif:
                    tags = tif.pages[0].tags
                    model = model or camera_name(tags.valueof("Model"))
                    ex = tags.valueof("ExifTag")
                    d = d or (day(ex.get("DateTimeOriginal")) if isinstance(ex, dict) else None)
            except Exception:
                pass
    return d, model


def hash_file(path):
    with path.open("rb") as f:
        h = hashlib.sha256()
        for block in iter(lambda: f.read(CHUNK), b""):
            h.update(block)
        return h.hexdigest()


def occupied(path):
    return path.exists() or is_link(path)


def choose_project(src_dir, project_dir, members):
    def conflict(folder):
        check_path(folder)
        for src in members:
            existing = folder / src.name
            check_path(existing)
            if occupied(existing) and (not existing.is_file()
                 or src.stat().st_size != existing.stat().st_size
                 or hash_file(src) != hash_file(existing)):
                return True
        return False
    if not conflict(project_dir):
        return project_dir
    suffix = hashlib.sha256(os.fsencode(src_dir)).hexdigest()[:10]
    alt = project_dir.with_name(project_dir.name + "-来源" + suffix)
    if conflict(alt):
        raise FileExistsError(f"同名文件内容不同，保留两边不动：{alt}")
    return alt


def copy_verified(src, dest):
    check_path(src)
    check_path(dest)
    if occupied(dest):
        if dest.is_file() and hash_file(src) == hash_file(dest):
            return "identical"
        raise FileExistsError(f"不会覆盖：{dest}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    check_path(dest)
    before = src.stat()
    temp = None
    try:
        h = hashlib.sha256()
        with tempfile.NamedTemporaryFile(dir=dest.parent, prefix=".copy-", delete=False) as w:
            temp = Path(w.name)
            with src.open("rb") as r:
                for block in iter(lambda: r.read(CHUNK), b""):
                    w.write(block)
                    h.update(block)
            w.flush()
            os.fsync(w.fileno())
        after = src.stat()
        if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            raise OSError(f"复制时源文件发生变化：{src}")
        if hash_file(temp) != h.hexdigest():
            raise OSError(f"副本校验不一致：{dest}")
        if os.name == "nt":
            temp.rename(dest)  # Windows rename fails if destination exists.
        else:
            os.link(temp, dest)  # Atomic non-overwriting publish on POSIX.
        return "copied"
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def scan(source, excludes, report):
    def on_error(error):
        raise error
    for base, dirs, names in os.walk(source, topdown=True, onerror=on_error, followlinks=False):
        folder = Path(base)
        dirs[:] = sorted(d for d in dirs if d.casefold() not in excludes and not is_link(folder / d))
        yield folder, [folder / n for n in sorted(names) if not is_link(folder / n)]


def organize(source, output, apply=False, excludes=(), ffprobe=None, manifest=False):
    source, output = Path(source).absolute(), Path(output).absolute()
    check_path(source)
    check_path(output)
    source, output = source.resolve(), output.resolve()
    if not source.is_dir() or (output.exists() and not output.is_dir()):
        raise ValueError("源必须是已有目录，目标不得是普通文件。")
    if source == output or source in output.parents or output in source.parents:
        raise ValueError("源目录和目标目录不能重叠，请选择并列目录或不同盘。")
    report = dict(planned=0, bytes=0, copied=0, identical=0, unmatched_sidecars=0, errors=[])
    if manifest:
        report["files"] = []
    exclusions = {x.casefold() for x in excludes}
    groups = defaultdict(list)
    for folder, entries in scan(source, exclusions, report):
        media = [p for p in entries if p.suffix.lower() in MEDIA and p.is_file()]
        if not media and not entries:
            continue
        records = {p: metadata(p, ffprobe) for p in media}
        dates = {d for d, _ in records.values() if d}
        models = {m for _, m in records.values() if m}
        event_name = folder.name
        if folder != source and folder.name.lower() in {"raw", "jpeg", "jpg", "video", "图像", "视频"}:
            event_name = folder.parent.name
        theme = re.sub(r"^(?:19|20)\d{2}[:.\-]\d{1,2}[:.\-]\d{1,2}[\s._\-]*", "", event_name)
        if not theme or theme.lower() in {"dcim", "photos", "pictures", "media"} or re.fullmatch(r"\d+[\w\-]*", theme):
            theme = "主题待确认-" + hashlib.sha256(os.fsencode(folder.relative_to(source))).hexdigest()[:8]
        path_date = next((d for part in reversed((source.name, *folder.relative_to(source).parts)) if (d := day(part))), None)
        fallback_date = path_date or (next(iter(dates)) if len(dates) == 1 else None)
        fallback_model = next(iter(models)) if len(models) == 1 else None
        targets = {}
        by_stem = defaultdict(set)
        for p, (d, m) in records.items():
            category = "图像" if p.suffix.lower() in IMAGE else "视频"
            project = safe_name(f"{d or fallback_date or '日期待确认'}-{m or fallback_model or '器材待确认'}-{theme}")
            targets[p] = output / category / project
            by_stem[p.stem.casefold()].add(targets[p])
        for p in entries:
            if p.suffix.lower() not in SIDE or not p.is_file():
                continue
            partners = by_stem[p.stem.casefold()] or by_stem[Path(p.stem).stem.casefold()]
            if len(partners) == 1:
                targets[p] = next(iter(partners))
            else:
                report["unmatched_sidecars"] += 1
        for p, target in targets.items():
            groups[(folder, target)].append(p)
    for (folder, candidate), members in groups.items():
        report["planned"] += len(members)
        report["bytes"] += sum(p.stat().st_size for p in members)
        try:
            project = choose_project(folder, candidate, members)
            for src in members:
                dest = project / src.name
                status = "preview"
                if apply:
                    status = copy_verified(src, dest)
                    report[status] += 1
                if manifest:
                    report["files"].append(dict(source=str(src.relative_to(source)),
                        destination=str(dest.relative_to(output)), status=status))
        except (OSError, ValueError) as e:
            report["errors"].append(str(e))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", help="一个已确认的个人影像源目录")
    parser.add_argument("--output", required=True, help="与源不重叠的整理目录")
    parser.add_argument("--apply", action="store_true", help="实际复制；默认只预览")
    parser.add_argument("--exclude", action="append", default=[], metavar="DIR", help="排除同名子目录，可重复")
    parser.add_argument("--ffprobe", default=shutil.which("ffprobe"), help="可选的 ffprobe 路径")
    parser.add_argument("--manifest", action="store_true", help="在终端附上相对路径映射；不要公开私人清单")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    try:
        report = organize(args.source, args.output, args.apply, args.exclude, args.ffprobe, args.manifest)
    except (OSError, ValueError) as e:
        parser.exit(1, f"{e}\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if report["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
