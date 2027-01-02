"""Resized WebP copies of images, made on first request and kept on disk.

Callers check access first, then ask for a copy by a key that changes whenever
the source bytes change (a sha256, or an immutable media id). The original is
never modified; downloads keep serving it.
"""

import io
import os
from pathlib import Path
import tempfile
from typing import Callable, Literal

from PIL import Image, ImageOps, UnidentifiedImageError

# Longest edge in pixels. A thumb fills a grid tile on a 3x phone screen;
# display fills the lightbox. Feed is for the two columns of 动态, where many load at once over a 3 Mbps line.
SIZES = {"feed": 560, "thumb": 720, "display": 1600}
# Avatars are circles of up to 78 CSS px (234 on a 3x screen): a centred square, as the page crops them.
AVATAR = 240
Size = Literal["avatar", "feed", "thumb", "display"]


class ImageVariants:
    def __init__(self, cache_dir: Path):
        self.cache_dir = Path(cache_dir)

    def get(self, key: str, size: str, source: Callable[[], bytes]) -> Path | None:
        """The copy's path, or None when the original should be served as it is."""
        target = self.cache_dir / f"{key}-{size}.webp"
        keep = self.cache_dir / f"{key}-{size}.original"  # remembers "no copy" decisions
        if target.is_file():
            return target
        if keep.is_file():
            return None
        data = _resize(source(), size)
        self._write(keep if data is None else target, data or b"")
        return None if data is None else target

    def _write(self, target: Path, data: bytes):
        # Two requests may race to make the same copy: each writes its own
        # temp file and the rename is atomic, so readers never see half a file.
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        fd, temp = tempfile.mkstemp(dir=self.cache_dir, suffix=".tmp")
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.replace(temp, target)


# Re-encoding would lose something in other formats: SVG is vector, and a
# GIF or animated WebP would keep only its first frame.
STILL_FORMATS = {"JPEG", "PNG", "WEBP"}


def _resize(data: bytes, size: Size) -> bytes | None:
    try:
        source = Image.open(io.BytesIO(data))
    except UnidentifiedImageError:
        return None
    with source:
        if source.format not in STILL_FORMATS or getattr(source, "is_animated", False):
            return None
        # Apply the phone's rotation tag to the pixels; the copy keeps no
        # metadata (no rotation tag, and no GPS location either).
        image = ImageOps.exif_transpose(source)
        if size == "avatar":
            edge = min(AVATAR, *image.size)
            image = ImageOps.fit(image, (edge, edge))
        else:
            image.thumbnail((SIZES[size], SIZES[size]))
        out = io.BytesIO()
        image.save(out, "WEBP", quality=80)
    return out.getvalue() if out.tell() < len(data) else None
