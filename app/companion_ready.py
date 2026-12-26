"""「AI 分身」: what must be set before an uploader's switch can be turned on (Specification: one list, read by the
switch, by the page it opens, and by the portal's checklist).

"Set" means saved by the admin at least once, even as it stands: nobody should meet a price, a number of free
replies or a notice that no one has looked at.
"""
from . import companion


def checklist(con, creator_id, model_name) -> list:
    """[{id, label, done, part}] in the order to do them; ``part`` is the portal screen where it is set."""
    row = con.execute("SELECT tuning_json,look_json FROM personas WHERE creator_id=?", (creator_id,)).fetchone()
    tuned, styled = (row["tuning_json"] != "{}", row["look_json"] != "{}") if row else (False, False)
    terms = con.execute("SELECT 1 FROM chat_terms WHERE id=1").fetchone()
    return [{"id": name, "label": label, "done": bool(done), "part": part} for name, label, done, part in (
        ("persona", "人设", row, "talk"),
        ("model", "AI 模型和密钥", model_name, "talk"),
        ("free", "免费回复条数", tuned, "tuning"),
        ("packs", "套餐和价格（至少一种）", companion.tuning(con, creator_id)["packs"], "tuning"),
        ("texts", "「开始之前」等聊天文字", styled, "texts"),
        ("terms", "18+ 提示、服务协议和隐私政策", terms, "terms"))]


def missing(con, creator_id, model_name) -> str:
    """The labels still open, for a message; empty when it is ready."""
    return "、".join(item["label"] for item in checklist(con, creator_id, model_name) if not item["done"])
