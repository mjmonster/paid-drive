"""「AI 分身」: which model provider answers, entered in the admin portal (Repository).

The API key is encrypted in the database and opened only to call the provider. The portal gets its
last four characters and nothing more.
"""
from dataclasses import dataclass, field
import re

from .access import now


@dataclass(frozen=True)
class Provider:
    name: str
    url: str
    example: str


# A fixed list: with a free address, anyone holding the admin login could have the key and the chats sent to themselves.
PROVIDERS = {
    "deepseek": Provider("DeepSeek", "https://api.deepseek.com", "deepseek-flash"),
    "qwen": Provider("阿里云百炼（通义千问）", "https://dashscope.aliyuncs.com/compatible-mode/v1", "qwen-plus"),
    "hunyuan": Provider("腾讯混元", "https://api.hunyuan.cloud.tencent.com/v1", "hunyuan-turbos-latest"),
    "doubao": Provider("火山方舟（豆包）", "https://ark.cn-beijing.volces.com/api/v3", ""),
    "kimi": Provider("月之暗面（Kimi）", "https://api.moonshot.cn/v1", "moonshot-v1-8k"),
    "glm": Provider("智谱（GLM）", "https://open.bigmodel.cn/api/paas/v4", "glm-4-flash"),
}


@dataclass(frozen=True)
class Account:
    url: str
    model: str
    key: str = field(repr=False)


class ModelSettings:
    def __init__(self, db, box):
        self.db, self.box = db, box

    def _row(self, con):
        return con.execute("SELECT * FROM companion_settings WHERE id=1").fetchone()

    def account(self) -> Account | None:
        """What is needed to call the provider; None when nothing usable is saved."""
        with self.db.connection() as con:
            row = self._row(con)
        key = row and row["provider"] in PROVIDERS and self.box.open(row["key_locked"])
        return Account(PROVIDERS[row["provider"]].url, row["model"], key) if key else None

    def described(self) -> dict:
        """What the portal may show."""
        with self.db.connection() as con:
            row = self._row(con)
        return {"provider": row["provider"] if row else "", "model": row["model"] if row else "", "key_hint": row["key_hint"] if row else "",
                "ready": self.account() is not None,
                "providers": [{"id": key, "name": p.name, "example": p.example} for key, p in PROVIDERS.items()]}

    def save(self, con, provider, model, key):
        """An empty key keeps the saved one. ValueError carries the message for the admin."""
        if provider not in PROVIDERS:
            raise ValueError("请选择列表里的模型服务商。")
        if not re.fullmatch(r"[A-Za-z0-9._:/-]{1,100}", model):
            raise ValueError("请填写模型名称，只能包含字母、数字和 . _ : / -。")
        if key:
            if not re.fullmatch(r"[\x21-\x7e]{12,500}", key):
                raise ValueError("API 密钥格式不正确，请从服务商后台完整复制。")
            locked, hint = self.box.lock(key), key[-4:]
        else:
            row = self._row(con)
            if not row or row["provider"] != provider or not self.box.open(row["key_locked"]):
                raise ValueError("请填写这家服务商的 API 密钥。")
            locked, hint = row["key_locked"], row["key_hint"]
        con.execute("INSERT INTO companion_settings(id,provider,model,key_locked,key_hint,updated_at) VALUES(1,?,?,?,?,?) "
                    "ON CONFLICT(id) DO UPDATE SET provider=excluded.provider,model=excluded.model,key_locked=excluded.key_locked,"
                    "key_hint=excluded.key_hint,updated_at=excluded.updated_at", (provider, model, locked, hint, now()))

    def remove(self, con):
        con.execute("DELETE FROM companion_settings")
