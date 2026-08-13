"""下载核心：封装 yt-dlp，支持单视频 / 批量下载与实时进度。"""
import logging
import os
import re
import sys
import threading
from dataclasses import dataclass
from pathlib import Path

import yt_dlp

from utils import (
    check_ffmpeg,
    convert_json_cookies,
    ensure_download_dir,
    sanitize_filename,
    unique_stem,
)

logger = logging.getLogger(__name__)

COOKIE_HINT = (
    "抖音接口需要有效 Cookie。可任选一种方式提供：\n"
    "  1. 在项目目录放置 cookies.txt（用浏览器插件如 Get cookies.txt 从 douyin.com 导出）\n"
    "  2. 设置环境变量 DOUYIN_COOKIES_FILE=/path/to/cookies.txt 指定文件路径\n"
    "  3. 设置环境变量 DOUYIN_COOKIES_BROWSER=edge（或 chrome/firefox），"
    "自动读取已登录抖音的浏览器 Cookie\n"
)

DEFAULT_COOKIE_FILE = Path("cookies.txt")
JSON_COOKIE_FILES = (Path("cookie.json"), Path("cookies.json"))


def _ensure_netscape_cookie_file(path: Path) -> Path | None:
    """若为 JSON Cookie 文件则转换为 Netscape 格式，返回可用的 cookies 文件路径。"""
    if not path.is_file():
        return None
    if path.suffix.lower() == ".json":
        out = path.parent / "cookies.txt"
        if convert_json_cookies(path, out):
            return out
        return None
    return path


def resolve_cookie_opts() -> dict:
    """根据配置解析 Cookie 相关 yt-dlp 选项。

    优先级：环境变量 > JSON 文件（自动转换并覆盖 cookies.txt）> 已有 cookies.txt > 浏览器。
    """
    env_file = os.environ.get("DOUYIN_COOKIES_FILE")
    cookie_file = _ensure_netscape_cookie_file(Path(env_file)) if env_file else None
    if cookie_file is None:
        for candidate in JSON_COOKIE_FILES:
            cookie_file = _ensure_netscape_cookie_file(candidate)
            if cookie_file is not None:
                break
    if cookie_file is None:
        cookie_file = _ensure_netscape_cookie_file(DEFAULT_COOKIE_FILE)
    if cookie_file is not None:
        return {"cookiefile": str(cookie_file)}

    browser = os.environ.get("DOUYIN_COOKIES_BROWSER")
    if browser:
        return {"cookiesfrombrowser": (browser, None, None, None)}
    return {}


def cookies_configured() -> bool:
    """是否已配置 Cookie。"""
    return bool(resolve_cookie_opts())

USER_PAGE_RE = re.compile(
    r"(?:https?://)?(?:www\.|m\.)?(?:v\.)?douyin\.com/(?:user/)?@?[A-Za-z0-9_\-]+/?$",
    re.IGNORECASE,
)
USER_ID_RE = re.compile(r"douyin\.com/user/([0-9]+)", re.IGNORECASE)


@dataclass
class DownloadStats:
    """一次任务的下载统计。"""

    url: str
    status: str = "pending"  # pending / success / failed
    filename: str = ""
    message: str = ""


def human_bytes(num: float) -> str:
    """将字节数转换为可读字符串。"""
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if abs(num) < 1024.0 or unit == "TiB":
            return f"{num:.1f} {unit}"
        num /= 1024.0
    return f"{num:.1f} B"


class ProgressPrinter:
    """实时刷新单行进度，支持批量序号前缀。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._active = False

    def start(self) -> None:
        self._active = True

    def stop(self) -> None:
        with self._lock:
            self._active = False
            sys.stdout.write("\r\033[K")
            sys.stdout.flush()

    def _write(self, line: str) -> None:
        with self._lock:
            if self._active:
                sys.stdout.write("\r\033[K" + line)
                sys.stdout.flush()

    def status(self, index: int, total: int, text: str) -> None:
        self._write(f"[{index}/{total}] {text}")

    def progress(self, index: int, total: int, info: dict) -> None:
        total_bytes = info.get("total_bytes") or info.get("total_bytes_estimate") or 0
        downloaded = info.get("downloaded_bytes") or 0
        percent = downloaded / total_bytes * 100.0 if total_bytes else 0.0
        speed = info.get("speed")
        eta = info.get("eta")
        speed_s = f"{human_bytes(speed)}/s" if speed else "?"
        eta_s = f"{eta}s" if eta is not None else "?"
        total_s = human_bytes(total_bytes) if total_bytes else "?"
        down_s = human_bytes(downloaded)
        line = (
            f"[{index}/{total}] {percent:6.1f}%  "
            f"{down_s} / {total_s}  {speed_s}  ETA {eta_s}"
        )
        self._write(line)


def _is_user_page(url: str) -> bool:
    """判断链接是否为抖音用户主页。"""
    return bool(USER_ID_RE.search(url)) or bool(USER_PAGE_RE.match(url.strip()))


def _attach_cookie_hint(message: str) -> str:
    """若为抖音 Cookie 相关错误，追加配置指引。"""
    lower = message.lower()
    if "Could not copy" in message and "cookie database" in lower:
        return (
            f"{message}\n无法读取浏览器 Cookie，可能因浏览器正在运行导致数据库被占用。"
            "请先完全退出浏览器，或改用 cookies.txt 方式。\n" + COOKIE_HINT
        )
    if "Fresh cookies" in message or "cookies" in lower:
        if not cookies_configured():
            return f"{message}\n{COOKIE_HINT}"
    return message


def _build_ydl_opts(
    url: str,
    index: int,
    total: int,
    outtmpl: str,
    printer: ProgressPrinter,
    ffmpeg_available: bool,
    final_path: dict,
) -> dict:
    def _progress_hook(d: dict) -> None:
        if d.get("status") == "downloading":
            printer.progress(index, total, d)
        elif d.get("status") == "finished":
            filepath = d.get("filename")
            if filepath:
                final_path["path"] = Path(filepath)

    def _pp_hook(d: dict) -> None:
        if d.get("status") == "finished":
            filepath = d.get("filepath")
            if filepath:
                final_path["path"] = Path(filepath)

    opts = {
        "outtmpl": outtmpl,
        "overwrites": True,
        "noplaylist": not _is_user_page(url),
        "retries": 3,
        "fragment_retries": 3,
        "socket_timeout": 30,
        "concurrent_fragment_downloads": 4,
        "noprogress": True,
        "quiet": True,
        "no_warnings": True,
        "progress_hooks": [_progress_hook],
        "postprocessor_hooks": [_pp_hook],
    }
    opts.update(resolve_cookie_opts())
    if ffmpeg_available:
        opts["format"] = "bestvideo*+bestaudio/best*"
        opts["merge_output_format"] = "mp4"
    else:
        opts["format"] = "best/bestvideo"
    return opts


def _download_one(
    url: str,
    index: int,
    total: int,
    download_dir: Path,
    printer: ProgressPrinter,
    ffmpeg_available: bool,
) -> DownloadStats:
    """下载单个链接并返回结果统计。"""
    stats = DownloadStats(url=url)
    is_user_page = _is_user_page(url)

    if not is_user_page:
        # 1. 先提取元数据，确定命名并做去重
        printer.status(index, total, f"正在解析: {url}")
        meta_opts = {
            "quiet": True,
            "no_warnings": True,
            "noplaylist": True,
            "skip_download": True,
        }
        meta_opts.update(resolve_cookie_opts())
        try:
            with yt_dlp.YoutubeDL(meta_opts) as ydl:
                info = ydl.extract_info(url, download=False)
                if info is None:
                    raise yt_dlp.utils.DownloadError("无法解析链接")
        except yt_dlp.utils.DownloadError as exc:
            stats.status = "failed"
            stats.message = f"解析失败: {exc}"
            stats.message = _attach_cookie_hint(stats.message)
            printer.status(index, total, stats.message)
            return stats
        except Exception as exc:  # noqa: BLE001
            stats.status = "failed"
            stats.message = f"解析失败: {exc}"
            stats.message = _attach_cookie_hint(stats.message)
            printer.status(index, total, stats.message)
            return stats

        title = info.get("title") or "video"
        author = info.get("uploader") or info.get("channel") or "unknown"
        video_id = info.get("id") or url
        base = unique_stem(
            download_dir, sanitize_filename(f"{author}_{title}_{video_id}")
        )
        outtmpl = str(download_dir / f"{base}.%(ext)s")
    else:
        # 主页链接：批量下载全部作品，每个视频独立命名
        outtmpl = str(
            download_dir
            / "%(uploader,channel,uploader_id)s_%(title)s_%(id)s.%(ext)s"
        )

    # 2. 用唯一命名执行下载
    final_path = {"path": None}
    ydl_opts = _build_ydl_opts(
        url, index, total, outtmpl, printer, ffmpeg_available, final_path
    )
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
            if info is None:
                raise yt_dlp.utils.DownloadError("无法解析链接")
            info = ydl.sanitize_info(info)
        path = final_path.get("path")
        if not path:
            path = Path(ydl.prepare_filename(info))
        stats.status = "success"
        stats.filename = path.name
        stats.message = f"完成: {path.name}"
    except yt_dlp.utils.DownloadError as exc:
        stats.status = "failed"
        stats.message = f"下载失败: {exc}"
        stats.message = _attach_cookie_hint(stats.message)
    except Exception as exc:  # noqa: BLE001 - 单任务异常不中断批量
        stats.status = "failed"
        stats.message = f"下载失败: {exc}"
        stats.message = _attach_cookie_hint(stats.message)
    printer.status(index, total, stats.message)
    return stats


def download_batch(urls: list, download_dir: Path) -> list:
    """批量下载链接列表，返回每个链接的统计结果。"""
    ensure_download_dir(download_dir)
    ffmpeg_available = check_ffmpeg()
    if not ffmpeg_available:
        logger.warning("ffmpeg 未检测到，将以单流模式下载（可能无声音）")

    printer = ProgressPrinter()
    printer.start()
    results: list = []
    try:
        for idx, url in enumerate(urls, start=1):
            results.append(
                _download_one(
                    url, idx, len(urls), download_dir, printer, ffmpeg_available
                )
            )
    finally:
        printer.stop()

    return results
