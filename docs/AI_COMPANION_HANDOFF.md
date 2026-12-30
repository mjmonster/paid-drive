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
| `app/static/companion_chat.*` | The phone page: her page, the notice, the chat, packs, help page, menu. Served to fans at `/c/<slug>/chat` and to the admin as the phone preview |
| `app/companion_look.py` | How her chat looks and what its page says: checks, usual values, storage (`personas.look_json`) |
| `app/admin_static/companion_look.*` | Draws the background and the small box, for the phone page and the portal's previews alike |
| `app/admin_static/companion_look_editor.js`, `chat_terms_editor.js` | The tab's screens for the look and for the terms |
| `app/companion_chooser.py`, `app/companion_intro.py` | The page to choose an uploader on (one for all) and each uploader's introduction. Words that make her sound underage are refused |
| `app/admin_static/companion_choose_editor.js` | The tab's screens for both, drawn by `companion_look.js`. The introduction is typed on the page itself (`detail(…, 'edit')`), with the fee and its replies, which are saved to the tuning. Under her summary it shows a sample chat, a text, a picture or nothing (`show`) |
| `app/pack_orders.py` | Orders for unlocking and for message packs, apart from `orders`, because settlement, buyer counts and access all read that one |
| `app/companion_stats.py`, `app/admin_static/companion_stats.js` | 「效果数据」: funnel, return rate, pack income. Counts only, never words. `audience_of` must learn to say `customer` when a public page exists |
| `app/chat_terms.py` | Every sentence of the site about paying, age, safety and privacy, one set for every uploader, with templates. `FIELDS` gives the portal its pages and labels. New wording a lawyer may question goes here, never into the page's code |
| `app/companion_wording.py` | Finds a phrase in everything a fan can read, and the portal field it is changed in |
| `app/admin_static/companion.js` | The 「AI 分身（测试）」 tab |
| `personas`, `companion_*` tables in `app/db.py` | Persona with a version number; fans, messages, memories, ratings |

### How it behaves
- **Persona:** 19 fields. "Her life" is one story per line; at most 3 that share words with the last few messages are sent. A line may start with keywords (`宠物、猫：…`). Words that became paid after saving are removed from every prompt.
- **Switch:** one per uploader, `off` (default) or `preview`. Preview opens `<admin path>/companion-preview/<slug>` for a logged-in
  admin only. There is deliberately no public stage; adding one means finishing [AI_COMPANION.md](AI_COMPANION.md) first.
- **The switch** is per uploader and asked on every message and purchase, so off also stops a page that is already open. Payments under way are still credited. The admin's pretend fans go on.
- **Before the switch can be turned on** (`app/companion_ready.py`): persona, model key, unlock fee, at least one priced pack, introduction, chat texts and the terms must each have been saved. The same list closes the page again if something is removed. A future public switch must use it too. Every form opens with a template, never blank; saving is how the admin confirms it.
- **Unlocking** (`companion.unlocking`, `companion_fans.unlocked`): a visitor pays an uploader's fee (`unlock_cents`, 0 = free, not set = her
  switch stays locked) before talking to her. It is an order of kind `unlock` in `pack_orders`, settled like a pack, and adds `unlock_replies`.
  Only then can packs be bought. The admin's own test fans in the tab are never locked.
- **Free messages before unlocking** (`trial_rounds`): 0 unless the admin switches them on. In total per fan and uploader, not per day. Messages
  a rule stopped are free, 换一个 counts, clearing the chat gives none back. Someone who has talked may always come back to read.
- **Message packs** (chosen by the owner on 2026-12-26 for when the replies run out): up to three per uploader, replies and price. Offered by the page
  only when nothing is left. In live mode a pack is a ZPay order, settled by the same notify and status check as unlocks (`live_order` in `app/main.py`); in demo mode it is paid at once without money. It never creates an `orders` or `purchases` row.
  Free replies are used first; paid ones are kept apart (`paid_left`), so changing the trial never takes them. The server only accepts a pack
  on offer at that exact price, once per purchase id. Someone marked under 18 cannot buy.
- **Tuning per uploader:** how many recent messages are sent word for word (default 20) and temperature (default 1.0, at most 1.3).
  Tried on `deepseek-flash`, 15 replies each: 0.5 repeats itself, 1.0 is best, 1.3 sometimes makes no sense, 1.5 often does not.
- **Typing wait:** 0.4-1.5 s of nothing, then dots, longer for longer replies, at most 6 s. The model's own time counts towards it. It is done by the page; nothing a rule answers waits.
- **Small box:** placed in pixels on a page 390 wide. Across it scales with the page, down it does not. Only the phone preview draws it.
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
- Chat must never create a `purchases` row: `unlocked` (`app/unlocks.py`) reads those as what someone bought.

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

## What a visitor may read

A visitor is never told about keys, balances, models or settings: the preview fan hears only that the AI is resting or missed a line, the admin's own test chat gets the real reason, and provider failures go to the log. The 「关于 AI 分身」 text is edited per uploader under 聊天文字 and must say she is an AI. 「联系客服」 uses the uploader's own support window, else the site's QR code; the tab warns when neither exists.

## Counting people who move between uploaders

A visitor is a separate fan of each uploader, so `companion_activity.visitor` says who it was across them; a visitor is the phone
preview (`companion_stats.visitor_of`) or a real person. The entrance and the choosing page (`listed`) count for the
uploader whose page it was, everything after the choice (`picked`) for the one chosen. Free messages before unlocking are `tried`, and
running out of them is not `ended`. The choosing page's switch is `on` in `companion_chooser`; off, a fan goes straight to that uploader's
introduction with her unlock button.

## Fans and the admin share one conversation

`app/companion_talks.py` holds every route of the conversation once. A `Desk` says who is asking: `AdminDesk` in `app/companion_admin.py`,
`FanDesk` in `app/companion_public.py`. Add a route there, not in one of the two, and always go through `fan_for`.

- **Who a fan is** (`app/companion_visitors.py`): a cookie of its own, kept as a hash, leads to a visitor; a visitor is one fan per uploader.
- **Closed to the admin:** a real fan's chat, memories and ratings text. The admin sees counts and orders only.
- **Consent** is stored with its time and the version of the terms. Saving the terms again asks everyone again.
- **`closed` and `shut`:** a missing setting closes the door to newcomers; only the admin's switch, or hiding her page, ends talks in progress.
- **Customer service** works from an order number: a link for a new phone, undoing an under-18 mistake, erasing someone.

Only a change to `chat_terms.AGREED` (18+ notice, agreement, privacy policy) makes a new version and asks fans again. Every version is kept in `chat_terms_versions`, so what a consent refers to can be read later. The hotline numbers are fixed on purpose.
