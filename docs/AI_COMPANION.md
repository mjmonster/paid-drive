# AI 分身 (AI companion)

Status, 2026-12-27: **built for customers, closed until an admin opens an uploader with 「对粉丝开放」.** The owner said on
that day that the lawyer's review and the legal requirements are finished, and that the lawyer accepted the 18+ button as the
only age check. The list below was written before that and is kept as it was: this code still has no real age check, no
emergency contact, no alert to a person when someone is in danger, and no moderation service.

## What exists

- Admin portal, 「AI 分身」 tab: write a persona per uploader, test the chat as a named pretend fan, rate replies, and see or change what the AI remembers. The interview script is [AI_COMPANION_INTERVIEW.md](AI_COMPANION_INTERVIEW.md).
- The first draft uses only her public bio and public posts. A persona containing the WeChat ID or the text of a locked post is refused.
- Test chats, ratings and memories **are stored on our site** until deleted. Messages, persona and memories **are also sent to the model provider**.
- Phone preview (admin only): her page with the small box, the 18+ notice (its button agrees to 18+, the AI notice and the agreements, which stand above it as links), the designed chat with a random typing wait, packs and payment.
- Per uploader, in the same tab: the box (place, size, words, picture), the chat background, the chat texts, her introduction, her unlock fee, free messages before unlocking (off) and packs.
- **Unlocking** (owner, 2026-12-27): after the 18+ notice a fan chooses an uploader, reads her introduction, and pays her fee once before chatting. The fee brings some replies; packs come after. Each uploader is unlocked separately.
- **Before the chat** (`app/chat_terms.py`, the same for every uploader): an 18+ notice, a service agreement and a privacy policy. They belong to the chat, not to the website (owner, 2026-12-26). They come as templates that describe what the site does today; if the site changes, they must.
- **Topics** (`app/companion_topics.py`, owner, 2026-12-27): 「效果数据」 shows what fans talk about, and which topics go with coming back, buying and good ratings. The request that learns facts also names one topic from a fixed list; only the topic and a count are kept. Short answers are labelled with the messages before them. The screen says what share is 「其他」 and warns above 30%; for those the model names the category it missed (2 to 6 characters, shown once 3 people talked about it), so the list in `TOPICS` can grow. `scripts/try_topics.py` measures the labels on made-up chats with the saved model: on 2026-12-27 deepseek-flash got 28 of 33 unseen chats right, and 1 of 83 went to 「其他」. Run it again after changing the list or the model. Counted only for fans whose accepted privacy policy mentions it (the word 「话题」), and only for what they wrote since. Topics with fewer than 10 people are hidden. The AI does not change itself from this; suggestions an admin approves could come later.
- Rules enforced in code (`app/companion_rules.py`): signs of self-harm, a stated age under 18 (also a short answer such as 「初二」 or 「15」 right after she asks about age or school), sexual words, contact details, "are you real?", the AI claiming to be her, and guilt-tripping.

## Set up

Nothing goes in `.env`. In the 「AI 分身」 tab, under 模型设置, choose the provider, type the model's name, paste the
API key and press 保存并测试. It works at once, without a restart. All uploaders share this one setting.

- The key is stored encrypted and opened only to call the provider. The portal shows its last four characters.
- What opens it is `secret.key` (made automatically, 0600) in the data folder, beside the database. Our backups do **not**
  contain it, so a leaked backup does not give the key away. After restoring to a new server, enter the key again.
- This does not protect against someone who has broken into the server itself. Set a spending limit at the provider.
- Only the providers listed in `app/companion_settings.py` can be chosen, so a stolen admin login cannot send the key elsewhere.
  Changing provider always needs a new key.

## Written before the launch

Have a lawyer confirm the legal items; article
numbers refer to 《人工智能拟人化互动服务管理暂行办法》 (in force since 2026-07-15), read from reprints.

**Minors**
- The owner decided on 2026-12-26 to have only the 18+ notice for now. It asks and checks nothing, so the first item below stays open.
- [ ] A real age check. The 18+ button in the phone prototype is a sample, not one: Art. 14 asks for "effective measures" to identify minors. Today the code only notices when someone *says* they are under 18, which is not one.
- [ ] No virtual partner or relative for minors (Art. 14).
- [ ] Decide how users register and give age and an emergency contact (Art. 12). Phone login was ruled out on 2026-12-25, so another method is needed, or that decision must be revisited.

**Legal**
- [ ] Safety assessment, required by launch itself (Art. 22), and algorithm filing (Art. 26).
- [ ] Have a lawyer confirm the 服务协议, the 隐私政策 and the 18+ words (`app/chat_terms.py`) and the 「AI 聊天说明」 text (`app/companion_look.py`). The two notices became one page on 2026-12-30: have them confirm that layout too. Who runs the site and how long backups are kept are not named yet.
- [ ] Emergency contact: collect one (Art. 12) and reach them when someone clearly threatens self-harm (Art. 13). The help page with 12356, 120 and 110 is only part of it.
- [ ] Ask the local regulator whether using a filed model needs its own registration; show the model's name and filing number.
- [ ] Explicit user consent before chats go to the model provider (Art. 16).
- [ ] Written consent from the uploader: name, likeness, persona, right to stop.
- [ ] Clear "AI, not her" label at all times and a reminder every 2 hours (Art. 18).
- [ ] Users can copy and delete their chats (Art. 16). Deleting exists for the admin; copying does not.
- [ ] Decide how long chats, ratings and memories are kept. Today: until someone deletes them, and database backups keep them longer.
- [ ] A person who handles self-harm alerts and complaints (Art. 13, 21).

**Content safety**
- [ ] A proper moderation service on both directions. Word lists miss rephrasing, and a provider's own filter is not a guarantee.
- [ ] Test the chosen model with attempts at sexual content, minors, contact details and prompt extraction.
- [ ] Clean the public page: "#脚控" and "少女" beside an AI companion add risk.
- [ ] Read the AlienChat ruling (Shanghai, December 2026): the operators of a paid AI companion went to prison for sexual chats, and private one-to-one chat did not save them.

**Money, if it is ever sold**
- [x] Message packs are paid through ZPay (`app/pack_orders.py`), in a ledger of their own. In live mode the admin's phone preview charges **real money**; in demo mode it is simulated.
- [ ] One small real payment on production, start to finish. Only a pretend gateway has been used so far.
- [x] A buyer gets their chats back on another phone: customer service finds the order and sends a link, good once and for three days.
- [ ] Decide what happens to unused replies when a fan is erased or the service stops (the order stays on record, the replies go with the fan). No refunds, decided 2026-12-26.
- [ ] Decide whether packs count towards the uploader's settlement. Today they do not: the tab 「效果数据」 shows them apart.
- [ ] If free messages before unlocking are switched on: a new browser gets them again, because there is no login.
- [x] Someone who says they are under 18 to one uploader's AI is stopped with all of them. Customer service can undo a mistake.
- [ ] Chat orders must not create a `purchases` row: `unlocked` (`app/unlocks.py`) reads those as what someone bought.

## Test personas

The idol-style test persona is for private testing on a local database only. The owner decided on 2026-12-25 that it will
**never be released**, because it is modelled on an existing character. It is not in this repository. Do not enter it for a real uploader's launch.
