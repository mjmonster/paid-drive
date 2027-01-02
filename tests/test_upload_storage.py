"""Uploaded images are stored in fewer bytes, with every pixel exactly as uploaded."""

import io
import shutil
import struct
from unittest import skipUnless
import zlib

from PIL import Image, ImageCms, PngImagePlugin

from app import page as pages
from test_image_variants import photo
from test_page_admin import ADMIN, AdminHarness


def picture(mode="RGB", size=(300, 200)):
    """A smooth picture with some detail, like a screenshot."""
    image = Image.linear_gradient("L").resize(size)
    return Image.merge("RGB", (image, image.rotate(180), image.transpose(Image.Transpose.FLIP_LEFT_RIGHT))).convert(mode)


def encoded(image, format, **options):
    out = io.BytesIO()
    image.save(out, format, **options)
    return out.getvalue()


def deep_png():
    """A 64x64 color PNG with 16 bits per channel, which Pillow reads but cannot write."""
    chunk = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    rows = b"".join(b"\0" + b"".join(struct.pack(">HHH", x * 1000, y * 1000, 777) for x in range(64)) for y in range(64))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 64, 64, 16, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows, 0)) + chunk(b"IEND", b""))


class UploadStorageTests(AdminHarness):
    def served(self, body):
        """What visitors get back for an upload."""
        response = self.upload(self.login(), body)
        self.assertEqual(response.status_code, 200, response.text)
        return self.client.get(f"/page-media/{response.json()['id']}")

    def assertSmallerWithSamePixels(self, body, served, mode="RGB"):
        self.assertLess(len(served.content), len(body))
        before, after = (Image.open(io.BytesIO(data)).convert(mode) for data in (body, served.content))
        self.assertEqual(before.size, after.size)
        self.assertEqual(before.tobytes(), after.tobytes())

    def test_a_png_is_stored_smaller_with_identical_pixels(self):
        body = encoded(picture(), "PNG")
        served = self.served(body)
        self.assertEqual(served.headers["content-type"], "image/webp")
        self.assertSmallerWithSamePixels(body, served)

    def test_a_jpeg_photo_is_stored_smaller_with_identical_pixels_and_its_color_and_rotation_tags(self):
        exif = Image.Exif()
        exif[0x0112] = 6                                       # "rotate 90°", as phones write it
        profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
        body = encoded(picture(size=(1200, 900)), "JPEG", quality=92, exif=exif.tobytes(), icc_profile=profile)
        served = self.served(body)
        self.assertEqual(served.headers["content-type"], "image/jpeg")
        self.assertSmallerWithSamePixels(body, served)
        stored = Image.open(io.BytesIO(served.content))
        self.assertEqual(stored.getexif()[0x0112], 6)
        self.assertEqual(stored.info["icc_profile"], profile)

    def test_transparency_survives_in_every_kind_of_png(self):
        clear = picture("RGBA")
        clear.putalpha(Image.linear_gradient("L").resize(clear.size))
        palette = picture().quantize(64)
        for name, body in {
            "alpha": encoded(clear, "PNG"),
            "palette": encoded(palette, "PNG", transparency=3),
            "one clear color": encoded(picture(), "PNG", transparency=picture().getpixel((5, 5))),
        }.items():
            with self.subTest(name):
                served = self.served(body)
                before, after = (Image.open(io.BytesIO(data)).convert("RGBA") for data in (body, served.content))
                self.assertLess(before.getchannel("A").getextrema()[0], 255)
                self.assertEqual(before.tobytes(), after.tobytes())

    def test_a_png_keeps_its_color_profile(self):
        profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
        served = self.served(encoded(picture(), "PNG", icc_profile=profile))
        self.assertEqual(served.headers["content-type"], "image/webp")
        self.assertEqual(Image.open(io.BytesIO(served.content)).info["icc_profile"], profile)

    def test_pictures_that_cannot_be_repacked_exactly_are_stored_as_uploaded(self):
        frames = [picture(), picture().rotate(180)]
        turned = Image.Exif()
        turned[0x0112] = 6
        dim = PngImagePlugin.PngInfo()
        dim.add(b"gAMA", struct.pack(">I", 100000))
        for name, body in {
            "16 bits per color": deep_png(),
            "animated PNG": encoded(frames[0], "PNG", save_all=True, append_images=frames[1:]),
            "rotated PNG": encoded(picture(), "PNG", exif=turned.tobytes()),
            "PNG with its own brightness curve": encoded(picture(), "PNG", pnginfo=dim),
            "animated GIF": encoded(frames[0], "GIF", save_all=True, append_images=frames[1:]),
            "lossy WebP": encoded(picture(), "WEBP", quality=80),
            "broken JPEG": b"\xff\xd8\xff" + b"broken" * 20,
        }.items():
            with self.subTest(name):
                self.assertEqual(self.served(body).content, body)


@skipUnless(shutil.which("cjxl") and shutil.which("djxl"), "the JPEG XL tools are needed (they are in the Docker image)")
class LargePhotoStorageTests(AdminHarness):
    """Big JPEGs are kept as JPEG XL, which few browsers open, so everyone is given the JPEG back."""

    def setUp(self):
        super().setUp()
        self.body = photo(1600, 1200, orientation=6)
        self.csrf = self.login()
        self.media = self.upload(self.csrf, self.body, content_type="image/jpeg").json()["id"]

    def test_it_takes_clearly_less_room(self):
        stored = self.rows("SELECT length(data) size FROM page_media WHERE id=?", (self.media,))[0]["size"]
        self.assertLess(stored, 0.9 * len(self.body))

    def test_visitors_and_the_admin_get_the_uploaded_file_byte_for_byte(self):
        for path in (f"/page-media/{self.media}", f"{ADMIN}/api/page-media/{self.media}"):
            with self.subTest(path):
                response = self.client.get(path)
                self.assertEqual((response.status_code, response.headers["content-type"]), (200, "image/jpeg"))
                self.assertEqual(response.content, self.body)

    def test_sized_copies_are_made_from_it(self):
        for path in (f"/page-media/{self.media}", f"{ADMIN}/api/page-media/{self.media}"):
            response = self.client.get(path, params={"size": "thumb"})
            self.assertEqual(response.headers["content-type"], "image/webp")
            self.assertEqual(Image.open(io.BytesIO(response.content)).size, (540, 720))   # turned upright

    def test_an_exported_page_holds_the_uploaded_jpeg(self):
        content = self.admin_page()["content"]
        content["cover"]["image"] = self.media
        self.assertEqual(self.save(content, self.csrf).status_code, 200)
        with self.app.state.db.connection() as con:
            pages.export_seed(con, self.app.state.catalog.get("alpha"), self.content)
        self.assertEqual((self.content / "pages" / "alpha" / "cover-image.jpg").read_bytes(), self.body)

    def test_a_damaged_photo_is_still_accepted_as_uploaded(self):
        cut = self.body[:len(self.body) // 2]
        media = self.upload(self.csrf, cut, content_type="image/jpeg").json()["id"]
        self.assertEqual(self.client.get(f"/page-media/{media}").content, cut)
