"""Text messages with a code. The rest of the site knows only `Sender`, and is given `Messages`, which decides who sends
(Proxy): Tencent Cloud once its keys are in the portal and the site runs for real, otherwise the stand-in, which sends
nothing and whose codes the portal's 「用户」 tab shows. So a developer's computer never sends a real one.
"""
from abc import ABC, abstractmethod
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import hmac
import json
import logging
import re

import httpx

from .access import now

log = logging.getLogger("paiddrive.sms")
HOST, REGION, MINUTES = "sms.tencentcloudapi.com", "ap-guangzhou", "5"   # MINUTES: phone_codes.VALID, in words of the template


class NotSent(Exception):
    """The provider did not take the message. Its text is the provider's code for the reason, never the message."""


def masked(phone) -> str:
    return f"{phone[:3]}****{phone[-4:]}"


class Sender(ABC):
    @abstractmethod
    def send(self, phone, code, purpose):
        """``phone``: 11 digits. NotSent when it failed. Neither the number nor the code may reach a log."""


class StandIn(Sender):
    def __init__(self):
        self.sent = deque(maxlen=20)   # in memory only: a restart forgets them

    def send(self, phone, code, purpose):
        self.sent.append({"phone": phone, "code": code, "purpose": purpose, "at": now()})
        log.info("stand-in, nothing was sent: %s for %s", masked(phone), purpose)


# ---- Tencent Cloud -----------------------------------------------------------------------------

@dataclass(frozen=True)
class Account:
    secret_id: str = field(repr=False)
    secret_key: str = field(repr=False)
    app_id: str
    sign_name: str       # the name in front of the message, 【…】
    template_id: str
    minutes: bool        # the approved text has a second blank, for how long the code is valid


def signed(account, phone, code, stamp) -> tuple:
    """(headers, body) of SendSms 2021-01-11, signed the TC3-HMAC-SHA256 way (cloud.tencent.com/document/api/382/52072)."""
    body = json.dumps({"PhoneNumberSet": ["+86" + phone], "SmsSdkAppId": account.app_id, "TemplateId": account.template_id, "SignName": account.sign_name,
                       "TemplateParamSet": [code, MINUTES] if account.minutes else [code]}).encode()
    day = datetime.fromtimestamp(stamp, timezone.utc).strftime("%Y-%m-%d")
    scope, names = f"{day}/sms/tc3_request", "content-type;host"
    request = f"POST\n/\n\ncontent-type:application/json\nhost:{HOST}\n\n{names}\n{hashlib.sha256(body).hexdigest()}"
    key = ("TC3" + account.secret_key).encode()
    for part in (day, "sms", "tc3_request"):
        key = hmac.new(key, part.encode(), hashlib.sha256).digest()
    signature = hmac.new(key, f"TC3-HMAC-SHA256\n{stamp}\n{scope}\n{hashlib.sha256(request.encode()).hexdigest()}".encode(), hashlib.sha256).hexdigest()
    return {"Content-Type": "application/json", "Host": HOST, "X-TC-Action": "SendSms", "X-TC-Version": "2021-01-11", "X-TC-Region": REGION, "X-TC-Timestamp": str(stamp),
            "Authorization": f"TC3-HMAC-SHA256 Credential={account.secret_id}/{scope}, SignedHeaders={names}, Signature={signature}"}, body


class Tencent(Sender):
    def __init__(self, account, transport=None):
        self.account, self.transport = account, transport

    def send(self, phone, code, purpose):
        headers, body = signed(self.account, phone, code, now())
        try:
            with httpx.Client(timeout=10.0, follow_redirects=False, transport=self.transport) as client:
                answer = client.post(f"https://{HOST}/", headers=headers, content=body).json()["Response"]
            if "Error" in answer:
                raise NotSent(str(answer["Error"]["Code"])[:100])
            result = (answer.get("SendStatusSet") or [{"Code": "empty"}])[0]["Code"]
        except httpx.HTTPError as error:
            raise NotSent(type(error).__name__) from None
        except (ValueError, KeyError, TypeError):
            raise NotSent("bad_answer") from None
        if result != "Ok":
            raise NotSent(str(result)[:100])


# ---- who sends, and the keys (Repository for sms_settings) ------------------------------------------

class Messages(Sender):
    def __init__(self, db, box, live):
        self.db, self.box, self.live = db, box, live
        self.transport = None     # network seam: tests swap in httpx.MockTransport; None means real HTTP
        self.stand_in, self.failed = StandIn(), None

    @staticmethod
    def _row(con):
        return con.execute("SELECT * FROM sms_settings WHERE id=1").fetchone()

    def _keys(self, row) -> dict | None:
        opened = row and self.box.open(row["keys_locked"])
        return json.loads(opened) if opened else None

    def _account(self, con) -> Account | None:
        row = self._row(con)
        keys = self._keys(row)
        return Account(**keys, **json.loads(row["account_json"])) if keys else None

    def real(self, con) -> bool:
        """Whether a message would really go out."""
        return self.live and self._account(con) is not None

    @property
    def sent(self):
        """What the stand-in was given."""
        return self.stand_in.sent

    def send(self, phone, code, purpose):
        with self.db.connection() as con:
            account = self._account(con) if self.live else None
        try:
            (Tencent(account, self.transport) if account else self.stand_in).send(phone, code, purpose)
            self.failed = None
        except NotSent as error:
            self.failed = {"why": str(error), "at": now()}
            raise

    def described(self, con) -> dict:
        """What the portal may show: never a key, only the end of the id."""
        row = self._row(con)
        return {"app_id": "", "sign_name": "", "template_id": "", "minutes": True, **(json.loads(row["account_json"]) if row else {}), "hint": row["hint"] if row else "",
                "ready": self._keys(row) is not None, "live": self.live, "real": self.real(con), "failed": self.failed}

    def save(self, con, secret_id, secret_key, app_id, sign_name, template_id, minutes):
        """Both keys empty: the saved ones stay. ValueError carries the message for the admin."""
        if not re.fullmatch(r"\d{5,20}", app_id):
            raise ValueError("SdkAppId 只能是数字，在腾讯云短信控制台的「应用管理」里。")
        if not re.fullmatch(r"\d{1,20}", template_id):
            raise ValueError("模板 ID 只能是数字，在腾讯云短信控制台的「正文模板管理」里。")
        if not re.fullmatch(r"[\w\u4e00-\u9fa5]{2,20}", sign_name):
            raise ValueError("请填写审核通过的签名内容，不要带【】。")
        row = self._row(con)
        if secret_id or secret_key:
            if not all(re.fullmatch(r"[A-Za-z0-9_-]{10,100}", key) for key in (secret_id, secret_key)):
                raise ValueError("SecretId 和 SecretKey 要一起填写，请从腾讯云完整复制。")
            locked, hint = self.box.lock(json.dumps({"secret_id": secret_id, "secret_key": secret_key})), secret_id[-4:]
        elif self._keys(row):
            locked, hint = row["keys_locked"], row["hint"]
        else:
            raise ValueError("请填写 SecretId 和 SecretKey。")
        account = json.dumps({"app_id": app_id, "sign_name": sign_name, "template_id": template_id, "minutes": minutes}, ensure_ascii=False)
        con.execute("INSERT INTO sms_settings(id,account_json,keys_locked,hint,updated_at) VALUES(1,?,?,?,?) ON CONFLICT(id) DO UPDATE SET account_json=excluded.account_json,keys_locked=excluded.keys_locked,hint=excluded.hint,updated_at=excluded.updated_at",
                    (account, locked, hint, now()))

    @staticmethod
    def remove(con) -> bool:
        return con.execute("DELETE FROM sms_settings").rowcount > 0
