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

# 网页播放器请求抖音详情接口时携带的完整参数。
# 缺少这些参数时，接口只返回最高 720p 的流；带上后可解锁 1080p / 2K / 4K / 原画。
_DOUYIN_DETAIL_QUERY = {
    "device_platform": "webapp",
    "aid": "6383",
    "channel": "channel_pc_web",
    "pc_client_type": "1",
    "version_code": "190500",
    "version_name": "19.5.0",
    "cookie_enabled": "true",
    "screen_width": "1920",
    "screen_height": "1080",
    "browser_language": "zh-CN",
    "browser_platform": "Win32",
    "browser_name": "Chrome",
    "browser_version": "126.0.0.0",
    "browser_online": "true",
    "engine_name": "Blink",
    "engine_version": "126.0.0.0",
    "os_name": "Windows",
    "os_version": "10",
    "cpu_core_num": "16",
    "device_memory": "8",
    "platform": "PC",
    "downlink": "10",
    "effective_type": "4g",
    "round_trip_time": "100",
}


def _patch_douyin_extractor() -> None:
    """给 yt-dlp 的抖音提取器注入完整网页参数，解锁 4K / 原画清晰度。

    原提取器请求详情接口时仅带 aweme_id，被抖音限制为最高 720p；
    且其按 url_key 解析分辨率时只认 `数字+p`（如 1440p），不认 `4k`，
    导致 4K 格式缺失宽高。这里一并修复。
    """
    try:
        from yt_dlp.extractor.tiktok import DouyinIE
        from yt_dlp.utils import ExtractorError, traverse_obj
    except ImportError:
        logger.warning("无法定位抖音提取器，保持 yt-dlp 默认清晰度。")
        return

    if getattr(DouyinIE, "_full_quality_patched", False):
        return

    def _apply_raw_dims(detail: dict, result: dict) -> None:
        """从原始 bit_rate 补齐缺失的宽高（4K 的 url_key 为 `_4k_`，解析不出宽高）。"""
        dims = {}
        video_info = detail.get("video") or {}
        for bitrate in video_info.get("bit_rate") or []:
            gear = bitrate.get("gear_name")
            play_addr = bitrate.get("play_addr") or {}
            width, height = play_addr.get("width"), play_addr.get("height")
            if gear and width and height:
                dims[str(gear)] = (int(width), int(height))
        if not dims:
            return
        for fmt in result.get("formats") or []:
            format_id = str(fmt.get("format_id") or "").split("-")[0]
            if format_id in dims and not (fmt.get("width") and fmt.get("height")):
                fmt["width"], fmt["height"] = dims[format_id]

    def _real_extract_full_quality(self, url):
        video_id = self._match_id(url)
        query = dict(_DOUYIN_DETAIL_QUERY)
        query["aweme_id"] = video_id
        detail = traverse_obj(
            self._download_json(
                "https://www.douyin.com/aweme/v1/web/aweme/detail/",
                video_id,
                "Downloading web detail JSON",
                "Failed to download web detail JSON",
                query=query,
                fatal=False,
            ),
            ("aweme_detail", {dict}),
        )
        if not detail:
            raise ExtractorError(
                "Fresh cookies (not necessarily logged in) are needed",
                expected=not self._get_cookies(self._WEBPAGE_HOST).get("s_v_web_id"),
            )
        result = self._parse_aweme_video_app(detail)
        _apply_raw_dims(detail, result)
        return result

    DouyinIE._real_extract = _real_extract_full_quality
    DouyinIE._full_quality_patched = True
    logger.info("已为抖音提取器启用完整清晰度参数（最高可达 4K/原画）。")


_patch_douyin_extractor()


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
        "format_sort": ["res", "br", "codec", "size"],
        # 抖音 CDN(douyinvod.com) 校验 Referer，缺失会返回 403；同时伪装浏览器 UA
        "http_headers": {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
            ),
            "Referer": "https://www.douyin.com/",
        },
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
