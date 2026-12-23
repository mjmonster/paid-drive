"""Short videos in posts: take an upload, convert it once, hand out the files.

Every upload becomes one light 720p MP4 plus a poster picture, sized for a server
with a 3 Mbps line: about 1.1 Mbps with sound, so two people can watch at once.
Callers check access first. Only this module knows where the files are, so moving
them to object storage later stays inside it.

A video's row is 'processing' until its MP4 is in place. That is the whole queue:
a restart in the middle of a conversion simply starts that one again.
"""
from contextlib import contextmanager
import io
import json
import logging
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import uuid

from PIL import Image, ImageFilter, ImageOps

from .access import now

log = logging.getLogger("paiddrive.videos")

MAX_SECONDS = 60
MAX_BYTES = 200 * 1024 * 1024
KEEP_FREE = 1024 * 1024 * 1024   # the disk is shared with the database and other sites
# Phones stop a "60 second" clip a few frames late.
_GRACE = 1
# What the upload window states and checks before sending anything.
LIMITS = {"text": "支持 MP4/MOV，最长 60 秒，最大 200 MB", "seconds": MAX_SECONDS + _GRACE, "bytes": MAX_BYTES}
# Uploads are untrusted: read them as MP4/MOV only, and never follow a reference to another file or URL.
_READ = ["-protocol_whitelist", "file", "-f", "mov"]
_SHORT_SIDE_720 = "scale='if(gt(iw,ih),-2,trunc(min(720,iw)/2)*2)':'if(gt(iw,ih),trunc(min(720,ih)/2)*2,-2)'"
# iPhones record HDR by default; without this its colours look grey on ordinary screens.
# The input colours are spelled out because some files tag only part of them.
_HDR = {"arib-std-b67", "smpte2084"}
_HDR_TO_SDR = ("zscale=tin={transfer}:pin=bt2020:min=bt2020nc:rin=tv:t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=hable:desat=0,"
               "zscale=t=bt709:m=bt709:r=tv")


class VideoError(ValueError):
    """The upload cannot be used; the message is for the admin."""
    def __init__(self, message, status=422):
        super().__init__(message)
        self.status = status


def cover_number(row) -> int | None:
    """Which cover is on show (0 = the video's own frame, then one more per upload); None = only a blur."""
    show = row["cover"] > 0 if row["show_cover"] is None else row["show_cover"]
    return row["cover"] if show else None


class _Stopped(Exception):
    """The app is shutting down; the video stays queued."""


class Videos:
    def __init__(self, folder: Path, db):
        self.folder, self.db = Path(folder), db
        self._running, self._stopping, self._lock = None, False, threading.Lock()
        for leftover in self.folder.glob("*.part"):   # half-written by a process that was killed
            leftover.unlink(missing_ok=True)

    # ---- files ------------------------------------------------------------
    def _path(self, video_id, suffix):
        return self.folder / f"{video_id}{suffix}"

    def file(self, video_id) -> Path:
        return self._path(video_id, ".mp4")

    def poster(self, video_id) -> Path:
        return self._path(video_id, ".jpg")

    def visible_poster(self, video) -> Path:
        """What may be shown as this video's thumbnail: its cover, or only a blur while that is
        switched off. The blur is made here, not in the page, so the clear picture is never sent."""
        if cover_number(video) is not None:
            return self.poster(video["id"])
        blur = self._path(video["id"], ".blur.jpg")
        if not blur.is_file():
            with Image.open(self.poster(video["id"])) as source:
                picture = source.convert("RGB")
            width, height = picture.size
            scale = 720 / max(width, height)
            # Down to a few colours, then up again softly: nothing recognisable survives.
            picture = (picture.resize((8, 8), Image.Resampling.BOX)
                       .resize((round(width * scale), round(height * scale)), Image.Resampling.BICUBIC)
                       .filter(ImageFilter.GaussianBlur(30)))
            with self.incoming() as handle:
                picture.save(handle, "JPEG", quality=80)
                handle.flush()
                os.replace(handle.name, blur)
        return blur

    def for_collection(self, con, collection_id) -> list:
        return con.execute("SELECT * FROM videos WHERE collection_id=?", (collection_id,)).fetchall()

    def kinds(self, con, collection_id) -> dict:
        """{id: 'public' | 'private'}, converted or not: a page may be saved while its video converts."""
        return {row["id"]: row["kind"] for row in self.for_collection(con, collection_id)}

    def ready(self, con, collection_id) -> dict:
        """{id: {seconds, cover}} of the videos visitors can be shown."""
        return {row["id"]: {"seconds": row["seconds"], "cover": cover_number(row)} for row in self.for_collection(con, collection_id) if row["status"] == "ready"}

    # ---- upload -----------------------------------------------------------
    @contextmanager
    def incoming(self):
        """A temporary file for the caller to write an upload into; gone afterwards unless add() took it."""
        self.folder.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=self.folder, suffix=".part", delete=False) as handle:
            try:
                yield handle
            finally:
                Path(handle.name).unlink(missing_ok=True)

    def check_room(self, size=0):
        """Refuse an upload of `size` bytes that is over the limit or would fill the disk."""
        if size > MAX_BYTES:
            raise VideoError("视频最大 200 MB。", 413)
        self.folder.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(self.folder).free < size + KEEP_FREE:
            raise VideoError("服务器磁盘空间不足，暂时不能上传视频。", 507)

    def add(self, upload, collection_id, kind) -> str:
        """Queue a finished upload for conversion and return the new video's id."""
        upload.flush()
        seconds = _inspect(upload.name)["seconds"]
        if seconds > MAX_SECONDS + _GRACE:
            raise VideoError(f"视频最长 {MAX_SECONDS} 秒，这个有 {round(seconds)} 秒。")
        video_id = uuid.uuid4().hex
        os.replace(upload.name, self._path(video_id, ".source"))
        with self.db.transaction() as con:
            con.execute("INSERT INTO videos(id,collection_id,kind,status,seconds,created_at) VALUES(?,?,?,'processing',?,?)",
                        (video_id, collection_id, kind, max(1, round(seconds)), now()))
        return video_id

    def get(self, video_id):
        with self.db.connection() as con:
            return con.execute("SELECT * FROM videos WHERE id=?", (video_id,)).fetchone()

    def set_poster(self, video_id, data: bytes) -> int:
        """Use the admin's own picture as the cover; returns the cover's new number."""
        try:
            with Image.open(io.BytesIO(data)) as source:
                picture = ImageOps.exif_transpose(source).convert("RGB")
        except (OSError, SyntaxError, ValueError, Image.DecompressionBombError):
            raise VideoError("无法识别这张图片，请换一张 JPG、PNG 或 WebP。", 415) from None
        picture.thumbnail((1600, 1600))
        with self.incoming() as handle:
            picture.save(handle, "JPEG", quality=88)
            handle.flush()
            os.replace(handle.name, self.poster(video_id))
        with self.db.transaction() as con:
            return con.execute("UPDATE videos SET cover=cover+1,show_cover=1 WHERE id=? RETURNING cover", (video_id,)).fetchone()["cover"]

    def switch_cover(self, video_id, show: bool) -> int | None:
        """Show the thumbnail or only a blur; returns cover_number()."""
        with self.db.transaction() as con:
            return cover_number(con.execute("UPDATE videos SET show_cover=? WHERE id=? RETURNING cover,show_cover",
                                            (int(show), video_id)).fetchone())

    # ---- conversion -------------------------------------------------------
    def convert_next(self) -> bool:
        """Convert the oldest waiting video. False when there is nothing to do (or the app is stopping)."""
        with self.db.connection() as con:
            row = con.execute("SELECT id FROM videos WHERE status='processing' ORDER BY created_at,rowid LIMIT 1").fetchone()
        if not row or self._stopping:
            return False
        try:
            self._convert(row["id"])
            status = "ready"
        except _Stopped:
            return False
        except (VideoError, OSError, subprocess.SubprocessError) as error:
            detail = (getattr(error, "stderr", None) or b"").decode("utf-8", "replace")[-500:]
            log.warning("video %s could not be converted: %s %s", row["id"], error, detail)
            status = "failed"
        with self.db.transaction() as con:
            con.execute("UPDATE videos SET status=? WHERE id=?", (status, row["id"]))
        if status == "ready":   # a failed one keeps its original, for retry()
            self._path(row["id"], ".source").unlink(missing_ok=True)
        return True

    def retry(self, video_id) -> bool:
        with self.db.transaction() as con:
            return con.execute("UPDATE videos SET status='processing' WHERE id=? AND status='failed'", (video_id,)).rowcount == 1

    def stop(self):
        """Shutting down: end the running conversion now instead of holding the app open."""
        with self._lock:
            self._stopping = True
            if self._running:
                self._running.terminate()

    def _convert(self, video_id):
        source, target, poster = (self._path(video_id, s) for s in (".source", ".mp4.part", ".jpg.part"))
        info = _inspect(source)
        filters = ",".join([_SHORT_SIDE_720, *([_HDR_TO_SDR.format(transfer=info["hdr"])] if info["hdr"] else []), "format=yuv420p"])
        self._ffmpeg([*_READ, "-i", str(source), "-map", "0:v:0", "-map", "0:a:0?", "-map_metadata", "-1",
                      "-vf", filters, "-fpsmax", "30", "-c:v", "libx264", "-threads", "2", "-preset", "medium", "-crf", "24",
                      "-maxrate", "1000k", "-bufsize", "2000k", "-c:a", "aac", "-b:a", "96k", "-ac", "2",
                      "-movflags", "+faststart", "-f", "mp4", str(target)])
        # Not the very first frame: phone clips often open dark or blurred.
        self._ffmpeg(["-ss", str(min(1, info["seconds"] / 2)), "-i", str(target), "-frames:v", "1", "-q:v", "3",
                      "-f", "mjpeg", str(poster)])
        os.replace(poster, self.poster(video_id))
        os.replace(target, self.file(video_id))

    def _ffmpeg(self, arguments):
        # Lowest priority and two threads: other sites run on this machine.
        command = ["nice", "-n", "19", "ffmpeg", "-nostdin", "-y", "-v", "error", "-threads", "2", *arguments]
        with self._lock:
            if self._stopping:
                raise _Stopped
            self._running = process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        _, errors = process.communicate()
        with self._lock:
            self._running = None
            if self._stopping:
                raise _Stopped
        if process.returncode:
            raise subprocess.CalledProcessError(process.returncode, "ffmpeg", stderr=errors)


def _inspect(path) -> dict:
    try:
        out = subprocess.run(["ffprobe", "-v", "error", *_READ, "-show_streams", "-show_format", "-of", "json", str(path)],
                             capture_output=True, timeout=60)
    except FileNotFoundError:
        raise VideoError("服务器还没有安装 ffmpeg，暂时不能上传视频。", 503) from None
    try:
        data = json.loads(out.stdout)
        picture = next(s for s in data["streams"] if s["codec_type"] == "video")
        transfer = picture.get("color_transfer")
        return {"seconds": float(data["format"]["duration"]), "hdr": transfer if transfer in _HDR else None}
    except (ValueError, KeyError, StopIteration):
        raise VideoError("无法识别这个文件，请上传 MP4 或 MOV 视频。", 415) from None
