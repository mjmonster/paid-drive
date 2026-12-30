"""「AI 分身」: what must be set before an uploader's switch can be turned on (Specification: one list, read by the
switch, by the page it opens, and by the portal's checklist).

"Set" means saved by the admin at least once, even as it stands: nobody should meet a price, an introduction
or a notice that no one has looked at.
"""
from . import chat_terms, companion


def checklist(con, creator_id, model_name) -> list:
    """[{id, label, done, part}] in the order to do them; ``part`` is the portal screen where it is set."""
    row = con.execute("SELECT tuning_json,look_json,intro_json FROM personas WHERE creator_id=?", (creator_id,)).fetchone()
    styled, introduced = (row["look_json"] != "{}", row["intro_json"] != "{}") if row else (False, False)
    tuning = companion.tuning(con, creator_id)
    return [{"id": name, "label": label, "done": bool(done), "part": part} for name, label, done, part in (
        ("persona", "人设", row, "talk"),
        ("model", "AI 模型和密钥", model_name, "talk"),
        ("unlock", "解锁费", tuning["unlock_cents"] is not None, "tuning"),
        ("packs", "套餐和价格（至少一种）", tuning["packs"], "tuning"),
        ("intro", "详情页", introduced, "intro"),
        ("texts", "「AI 聊天说明」等聊天文字", styled, "texts"),
        ("terms", "18+ 提示、服务协议和隐私政策", chat_terms.confirmed(con), "terms"))]


def missing(con, creator_id, model_name) -> str:
    """The labels still open, for a message; empty when it is ready."""
    return "、".join(item["label"] for item in checklist(con, creator_id, model_name) if not item["done"])
