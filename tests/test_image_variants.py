"""Sized copies of images: ?size=avatar|thumb|display on /media and /page-media.

Phones show a photo at ~400 CSS px, so the page asks for a resized WebP and
keeps the untouched original for downloads. The paywall must not move.
"""

import unittest
from pathlib import Path
import re
import io

from PIL import Image

from test_app import IsolatedProject
from test_page_admin import ADMIN, AdminHarness


def photo(width, height, orientation=None, color=(180, 90, 40)):
    """A noisy JPEG, so encoders cannot shrink it to nothing."""
    image = Image.effect_noise((width, height), 64).convert("RGB")
    image = Image.blend(image, Image.new("RGB", (width, height), color), 0.5)
    out = io.BytesIO()
    exif = Image.Exif()
    if orientation:
        exif[0x0112] = orientation
    image.save(out, "JPEG", quality=95, exif=exif.tobytes())
    return out.getvalue()


def opened(response):
    return Image.open(io.BytesIO(response.content))


class PhotoCollection(IsolatedProject):
    """alpha's five items become 3000x2000 photos: items 1-3 free, 4-5 paid."""

    def setUp(self):
        super().setUp()
        self.originals = {}
        for index, item in enumerate(self.collections[0]["items"], start=1):
            name = f"alpha-{index}.jpg"
            # Item 3 is a portrait shot stored sideways, as phones do: EXIF says "rotate 90°".
            self.originals[item["id"]] = photo(3000, 2000, orientation=6 if index == 3 else None)
            (self.content / "images" / name).write_bytes(self.originals[item["id"]])
            item.update(file=f"images/{name}", width=3000, height=2000)
        self.write_catalog()
        self.start_app()


class SizedCollectionImageTests(PhotoCollection):
    def test_thumb_of_a_free_preview_is_a_small_webp(self):
        response = self.client.get("/media/alpha/v1/image-1", params={"size": "thumb"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.headers["content-type"], "image/webp")
        self.assertEqual(opened(response).size, (720, 480))

    def test_sized_copies_of_paid_images_need_a_purchase(self):
        for size in ("thumb", "display"):
            self.assertEqual(self.client.get("/media/alpha/v1/image-4", params={"size": size}).status_code, 403)
        self.buy_demo()
        self.assertEqual(self.client.get("/media/alpha/v1/image-4", params={"size": "display"}).status_code, 200)
        self.assertEqual(self.other_client().get("/media/alpha/v1/image-4", params={"size": "thumb"}).status_code, 403)

    def test_download_is_the_untouched_original_even_when_a_size_is_asked(self):
        response = self.client.get("/media/alpha/v1/image-2", params={"size": "display", "download": 1})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, self.originals["image-2"])
        self.assertIn("attachment", response.headers["content-disposition"])

    def test_copies_are_turned_upright_from_the_phone_orientation_tag(self):
        response = self.client.get("/media/alpha/v1/image-3", params={"size": "thumb"})
        image = opened(response)
        self.assertEqual(image.size, (480, 720))
        self.assertNotIn(0x0112, image.getexif())

    def test_vector_and_animated_images_are_served_as_they_are(self):
        svg = self.client.get("/media/beta/v1/image-1", params={"size": "thumb"})
        self.assertEqual(svg.status_code, 200)
        self.assertEqual(svg.content, (self.content / "images" / "beta-1.svg").read_bytes())
        self.assertTrue(svg.headers["content-type"].startswith("image/svg+xml"))
        self.assertIn("sandbox", svg.headers["content-security-policy"])

        frames = [Image.new("RGB", (1000, 1000), color) for color in ("red", "blue")]
        gif = io.BytesIO()
        frames[0].save(gif, "GIF", save_all=True, append_images=frames[1:], duration=100)
        (self.content / "images" / "beta-2.svg").unlink()
        (self.content / "images" / "beta-2.gif").write_bytes(gif.getvalue())
        self.collections[1]["items"][1]["file"] = "images/beta-2.gif"
        self.collections[1]["version"] = "v2"
        self.write_catalog()
        self.start_app()
        response = self.client.get("/media/beta/v2/image-2", params={"size": "thumb"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, gif.getvalue())

    def test_an_image_already_smaller_than_its_copy_is_served_as_it_is(self):
        tiny = io.BytesIO()
        Image.effect_noise((300, 200), 64).convert("RGB").save(tiny, "JPEG", quality=5)
        (self.content / "images" / "beta-3.jpg").write_bytes(tiny.getvalue())
        self.collections[1]["items"][2]["file"] = "images/beta-3.jpg"
        self.collections[1]["version"] = "v2"
        self.write_catalog()
        self.start_app()
        response = self.client.get("/media/beta/v2/image-3", params={"size": "thumb"})
        self.assertEqual(response.content, tiny.getvalue())
        self.assertEqual(response.headers["content-type"], "image/jpeg")


class SizedPageImageTests(AdminHarness):
    """Images uploaded in the editor: a public cover and a buyers-only picture."""

    def test_uploaded_images_have_sized_copies_and_private_ones_stay_private(self):
        csrf = self.login()
        cover = self.upload(csrf, body=photo(2400, 1600), content_type="image/jpeg").json()["id"]
        response = self.client.get(f"/page-media/{cover}", params={"size": "display"})
        self.assertEqual(response.headers["content-type"], "image/webp")
        self.assertEqual(opened(response).size, (1600, 1067))

        private = self.upload(csrf, body=photo(2400, 1600), kind="private", content_type="image/jpeg").json()["id"]
        visitor = self.other_client()
        self.assertEqual(visitor.get(f"/page-media/{private}", params={"size": "thumb"}).status_code, 403)


class ImageCacheHeaderTests(PhotoCollection):
    """Image URLs name fixed bytes, so browsers may keep them; only free ones may be shared."""

    YEAR = "max-age=31536000, immutable"

    def cache(self, path, client=None, **params):
        response = (client or self.client).get(path, params=params)
        return response.status_code, response.headers.get("cache-control", "")

    def test_free_previews_may_be_cached_anywhere_for_a_year(self):
        for params in ({}, {"size": "thumb"}, {"size": "display"}):
            with self.subTest(params=params):
                self.assertEqual(self.cache("/media/alpha/v1/image-1", **params), (200, f"public, {self.YEAR}"))

    def test_paid_images_are_cached_only_in_the_buyers_own_browser(self):
        self.buy_demo()
        for params in ({}, {"size": "thumb"}):
            with self.subTest(params=params):
                self.assertEqual(self.cache("/media/alpha/v1/image-4", **params), (200, f"private, {self.YEAR}"))

    def test_refusals_downloads_and_api_answers_are_never_stored(self):
        self.assertEqual(self.cache("/media/alpha/v1/image-4", size="thumb"), (403, "private, no-store"))
        self.assertEqual(self.cache("/media/alpha/v1/missing", size="thumb"), (404, "private, no-store"))
        self.assertEqual(self.cache("/media/alpha/v1/image-1", download=1), (200, "private, no-store"))
        self.assertEqual(self.cache("/api/bootstrap", slug="alpha-collection"), (200, "private, no-store"))


class PageImageCacheHeaderTests(AdminHarness):
    def test_public_uploads_are_shareable_and_private_ones_stay_in_the_buyers_browser(self):
        csrf = self.login()
        public = self.upload(csrf, body=photo(1200, 800), content_type="image/jpeg").json()["id"]
        private = self.upload(csrf, body=photo(1200, 800), kind="private", content_type="image/jpeg").json()["id"]
        visitor = self.other_client()
        year = "max-age=31536000, immutable"
        for params in ({}, {"size": "thumb"}):
            with self.subTest(params=params):
                self.assertEqual(visitor.get(f"/page-media/{public}", params=params).headers["cache-control"], f"public, {year}")
                refused = visitor.get(f"/page-media/{private}", params=params)
                self.assertEqual((refused.status_code, refused.headers["cache-control"]), (403, "private, no-store"))
        self.buy_demo(client=visitor)
        self.assertEqual(visitor.get(f"/page-media/{private}", params={"size": "thumb"}).headers["cache-control"], f"private, {year}")


class AvatarTests(AdminHarness):
    """Avatars are drawn as small circles, many to a page: a centred 240px square each."""

    def avatar(self, width, height):
        return self.upload(self.login(), photo(width, height), content_type="image/jpeg").json()["id"]

    def test_an_avatar_is_a_small_square_however_the_photo_was_shaped(self):
        for shape in ((1200, 800), (800, 1200)):
            response = self.client.get(f"/page-media/{self.avatar(*shape)}", params={"size": "avatar"})
            self.assertEqual((response.headers["content-type"], opened(response).size), ("image/webp", (240, 240)))
            self.assertIn("immutable", response.headers["cache-control"])

    def test_a_small_photo_is_never_enlarged(self):
        response = self.client.get(f"/page-media/{self.avatar(100, 150)}", params={"size": "avatar"})
        self.assertEqual(opened(response).size, (100, 100))

    def test_the_admin_gets_small_copies_too_but_only_when_signed_in(self):
        media = self.avatar(1200, 800)
        response = self.client.get(f"{ADMIN}/api/page-media/{media}", params={"size": "avatar"})
        self.assertEqual(opened(response).size, (240, 240))
        self.assertEqual(opened(self.client.get(f"{ADMIN}/api/page-media/{media}")).size, (1200, 800))
        self.assertEqual(self.other_client().get(f"{ADMIN}/api/page-media/{media}", params={"size": "avatar"}).status_code, 401)


class OneDoorTests(unittest.TestCase):
    def test_stored_pictures_are_read_and_written_in_one_place(self):
        """So that a change of how they are kept reaches every page, also the ones added later."""
        app = Path(__file__).resolve().parents[1] / "app"
        reads = re.compile(r"SELECT[^\"]*\bdata\b[^\"]*FROM page_media")
        self.assertEqual({file.name: len(reads.findall(file.read_text("utf-8"))) for file in app.glob("*.py") if reads.search(file.read_text("utf-8"))}, {"page.py": 2})   # `picture`, and `copy_picture`, which copies them as they are
