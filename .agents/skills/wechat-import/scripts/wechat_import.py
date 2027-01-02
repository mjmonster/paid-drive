#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["httpx>=0.28", "pillow>=11", "opencv-python-headless>=4.10"]
# ///
"""把公众号文章做成网站的定时动态。用法见 ../SKILL.md。

collect（收集） → prepare（裁剪、排时间、出预览） → publish（上传，需要预览的确认码）
Every step reads and writes one folder per article; post.json in it is the whole state, so a step can be repeated.
"""
import argparse
import hashlib
import html
from html.parser import HTMLParser
import io
import json
import os
from pathlib import Path
import random
import re
import shutil
import sys
import time
from urllib.parse import urlsplit

import httpx
from PIL import Image, ImageOps

MOST_PICTURES, MOST_TEXT = 50, 3000    # what the site takes in one post
MOST_BYTES, MOST_UPLOAD = 30 * 1024 * 1024, 5 * 1024 * 1024
# 图片按导入方自有素材处理；默认裁掉底部 8%（公众号标记通常所在位置）。
RIGHTS = {"own": ("自己的图片", 0.08), "agreed": ("同意去掉标记", 0.08), "repost": ("同意转载", 0), "none": ("没有授权", 0)}
DEFAULT_RIGHTS = "own"
BEIJING, DAY = 8 * 3600, 86400
FIRST, LAST = 8 * 60, 23 * 60 + 30    # minutes of the day in Beijing
HALF_HOUR = 1800    # an uploader's posts come out on the full and half hour only (app/page.py LOOK_EVERY)
LEAD = 15 * 60    # seconds to look at the preview before the first post could be due
BROWSER = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36", "Accept-Language": "zh-CN,zh;q=0.9"}


class Stop(Exception):
    """The step cannot go on; the message says what the person can do."""


# ---- words -----------------------------------------------------------------------------------
_LINK = re.compile(r"(?:https?://)?(?<![\w.-])(?:[\w-]+\.)*(?:weixin\.qq\.com|wechat\.com|wxaurl\.cn)[^\s\u3000-\u303f\u4e00-\u9fff\uff00-\uffef]*|weixin://[^\s\u4e00-\u9fff]+|#小程序://\S+", re.I | re.A)
_ID = re.compile(r"(?:请?(?:加|添加))?(?:我的?|客服|作者|摄影师)?(?<![a-z0-9])(?:微信号?|公众号|V信|VX|WX|wechat)\s*(?:ID|号)?\s*[:：]?\s*(?<![a-z0-9])[a-z][a-z0-9_-]{5,19}(?![a-z0-9])", re.I)
_INVITATION = re.compile(r"阅读原文|长按.{0,8}(?:识别|扫|二维码)|扫一扫|扫码|扫描.{0,8}二维码|(?:点击|戳).{0,12}(?:关注|蓝字|名片|卡片)|关注(?:我们|本号|公众号|.{0,10}公众号)|(?:设为|加个?)星标|点个?在看|(?:请|欢迎)?添?加.{0,6}微信")


def strip_wechat(text: str) -> tuple[str, list]:
    """(the text without links, ids and invitations that lead to WeChat, what was taken out)"""
    removed, lines = [], []

    def take(match):
        removed.append(match[0].strip())
        return ""

    for line in text.splitlines():
        before, kept = len(removed), ""
        for sentence in re.split(r"(?<=[。！!？?；;])", _ID.sub(take, _LINK.sub(take, line))):
            if _INVITATION.search(sentence):
                removed.append(sentence.strip())
            else:
                kept += sentence
        if len(removed) == before or re.search(r"\w", kept):
            lines.append(kept.strip())
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip(), removed


# ---- reading an article ------------------------------------------------------------------------
class _Article(HTMLParser):
    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
    BLOCK = {"p", "section", "div", "li", "blockquote", "h1", "h2", "h3", "h4", "tr", "figure"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.open, self.meta, self.parts, self.images = [], {}, {"activity-name": [], "js_name": [], "js_content": []}, []

    def _inside(self):
        return next((name for _, name in reversed(self.open) if name), None)

    def handle_starttag(self, tag, attrs):
        given = {key: value or "" for key, value in attrs}
        if tag == "meta":
            self.meta.setdefault(given.get("property") or given.get("name"), given.get("content", ""))
        place = self._inside()
        if place == "js_content":
            if tag == "img" and (address := given.get("data-src") or given.get("src")):
                self.images.append(address)
            elif tag == "br" or tag in self.BLOCK:
                self.parts[place].append("\n")
        if tag not in self.VOID:
            hidden = tag in ("script", "style", "iframe", "svg") or tag.startswith("mp-")    # mp-: cards of accounts and mini programs
            self.open.append((tag, "hidden" if hidden or place == "hidden" else given.get("id") if given.get("id") in self.parts else None))

    def handle_endtag(self, tag):
        if any(name == tag for name, _ in self.open):
            if self._inside() == "js_content" and tag in self.BLOCK:
                self.parts["js_content"].append("\n")
            while self.open.pop()[0] != tag:
                pass

    def handle_data(self, data):
        if self._inside() in self.parts:
            self.parts[self._inside()].append(re.sub(r"\s+", " ", data))

    def text(self, name):
        lines = (re.sub(r"[ \u200b\xa0]+", " ", line).strip() for line in "".join(self.parts[name]).split("\n"))
        return "\n".join(line for line in lines if line)


def _unescaped(text):
    return html.unescape(re.sub(r"\\x([0-9a-fA-F]{2})", lambda match: chr(int(match[1], 16)), text))


def _listed(page) -> list:
    """The pictures of a picture post: the address of each entry itself, not of what is nested in it."""
    start = re.search(r"picture_page_info_list\s*=\s*\[", page)
    found, depth = [], 0
    for token in re.finditer(r"cdn_url\s*:\s*(?:JsDecode\(\s*)?(['\"])(.*?)\1|'(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\"|[{}\]]", page[start.end():] if start else ""):
        if token[2] is not None:
            if depth == 1:
                found.append(_unescaped(token[2]))
        elif token[0] == "]" and depth == 0:
            break
        else:
            depth += {"{": 1, "}": -1}.get(token[0], 0)
    return found


def read_article(page: str) -> dict:
    article = _Article()
    article.feed(page)
    named = re.search(r"\bnickname\s*=\s*(?:htmlDecode\()?\s*(['\"])(.*?)\1", page)
    images = article.images or _listed(page)
    if not images:
        for words, said in (("删除", "文章已被发布者删除。"), ("违规", "文章因违规无法查看。"), ("环境异常", "微信要求验证。请在自己的浏览器里打开文章并完成验证，把网页存成 HTML 文件，再加上 --html 文件路径 重试。")):
            if words in page and not article.parts["js_content"]:
                raise Stop(said)
        raise Stop("这篇文章里没有找到图片。如果浏览器里能看到图片，请把网页存成 HTML 文件，再加上 --html 文件路径 重试。")
    return {"title": article.text("activity-name") or _unescaped(article.meta.get("og:title", "")).strip(),
            "account": article.text("js_name") or (_unescaped(named[2]).strip() if named else ""),
            "author": _unescaped(article.meta.get("author", "")).strip(),
            "body": article.text("js_content") or _unescaped(article.meta.get("og:description", "")).strip(), "images": images}


# ---- pictures ------------------------------------------------------------------------------------
def _largest(address):
    """The address of the largest copy, or None when the picture is not WeChat's: a page cannot send us anywhere else."""
    parts = urlsplit("https:" + address if address.startswith("//") else address)
    if parts.scheme not in ("http", "https") or not (parts.hostname or "").endswith((".qpic.cn", ".qlogo.cn")) or parts.port:
        return None
    return parts._replace(scheme="https", path=re.sub(r"/\d+$", "/0", parts.path), fragment="").geturl()


def _has_qr(image) -> bool | None:
    """None when it could not be looked at."""
    try:
        import cv2
        import numpy
    except ImportError:
        return None
    small = image.convert("L")
    small.thumbnail((1600, 1600))
    return bool(cv2.QRCodeDetector().detect(numpy.array(small))[0])


def _why_not(image, known) -> str:
    """Why this is probably no photo; empty when it looks like one."""
    width, height = image.size
    if known:
        return "和前面的图片相同"
    if getattr(image, "is_animated", False) or image.format == "GIF":
        return "动图，多半是引导关注或装饰"
    if min(width, height) < 300 and max(width, height) < 3 * min(width, height):
        return "太小，多半是图标"
    if max(width, height) >= 3 * min(width, height):
        return "又长又窄，多半是横幅或分隔线"
    return "有二维码" if _has_qr(image) else ""


def _download(web, address):
    with web.stream("GET", address, headers={**BROWSER, "Referer": "https://mp.weixin.qq.com/"}) as answer:
        answer.raise_for_status()
        data = bytearray()
        for piece in answer.iter_bytes():
            data += piece
            if len(data) > MOST_BYTES:
                raise ValueError("too large")
    return bytes(data)


def _keep(folder, data, number, seen) -> dict:
    with Image.open(io.BytesIO(data)) as image:
        image.load()
        digest = hashlib.sha256(data).hexdigest()
        why = _why_not(image, digest in seen)
        seen.add(digest)
        name = f"{number:02d}.{(image.format or 'bin').lower().replace('jpeg', 'jpg')}"
    (folder / "原图").mkdir(parents=True, exist_ok=True)
    (folder / "原图" / name).write_bytes(data)
    return {"file": name, "use": not why, "crop": True, "why": why}


# ---- steps ---------------------------------------------------------------------------------------
def _save(folder, post):
    (folder / "post.json").write_text(json.dumps(post, ensure_ascii=False, indent=2) + "\n", "utf-8")


def _get_page(web, link):
    try:
        answer = web.get(link, headers=BROWSER)
        answer.raise_for_status()
        return answer.text
    except httpx.HTTPError as error:
        raise Stop(f"打不开文章（{type(error).__name__}）。请在自己的浏览器里打开它，把网页存成 HTML 文件，再加上 --html 文件路径 重试。") from None


def collect(options, web, site):
    parts = urlsplit(options.link)
    if parts.scheme not in ("http", "https") or parts.netloc != "mp.weixin.qq.com" or not parts.path.startswith("/s"):
        raise Stop("这不是公众号文章的链接（应以 https://mp.weixin.qq.com/s 开头）。")
    article = read_article(options.html.read_text("utf-8", "replace") if options.html else _get_page(web, options.link))
    if not article["account"]:
        raise Stop("读不出公众号的名字，请确认网页存得完整。")
    text, removed = strip_wechat(article["title"] + "\n\n" + article["body"])
    notes = []
    if len(text) > MOST_TEXT - 100:    # leaves room for the source
        text = text[:MOST_TEXT - 100].rsplit("\n", 1)[0]
        notes.append("正文太长，后面的部分没有放进动态。")
    folder = options.out / (re.sub(r"[^\w-]+", "", article["title"])[:20] + "-" + hashlib.sha256(options.link.encode()).hexdigest()[:6])
    pictures, seen = [], set()
    for number, address in enumerate(article["images"], 1):
        largest = _largest(address)
        if not largest:
            continue
        try:
            pictures.append(_keep(folder, _download(web, largest), number, seen))
        except (httpx.HTTPError, OSError, ValueError, Image.DecompressionBombError) as error:
            notes.append(f"第 {number} 张图片没有下载成功（{type(error).__name__}）。")
    if not pictures:
        raise Stop("图片一张也没有下载成功，请稍后再试。")
    for picture in [picture for picture in pictures if picture["use"]][MOST_PICTURES:]:
        picture.update(use=False, why=f"一条动态最多 {MOST_PICTURES} 张")
    if _has_qr(Image.new("L", (10, 10))) is None:
        notes.append("没有安装 opencv，二维码没有自动检查，请逐张看。")
    _save(folder, {"source": options.link, "account": article["account"], "author": article["author"], "title": article["title"], "text": text,
                   "pictures": pictures, "removed": removed, "notes": notes, "publish_at": None})
    print(json.dumps({"folder": str(folder), "account": article["account"], "title": article["title"], "pictures": len(pictures),
                      "used": sum(picture["use"] for picture in pictures), "notes": notes}, ensure_ascii=False))


# ---- settings of this computer -----------------------------------------------------------------------
def _home():
    return Path(os.environ.get("PAIDDRIVE_IMPORT_HOME") or Path.home() / ".config/paiddrive-import")


def _setting(variable, name):
    file = _home() / name
    return os.environ.get(variable) or (file.read_text("utf-8").strip() if file.is_file() else "")


class Site:
    """The site's import addresses (app/import_web.py)."""

    def __init__(self, client):
        url, self._key = _setting("PAIDDRIVE_URL", "site").rstrip("/"), _setting("PAIDDRIVE_IMPORT_KEY", "key")
        self.ready = bool(url and self._key)
        parts = urlsplit(url)
        if self.ready and parts.scheme != "https" and parts.hostname not in ("localhost", "127.0.0.1"):
            raise Stop("网站地址要以 https:// 开头，密钥不能明文发送。")
        self._client = client or (httpx.Client(base_url=url, timeout=60) if self.ready else None)

    def ask(self, method, path, **content):
        if not self.ready:
            raise Stop(f"还没有设置网站地址和导入密钥。请把它们分别存到 {_home() / 'site'} 和 {_home() / 'key'}（密钥在后台「新版」里生成）。")
        try:
            answer = self._client.request(method, "/api/import" + path, headers={"Authorization": "Bearer " + self._key}, **content)
        except httpx.HTTPError as error:
            raise Stop(f"连不上网站（{type(error).__name__}），请稍后再试。已经完成的不会重复。") from None
        if answer.is_success or answer.status_code == 409:
            return answer
        try:
            said = answer.json()["detail"]
        except (ValueError, KeyError, TypeError):
            said = ""
        raise Stop(f"网站没有接受（{answer.status_code}）：{said if isinstance(said, str) else '内容格式不正确'}")


# ---- from an article to what will be shown -----------------------------------------------------------
def random_times(count, start, hours, chance=random, step=60) -> list:
    """``count`` random moments by day in Beijing within ``hours``, each a whole number of ``step`` seconds."""
    by_day = [at for at in range((start + LEAD) // step * step + step, start + hours * 3600 + 1, step) if FIRST <= (at + BEIJING) % DAY // 60 <= LAST]
    if not by_day:
        raise Stop(f"接下来 {hours} 小时都不在 8:00 到 23:30 之间。请加上 --hours 24 或更长。")
    return [chance.choice(by_day) for _ in range(count)]


def _encoded(image, kind) -> bytes:
    """As its own kind; as a JPEG, smaller each time, while the site would not take it."""
    def saved(image, kind, **how):
        out = io.BytesIO()
        image.save(out, kind, **how)
        return out.getvalue()

    data = saved(image, kind, **({"quality": 92} if kind != "PNG" else {})) if kind in ("JPEG", "PNG", "WEBP") else b""
    while not data or len(data) > MOST_UPLOAD:
        if data:
            image = image.resize((round(image.width * 0.85), round(image.height * 0.85)))
        data = saved(image.convert("RGB"), "JPEG", quality=90)
    return data


def _finished(data, share) -> bytes:
    """A picture without the lowest ``share`` of its height, as it is seen: a photo taken sideways is turned first."""
    with Image.open(io.BytesIO(data)) as image:
        moving, kind = getattr(image, "is_animated", False), image.format
        if moving or not share and len(data) <= MOST_UPLOAD and kind in ("JPEG", "PNG", "WEBP", "GIF"):
            return data
        upright = ImageOps.exif_transpose(image)
        return _encoded(upright.crop((0, 0, upright.width, round(upright.height * (1 - share)))), kind)


def _words(post, rights) -> str:
    """The post's text. Who only agreed to reposting is always named."""
    return post["text"] if rights != "repost" or post["account"] in post["text"] else f"{post['text']}\n\n图文来源：{post['account']}".strip()


def _length(post, rights) -> int:
    """As the site counts: on an uploader's page each line break and sign of markup takes more room."""
    words = _words(post, rights)
    return len(html.escape(words, quote=False).replace("\n", "<br>") if post.get("uploader") else words)


def _uploader(site, named) -> dict | None:
    """Who the posts are for: by her name or her address, None when nobody was named."""
    if not named:
        return None
    there = site.ask("GET", "/uploaders").json()["uploaders"]
    found = [her for her in there if her["slug"] == named] or [her for her in there if her["name"] == named]
    if len(found) != 1:
        raise Stop((f"有 {len(found)} 位UP主叫「{named}」，请用主页链接里的名字" if found else f"没有找到UP主「{named}」") + "。现在有：" + "、".join(f"{her['name']}（{her['slug']}）" for her in there))
    return found[0]


def uploaders(options, web, site):
    print(json.dumps(Site(site).ask("GET", "/uploaders").json(), ensure_ascii=False, indent=2))


def _load(folder) -> dict:
    try:
        return json.loads((folder / "post.json").read_text("utf-8"))
    except (OSError, ValueError):
        raise Stop(f"{folder} 里没有能读的 post.json，请先 collect。") from None


def _pictures(folder):
    return sorted((folder / "成品").iterdir()) if (folder / "成品").is_dir() else []


def _code(ready) -> str:
    """Stands for everything the preview showed: any change after it gives another one."""
    shown = [[post["source"], post["account"], (post.get("uploader") or {}).get("slug"), rights, _words(post, rights), post["publish_at"], [hashlib.sha256(path.read_bytes()).hexdigest() for path in _pictures(folder)]] for folder, post, rights in ready]
    return hashlib.sha256(json.dumps(shown, ensure_ascii=False).encode()).hexdigest()[:8]


def _clock(at):
    return time.strftime("%m-%d %H:%M", time.gmtime(at + BEIJING))


def _preview(ready) -> str:
    def part(folder, post, rights):
        out = [picture for picture in post["pictures"] if not picture["use"]]
        show = lambda path: f'<img src="{html.escape(folder.name)}/{path}" alt="">'
        cut = RIGHTS[rights][1]
        return f"""<article><h2>{_clock(post['publish_at'])} · {html.escape(post['account'])}</h2><p class="n">{html.escape("UP主：" + post["uploader"]["name"]) if post.get("uploader") else "没有UP主"} · {RIGHTS[rights][0]}{f'，已裁掉底部 {cut:.0%}' if cut else ''}</p>
          <pre>{html.escape(_words(post, rights))}</pre><div>{''.join(show('成品/' + path.name) for path in _pictures(folder))}</div>
          {f"<details open><summary>没有放进去的图片</summary><div class='s'>{''.join('<figure>' + show('原图/' + p['file']) + f'<figcaption>{html.escape(p["file"] + " " + p["why"])}</figcaption></figure>' for p in out)}</div></details>" if out else ''}
          {f"<details open><summary>删掉的文字</summary><pre>{html.escape(chr(10).join(post['removed']))}</pre></details>" if post['removed'] else ''}
          {''.join(f'<p class="n">注意：{html.escape(note)}</p>' for note in post['notes'])}</article>"""
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>导入预览</title>
<style>body{{font:16px/1.6 system-ui;max-width:960px;margin:auto;padding:16px;color:#222}}article{{border-top:1px solid #ccc;padding:16px 0}}h2{{margin:0}}pre{{font:inherit;white-space:pre-wrap}}img{{width:220px;vertical-align:top;margin:0 8px 8px 0}}.s img{{width:110px}}figure{{display:inline-block;width:120px;margin:0 8px 8px 0;vertical-align:top}}.n,figcaption{{color:#666;font-size:13px}}</style>
<h1>导入预览 · {len(ready)} 篇</h1>{''.join(part(*one) for one in ready)}</html>"""


def prepare(options, web, site):
    site = Site(site)
    her = _uploader(site, options.uploader)
    posts = [(folder, _load(folder)) for folder in options.folders]
    there = {post["source"] for post in site.ask("GET", "/posts").json()["posts"]} if site.ready else set()
    ready, skipped, notes = [], [], []
    if not site.ready:
        notes.append("还没有设置网站和密钥，所以没有检查哪些文章已经导入过。")
    for folder, post in posts:
        why = "已经导入过" if post.get("post_id") or post["source"] in there or re.split(r"[?#]", post["source"])[0] in there else ""
        if why:
            skipped.append(str(folder))
            notes.append(f"{folder.name}：{why}，跳过。")
            continue
        rights = DEFAULT_RIGHTS
        post["uploader"] = her and {"slug": her["slug"], "name": her["name"]}
        used = [picture for picture in post["pictures"] if picture["use"]]
        if not 0 < len(used) <= MOST_PICTURES:
            raise Stop(f"{folder.name}：要留 1 到 {MOST_PICTURES} 张图片，现在是 {len(used)} 张。请改 post.json 里的 use。")
        if _length(post, rights) > MOST_TEXT:
            raise Stop(f"{folder.name}：文字超过 {MOST_TEXT} 个字，请先改短。")
        shutil.rmtree(folder / "成品", ignore_errors=True)
        (folder / "成品").mkdir()
        for picture in used:
            data = _finished((folder / "原图" / picture["file"]).read_bytes(), RIGHTS[rights][1] if picture["crop"] else 0)
            (folder / "成品" / picture["file"]).write_bytes(data)
        ready.append((folder, post, rights))
    if her and len(ready) > her["room"]:
        raise Stop(f"「{her['name']}」的主页最多 50 条动态，现在只放得下 {her['room']} 条。请先在后台删除旧的，或少导入几篇。")
    now, step = int(time.time()), HALF_HOUR if her else 60
    late = [post for _, post, _ in ready if not (post["publish_at"] or 0) > now + LEAD or post["publish_at"] % step]
    for post, at in zip(late, random_times(len(late), now, options.hours, step=step)):
        post["publish_at"] = at
    for folder, post, _ in ready:
        _save(folder, post)
    ready.sort(key=lambda one: one[1]["publish_at"])
    for place in {folder.parent for folder, _, _ in ready}:
        (place / "预览.html").write_text(_preview([one for one in ready if one[0].parent == place]), "utf-8")
    print(json.dumps({"code": _code(ready) if ready else None, "uploader": her and her["name"], "preview": sorted({str(folder.parent / "预览.html") for folder, _, _ in ready}),
                      "posts": [{"folder": str(folder), "title": post["title"], "account": post["account"], "time": _clock(post["publish_at"]), "pictures": len(_pictures(folder))} for folder, post, _ in ready],
                      "skipped": skipped, "notes": notes}, ensure_ascii=False, indent=2))


def publish(options, web, site):
    site = Site(site)
    ready = [(folder, post := _load(folder), DEFAULT_RIGHTS) for folder in options.folders]
    ready.sort(key=lambda one: one[1]["publish_at"] or 0)
    if _code(ready) != options.code:
        raise Stop("确认码不对：内容和用户看过的预览不一样。请重新 prepare，让用户再看一次。")
    if late := [folder.name for folder, post, _ in ready if not post.get("post_id") and post["publish_at"] <= time.time()]:
        raise Stop("发布时间已经过了，请重新 prepare：" + "、".join(late))
    done = []
    for folder, post, rights in ready:
        if not post.get("post_id"):
            sent, hers = post.setdefault("uploaded", {}), {"uploader": post["uploader"]["slug"]} if post.get("uploader") else {}
            pictures = []
            for path in _pictures(folder):
                digest = ":".join([*hers.values(), hashlib.sha256(data := path.read_bytes()).hexdigest()])    # a picture belongs to one page
                if digest not in sent:
                    sent[digest] = site.ask("POST", "/pictures", content=data, params=hers).json()["id"]
                    _save(folder, post)    # after a broken connection only the rest is sent
                pictures.append(sent[digest])
            answer = site.ask("POST", "/posts", json={"source": post["source"], "account": post["account"], "rights": rights, "text": _words(post, rights),
                                                      "pictures": list(dict.fromkeys(pictures)), "publish_at": post["publish_at"], **hers})
            post["post_id"] = "已经在网站上" if answer.status_code == 409 else answer.json()["id"]
            _save(folder, post)
        done.append({"title": post["title"], "uploader": (post.get("uploader") or {}).get("name"), "time": _clock(post["publish_at"]), "id": post["post_id"]})
    print(json.dumps({"published": done}, ensure_ascii=False, indent=2))


def main(argv=None, *, web=None, site=None) -> int:
    parser = argparse.ArgumentParser(description="把公众号文章做成网站的定时动态")
    steps = parser.add_subparsers(required=True)
    step = steps.add_parser("collect", help="收集一篇文章的文字和图片")
    step.add_argument("link")
    step.add_argument("--html", type=Path, help="在浏览器里存好的网页，微信要求验证时用")
    step.add_argument("--out", type=Path, default=Path("公众号导入"))
    step.set_defaults(run=collect)
    step = steps.add_parser("uploaders", help="列出可以选的UP主，和主页还放得下几条")
    step.set_defaults(run=uploaders)
    step = steps.add_parser("prepare", help="裁剪、排时间、出预览")
    step.add_argument("folders", nargs="+", type=Path)
    step.add_argument("--hours", type=int, default=24, choices=range(1, 30 * 24 + 1), metavar="小时")
    step.add_argument("--uploader", metavar="UP主", help="放进这位UP主的主页：名字，或主页链接 /c/ 后面的部分。不写就是没有UP主")
    step.set_defaults(run=prepare)
    step = steps.add_parser("publish", help="把用户看过的预览定时发布")
    step.add_argument("folders", nargs="+", type=Path)
    step.add_argument("--code", required=True, help="prepare 给出的确认码")
    step.set_defaults(run=publish)
    options = parser.parse_args(argv)
    try:
        options.run(options, web or httpx.Client(timeout=20, follow_redirects=True), site)
    except Stop as stop:
        print(stop)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
