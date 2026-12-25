# AI 分身: handoff for the next build

Written 2026-12-25. Branch: `feat/ai-companion`. Launch checklist: [AI_COMPANION.md](AI_COMPANION.md).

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

The owner was shown the build order below and said "sounds nice", then asked for implementation to start.

## What exists

| File | Role |
|---|---|
| `app/companion.py` | Persona fields and validation, the prompt, the safety rules, `reply()` |
| `app/chat_model.py` | Adapter for any "chat completions" provider (three `COMPANION_*` settings) |
| `app/admin_web.py` | `GET`/`PUT /api/companion`, `POST /api/companion/chat`, all behind the admin login |
| `app/admin_static/companion.js` | The 「AI 分身（测试）」 tab |
| `personas` table in `app/db.py` | One persona per uploader |
| `tests/test_companion.py` | Tests at the admin API and at the provider's network edge |

Today the browser holds the test chat and sends the last 11 messages; nothing is stored. The chat has
**never been run against a real model**: there is no API key yet. It was tried in a browser with a stand-in.

## Build now, in this order

Each part is its own slice: test red, then green, then the next.

### 1. A richer persona
- Fields the interview fills: opinions, humour, what annoys her, how she comforts, typing habits, words she never uses.
- Example replies grouped by situation: greeting, teasing, comforting, disagreeing, saying no.
- A list of approved facts and stories ("her life"). Send only the ones relevant to the message, not all of them.
- An opening message, so the fan never faces an empty box. It may mention her latest **public** post.
- Personas already saved must keep working.
- Write the interview script (60-90 minutes, in Chinese) as `docs/AI_COMPANION_INTERVIEW.md`.

**Done when:** the admin can enter all of this, and tests show the prompt uses it and still never contains paid content.

### 2. Reply ratings and "try another reply"
- 👍 / 👎 on each AI reply, and 换一个 to get another.
- Store the rating with the message, the reply, the model and the persona version, so the uploader can review them.

**Done when:** ratings can be listed in the admin tab and deleted.

### 3. Memory
- Layers: recent messages, a running summary, facts about the fan, follow-ups with a date ("面试 on Friday").
- The admin tests as a named pretend fan. Key memory by that id, **not** by the browser session: `redeem` in
  `app/main.py` replaces session ids, so a session key would lose a real customer's memory later.
- Memory can be seen, corrected and deleted, and one button erases everything about a fan.
- Do not keep sensitive details (health, ID, address, sexuality, money). Do not save anything from a message a safety rule stopped.
- Treat remembered text as data in the prompt, never as instructions: a fan can write anything into it.
- If the summary or fact call fails, the reply must still arrive.

**Done when:** a detail from an earlier chat is used in a later one, and deleted details never reach the model.

### 4. Greetings inside the chat page
- A good morning or good evening message waiting when the chat is opened, using memory where it fits.
- At most one a day, none late at night, stop after three unanswered, and an off switch. Dates are Beijing time.

**Done when:** each limit has a test.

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
- Tests: `/Users/mewtwo/Workspace/PaidDrive/.venv/bin/python -m unittest discover -s tests` (about 25 seconds).
  35 video tests are skipped without `ffmpeg`. `test_videos.py` has one test that fails when that file runs alone; it failed before this work.
- To try it without a key, start the app on a temporary database and set `app.state.companion_model.transport` to an `httpx.MockTransport`.
- Admin requests other than `PUT` are limited to 16 KB.

## Needed from the owner
- [ ] An API key in `.env` (`COMPANION_API_URL`, `COMPANION_API_KEY`, `COMPANION_MODEL`), then a blind test of 2-3 models
- [ ] The interview, and 30-50 of her real replies
- [ ] Her written consent
- [ ] How long chats and memories may be kept
