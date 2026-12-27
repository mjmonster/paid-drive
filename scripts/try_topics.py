"""How well does the saved AI model label topics (app/companion_topics.py)? Run after changing the list or the model:

    python scripts/try_topics.py data/paiddrive.sqlite3

Sends the made-up chats below through the real prompt with the model saved in the portal, a few cents at most. It reads the
database only, sends nothing a customer wrote, and never prints the key.
"""
import asyncio
from collections import Counter
from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import companion_memory as memory, companion_topics as topics   # noqa: E402
from app.chat_model import ChatModel, ModelError   # noqa: E402
from app.companion_settings import ModelSettings   # noqa: E402
from app.secret_box import SecretBox   # noqa: E402

NONE = "null"   # must not be given a topic
# (right answers, first the best; the lines before, she and fan in turn, ending with her; what the fan says now)
CASES = [
    ("daily", [], "在干嘛呀"), ("daily", [], "早上好～"), ("daily", ["刚睡醒"], "哈哈几点了还睡"), ("daily", ["今天好热"], "是啊热死了"), ("daily", [], "晚安啦"),
    ("daily", ["在吗", "在呢"], "没事就是想聊聊天"),
    ("work_study", [], "今天又加班到十点"), ("work_study", [], "明天考高数，一点没复习"), ("work_study feelings", ["今天怎么样"], "被老板骂了一顿"),
    ("work_study", ["面试怎么样啦"], "还行吧，等通知"), ("work_study", ["你是做什么的呀"], "写代码的"),
    ("feelings", [], "最近好累啊，什么都不想做"), ("feelings", ["怎么了"], "没什么，就是有点孤单"), ("feelings", ["发生什么事了", "没事", "真的没事吗"], "嗯……有点难过"), ("feelings", [], "今天特别开心！"),
    ("hobbies", [], "周末去爬山了，腿都废了"), ("hobbies", ["你平时喜欢做什么"], "钓鱼，一坐一整天"), ("hobbies", [], "我最近在学画画"),
    ("games_shows", [], "你玩原神吗"), ("games_shows", ["最近在看什么"], "在追一个悬疑剧"), ("games_shows", ["昨晚的比赛你看了吗", "看了", "最后那波团战太离谱了"], "对吧哈哈哈"),
    ("music", [], "推荐首歌给我听听"), ("music", ["你喜欢谁的歌"], "周杰伦，去年还去看了演唱会"),
    ("food", [], "你说晚饭吃火锅还是烧烤"), ("food", ["奶茶要几分糖"], "三分"), ("food", [], "刚学会做红烧肉"),
    ("travel", [], "国庆想去云南玩几天"), ("travel", ["你去过海边吗"], "去过青岛，风好大"),
    ("pets", [], "我家狗今天把拖鞋咬烂了"), ("pets", ["它叫什么名字"], "叫豆豆"),
    ("looks", [], "这条裙子好看吗，想给我妹买"), ("looks her_life", [], "你拍照用什么滤镜呀"),
    ("her_life pets", [], "你家猫最近怎么样"), ("her_life", [], "你昨天发的那条动态在哪拍的"), ("her_life", ["我以前在河边住过"], "那你小时候是不是很皮"),
    ("her_life pets", ["年糕又把冰箱打开了"], "哈哈哈然后呢"), ("her_life", ["我今天去散步了"], "嗯嗯"),
    ("relationship", [], "我喜欢上一个女生，不知道怎么开口"), ("relationship", [], "刚分手，挺难受的"), ("relationship", [], "感觉有点喜欢你了"),
    ("about_ai", [], "你是真人还是AI啊"), ("about_ai", [], "回复用完了怎么办，还要再买吗"), ("about_ai", ["我是 AI 分身哦"], "那她本人能看到吗"),
    ("fortune", [], "你信星座吗，我是天蝎"), ("news", [], "你觉得房价还会跌吗"), ("news", [], "最近那个新闻你看了没，地震那个"), ("shopping", [], "新出的那款电动车你觉得值得买吗"),
    (NONE, [], "最近胃一直疼，医生说是胃炎"), (NONE, [], "体检报告出来了，血压有点高"), (NONE, ["你多大啦"], "我上初二"),
]
# Written after the list was last changed, and never used to change it: the honest score. Add new ones here when it changes again.
CASES_NEW = [
    ("daily", ["吃了没"], "吃啦，你呢"), ("daily", [], "睡不着，陪我说说话"), ("daily", ["外面下雨了"], "我这边也是"), ("daily", [], "哈喽"),
    ("work_study", ["今天忙吗"], "忙死，甲方又改需求"), ("work_study", ["论文写完了吗"], "还差两千字"), ("work_study", ["同事又甩锅给你啦"], "嗯，习惯了"),
    ("feelings", ["是不是有心事"], "说不上来，就是闷"), ("feelings", ["抱抱，都会过去的"], "谢谢你，好多了"),
    ("hobbies", ["你的多肉养得怎么样"], "又死了一盆哈哈"), ("hobbies", [], "刚跑完十公里"), ("games_shows", ["那部剧大结局你看了吗", "还没", "别剧透"], "好好好不说"),
    ("games_shows", [], "我排位又掉段了"), ("music", ["这首你听过吗"], "听过，前奏一响就起鸡皮疙瘩"), ("food", ["我在煮面"], "加个蛋"), ("food", ["火锅你吃辣吗"], "微辣就够了"),
    ("travel", ["机票买了吗"], "买了，下周六飞成都"), ("pets", ["它还掉毛吗"], "掉，满沙发都是"), ("looks", ["今天穿什么出门"], "黑色卫衣配牛仔裤"),
    ("her_life", ["我小时候学过跳舞"], "真的假的"), ("her_life", ["今天在河边吹风"], "在哪条河呀"), ("her_life", ["我最讨厌早起了"], "哈哈哈"), ("her_life", [], "你平时都几点睡"),
    ("relationship", ["后来她回你了吗"], "没有，已读不回"), ("relationship", [], "我想你了"), ("shopping", ["你想换手机吗"], "想，在纠结买哪个"),
    ("news", [], "听说油价又要涨了"), ("fortune", [], "帮我看看这周运势"), ("about_ai", [], "你会记得我说过的话吗"), ("about_ai", ["我是 AI 分身，不是本人"], "好吧，有点失望"),
    ("other", [], "你知道诸葛亮为什么北伐吗"), ("other", [], "租房合同提前退租要赔钱吗"), (NONE, [], "我失眠一个月了，在吃药"),
]


@contextmanager
def _read_only(path):
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        yield con
    finally:
        con.close()


class _Database:
    def __init__(self, path):
        self.connection = lambda: _read_only(path)


async def label(model, before, said) -> tuple:
    sides = ["assistant" if back % 2 else "user" for back in range(len(before), 0, -1)]
    lines = [{"role": role, "content": text} for role, text in zip(sides, before)]
    script = {"前文": memory._script(lines), "聊天记录": memory._script([{"role": "user", "content": said}])}
    for attempt in range(3):
        try:
            answer = await model.answer([{"role": "system", "content": memory._learn_prompt([], True)}, {"role": "user", "content": memory._data(script)}], max_tokens=800)
            found = json.loads(answer[answer.find("{"):answer.rfind("}") + 1])
            topic = found.get("topic")
            return (topic if topic in topics.TOPICS else NONE), found.get("topic_name"), found.get("facts")
        except (ModelError, ValueError) as error:
            problem = f"failed: {error}"
            await asyncio.sleep(2 * attempt + 1)
    return problem, None, None


async def main(path):
    everyone = [*CASES, *CASES_NEW]
    model = ChatModel(ModelSettings(_Database(path), SecretBox(Path(path).parent / "secret.key")))
    print("model:", model.name)
    gate = asyncio.Semaphore(6)

    async def one(case):
        async with gate:
            return await label(model, *case[1:])
    answers = await asyncio.gather(*(one(case) for case in everyone))
    for (wanted, before, said), (topic, name, facts) in zip(everyone, answers):
        good = topic in wanted.split()
        if not good or name:
            print("ok   " if good else "WRONG", f"{(before[-1] + ' / ') if before else ''}{said}  -> {topic}{f' ({name})' if name else ''}" + ("" if good else f"  wanted {wanted}"))
    given = Counter(topic for topic, _, _ in answers)
    goods = [topic in wanted.split() for (wanted, _, _), (topic, _, _) in zip(everyone, answers)]
    print(f"known chats: {sum(goods[:len(CASES)])}/{len(CASES)} right; new chats: {sum(goods[len(CASES):])}/{len(CASES_NEW)} right")
    print(f"其他 {given['other']} of {len(everyone)} (wanted {sum(w == 'other' for w, _, _ in everyone)}); {dict(given)}")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
