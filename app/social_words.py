"""The new app (动态 / 聊天 / 我的): who may open it, and every text on it (Repository).

One set of texts for the whole site (owner, 2027-01-01): a text the admin never touched is the shared one below, so
improving a default reaches everyone who kept it. Only what differs is saved.
"""
from dataclasses import dataclass
import json
import re
import secrets

from .access import now

STAGES = ("off", "preview", "on")   # closed; for whoever opened the preview link; for everyone


@dataclass(frozen=True)
class Text:
    name: str
    group: str
    label: str
    usual: str
    longest: int = 24


def _group(title, *texts):
    return [Text(name, title, label, usual, *longest) for name, label, usual, *longest in texts]


# A new text needs one line here and nothing else: the portal and the pages read this list.
TEXTS = [
    *_group("品牌和底部按钮", ("product", "产品名", "PaidDrive"), ("tab_posts", "第一个按钮", "动态", 6), ("tab_chat", "第二个按钮", "聊天", 6), ("tab_me", "第三个按钮", "我的", 6)),
    *_group("看图和上锁", ("locked", "上锁的图片", "这张图片上锁了", 40), ("locked_button", "上锁图片的按钮", "查看订阅套餐", 16), ("subscribe", "名字旁的按钮", "订阅", 8),
            ("more", "长文字：展开", "展开", 8), ("less", "长文字：收起", "收起", 8)),
    *_group("聊天页", ("chat_title", "标题", "聊天"), ("subscribed_count", "已订阅人数", "已订阅 {人数} 位"), ("unread", "未读数字（读屏用）", "{数量} 条未读消息", 30), ("more_uploaders", "折叠的一组", "更多 UP主")),
    *_group("UP主主页", ("her_posts", "动态一栏", "我的动态", 12), ("her_chat", "聊天按钮", "聊天", 8), ("her_ai_chat", "AI 聊天按钮（能和真人聊天时）", "AI 聊天", 8), ("her_subscribe", "订阅按钮", "订阅", 8), ("her_plan", "订阅一栏：标题", "订阅", 12),
            ("her_plan_left", "订阅一栏：已订阅", "{套餐}，还剩 {天数} 天", 40), ("her_plan_bought", "订阅一栏：单独买过", "已购内容，一直可以看", 40), ("her_plan_none", "订阅一栏：未订阅", "还没有订阅", 40),
            ("wechat", "右上角微信按钮", "解锁微信", 10), ("wechat_open", "已解锁微信的按钮", "查看微信", 10),
            ("background", "本人：换背景按钮", "换背景", 10), ("background_save", "本人：保存背景", "保存", 8), ("background_cancel", "本人：取消", "取消", 8),
            ("background_waiting", "本人：等待审核", "新背景审核中，通过后所有人可见", 60)),
    *_group("和UP主聊天", ("talk_empty", "还没有消息时", "打个招呼吧。回复可能要等一会儿，你的消息会一直在这里。", 80), ("talk_write", "输入框", "想说点什么？", 20), ("talk_send", "发送按钮（读屏用）", "发送", 8), ("talk_sending", "正在发送", "发送中", 12),
            ("talk_failed", "没发出去", "没发出去，点一下重试", 20), ("talk_older", "看更早的消息", "更早的消息", 12), ("talk_new", "往上看时来了新消息", "有新消息", 12),
            ("talk_offer_title", "还没订阅：标题", "订阅后，就能和她聊天", 24), ("talk_offer_text", "还没订阅：说明", "订阅包含「真人聊天」的套餐就可以开始。仅限年满 18 周岁的用户，回复可能要等一会儿。", 80), ("talk_offer_button", "还没订阅：按钮", "查看订阅套餐", 16), ("talk_renew", "到期后的按钮", "续订", 8)),
    *_group("聊天的安全", ("talk_rules", "聊天窗口上方的规则（粉丝看到）", "仅限年满 18 周岁。不能发送或索要联系方式、链接和色情内容。", 80), ("desk_rules", "聊天窗口上方的规则（UP主看到）", "不能发送或索要联系方式、链接和色情内容。对方未满 18 岁时，请停止聊天并举报。", 80),
            ("talk_minor", "未满 18 岁，聊天已关闭", "这个聊天只对成年人开放，我们就聊到这里吧。有烦心事的话，可以找爸爸妈妈或老师说说。如果是误会，请联系客服。", 120), ("talk_farewell", "点了「未满 18 周岁」之后", "聊天只对成年人开放，其他内容可以继续看。", 60),
            ("talk_muted", "被禁言时，代替输入框", "你现在不能发言：{原因}。有疑问请联系客服。", 60), ("report", "举报按钮（读屏用）", "举报这条消息", 12), ("report_title", "举报窗口：标题", "举报这条消息", 16), ("report_text", "举报窗口：说明", "客服会查看这条消息和它前后的聊天。", 60),
            ("report_reason", "举报窗口：输入框", "哪里不合适？（可以不填）", 30), ("report_send", "举报窗口：按钮", "提交举报", 8), ("report_done", "举报之后", "已收到，客服会处理。", 30),
            ("help_title", "求助窗口：标题", "听到你这么说，我们很担心你。", 30), ("help_text", "求助窗口：说明", "请现在就联系你信任的人，或者拨打下面的电话。", 80), ("help_line", "求助窗口：12356 的名字", "全国心理援助热线", 16), ("help_ambulance", "求助窗口：120 的名字", "急救", 8), ("help_police", "求助窗口：110 的名字", "报警", 8),
            ("help_fine", "求助窗口：小字", "12356 各地的服务时间不同。打不通又很危急时，请直接拨打 120 或 110。", 80)),
    *_group("聊天里不能发的", ("refused_contact", "联系方式和链接", "请不要发送联系方式或链接。", 60), ("refused_sexual", "色情内容", "这条消息不能发送，换个说法吧。", 60), ("refused_paid", "UP主发付费内容", "这是付费内容，不能直接发在聊天里。", 60), ("refused_young", "UP主说自己未满 18 岁", "本站只对成年人开放，不能说自己未满 18 岁。", 60), ("refused_word", "后台列出的词", "这条消息里有不能发送的词，换个说法吧。", 60),
            ("refused_muted", "被禁言的人", "你现在不能发言：{原因}", 60), ("refused_ended", "订阅已到期", "订阅已到期，续订后可以继续聊。", 60), ("refused_off", "UP主暂停聊天", "她现在不接收新消息，以前的消息还能看。", 60), ("refused_minor", "UP主回复未成年人", "对方说自己未满 18 岁，这个聊天已经关闭。", 60)),
    *_group("UP主的收件箱", ("inbox_title", "标题", "收件箱", 12), ("inbox_waiting", "多少人在等", "{数量} 位在等回复", 24), ("inbox_empty", "没有消息时", "还没有人写消息", 40), ("inbox_more", "显示更多", "再显示一些", 12), ("waited_minutes", "等了几分钟", "等了 {数量} 分钟", 16),
            ("waited_hours", "等了几小时", "等了 {数量} 小时", 16), ("waited_days", "等了几天", "等了 {数量} 天", 16), ("answered", "已经回复", "已回复", 10), ("inbox_urgent", "可能有危险的人", "可能有危险，请先回复", 16), ("fan_plan", "粉丝的订阅", "订阅还剩 {天数} 天", 24), ("fan_no_plan", "粉丝没有订阅", "现在没有订阅", 24)),
    *_group("订阅窗口", ("plans_title", "标题", "选择订阅套餐"), ("plans_text", "说明", "付款后立即生效，不会自动续费。", 80), ("plans_one", "只订阅一位", "只订阅她", 12), ("plans_all", "订阅全部", "全部 UP主", 12),
            ("plans_all_text", "订阅全部：说明", "包含以后加入的 UP主", 40), ("plan_days", "套餐天数", "{天数} 天", 16), ("pay", "付款按钮", "支付宝付款 ¥{价格}", 24),
            ("pay_waiting", "等待付款时", "付款后会自动更新，请稍等…", 60), ("pay_done", "付款成功", "订阅成功", 40), ("plans_login", "没登录时的按钮", "登录后订阅", 16)),
    *_group("我的", ("username", "用户名说明", "用户名 {用户名}，只有你能看到", 60), ("my_plans", "订阅标题", "我的订阅"), ("no_plans", "没有订阅时", "还没有订阅，去动态看看吧", 60), ("days_left", "剩余天数", "还剩 {天数} 天"),
            ("until", "到期日期", "{套餐}，{日期} 到期", 40), ("renew", "续订按钮", "续订", 8), ("bought", "已购内容", "已购内容", 12), ("email", "找回邮箱", "找回邮箱", 12), ("email_none", "邮箱没填时", "未填写", 12),
            ("password", "修改密码", "修改密码", 12), ("support", "联系客服", "联系客服", 12), ("support_text", "客服窗口的说明", "付款或打不开都可以找我们。", 120), ("logout", "退出登录", "退出登录", 12)),
    *_group("修改昵称", ("nickname_title", "窗口标题", "修改昵称", 16), ("nickname_text", "说明", "2 到 20 个字，每天最多改 3 次", 60), ("nickname_save", "保存按钮", "保存", 8)),
    *_group("未登录", ("guest_title", "标题", "登录后，订阅和聊天都在这里", 40), ("guest_text", "说明", "不填手机号也能注册。换手机登录，也能看到已购内容。", 80), ("guest_button", "登录按钮", "登录 / 注册", 16)),
    *_group("空页面和提示", ("no_posts", "还没有动态", "还没有动态", 40), ("no_subscribed", "还没有订阅的 UP主", "还没有订阅的 UP主", 40), ("failed", "没加载出来", "没加载出来，点一下重试", 40), ("close", "关闭按钮（读屏用）", "关闭", 8), ("back", "返回按钮（读屏用）", "返回", 8)),
]
# The portal's own words: editable like the others, and never sent to visitors.
PORTAL_TEXTS = _group("导入公众号文章（只有后台看到）", ("import_title", "标题", "导入公众号文章"), ("import_text", "说明", "AI 助手用导入密钥，把公众号文章的图片和文字定时发布成免费动态，放进一位UP主的主页。密钥只能添加动态，不能看订单，也不能改别的内容。", 200),
                      ("import_none", "还没有密钥", "还没有密钥", 20), ("import_made", "正在使用的密钥", "密钥生成于 {时间}", 40), ("import_make", "第一次生成的按钮", "生成导入密钥", 12), ("import_renew", "换密钥的按钮", "换新密钥", 12), ("import_stop", "停用的按钮", "停用密钥", 12),
                      ("import_once", "新密钥下面的提示", "只显示这一次。请保存到运行 AI 助手的电脑上，不要发到聊天里。", 80), ("import_ends", "换或停用前的提醒", "现在的密钥会立刻失效。再点一次确认。", 60), ("import_done", "换或停用之后", "已生效。", 20),
                      ("import_hers", "导入到UP主主页的标题", "导入到UP主主页的文章", 40), ("import_hers_text", "导入到UP主主页的说明", "要修改或删除，请在「编辑」里打开她的主页。", 80), ("import_waits", "还没到发布时间", "等待发布", 12))
PORTAL_TEXTS += _group("发布、隐藏和归属（只有后台看到）", ("publish_title", "发布图片的标题", "发布图片到UP主主页", 40), ("publish_text", "发布图片的说明", "每组图片都属于一位UP主：放进她的主页，全部免费，第一张是封面。定时发布请选整点或半点。以后在「编辑」里打开她的主页修改、隐藏或删除。", 120),
                       ("publish_to", "选UP主的一栏", "UP主"), ("publish_done", "发布之后", "已放进她的主页。", 40), ("left_title", "旧动态的标题", "以前没有UP主的图片", 40), ("left_text", "旧动态的说明", "以前发布的，不属于任何UP主。可以放进一位UP主的主页，也可以隐藏或删除。", 120),
                       ("hide_button", "隐藏按钮", "隐藏", 12), ("show_button", "重新显示按钮", "显示", 12), ("hidden_badge", "隐藏后的标记", "已隐藏，顾客看不到", 30), ("hide_done", "隐藏之后", "已隐藏，顾客看不到了。", 40), ("show_done", "重新显示之后", "已重新显示。", 40), ("hide_save", "在「编辑」里点了隐藏或显示", "保存后生效。", 40),
                       ("assign_choose", "还没选UP主", "选择UP主…", 16), ("assign_button", "交给UP主的按钮", "放进她的主页", 12), ("assign_none", "没选就点按钮", "请先选择一位UP主。", 40),
                       ("assign_sure", "确认前的提醒", "这一组会变成她的免费动态，图片、时间和浏览数据不变。以后要在「编辑」里打开她的主页修改或删除，不能再移回来。再点一次确认。", 120), ("assign_done", "完成之后", "已放进她的主页。", 40))
BY_NAME = {text.name: text for text in TEXTS + PORTAL_TEXTS}
_BLANKS = re.compile(r"\{[^{}]*\}")


def check(typed) -> dict:
    """What to save of what was typed: an emptied text, or one like the shared one, is not kept."""
    kept = {}
    for name, value in typed.items():
        text = BY_NAME.get(name)
        if not text or not isinstance(value, str):
            raise ValueError("有一条文字不存在，请刷新页面。")
        value = value.strip()
        if not value or value == text.usual:
            continue
        if len(value) > text.longest:
            raise ValueError(f"「{text.label}」最多 {text.longest} 个字。")
        if sorted(_BLANKS.findall(value)) != sorted(_BLANKS.findall(text.usual)):
            raise ValueError(f"「{text.label}」需要保留 {'、'.join(_BLANKS.findall(text.usual)) or '原来的写法，不能加 {}'}。")
        kept[name] = value
    return kept


def _row(con):
    return con.execute("SELECT * FROM social_settings WHERE id=1").fetchone()


def _typed(con) -> dict:
    row = _row(con)
    return {name: value for name, value in json.loads(row["words_json"]).items() if name in BY_NAME} if row else {}


def load(con, texts=TEXTS) -> dict:
    typed = _typed(con)
    return {text.name: typed.get(text.name, text.usual) for text in texts}


def store(con, typed):
    """Changes only the texts in ``typed``."""
    words = {name: value for name, value in _typed(con).items() if name not in typed} | check(typed)
    con.execute("INSERT INTO social_settings(id,words_json,updated_at) VALUES(1,?,?) ON CONFLICT(id) DO UPDATE SET words_json=excluded.words_json,updated_at=excluded.updated_at",
                (json.dumps(words, ensure_ascii=False), now()))


def stage(con) -> str:
    row = _row(con)
    return row["stage"] if row else "off"


def preview_key(con) -> str | None:
    row = _row(con)
    return row["preview_key"] if row and row["stage"] == "preview" else None


def switch(con, to):
    """Every preview begins with a new key, so a link given out earlier stops working."""
    if to not in STAGES:
        raise ValueError("没有这个选项。")
    if to == stage(con):
        return
    con.execute("INSERT INTO social_settings(id,words_json,stage,preview_key,updated_at) VALUES(1,'{}',?,?,?) ON CONFLICT(id) DO UPDATE SET stage=excluded.stage,preview_key=excluded.preview_key,updated_at=excluded.updated_at",
                (to, secrets.token_urlsafe(24) if to == "preview" else None, now()))
