# 抖音视频下载器 (Douyin Downloader)

命令行交互式抖音视频下载工具，粘贴链接、按回车即可下载最高清晰度视频。支持 Windows / macOS / Linux。

## 功能特性

- 交互式命令行：粘贴抖音视频链接即下载，支持一次多条（换行/空格分隔）
- 最高清晰度 + 最高码率，音视频自动合并为完整 `.mp4`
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

## 下载产物

- 默认保存到 `./downloads` 目录
- 命名格式：`作者昵称_视频标题.mp4`
