"""Stores an uploaded image in fewer bytes without changing a single pixel.

Large JPEGs are kept as JPEG XL, which most browsers cannot open. Whoever reads
a stored image goes through ``restore``, which gives back the uploaded file.
"""

import io
from pathlib import Path
import shutil
import subprocess
import tempfile

import mozjpeg_lossless_optimization as mozjpeg
from PIL import Image


def compact(data: bytes, mime: str) -> tuple[bytes, str]:
    """The smallest lossless form of an upload and its type; the upload itself when nothing is gained."""
    try:
        smaller = _REPACK[mime](data) if mime in _REPACK else None
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError, subprocess.SubprocessError):
        smaller = None                       # unreadable or unusual: keep what was uploaded
    return smaller if smaller and len(smaller[0]) < len(data) else (data, mime)


def restore(data: bytes, mime: str) -> tuple[bytes, str]:
    """A stored image as browsers can open it, and its type. The counterpart of ``compact``."""
    return (_convert("djxl", data, ".jxl", ".jpg"), "image/jpeg") if mime == JPEG_XL else (data, mime)


# What a PNG may say about its colors without meaning anything but ordinary sRGB.
_SRGB_GAMMA = (0.45455,)
_SRGB_COLORS = (0.3127, 0.329, 0.64, 0.33, 0.3, 0.6, 0.15, 0.06)
MAX_PIXELS = 40_000_000     # unpacking more than this could exhaust the server's memory


def _fits_webp(data, image):
    """Whether WebP (8 bits per color, no gamma tag) can show this PNG exactly as browsers show it now."""
    def ordinary(value, expected):
        values = value if isinstance(value, tuple) else (value,)
        return all(abs(a - b) < 0.001 for a, b in zip(values, expected))

    info = image.info
    return (data[24] <= 8                                     # bit depth in the header; Pillow hides 16
            and not getattr(image, "is_animated", False)
            and image.width * image.height <= MAX_PIXELS
            and image.getexif().get(0x0112, 1) == 1           # rotation
            and ("srgb" in info or "icc_profile" in info      # either one overrides the two below
                 or (ordinary(info.get("gamma", _SRGB_GAMMA), _SRGB_GAMMA)
                     and ordinary(info.get("chromaticity", _SRGB_COLORS), _SRGB_COLORS))))


def _png(data):
    with Image.open(io.BytesIO(data)) as source:
        if not _fits_webp(data, source):
            return None
        image = source.convert("RGBA" if source.has_transparency_data else "RGB")
        out = io.BytesIO()
        image.save(out, "WEBP", lossless=True, exact=True, icc_profile=source.info.get("icc_profile"))
    return out.getvalue(), "image/webp"


JPEG_XL = "image/jxl"
# Unpacking runs a program. Small images are served whole and often, and would save only a few KB each.
LARGE_JPEG = 200 * 1024


def _jpeg(data):
    if len(data) >= LARGE_JPEG and shutil.which("cjxl") and shutil.which("djxl"):
        try:
            packed = _convert("cjxl", data, ".jpg", ".jxl", "--lossless_jpeg=1")
            if len(packed) < len(data) and restore(packed, JPEG_XL)[0] == data:    # proven, before the original is let go
                return packed, JPEG_XL
        except (OSError, subprocess.SubprocessError):
            pass                             # a JPEG these tools cannot take
    # Repacks the compressed data without decoding it to pixels, so nothing is lost a second time.
    # All tags stay: the phone's rotation and the color profile decide how the photo looks.
    smaller = mozjpeg.optimize(data, copy=mozjpeg.COPY_MARKERS.ALL)
    return (smaller, "image/jpeg") if _pixels(smaller) == _pixels(data) else None


def _pixels(data):
    """Raises for a damaged image, which is then kept as uploaded."""
    with Image.open(io.BytesIO(data)) as image:
        if image.width * image.height > MAX_PIXELS:
            raise ValueError("too large to compare")
        return image.size, image.tobytes()


def _convert(program, data, before, after, *options):
    with tempfile.TemporaryDirectory(prefix="paiddrive-image-") as folder:
        source, target = Path(folder, "in" + before), Path(folder, "out" + after)
        source.write_bytes(data)
        subprocess.run([program, source, target, "--quiet", *options], check=True, capture_output=True, timeout=30)
        return target.read_bytes()


# Strategy per format. GIF and WebP are absent: they are already compact, and may be animated.
_REPACK = {"image/png": _png, "image/jpeg": _jpeg}
