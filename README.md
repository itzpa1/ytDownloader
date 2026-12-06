<div align="center">

![ytDownloader logo](./icon_64x64.png)

# ytDownloader

A simple local web app to download online videos, convert video files to audio, and inspect media metadata using yt-dlp and FFmpeg.

[![GitHub Stars](https://img.shields.io/github/stars/itzpa1/ytDownloader?style=flat)](https://github.com/itzpa1/ytDownloader/stargazers)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)
[![MIT License](https://img.shields.io/badge/license-MIT-green)](./LICENSE)

</div>

Everything runs locally on your machine at `http://127.0.0.1:8000` with a clean dark UI.

## ✨ What it does

- **Media Downloader**: Save MP4 videos in your preferred resolution (merged with FFmpeg) or extract audio as MP3, M4A, or WAV with live progress, speed, and ETA.
- **Video to Audio Converter**: Drag and drop a video file, or pick an entire folder (`.mp4`, `.mkv`, `.avi`, `.mov`) to batch convert everything at once. Defaults to 16kHz mono PCM WAV (`ffmpeg -i input.mp4 -vn -ac 1 -ar 16000 -c:a pcm_s16le`), which works great for Whisper and transcription, and also supports MP3, AAC, M4A, FLAC, and OGG.
- **Metadata Viewer**: Paste any supported video, Shorts, channel, or playlist URL to see views, likes, comments, duration, tags (with one-click copy), thumbnails, chapters, description, and raw JSON.
- **Downloads Library**: View your saved files in list or grid mode, play audio and video right in the browser, download, or delete them.

## 🚀 Quick Start (Windows)

```powershell
git clone https://github.com/itzpa1/ytDownloader.git
cd ytDownloader
.\run.bat
```

You can also just double-click `run.bat`. On the first run, it checks your system for Python, FFmpeg, and the required Python packages, offers to install anything missing via `winget` or `pip`, creates a shortcut on your Desktop, and opens the app in your browser.

## 🛠️ Manual Setup

Make sure you have Python 3.10+ and FFmpeg installed, then run:

```powershell
pip install -r requirements.txt
python main.py
```

Open `http://127.0.0.1:8000` in your browser.

## 📁 Project Files

```text
ytDownloader/
├── main.py             FastAPI backend with yt-dlp and FFmpeg
├── index.html          Dark-themed web UI
├── run.bat             Windows setup check and launcher
├── requirements.txt    Python dependencies
├── icon.ico            Desktop shortcut icon
├── icon_64x64.png      App logo and favicon
├── downloads/          Saved media files (ignored by git)
└── LICENSE             MIT License
```

## 📦 Tested Versions

| Component | Version |
| :--- | :--- |
| Python | `3.14.7` |
| FFmpeg (`Gyan.FFmpeg.Essentials`) | `9.0.2` |
| yt-dlp | `2026.08.19` |
| FastAPI | `0.141.1` |
| Uvicorn | `0.52.4` |
| python-multipart | `0.0.32` |

## 🔧 Troubleshooting

- **Download fails or returns 403**: Update `yt-dlp` to the newest version with `pip install -U yt-dlp`.
- **FFmpeg not found right after installing**: Close and reopen your terminal or run `run.bat` again.

## ⭐ Support

If this tool saved you time, please consider giving the project a [star on GitHub](https://github.com/itzpa1/ytDownloader).

## ⚠️ Disclaimer

This project is intended for personal, educational, and authorized use only (such as downloading your own content, public domain media, or Creative Commons material). You are responsible for following copyright laws and the Terms of Service of any platform you use this tool with. The author is not responsible for any misuse.

## 📄 License

[MIT License](./LICENSE). Copyright © 2026 [itzpa1](https://github.com/itzpa1)
