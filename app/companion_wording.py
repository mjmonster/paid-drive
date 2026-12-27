"""「AI 分身」: everywhere a phrase stands in what a fan can read. A legal wording is often repeated, and changing one
place of three would contradict the other two."""
from . import chat_terms, companion, companion_chooser as choosers, companion_intro as intros, companion_look as looks, companion_rules as rules, creators, page as pages

AROUND = 24   # characters shown on each side


def _shared(con):
    """(where, the portal screen, its field, the text)"""
    terms = chat_terms.load(con)
    for field in chat_terms.FIELDS:
        yield f"{field['group']}：{field['label']}", "terms", field["name"], terms[field["name"]]
    chooser = choosers.load(con)
    yield "选人页：标题", "choose", "title", chooser["title"]
    yield "选人页：说明", "choose", "text", chooser["text"]


def _hers(con, creator_id, page):
    persona, _ = companion.load(con, creator_id)
    if persona is None:
        return
    look, intro = looks.load(con, creator_id), intros.load(con, creator_id, page)
    texts, box = look["texts"], look["box"]
    yield "开场白", "talk", "opening", companion.opening(persona, page)
    yield "聊天文字：开始之前的标题", "texts", "texts.title", texts["title"]
    for n, line in enumerate(texts["lines"]):
        yield f"聊天文字：第{'一二三四五'[n]}条", "texts", f"texts.lines.{n}", line
    for name, label in (("button", "按钮"), ("placeholder", "输入框里的提示"), ("ended", "回复用完时"), ("about", "关于 AI 分身")):
        yield f"聊天文字：{label}", "texts", "texts." + name, texts[name]
    for name, label in (("title", "标题"), ("text", "说明"), ("paid_text", "已付款的人看到的说明")):
        yield f"主页小方框：{label}", "box", "box." + name, box[name]
    for name, label in (("line", "一句话介绍"), ("bio", "简介"), ("heading", "小标题"), ("note", "文字"), ("button", "解锁按钮")):
        yield f"详情页：{label}", "intro", name, intro[name]
    for n, tag in enumerate(intro["tags"]):
        yield "详情页：标签", "intro", f"tags.{n}", tag
    for n, said in enumerate(intro["chat"]):
        yield "详情页：聊天示例", "intro", f"chat.{n}", said["text"]
    yield "客服弹窗（在「编辑」里改）", None, None, (page.get("support") or {}).get("text") or pages.SUPPORT_TEXT


def find(con, mode, catalog, phrase) -> list:
    """[{who, slug, where, part, field, text}]: ``who`` is None for what all uploaders share; ``part`` and ``field`` are
    where the portal changes it."""
    places = [(None, None, *place) for place in _shared(con)]
    for c in creators.listing(con, mode):
        page = pages.load(con, catalog.get(c["id"]))
        places += [(rules.name_of(page), c["slug"], *place) for place in _hers(con, c["id"], page)]
    found = []
    for who, slug, where, part, field, text in places:
        at = text.casefold().find(phrase.casefold())
        if at >= 0:
            start, end = max(0, at - AROUND), at + len(phrase) + AROUND
            found.append({"who": who, "slug": slug, "where": where, "part": part, "field": field,
                          "text": ("…" if start else "") + " ".join(text[start:end].split()) + ("…" if end < len(text) else "")})
    return found
