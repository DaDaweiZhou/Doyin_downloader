# 抖音视频下载器 (Douyin Downloader)

命令行交互式抖音视频下载工具，粘贴链接、按回车即可下载最高清晰度视频。支持 Windows / macOS / Linux。

## 功能特性

- 交互式命令行：粘贴抖音视频链接即下载，支持一次多条（换行/空格分隔）
- 最高清晰度 + 最高码率，音视频自动合并为完整 `.mp4`（支持 1080p / 2K / 4K / 原画）
- 实时下载进度（百分比 / 速度 / 剩余时间）
- 支持抖音分享链接、短链（`v.douyin.com/...`）、主页链接批量下载
- 跨平台，无图形界面

## 环境要求

- Python 3.9+
- [ffmpeg](https://ffmpeg.org/)（用于音视频合并）

## 安装

### 1. 安装 ffmpeg

**Windows**（任选其一）：
- 使用包管理器：`winget install Gyan.FFmpeg` 或 `choco install ffmpeg`
- 或从 [ffmpeg 官网](https://ffmpeg.org/download.html) 下载并加入 `PATH`

**macOS**：
```bash
brew install ffmpeg
```

**Linux (Debian/Ubuntu)**：
```bash
sudo apt update && sudo apt install ffmpeg
```

**Linux (Fedora)**：
```bash
sudo dnf install ffmpeg
```

### 2. 安装 Python 依赖

```bash
pip install -r requirements.txt
```

## 使用

```bash
python main.py
```

启动后：

```
请输入抖音视频链接（多条用换行或空格分隔，输入 q 退出）:
> https://v.douyin.com/xxxxxx/
```

输入链接按回车即可开始下载，下载完成后可继续粘贴下一条。

### 命令

| 输入 | 说明 |
|------|------|
| 视频链接 | 下载对应视频，支持多条 |
| 主页链接 | 批量下载该用户全部视频 |
| `help` | 显示帮助 |
| `q` / `quit` / `exit` | 退出 |

## 配置 Cookie（抖音接口必需）

抖音网页接口要求有效 Cookie，否则报错 `Fresh cookies are needed`。

> **重要**：yt-dlp 只认 **Netscape 格式** 的 `cookies.txt`。程序能自动把 Cookie-Editor 的 JSON 转换成 Netscape 格式，所以两种格式都支持。任选其一：

**方式一：Cookie 文件（推荐）**
用浏览器打开 `douyin.com`，通过扩展导出，把文件放到项目目录即可：
- `cookie.json` / `cookies.json`（Cookie-Editor 导出，JSON 格式。程序自动转换为 Netscape 格式的 `cookies.txt`，无需手动处理）
- 或 `cookies.txt`（**Netscape 格式**，如用 Get cookies.txt 扩展导出，可直接使用）

也可通过环境变量指定：`DOUYIN_COOKIES_FILE=C:\path\to\cookies`（JSON 或 Netscape 格式均可）

> 更新 Cookie 时，直接重新导出覆盖 `cookie.json`，程序会自动重新转换。

**方式二：读取浏览器 Cookie**
```bash
# Windows（edge/chrome），需已用该浏览器访问过抖音，并完全退出浏览器后再运行
set DOUYIN_COOKIES_BROWSER=edge
python main.py
```

> 若报错 `Could not copy ... cookie database`，说明浏览器仍在运行，请完全退出后重试。

## 下载产物

- 默认保存到 `./downloads` 目录
- 命名格式：`作者昵称_视频标题_视频ID.mp4`
- 同名文件自动追加 `(1)`、`(2)` 序号，避免覆盖

## 项目结构

```
main.py        入口与交互循环
downloader.py  下载核心（封装 yt-dlp、Cookie 解析、进度显示、批量下载）
utils.py       工具函数（命名清洗、去重、ffmpeg 检测）
requirements.txt  Python 依赖
```
