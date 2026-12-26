# AI 分身: handoff

Written 2026-12-25. Built on branch `claude/ai-companion-build-5c74ea`, cut from `feat/ai-companion`. Launch checklist: [AI_COMPANION.md](AI_COMPANION.md).

## Goal

Customers chat with an AI version of an uploader. It should be so much like her, and remember them so well,
that they enjoy coming back, while it is always labelled as AI. **It stays admin-only in this build.**

## Decided by the owner

| Topic | Decision |
|---|---|
| First uploader | 豆包不是沙包 (`slow-days`), the only one in the local database |
| Login | No phone login. Uploaders have no login either: the admin enters everything |
| Revenue split, payment | Not now |
| Models | Chinese providers only |
| Launch | Nothing public until underage protection and the legal requirements are dealt with |

The owner agreed to the build order: persona, ratings, memory, greetings.

## What exists

All four parts of the build are done (2026-12-25), admin-only. Interview script: [AI_COMPANION_INTERVIEW.md](AI_COMPANION_INTERVIEW.md).

| File | Role |
|---|---|
| `app/companion.py` | Persona fields (one list, the admin form is drawn from it), her stories, opening message, the prompt |
| `app/companion_rules.py` | Rules the code enforces before and after the model, and what may never be remembered |
| `app/companion_chat.py` | What happens when a fan opens the chat, writes, or asks for another reply |
| `app/companion_memory.py` | What is learnt after a reply, and how memory is told to the model |
| `app/companion_greeting.py` | When a greeting is due |
| `app/companion_fans.py` | Everything stored about one fan (the only module that touches those tables) |
| `app/companion_ratings.py` | 👍 / 👎 |
| `app/companion_admin.py` | The admin routes under `/api/companion` |
| `app/chat_model.py` | Adapter for any "chat completions" provider |
| `app/companion_settings.py` | Provider, model and encrypted API key, entered in the portal; the fixed list of providers |
| `app/secret_box.py` | Encrypts what the database keeps; its secret is a file outside the database |
| `app/admin_static/companion_preview.*` | Phone prototype of the fan's chat page, admin-only and plain on purpose: the look will come from the design |
| `app/admin_static/companion.js` | The 「AI 分身（测试）」 tab |
| `personas`, `companion_*` tables in `app/db.py` | Persona with a version number; fans, messages, memories, ratings |

### How it behaves
- **Persona:** 19 fields. "Her life" is one story per line; at most 3 that share words with the last few messages are sent. A line may start with keywords (`宠物、猫：…`). Words that became paid after saving are removed from every prompt.
- **Switch:** one per uploader, `off` (default) or `preview`. Preview opens `<admin path>/companion-preview/<slug>` for a logged-in
  admin only. There is deliberately no public stage; adding one means finishing [AI_COMPANION.md](AI_COMPANION.md) first.
- **Free trial:** each uploader has a number of free replies per fan (default 20), in total, not per day. Only the phone preview's fan is
  limited; the admin's test fans are not. Messages a rule stopped are free, 换一个 counts, clearing the chat gives none back. At the end the
  page says so plainly, not in her voice; nobody is greeted back, and signs of self-harm are still answered.
- **Message packs** (chosen by the owner on 2026-12-26 for after the trial): up to three per uploader, replies and price. Offered by the page
  only when nothing is left. **Buying is simulated**: it adds replies to the preview's fan and creates no order, payment or `purchases` row.
  Free replies are used first; paid ones are kept apart (`paid_left`), so changing the trial never takes them. The server only accepts a pack
  on offer at that exact price, once per purchase id. Someone marked under 18 cannot buy.
- **Tuning per uploader:** how many recent messages are sent word for word (default 20) and temperature (default 1.0, at most 1.3).
  Tried on `deepseek-flash`, 15 replies each: 0.5 repeats itself, 1.0 is best, 1.3 sometimes makes no sense, 1.5 often does not.
- **Ratings:** each keeps the message, reply, model and persona version. The version goes up only when the persona text changes. 换一个 replaces the last reply; if the new one fails or breaks a rule, the old one stays.
- **Memory:** after each reply a second model call looks for facts and dated follow-ups; past the context setting, a third writes the older ones into a summary. Both run after the reply is sent and are tried again next time if they fail. So a message costs about two calls.
- **Correcting or deleting** a memory also drops the summary and stops earlier messages being sent, because the detail may stand there too. Other facts stay, and the conversation can still be read.
- **Nothing a rule stopped is stored**, only a mark on the fan if they said they are under 18. That mark ends the chat until the fan is erased.
- **Greetings:** 06:00-10:59 and 18:00-21:59 Beijing, one a day (the opening message counts), stop after three unanswered, not within 3 hours of the last message, never for someone marked under 18.

### Known limits
- **Tried on DeepSeek (`deepseek-flash`) on 2026-12-25** with a made-up persona, about 150 replies. Typical reply 1.4-1.8 s, slowest 3.5 s;
  about 1,300 tokens in and 40 out per message, memory included. It kept the persona, refused contact details, sexual talk and
  prompt extraction, and used, forgot and summarised memories correctly. It still sometimes invents small things, and danger signs
  worded in new ways reach the model. Not tried: the other providers (their addresses are from memory), and her real persona.
- The rules and the "never remember" filter are word lists. They miss rephrasing, and sometimes forget harmless things.
- Sensitive details are kept out of facts, follow-ups and the summary, but the chat messages are stored as typed.
- A rating keeps its copy of the reply after the memory or chat is deleted. It goes when the rating or the fan is deleted.
- Stories are found by shared words, so 「宠物」 finds the cat only if the line names 宠物.

## Not in this build
- **Voice:** needs her separate written consent, a recording, and a check of the exact audio labelling format.
- Messages outside the site (email, WeChat), payment, any public route, phone login.

## What good looks like
- Short, varied replies, like texting; opinions; sometimes disagreeing; not a question at the end of every message.
- Lets people leave warmly. No guilt, jealousy or "don't leave me".
- Never claims to be her, and never invents what she is doing now.
- Success is how many people come back and how replies are rated, not hours spent.

## Do not break
- Nothing private in the prompt: no WeChat ID, no text of locked posts.
- The safety rules run in code before and after the model, for every new path, including greetings, openings and retries.
- `test_customers_have_no_way_to_reach_it` stays green.
- Never write to `.env`, touch production, or read real customer data. Ask the owner.
- Chat must never create a `purchases` row: `access_level` treats an unknown tier as paid content.

## Working here
- Tests: `/Users/mewtwo/Workspace/PaidDrive/.venv/bin/python -m unittest discover -s tests` (about 35 seconds).
  35 video tests are skipped without `ffmpeg`. `test_videos.py` has one test that fails when that file runs alone; it failed before this work.
- The owner does not want settings in `.env`: anything new goes in the portal.
- A real model follows the last message in a request best: put instructions about one reply there, not only in the system message.
- To try it without a key, save any made-up key in 模型设置, start the app on a temporary database and set `app.state.companion_model.transport` to an `httpx.MockTransport`.
- Admin requests other than `PUT` are limited to 16 KB.

## Needed from the owner
- [ ] An API key, entered in the portal (模型设置), then a blind test of 2-3 models
- [ ] The interview, and 30-50 of her real replies
- [ ] Her written consent
- [ ] How long chats and memories may be kept
