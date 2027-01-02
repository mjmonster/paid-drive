"""Which channel brought a visitor here, from the best clue available:

1. the link's own tag, /c/<slug>?src=douyin (any short name the admin makes up);
2. the site that linked here;
3. the app the page opened in: WeChat, Douyin and others send no referrer.

``src``, not ``from``: WeChat adds its own from=... to every link shared in it.
"""
import re

DIRECT = "direct"            # no clue: typed, bookmarked, or an app that says nothing
UNRECORDED = "unrecorded"    # first came before sources were recorded, or the visit was never reported
SPECIAL = {DIRECT: "直接访问 / 未知", UNRECORDED: "无来源记录"}

# key: (name, sites, marks in the browser's user agent)
CHANNELS = {
    "wechat": ("微信", ("weixin.qq.com", "wechat.com"), ("micromessenger",)),
    "douyin": ("抖音", ("douyin.com", "iesdouyin.com"), ("aweme",)),
    "xiaohongshu": ("小红书", ("xiaohongshu.com", "xhslink.com"), ("xhsdiscover",)),
    "kuaishou": ("快手", ("kuaishou.com",), ("kwai",)),
    "bilibili": ("B站", ("bilibili.com", "b23.tv"), ("biliapp",)),
    "weibo": ("微博", ("weibo.com", "weibo.cn", "t.cn"), ("weibo",)),
    "qq": ("QQ", ("qq.com",), (" qq/",)),
    "zhihu": ("知乎", ("zhihu.com",), ("zhihuhybrid",)),
    "tieba": ("贴吧", ("tieba.baidu.com",), ("tieba",)),
    "baidu": ("百度", ("baidu.com",), ("baiduboxapp",)),
    "google": ("Google", ("google.com", "google.com.hk"), ()),
    "bing": ("必应", ("bing.com",), ()),
    "sogou": ("搜狗", ("sogou.com",), ()),
    "so": ("360搜索", ("so.com",), ()),
}
_TAG = re.compile(r"[\w-]{1,32}")   # no dots, so a tag never looks like a site
_HOST = re.compile(r"(?=.{4,100}$)([a-z0-9-]+\.)+[a-z0-9-]{2,}")


def classify(src: str | None, referrer: str | None, user_agent: str) -> str:
    tag = (src or "").strip().lower()
    if _TAG.fullmatch(tag) and tag not in SPECIAL:
        return tag
    host = (referrer or "").strip().lower()
    if _HOST.fullmatch(host):
        # In order: weixin.qq.com is WeChat before it is QQ.
        return next((key for key, (_, sites, _) in CHANNELS.items()
                     if any(host == site or host.endswith("." + site) for site in sites)), host)
    agent = user_agent.lower()
    return next((key for key, (_, _, marks) in CHANNELS.items() if any(mark in agent for mark in marks)), DIRECT)


def label(source: str, noted: dict | None = None) -> str:
    """The channel's name, with the admin's note (see ``notes``) when there is one."""
    name = SPECIAL.get(source) or (CHANNELS[source][0] if source in CHANNELS else source)
    note = (noted or {}).get(source)
    return f"{name}（{note}）" if note else name


def notes(con) -> dict:
    return {r["source"]: r["note"] for r in con.execute("SELECT source,note FROM source_notes ORDER BY source")}


def write_note(con, source: str, note: str) -> str:
    """Say what a channel stands for; an empty note removes it. Returns the channel as it is recorded."""
    source, note = source.strip().lower(), " ".join(note.split())
    if source in SPECIAL or not (_TAG.fullmatch(source) or _HOST.fullmatch(source)):
        raise ValueError("渠道名只能用文字、数字、- 和 _，不能有空格，最多 32 个字。")
    if note:
        con.execute("INSERT INTO source_notes(source,note) VALUES(?,?) ON CONFLICT(source) DO UPDATE SET note=excluded.note", (source, note))
    else:
        con.execute("DELETE FROM source_notes WHERE source=?", (source,))
    return source
