"""「聊什么」: which topics fans talk about, and which of them they like.

The model that learns facts from a chat (app/companion_memory.py) also names its topic, in the same request. Only an id
from this list (and, for 「其他」, the name of a category) is kept, as a count beside the other statistics (app/companion_stats.py): never a word anyone said.
Counted only for fans who accepted a privacy policy that says so, and only for what they wrote since.
"""
from collections import defaultdict
import json
import re
from statistics import median

from . import companion_fans as fans, companion_rules as rules, companion_stats as stats, companion_visitors as visitors

TOPICS = {"daily": "日常", "work_study": "工作学习", "feelings": "心情", "hobbies": "兴趣爱好", "games_shows": "游戏影视", "music": "音乐",
          "food": "吃喝", "travel": "出门旅行", "pets": "宠物", "looks": "穿搭拍照", "her_life": "她的生活", "relationship": "感情话题",
          "shopping": "买东西", "news": "新闻社会", "fortune": "星座运势", "about_ai": "聊 AI 本身", "other": "其他"}
LEAST = 10        # fewer people than this say nothing about fans in general, and could point to someone
_KIND = "topic:"

_MISSING = "topic?"   # what the model would call a topic the list does not have
SEVERAL = 3           # people who must have talked about it before its name is shown
_NAME = re.compile(r"[\u4e00-\u9fff]{2,6}")
CONTEXT = 8           # earlier messages sent along, because 「嗯嗯」 alone has no topic

# What belongs where, for the model. "Other" is the last resort: everyday talk without a subject is 日常.
_MEANS = {"daily": "打招呼、寒暄、在干嘛、天气、作息、随口闲聊", "work_study": "上班、同事、考试、学校、找工作", "feelings": "开心、难过、压力、累、孤单、求安慰",
          "hobbies": "运动、手工、收藏、画画等爱好", "games_shows": "游戏、电影、剧、动漫、综艺、直播", "music": "歌、歌手、演唱会、乐器", "food": "吃的、喝的、做饭、餐厅",
          "travel": "旅行、出门玩、去过或想去的地方", "pets": "粉丝自己的或一般的猫狗等动物", "looks": "衣服、妆发、拍照、身材打扮", "her_life": "问她的事：她的一天、喜好、经历、动态、她的宠物",
          "relationship": "恋爱、暗恋、分手（难过也算这里）、暧昧、对她的好感",
          "shopping": "手机、电脑、车和其他东西值不值得买", "news": "时事、新闻、房价、社会话题", "fortune": "星座、运势、算命、性格测试", "about_ai": "问是不是 AI、是不是本人、怎么运作、付费和次数", "other": "以上都不合适时才用"}
PROMPT = ("\n- topic：粉丝在「聊天记录」里主要在聊什么，只能填下面的一个代号："
          + "".join(f"\n  {key}：{label}（{_MEANS[key]}）" for key, label in TOPICS.items())
          + "\n  很短的话（例如「嗯嗯」「哈哈」「然后呢」）按「前文」正在聊的事来判断，例如她刚说了自己的事，就是 her_life。「前文」只用来判断 topic，不要从里面整理 facts 和 followups。"
          "\n  提到伤害自己、疾病、性，或者可能未成年时，填 null。"
          "\n- topic_name：只有 topic 是 other 时才填，用 2 到 6 个汉字写出这类话题的名称，例如「历史军事」。只写类别，不写人名、地名或具体的事。其他时候填 null。")


def may_count(con, fan, said) -> bool:
    """``said``: the messages the topic would be taken from. The admin's own tests need nobody's consent."""
    if fan["underage"]:
        return False
    if not fan["visitor"]:
        return True
    visitor = visitors.get(con, fan["visitor"])
    accepted = visitor and con.execute("SELECT content_json FROM chat_terms_versions WHERE version=?", (visitor["agreed_to"],)).fetchone()
    return bool(accepted) and "话题" in (json.loads(accepted["content_json"]).get("privacy") or "") and said[0]["created_at"] >= visitor["agreed_at"]


def context(con, fan, before) -> list:
    """The messages just before message ``before`` that may be read again: not those from before a correction, a deletion
    or the fan's consent."""
    since = 0
    if fan["visitor"]:
        since = visitors.get(con, fan["visitor"])["agreed_at"]
    said = fans.messages(con, fan["id"], after=fan["settled_to"])
    return [m for m in said if m["id"] < before and m["created_at"] >= since][-CONTEXT:]


def count(con, mode, fan, found, said, page):
    """``found``: what the model answered, {"topic", "topic_name"}, not to be trusted."""
    topic, name, times = found.get("topic"), found.get("topic_name"), sum(m["role"] == "user" for m in said)
    if not isinstance(topic, str) or topic not in TOPICS:
        return
    stats.record(con, mode, fan, _KIND + topic, times)
    if topic == "other" and isinstance(name, str) and _NAME.fullmatch(name) and rules.may_remember(name, page):
        stats.record(con, mode, fan, _MISSING + name, times)


def report(con, rows, audience, since, creator_id=None) -> dict:
    """``rows``: the activity app/companion_stats.py reports on. Most people first. "Liked" is every vote these people
    gave in that time: a vote belongs to a reply, not to a topic."""
    talked, active, buyers, named = defaultdict(lambda: defaultdict(int)), defaultdict(set), set(), defaultdict(set)
    for r in rows:
        if r["kind"].startswith(_KIND):
            talked[r["kind"][len(_KIND):]][r["who"]] += r["n"]
        elif r["kind"].startswith(_MISSING):
            named[r["kind"][len(_MISSING):]].add(r["who"])
        elif r["kind"] == "chatted":
            active[r["who"]].add(r["day"])
        elif r["kind"] == "paid":
            buyers.add(r["who"])
    scope, args = (" AND f.creator_id=?", [creator_id]) if creator_id else ("", [])
    votes = con.execute("SELECT COALESCE(f.visitor,'preview') who,r.vote FROM companion_ratings r JOIN companion_fans f ON f.id=r.fan_id "
                        f"WHERE f.on_trial=1 AND (f.visitor IS NOT NULL)=? AND r.created_at>=?{scope}", (audience == "customer", since, *args)).fetchall()
    least = LEAST if audience == "customer" else 1   # the phone preview is one visitor: the admin's own words
    shown = []
    for topic, people in talked.items():
        if len(people) >= least and topic in TOPICS:
            given = [v["vote"] for v in votes if v["who"] in people]
            shown.append({"id": topic, "label": TOPICS[topic], "people": len(people), "replies": median(people.values()),
                          "returned": sum(len(active[who]) > 1 for who in people), "paid": len(buyers & set(people)), "up": given.count("up"), "votes": len(given)})
    everything, everyone = sum(sum(people.values()) for people in talked.values()), {who for people in talked.values() for who in people}
    return {"least": least, "hidden": len(talked) - len(shown),
            "other": round(sum(talked.get("other", {}).values()) / everything, 4) if everything and len(everyone) >= least else None,   # of all messages
            "missing": sorted((name for name, people in named.items() if len(people) >= min(SEVERAL, least)), key=lambda name: (-len(named[name]), name))[:10],
            "shown": sorted(shown, key=lambda t: (-t["people"], t["id"]))}
