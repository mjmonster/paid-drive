"""Every word of the account pages and buttons, the agreement, and the switch that opens registration.

One set for the site, edited in the portal's 「用户」 tab. The agreement is a template that says what the site really does
today; a lawyer has not confirmed it. An account keeps the id of the exact text it accepted, and that text is kept.
"""
import hashlib
import json
from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints

from .access import now

VISITS = "我们还会记录你注册时来自哪个渠道，以及你使用本站的日期。"   # app/user_stats.py
AGREEMENT = f"""一、账号
账号由用户名和密码组成，不需要手机号。请保管好密码，不要把账号借给别人。

二、购买和订阅
订阅：付一次使用一段时间。包含什么、多少天、多少钱，以付款页面写明的为准。不会自动续费，到期后停止，需要再次购买。提前续费，时间加在原来的后面；换成另一种套餐会马上开始，原来的套餐照常到期，不折算差价。
套餐以后可能调整。已经购买的，按购买时写明的内容使用到到期。
套餐是否包含微信，以付款页面写明的为准。包含时，订阅期间可以查看，到期后不再显示。
付款由支付平台处理。付款或使用中遇到问题，请联系客服。

三、AI 聊天
使用 AI 聊天前，还需要年满 18 周岁，并同意它的《服务协议》和《隐私政策》。

四、我们保存什么
用户名、加密后的密码、注册和登录时间、你购买的内容，以及你自愿填写的邮箱。我们看不到你的密码。下单时，我们会保存 IP 地址（用来推算所在城市）、设备和浏览器类型，以及你从哪个渠道来到本站。如果你使用 AI 聊天，聊天也会和账号关联。{VISITS}我们用 Cookie 记住你的浏览器和登录状态。

五、用来做什么
让你换手机后仍能看到已购内容，处理付款、核对异常付款，统计访问和销售，以及在你联系客服时找到你的账号和订单。

六、忘记密码
请联系客服。客服会核对你的购买记录或邮箱，再重置密码。

七、你可以做什么
你可以随时修改密码、修改或删除邮箱。需要删除账号，请联系客服。"""


def _words(longest):
    return Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=longest)]


class AccountWords(BaseModel):
    model_config = ConfigDict(extra="forbid")
    entry: _words(12) = "登录 / 注册"
    mine: _words(12) = "我的账号"
    top_entry: _words(8) = "登录 / 注册"
    top_mine: _words(8) = "我的"
    panel_none: _words(40) = "还没有订阅。"
    panel_all: _words(16) = "查看全部和设置"
    save_prompt: _words(24) = "注册账号，换手机也能看"
    kept: _words(60) = "已存入你的账号，换手机登录后也能看到。"
    back: _words(12) = "返回"
    register_title: _words(20) = "注册账号"
    register_text: _words(120) = "不需要手机号。注册后，换手机登录也能看到已购内容。"
    quick_button: _words(16) = "同意协议，一键注册"
    register_button: _words(16) = "同意协议并注册"
    to_login: _words(24) = "已有账号？去登录"
    agree: _words(40) = "注册前请阅读"
    agreement_name: _words(20) = "《账号协议》"
    agreement: _words(10000) = AGREEMENT
    login_title: _words(20) = "登录"
    login_button: _words(12) = "登录"
    to_register: _words(24) = "没有账号？去注册"
    forgot: _words(80) = "忘记密码？请联系客服重置。"
    to_reset: _words(24) = "重设密码"
    reset_title: _words(20) = "重设密码"
    reset_text: _words(120) = "需要填写现在的密码。重设后会直接登录，其他设备需要重新登录。"
    reset_who: _words(20) = "用户名或邮箱"
    reset_button: _words(12) = "重设并登录"
    done_title: _words(20) = "注册成功"
    done_text: _words(120) = "请截图或复制下面的账号和密码。我们看不到你的密码，之后不会再显示。"
    copy_button: _words(16) = "复制账号和密码"
    done_button: _words(12) = "我已保存，继续"
    purchases_title: _words(20) = "已购内容"
    subscriptions_title: _words(20) = "我的订阅"
    chats_title: _words(20) = "AI 聊天"
    nothing: _words(40) = "这里还没有内容。"
    merge_text: _words(120) = "这台设备上有登录前购买的内容或 AI 聊天。如果是你的，可以加入账号。"
    merge_button: _words(16) = "加入我的账号"
    email_title: _words(20) = "找回邮箱（选填）"
    email_text: _words(120) = "可以用它重设密码。忘记密码时，客服也可以用它找到你的账号。"
    email_button: _words(12) = "保存邮箱"
    password_title: _words(20) = "修改密码"
    password_text: _words(120) = "修改后，其他设备需要重新登录。"
    password_button: _words(12) = "修改密码"
    logout_button: _words(12) = "退出登录"
    logout_text: _words(120) = "退出后，这台设备看不到账号里的内容，重新登录就能看到。"
    invite_title: _words(20) = "UP主邀请"
    invite_text: _words(120) = "邀请你管理「{名字}」的主页。请注册一个账号，或者先登录。"
    invite_button: _words(12) = "接受邀请"
    pages_title: _words(20) = "我管理的主页"


_LABELS = {   # name: (group; label; rows of the field, 0 = one line; help)
    "entry": ("主页上的按钮", "页脚按钮（未登录）", 0, ""), "mine": ("主页上的按钮", "页脚按钮（已登录）", 0, "也是账号页的标题"), "top_entry": ("主页上的按钮", "右上角按钮（未登录）", 0, "打开登录和注册"), "top_mine": ("主页上的按钮", "右上角按钮（已登录）", 0, "打开小窗：用户名、邮箱和订阅"),
    "panel_none": ("主页上的按钮", "右上角小窗：没有订阅时", 0, ""), "panel_all": ("主页上的按钮", "右上角小窗：去账号页的按钮", 0, ""),
    "save_prompt": ("主页上的按钮", "买家卡片里的按钮", 0, "只给已购买、还没登录的人看"),
    "kept": ("主页上的按钮", "登录后付款成功的说明", 0, ""), "back": ("我的账号", "返回按钮", 0, ""),
    "register_title": ("注册", "标题", 0, ""), "register_text": ("注册", "说明", 2, ""), "quick_button": ("注册", "自动生成账号并注册的按钮", 0, "必须写明「同意」"), "register_button": ("注册", "注册按钮", 0, "必须写明「同意」"), "to_login": ("注册", "去登录的按钮", 0, ""),
    "done_title": ("注册", "成功后的标题", 0, ""), "done_text": ("注册", "成功后的说明", 2, ""), "copy_button": ("注册", "复制按钮", 0, ""), "done_button": ("注册", "继续按钮", 0, ""),
    "agree": ("协议", "按钮上方的一句话", 0, "后面接协议名称，点开看全文"), "agreement_name": ("协议", "协议名称", 0, ""), "agreement": ("协议", "协议全文", 14, "每个版本都会留底"),
    "login_title": ("登录", "标题", 0, ""), "login_button": ("登录", "登录按钮", 0, ""), "to_register": ("登录", "去注册的按钮", 0, ""), "forgot": ("登录", "忘记密码的提示", 2, ""),
    "to_reset": ("重设密码", "登录页里的按钮", 0, ""), "reset_title": ("重设密码", "标题", 0, ""), "reset_text": ("重设密码", "说明", 2, ""), "reset_who": ("重设密码", "第一个输入框的名称", 0, ""), "reset_button": ("重设密码", "提交按钮", 0, ""),
    "purchases_title": ("我的账号", "已购内容的标题", 0, ""), "subscriptions_title": ("我的账号", "订阅的标题", 0, ""), "chats_title": ("我的账号", "聊天的标题", 0, ""), "nothing": ("我的账号", "什么都没有时", 0, ""),
    "merge_text": ("我的账号", "登录前购买的内容：说明", 2, ""), "merge_button": ("我的账号", "登录前购买的内容：按钮", 0, ""),
    "email_title": ("我的账号", "邮箱标题", 0, "注册成功后和右上角小窗里也用"), "email_text": ("我的账号", "邮箱说明", 2, "注册成功后和右上角小窗里也用"), "email_button": ("我的账号", "邮箱按钮", 0, "右上角小窗里也用"),
    "password_title": ("我的账号", "修改密码标题", 0, ""), "password_text": ("我的账号", "修改密码说明", 2, ""), "password_button": ("我的账号", "修改密码按钮", 0, ""),
    "logout_button": ("我的账号", "退出按钮", 0, ""), "logout_text": ("我的账号", "退出说明", 2, ""),
    "invite_title": ("UP主邀请", "标题", 0, ""), "invite_text": ("UP主邀请", "说明", 2, "{名字} 会换成UP主的名字"), "invite_button": ("UP主邀请", "接受按钮", 0, ""), "pages_title": ("UP主邀请", "账号页里的标题", 0, "")}
FIELDS = [{"name": name, "group": group, "label": label, "rows": rows, "help": help,
           "longest": next(m.max_length for m in AccountWords.model_fields[name].metadata if getattr(m, "max_length", None))}
          for name, (group, label, rows, help) in _LABELS.items()]


def _row(con):
    return con.execute("SELECT * FROM account_settings WHERE id=1").fetchone()


def load(con) -> dict:
    row = _row(con)
    return {**AccountWords().model_dump(), **(json.loads(row["content_json"]) if row else {})}


def store(con, words: AccountWords):
    """Pressing the button is the consent (owner, 2026-12-30: no tick box), so the button has to say so."""
    if not all("同意" in button for button in (words.register_button, words.quick_button)):
        raise ValueError("两个注册按钮都要写明「同意」，因为点按钮就表示同意协议。")
    con.execute("INSERT INTO account_settings(id,content_json,updated_at) VALUES(1,?,?) ON CONFLICT(id) DO UPDATE SET content_json=excluded.content_json,updated_at=excluded.updated_at",
                (json.dumps(words.model_dump(), ensure_ascii=False), now()))


def is_open(con) -> bool:
    row = _row(con)
    return bool(row and row["is_open"])


def login_required(con, user_id) -> bool:
    """Owner, 2026-12-29: buying and the AI chat are for logged-in users. Only once accounts are open, or nobody could
    buy. What someone bought before stays open to them without an account."""
    return not user_id and is_open(con)


def switch(con, on):
    con.execute("INSERT INTO account_settings(id,content_json,is_open,updated_at) VALUES(1,'{}',?,?) ON CONFLICT(id) DO UPDATE SET is_open=excluded.is_open", (on, now()))


def agreement(con) -> dict:
    """The text, and an id made from it: another text is another id."""
    text = load(con)["agreement"]
    return {"id": hashlib.sha256(text.encode()).hexdigest()[:16], "text": text}


def behind(con) -> bool:
    """The saved agreement is from before the days of use were kept, or leaves them out. It never changes by itself."""
    return "使用本站的日期" not in load(con)["agreement"]


def keep_agreement(con) -> str:
    shown = agreement(con)
    con.execute("INSERT OR IGNORE INTO account_agreements(id,text,created_at) VALUES(?,?,?)", (shown["id"], shown["text"], now()))
    return shown["id"]
