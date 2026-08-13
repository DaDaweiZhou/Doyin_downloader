"""工具函数：文件命名清洗、目录创建、ffmpeg 检测、Cookie 转换。"""
import json
import os
import re
import shutil
from pathlib import Path

from yt_dlp.utils import sanitize_filename as _yt_sanitize


INVALID_CHARS = r'[\\/:*?"<>|\r\n]+'
RESERVED_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


def sanitize_filename(name: str) -> str:
    """清洗文件名中的非法字符，并处理 Windows 保留名。"""
    name = _yt_sanitize(name, restricted=False)
    name = re.sub(INVALID_CHARS, "_", name)
    name = name.strip(" .")
    if not name:
        name = "video"
    stem = Path(name).stem
    if stem.upper() in RESERVED_NAMES:
        name = f"_{name}"
    return name[:200]


def unique_filename(path: Path) -> Path:
    """同名文件自动去重，追加 (1)、(2) 序号，避免覆盖。"""
    if not path.exists():
        return path
    stem = path.stem
    suffix = path.suffix
    parent = path.parent
    counter = 1
    while True:
        candidate = parent / f"{stem} ({counter}){suffix}"
        if not candidate.exists():
            return candidate
        counter += 1


def unique_stem(directory: Path, base: str) -> str:
    """返回目录中不冲突的基底名（考虑不同扩展名），冲突时追加 (1)、(2)。"""
    if not directory.exists():
        return base
    taken = {p.stem for p in directory.iterdir() if p.is_file()}
    if base not in taken:
        return base
    counter = 1
    while f"{base} ({counter})" in taken:
        counter += 1
    return f"{base} ({counter})"


def ensure_download_dir(directory: Path) -> Path:
    """确保下载目录存在并返回。"""
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def check_ffmpeg() -> bool:
    """检测系统是否安装了 ffmpeg。"""
    return shutil.which("ffmpeg") is not None


def ffmpeg_install_guide() -> str:
    """返回各平台 ffmpeg 安装指引。"""
    lines = [
        "未检测到 ffmpeg，音视频合并将不可用。请按平台安装：",
        "  Windows: winget install Gyan.FFmpeg  或  choco install ffmpeg",
        "  macOS:   brew install ffmpeg",
        "  Linux:   sudo apt install ffmpeg   (Debian/Ubuntu)",
        "           sudo dnf install ffmpeg   (Fedora)",
        "安装后请确保 ffmpeg 在 PATH 中，然后重新运行本程序。",
    ]
    return os.linesep.join(lines)


def convert_json_cookies(json_path: Path, out_path: Path) -> bool:
    """将 Cookie-Editor 导出的 JSON Cookie 转为 Netscape 格式。

    返回是否转换成功（文件有效且写出）。
    """
    try:
        data = json.loads(json_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not isinstance(data, list):
        return False

    lines = ["# Netscape HTTP Cookie File"]
    for cookie in data:
        if not isinstance(cookie, dict):
            continue
        domain = str(cookie.get("domain", "")).strip()
        name = str(cookie.get("name", "")).strip()
        if not domain or not name:
            continue
        value = str(cookie.get("value", ""))
        path = str(cookie.get("path", "/")) or "/"
        include_subdomains = "TRUE" if domain.startswith(".") else "FALSE"
        secure = "TRUE" if cookie.get("secure") else "FALSE"
        expires = cookie.get("expirationDate")
        try:
            expires = str(int(float(expires)))
        except (TypeError, ValueError):
            expires = "0"
        lines.append("\t".join([domain, include_subdomains, path, secure, expires, name, value]))

    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return True
