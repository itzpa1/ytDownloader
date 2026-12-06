import os
import sys
import uuid
import shutil
import asyncio
import mimetypes
import threading
import subprocess
from pathlib import Path
from typing import Optional, Dict, Any

from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
import uvicorn
import yt_dlp

BASE_DIR = Path(__file__).resolve().parent
DOWNLOADS_DIR = BASE_DIR / "downloads"
DOWNLOADS_DIR.mkdir(exist_ok=True)


def _find_ffmpeg() -> str:
    found = shutil.which("ffmpeg")
    if found:
        return found
    if sys.platform == "win32":
        winget_dir = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Packages"
        if winget_dir.exists():
            for exe in winget_dir.glob("Gyan.FFmpeg*/*/bin/ffmpeg.exe"):
                return str(exe)
    return "ffmpeg"


FFMPEG_PATH = _find_ffmpeg()

app = FastAPI(title="Local YouTube Downloader & Audio Converter")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# In-memory task status storage
tasks: Dict[str, Dict[str, Any]] = {}


def format_bytes(size: Optional[float]) -> str:
    if not size:
        return "0 B"
    for unit in ["B", "KB", "MB", "GB"]:
        if size < 1024.0:
            return f"{size:.1f} {unit}"
        size /= 1024.0
    return f"{size:.1f} TB"


def format_seconds(seconds: Optional[float]) -> str:
    if seconds is None:
        return "--:--"
    m, s = divmod(int(seconds), 60)
    h, m = divmod(m, 60)
    if h > 0:
        return f"{h:02d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


@app.get("/", response_class=HTMLResponse)
async def serve_index():
    index_file = BASE_DIR / "index.html"
    if not index_file.exists():
        raise HTTPException(status_code=404, detail="index.html not found")
    return HTMLResponse(content=index_file.read_text(encoding="utf-8"))


@app.get("/favicon.ico")
async def serve_favicon_ico():
    ico_file = BASE_DIR / "icon.ico"
    if ico_file.exists():
        return FileResponse(path=ico_file, media_type="image/x-icon")
    png_file = BASE_DIR / "icon_64x64.png"
    if png_file.exists():
        return FileResponse(path=png_file, media_type="image/png")
    raise HTTPException(status_code=404, detail="Favicon not found")


@app.get("/favicon.png")
@app.get("/icon_64x64.png")
async def serve_favicon_png():
    png_file = BASE_DIR / "icon_64x64.png"
    if png_file.exists():
        return FileResponse(path=png_file, media_type="image/png")
    raise HTTPException(status_code=404, detail="Favicon not found")


@app.get("/api/system-status")
def get_system_status():
    ffmpeg_found = shutil.which("ffmpeg") is not None or Path(FFMPEG_PATH).is_file()
    return {
        "ffmpeg_available": ffmpeg_found,
        "ffmpeg_path": FFMPEG_PATH,
        "ytdlp_version": yt_dlp.version.__version__,
        "downloads_dir": str(DOWNLOADS_DIR),
    }


@app.get("/api/info")
async def get_video_info(url: str):
    if not url.strip():
        raise HTTPException(status_code=400, detail="URL cannot be empty")

    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "ffmpeg_location": FFMPEG_PATH,
    }

    try:
        loop = asyncio.get_running_loop()

        def extract():
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                return ydl.extract_info(url, download=False)

        info = await loop.run_in_executor(None, extract)

        # Collect available resolutions
        formats = info.get("formats", [])
        resolutions = set()
        for f in formats:
            height = f.get("height")
            if height and height >= 144:
                resolutions.add(height)

        sorted_resolutions = sorted(list(resolutions), reverse=True)

        return {
            "title": info.get("title", "Unknown Title"),
            "uploader": info.get("uploader", "Unknown Channel"),
            "duration": info.get("duration", 0),
            "duration_string": format_seconds(info.get("duration")),
            "thumbnail": info.get("thumbnail", ""),
            "view_count": info.get("view_count", 0),
            "resolutions": sorted_resolutions,
            "webpage_url": info.get("webpage_url", url),
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


def _format_upload_date(raw_date: Optional[str]) -> Optional[str]:
    if raw_date and len(raw_date) == 8 and raw_date.isdigit():
        return f"{raw_date[:4]}-{raw_date[4:6]}-{raw_date[6:8]}"
    return raw_date


def _pick_thumbnail(info: dict) -> str:
    if info.get("thumbnail"):
        return info["thumbnail"]
    thumbs = info.get("thumbnails") or []
    if thumbs:
        return thumbs[-1].get("url", "")
    return ""


@app.get("/api/metadata")
async def get_metadata(url: str):
    clean_url = url.strip()
    if not clean_url:
        raise HTTPException(status_code=400, detail="URL cannot be empty")

    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "extract_flat": "in_playlist",
        "playlistend": 30,
        "ffmpeg_location": FFMPEG_PATH,
    }

    try:
        loop = asyncio.get_running_loop()

        def extract():
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(clean_url, download=False)
                return ydl.sanitize_info(info)

        info = await loop.run_in_executor(None, extract)
        if not info:
            raise ValueError("No metadata returned")

        webpage_url = info.get("webpage_url") or clean_url
        info_type = info.get("_type") or "video"
        if info_type == "playlist":
            if "/@" in webpage_url or "/channel/" in webpage_url or "/c/" in webpage_url or "/user/" in webpage_url:
                kind = "channel"
            else:
                kind = "playlist"
        elif "/shorts/" in clean_url or "/shorts/" in webpage_url:
            kind = "short"
        else:
            kind = "video"

        entries_raw = info.get("entries") or []
        entries = []
        for entry in entries_raw:
            if not isinstance(entry, dict):
                continue
            entries.append({
                "id": entry.get("id"),
                "title": entry.get("title") or "Untitled",
                "url": entry.get("url") or entry.get("webpage_url"),
                "duration": format_seconds(entry.get("duration")) if entry.get("duration") else None,
                "view_count": entry.get("view_count"),
            })

        formats_raw = info.get("formats") or []
        format_count = 0
        max_height = 0
        max_fps = 0
        max_width = 0
        for f in formats_raw:
            if not isinstance(f, dict):
                continue
            vcodec = f.get("vcodec") or "none"
            acodec = f.get("acodec") or "none"
            if vcodec == "none" and acodec == "none":
                continue
            format_count += 1
            h = f.get("height") or 0
            w = f.get("width") or 0
            fps_val = f.get("fps") or 0
            if h > max_height:
                max_height = h
                max_width = w
            if fps_val > max_fps:
                max_fps = fps_val

        # Deduplicated thumbnails sorted largest -> smallest
        thumbs_raw = info.get("thumbnails") or []
        seen_thumb_urls = set()
        thumbnails = []
        for t in thumbs_raw:
            if not isinstance(t, dict) or not t.get("url"):
                continue
            t_url = t["url"]
            if t_url in seen_thumb_urls:
                continue
            seen_thumb_urls.add(t_url)
            tw = t.get("width")
            th = t.get("height")
            label = f"{tw}x{th}" if tw and th else (t.get("id") or "thumbnail")
            thumbnails.append({
                "url": t_url,
                "width": tw or 0,
                "height": th or 0,
                "label": label,
            })
        thumbnails.sort(key=lambda x: (x["width"] * x["height"], x["width"]), reverse=True)
        if not thumbnails and info.get("thumbnail"):
            thumbnails.append({"url": info["thumbnail"], "width": 0, "height": 0, "label": "default"})

        subtitles = list((info.get("subtitles") or {}).keys())
        auto_captions = list((info.get("automatic_captions") or {}).keys())

        definition = None
        if max_height >= 2160:
            definition = f"4K ({max_height}p)"
        elif max_height >= 1440:
            definition = f"2K ({max_height}p)"
        elif max_height >= 720:
            definition = f"HD ({max_height}p)"
        elif max_height > 0:
            definition = f"SD ({max_height}p)"

        details_grid = []
        if kind in ("video", "short"):
            details_grid = [
                {"label": "Views", "value": info.get("view_count")},
                {"label": "Likes", "value": info.get("like_count")},
                {"label": "Comments", "value": info.get("comment_count")},
                {"label": "Duration", "value": format_seconds(info.get("duration")) if info.get("duration") is not None else None},
                {"label": "Published", "value": _format_upload_date(info.get("upload_date"))},
                {"label": "Category", "value": ", ".join(info.get("categories") or []) or None},
                {"label": "Definition", "value": definition},
                {"label": "Max FPS", "value": max_fps or None},
                {"label": "Captions", "value": f"Yes ({len(subtitles)} manual, {len(auto_captions)} auto)" if (subtitles or auto_captions) else "No"},
                {"label": "Live Status", "value": info.get("live_status")},
                {"label": "Age Limit", "value": f"{info.get('age_limit')}+" if info.get("age_limit") else "0 (All)"},
                {"label": "Availability", "value": info.get("availability")},
            ]
        else:
            details_grid = [
                {"label": "Subscribers", "value": info.get("channel_follower_count")},
                {"label": "Items", "value": info.get("playlist_count") or len(entries)},
                {"label": "Channel ID", "value": info.get("channel_id") or info.get("id")},
                {"label": "Uploader ID", "value": info.get("uploader_id")},
                {"label": "Availability", "value": info.get("availability")},
                {"label": "Type", "value": kind.upper()},
            ]
        details_grid = [d for d in details_grid if d["value"] is not None and d["value"] != ""]

        fields = {
            "ID": info.get("id"),
            "Type": kind.upper(),
            "Title": info.get("title"),
            "Channel": info.get("channel") or info.get("uploader"),
            "Channel ID": info.get("channel_id") or info.get("uploader_id"),
            "Channel URL": info.get("channel_url") or info.get("uploader_url"),
            "Subscribers": info.get("channel_follower_count"),
            "Max Resolution": f"{max_width}x{max_height}" if max_width and max_height else None,
            "Aspect Ratio": info.get("aspect_ratio"),
            "Language": info.get("language"),
            "Subtitles": ", ".join(subtitles[:15]) + (f" (+{len(subtitles)-15})" if len(subtitles) > 15 else "") if subtitles else None,
            "Auto Captions": f"{len(auto_captions)} languages" if auto_captions else None,
            "Format Count": format_count or None,
            "License": info.get("license"),
            "Webpage URL": webpage_url,
        }
        fields = {k: v for k, v in fields.items() if v is not None and v != ""}

        chapters = [
            {
                "title": c.get("title") or "Chapter",
                "start": format_seconds(c.get("start_time")),
                "end": format_seconds(c.get("end_time")),
            }
            for c in (info.get("chapters") or [])
            if isinstance(c, dict)
        ]

        return {
            "kind": kind,
            "title": info.get("title") or "Untitled",
            "thumbnail": _pick_thumbnail(info),
            "thumbnails": thumbnails,
            "webpage_url": webpage_url,
            "channel": info.get("channel") or info.get("uploader"),
            "channel_url": info.get("channel_url") or info.get("uploader_url"),
            "details_grid": details_grid,
            "fields": fields,
            "description": info.get("description") or "",
            "tags": info.get("tags") or [],
            "chapters": chapters,
            "entries": entries,
            "raw": info,
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


def run_ytdlp_download(task_id: str, url: str, options: dict):
    task = tasks[task_id]
    task["status"] = "downloading"

    def progress_hook(d):
        if d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            downloaded = d.get("downloaded_bytes") or 0
            speed = d.get("speed")
            eta = d.get("eta")

            percent = (downloaded / total * 100) if total > 0 else 0
            speed_str = f"{format_bytes(speed)}/s" if speed else "--"
            eta_str = format_seconds(eta) if eta is not None else "--"

            task["percent"] = round(percent, 1)
            task["speed"] = speed_str
            task["eta"] = eta_str
            task["downloaded"] = format_bytes(downloaded)
            task["total"] = format_bytes(total)
            task["filename"] = os.path.basename(d.get("filename", ""))
        elif d.get("status") == "finished":
            task["status"] = "processing"
            task["percent"] = 99.0
            task["message"] = "Post-processing with FFmpeg..."
            final_file = d.get("filename", "")
            if final_file:
                task["filename"] = os.path.basename(final_file)

    format_type = options.get("format_type", "video")
    resolution = options.get("resolution", "best")
    audio_format = options.get("audio_format", "mp3")
    audio_quality = options.get("audio_quality", "320")

    ydl_opts: Dict[str, Any] = {
        "outtmpl": str(DOWNLOADS_DIR / "%(title)s.%(ext)s"),
        "ffmpeg_location": FFMPEG_PATH,
        "progress_hooks": [progress_hook],
        "quiet": True,
        "no_warnings": True,
        "windowsfilenames": True,
    }

    if format_type == "audio":
        ydl_opts.update({
            "format": "bestaudio/best",
            "postprocessors": [
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": audio_format,
                    "preferredquality": audio_quality,
                }
            ],
        })
    else:
        # Video download
        if resolution == "best" or not resolution:
            fmt = "bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo+bestaudio/best"
        else:
            fmt = f"bestvideo[height<={resolution}][ext=mp4]+bestaudio[ext=m4a]/bestvideo[height<={resolution}]+bestaudio/best[height<={resolution}]/best"

        ydl_opts.update({
            "format": fmt,
            "merge_output_format": "mp4",
        })

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            extracted = ydl.extract_info(url, download=True)
            # Find the actual saved file
            if "requested_downloads" in extracted and extracted["requested_downloads"]:
                saved_path = extracted["requested_downloads"][0].get("filepath")
                if saved_path:
                    task["filename"] = os.path.basename(saved_path)
            elif "filepath" in extracted:
                task["filename"] = os.path.basename(extracted["filepath"])
            elif not task.get("filename"):
                title = extracted.get("title", "download")
                ext = audio_format if format_type == "audio" else "mp4"
                task["filename"] = f"{title}.{ext}"

        task["status"] = "completed"
        task["percent"] = 100.0
        task["message"] = "Download and processing completed successfully!"
    except Exception as e:
        task["status"] = "error"
        task["error"] = str(e)


@app.post("/api/download")
async def start_download(payload: dict):
    url = payload.get("url")
    if not url:
        raise HTTPException(status_code=400, detail="Missing URL")

    task_id = str(uuid.uuid4())
    tasks[task_id] = {
        "task_id": task_id,
        "status": "pending",
        "percent": 0.0,
        "speed": "--",
        "eta": "--",
        "downloaded": "0 B",
        "total": "0 B",
        "filename": "",
        "message": "Initializing...",
        "error": None,
    }

    thread = threading.Thread(
        target=run_ytdlp_download, args=(task_id, url, payload), daemon=True
    )
    thread.start()

    return {"task_id": task_id}


@app.get("/api/progress/{task_id}")
def get_progress(task_id: str):
    task = tasks.get(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    return task


def _build_ffmpeg_audio_cmd(input_path: Path, out_path: Path, output_format: str, bitrate: str) -> list[str]:
    fmt = output_format.lower()
    cmd = [FFMPEG_PATH, "-y", "-i", str(input_path), "-vn"]
    if fmt == "wav":
        cmd.extend(["-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le"])
    elif fmt == "mp3":
        cmd.extend(["-c:a", "libmp3lame", "-b:a", f"{bitrate}k"])
    elif fmt in ("aac", "m4a"):
        cmd.extend(["-c:a", "aac", "-b:a", f"{bitrate}k"])
    elif fmt == "flac":
        cmd.extend(["-c:a", "flac"])
    elif fmt == "ogg":
        cmd.extend(["-c:a", "libvorbis", "-b:a", f"{bitrate}k"])
    else:
        cmd.extend(["-b:a", f"{bitrate}k"])
    cmd.append(str(out_path))
    return cmd


def _unique_output_path(directory: Path, stem: str, suffix: str, ext: str) -> Path:
    safe_suffix = suffix.strip()
    out_path = directory / f"{stem}{safe_suffix}.{ext}"
    counter = 1
    while out_path.exists():
        out_path = directory / f"{stem}{safe_suffix}_{counter}.{ext}"
        counter += 1
    return out_path


def run_ffmpeg_conversion(task_id: str, input_path: Path, output_format: str, bitrate: str, suffix: str = "_16k"):
    task = tasks[task_id]
    task["status"] = "converting"
    task["message"] = f"Converting to {output_format.upper()}..."

    out_path = _unique_output_path(DOWNLOADS_DIR, input_path.stem, suffix, output_format)
    cmd = _build_ffmpeg_audio_cmd(input_path, out_path, output_format, bitrate)

    try:
        subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=True)
        task["status"] = "completed"
        task["percent"] = 100.0
        task["filename"] = out_path.name
        task["message"] = "Conversion finished successfully!"
    except subprocess.CalledProcessError as e:
        task["status"] = "error"
        task["error"] = f"FFmpeg error: {e.stderr[:300] if e.stderr else str(e)}"
    except Exception as e:
        task["status"] = "error"
        task["error"] = str(e)
    finally:
        if input_path.parent != DOWNLOADS_DIR:
            try:
                if input_path.exists():
                    input_path.unlink()
                if input_path.parent.exists() and input_path.parent != BASE_DIR / "temp":
                    input_path.parent.rmdir()
            except Exception:
                pass


@app.post("/api/convert")
async def convert_file(
    file: UploadFile = File(...),
    output_format: str = Form("wav"),
    bitrate: str = Form("320"),
    suffix: str = Form("_16k"),
):
    task_id = str(uuid.uuid4())
    task_temp_dir = BASE_DIR / "temp" / task_id
    task_temp_dir.mkdir(parents=True, exist_ok=True)
    safe_name = Path(file.filename or "upload").name
    temp_input_path = task_temp_dir / safe_name

    with open(temp_input_path, "wb") as f:
        shutil.copyfileobj(file.file, f)

    tasks[task_id] = {
        "task_id": task_id,
        "status": "pending",
        "percent": 0.0,
        "speed": "--",
        "eta": "--",
        "filename": "",
        "message": "File received, starting conversion...",
        "error": None,
    }

    thread = threading.Thread(
        target=run_ffmpeg_conversion,
        args=(task_id, temp_input_path, output_format, bitrate, suffix),
        daemon=True,
    )
    thread.start()

    return {"task_id": task_id}


BULK_VIDEO_EXTS = {".mp4", ".mkv", ".avi", ".mov"}


def run_bulk_folder_conversion(task_id: str, files: list[Path], output_format: str, bitrate: str, suffix: str):
    task = tasks[task_id]
    task["status"] = "converting"
    total = len(files)
    converted = []
    errors = []

    for idx, src in enumerate(files, start=1):
        task["current"] = idx
        task["total_files"] = total
        task["current_file"] = src.name
        task["percent"] = round(((idx - 1) / total) * 100, 1)
        task["message"] = f"Converting {idx}/{total}: {src.name}"

        out_path = _unique_output_path(src.parent, src.stem, suffix, output_format)
        cmd = _build_ffmpeg_audio_cmd(src, out_path, output_format, bitrate)
        try:
            subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=True)
            converted.append(out_path.name)
        except subprocess.CalledProcessError as e:
            err_msg = e.stderr[:200] if e.stderr else str(e)
            errors.append(f"{src.name}: {err_msg}")
        except Exception as e:
            errors.append(f"{src.name}: {e}")

    task["converted_files"] = converted
    task["errors"] = errors
    task["percent"] = 100.0
    if converted:
        task["status"] = "completed"
        task["message"] = f"Converted {len(converted)}/{total} files."
    else:
        task["status"] = "error"
        task["error"] = errors[0] if errors else "No files converted"


@app.post("/api/pick-folder")
async def pick_folder():
    script = (
        "import tkinter as tk; from tkinter import filedialog; "
        "r = tk.Tk(); r.withdraw(); r.attributes('-topmost', True); "
        "p = filedialog.askdirectory(title='Select Folder with Videos'); "
        "print(p or '')"
    )
    try:
        loop = asyncio.get_running_loop()
        res = await loop.run_in_executor(
            None,
            lambda: subprocess.run([sys.executable, "-c", script], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True),
        )
        folder = res.stdout.strip()
        return {"folder_path": folder}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/convert-folder")
async def convert_folder(payload: dict):
    folder_str = (payload.get("folder_path") or "").strip()
    if not folder_str:
        raise HTTPException(status_code=400, detail="Folder path cannot be empty")

    folder = Path(folder_str)
    if not folder.exists() or not folder.is_dir():
        raise HTTPException(status_code=400, detail="Folder does not exist")

    output_format = (payload.get("output_format") or "wav").strip().lower()
    bitrate = str(payload.get("bitrate") or "320")
    suffix = payload.get("suffix") if payload.get("suffix") is not None else "_16k"

    video_files = sorted(
        [f for f in folder.iterdir() if f.is_file() and f.suffix.lower() in BULK_VIDEO_EXTS],
        key=lambda p: p.name.lower(),
    )
    if not video_files:
        raise HTTPException(status_code=400, detail="No .mp4, .mkv, .avi, or .mov files found in folder")

    task_id = str(uuid.uuid4())
    tasks[task_id] = {
        "task_id": task_id,
        "status": "pending",
        "percent": 0.0,
        "current": 0,
        "total_files": len(video_files),
        "current_file": "",
        "converted_files": [],
        "errors": [],
        "message": f"Found {len(video_files)} video files. Starting...",
        "error": None,
    }

    thread = threading.Thread(
        target=run_bulk_folder_conversion,
        args=(task_id, video_files, output_format, bitrate, suffix),
        daemon=True,
    )
    thread.start()

    return {"task_id": task_id, "total_files": len(video_files)}


@app.get("/api/files")
def list_files():
    file_list = []
    if DOWNLOADS_DIR.exists():
        for f in DOWNLOADS_DIR.iterdir():
            if f.is_file():
                stat = f.stat()
                file_list.append({
                    "name": f.name,
                    "size": format_bytes(stat.st_size),
                    "size_bytes": stat.st_size,
                    "modified": stat.st_mtime,
                    "ext": f.suffix.lower().lstrip("."),
                })
    file_list.sort(key=lambda x: x["modified"], reverse=True)
    return file_list


def _safe_download_path(filename: str) -> Path:
    base = DOWNLOADS_DIR.resolve()
    target = (base / filename).resolve()
    if target.parent != base or not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    return target


@app.get("/api/download-file/{filename}")
def download_file(filename: str):
    file_path = _safe_download_path(filename)
    return FileResponse(
        path=file_path,
        filename=filename,
        media_type="application/octet-stream",
    )


@app.get("/api/media/{filename}")
def stream_media(filename: str):
    file_path = _safe_download_path(filename)
    media_type, _ = mimetypes.guess_type(str(file_path))
    return FileResponse(
        path=file_path,
        media_type=media_type or "application/octet-stream",
    )


@app.delete("/api/files/{filename}")
def delete_file(filename: str):
    file_path = _safe_download_path(filename)
    file_path.unlink()
    return {"success": True, "message": f"Deleted {filename}"}


@app.post("/api/open-folder")
def open_folder():
    try:
        if sys.platform == "win32":
            os.startfile(str(DOWNLOADS_DIR))
        elif sys.platform == "darwin":
            subprocess.run(["open", str(DOWNLOADS_DIR)])
        else:
            subprocess.run(["xdg-open", str(DOWNLOADS_DIR)])
        return {"success": True, "path": str(DOWNLOADS_DIR)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


if __name__ == "__main__":
    print("\n" + "=" * 50)
    print("🚀 Local YouTube Downloader & Audio Converter")
    print(f"📁 Downloads directory: {DOWNLOADS_DIR}")
    print(f"🎬 FFmpeg status: {'Available' if shutil.which('ffmpeg') else 'Not Found in PATH'}")
    print(f"🌐 Server starting at: http://127.0.0.1:8000")
    print("=" * 50 + "\n")
    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)
