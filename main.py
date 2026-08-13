"""抖音视频下载器 — CLI 入口与交互循环。"""
import logging
import re
import sys
from pathlib import Path

from downloader import download_batch
from downloader import COOKIE_HINT, cookies_configured
from utils import check_ffmpeg, ffmpeg_install_guide

try:
    # 仅在管道/重定向（非交互控制台）时强制 UTF-8，避免 Windows GBK 控制台乱码
    if not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stdin.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, ValueError):
    pass

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)

BANNER = r"""
   ____                    __
  / __ \  ____  ____ ___  / /_  ____
 / / / / / __ \/ __ `/ _ \/ __ \/ __ \
/ /_/ / / /_/ / /_/ /  __/ / / / /_/ /
\____/  \____/\__, /\___/_/ /_/\____/
             /____/   抖音视频下载器
"""

HELP_TEXT = """\
可用命令:
  <链接>         下载视频，多条链接用换行或空格分隔
  help           显示本帮助
  q / quit / exit 退出程序

说明:
  - 支持抖音分享链接、短链(v.douyin.com/...)及完整 URL
  - 支持用户主页链接，批量下载该用户全部作品
  - 自动选择最高画质与码率，音视频合并为 .mp4
  - 默认保存到 ./downloads

Cookie 配置(抖音接口需要):
  - 项目目录放置 cookie.json / cookies.json (Cookie-Editor JSON 格式)，
    或 cookies.txt (Netscape 格式)，程序自动识别并转换
  - 或设置环境变量 DOUYIN_COOKIES_FILE=/path/to/cookies 指定文件
  - 或设置环境变量 DOUYIN_COOKIES_BROWSER=edge/chrome/firefox
    (需已用该浏览器访问过抖音，且退出浏览器后再运行)
"""

URL_RE = re.compile(r"https?://[^\s]+", re.IGNORECASE)


def extract_urls(raw: str) -> list:
    """从输入中提取去重后的 URL 列表。"""
    urls = URL_RE.findall(raw)
    seen = set()
    result = []
    for url in urls:
        if url not in seen:
            seen.add(url)
            result.append(url)
    return result


def parse_input(raw: str) -> tuple:
    """解析用户输入，返回 (action, args)。

    action: 'download' | 'help' | 'quit' | 'skip'
    """
    text = raw.strip()
    if not text:
        return "skip", []
    lower = text.lower()
    if lower in ("q", "quit", "exit"):
        return "quit", []
    if lower == "help":
        return "help", []
    urls = extract_urls(text)
    if not urls:
        return "skip", []
    return "download", urls


def report(results: list) -> None:
    """汇总打印下载结果。"""
    ok = [r for r in results if r.status == "success"]
    failed = [r for r in results if r.status != "success"]
    print()
    for r in ok:
        print(f"  [成功] {r.filename}")
    for r in failed:
        print(f"  [失败] {r.message}")
    print(f"\n  合计 {len(results)} 个任务: 成功 {len(ok)} 个, 失败 {len(failed)} 个")


def main() -> None:
    print(BANNER)
    if not check_ffmpeg():
        logger.warning(ffmpeg_install_guide())
    if not cookies_configured():
        logger.warning("未检测到 Cookie 配置，抖音接口可能拒绝访问。输入 help 查看配置方法。")
    download_dir = Path("./downloads")
    while True:
        try:
            raw = input("请粘贴抖音视频链接 (多条用空格/换行分隔, q 退出): ")
        except (EOFError, KeyboardInterrupt):
            print("\n再见!")
            break

        action, args = parse_input(raw)
        if action == "quit":
            print("再见!")
            break
        if action == "help":
            print(HELP_TEXT)
            continue
        if action == "skip":
            print("未识别到有效链接，输入 help 查看帮助。")
            continue

        print(f"共 {len(args)} 个任务，开始下载...")
        results = download_batch(args, download_dir)
        report(results)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n程序已中断。")
        sys.exit(130)
