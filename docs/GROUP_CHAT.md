# Group chat: design

Status: planned on 2027-01-01 and set aside by the owner. Nothing is built. The code it refers to is as of that day, so check it before building.

## First version

One lobby for the whole site. Uploaders write by hand from their own accounts and carry a badge.

| | Text | Emoji | Voice | Images |
|---|---|---|---|---|
| Users | yes | yes | yes | no |
| Uploaders | yes | yes | yes | yes |

Only uploaders send images (owner, 2027-01-01). Users see no image button, and the server refuses an image from anyone else. Emoji are the phone's own, with a small picker beside the text box, and travel as ordinary text.

Not in it: uploader groups, AI replies, private messages, sticker packs, notifications, unread counts, @mentions, replies to a message, reactions.

## Selling it

Like the WeChat unlock: inside a subscription, or by itself.

- `FEATURES` in `app/subscriptions.py` gets one line, `"group": "群聊"`. It becomes a tick box on every plan.
- **By itself** is a plan with only that box ticked, for example 30 days. Payment, renewal, orders and refunds by customer service already work for it.
- **Any** running plan with the box opens the lobby, also a plan for one uploader.
- A lobby-only plan is offered in the lobby and not on an uploader's page, where it would open nothing of hers.
- Uploaders enter free.
- Without a plan, someone sees the lobby's name, an introduction and the subscribe button. No messages are shown, because members wrote those for members.

One difference from WeChat: a WeChat unlock bought alone is for good, a lobby plan ends after its days. A lobby costs moderation every month, so selling it for good is not advised.

## How messages travel

The open page asks for messages after the last one it has: every 3 seconds, every 15 after a minute of silence, and not at all while the page is hidden. There is nothing to keep connected, so it suits one process, SQLite and a 3 Mbps line. Websockets can replace it later behind the same message format.

## Names and pictures

- **Nickname:** 2 to 20 characters, checked against the word list, changed at most 3 times a day. It need not be unique, but an uploader's name is refused to others.
- Until one is chosen the lobby shows a made-up name such as 「粉丝4821」. The username is never shown: it is half of the login.
- **Default picture:** the first character on one of 12 colours, picked from the account id and drawn by CSS. No file, no storage.
- **Own picture:** at most 1 MB, stored only as a 240 px WebP of about 10 KB, shown after the same AI check as images.

## Checks

| What | Check | When unsure |
|---|---|---|
| Text, nickname | Word list, edited in the portal; spaces, symbols and full-width letters are ignored when comparing | Refused, and the sender is told |
| Uploader's image, anyone's own picture | AI image check | Hidden from others until the admin decides |
| Voice | AI audio check | Hidden from others until the admin decides |

- If the check service fails or has no key, nothing unchecked is shown. Text keeps working.
- Voice is the riskiest part: any user can send it and the word list cannot read it. If the audio check is too slow or dear, the fallback is speech to text and then the word list, which misses sounds that are not words.
- The sender sees 「审核中」 on their own message meanwhile.
- The service is Tencent Cloud's content safety, called over HTTPS without a new library. Its key is entered in the portal and encrypted, as the AI model's key is. It sits behind one small interface (Strategy), so another provider is one class.
- The word list starts with the rules the AI chat already has for sexual content, contact details and minors.

## Limits

Text 500 characters. Images (uploaders) 5 MB, stored as 1280 px WebP without location data. Voice 30 seconds, stored as small mono AAC. Per person: 10 messages a minute, 30 voice messages a day, and 20 images a day for an uploader. The admin can change the numbers.

## Admin portal, 「群聊」

- Switch: off, internal test (uploaders and chosen accounts), open. Off as it starts.
- Every button, title and text of the lobby, opening with a filled-in template.
- Word list, limits and the content safety key, with a test button.
- The queue of what waits for a decision.
- Recent messages with the username behind each nickname: remove a message, mute someone for a time or for good.
- Members can report a message; it joins the queue.

A removed message disappears for members but stays in the database for the record. Messages are kept for at least 180 days.

## Code

| Module | Responsibility |
|---|---|
| `app/profiles.py` | Nickname and picture (Repository) |
| `app/lobby.py` | Messages, mutes and reports (Repository) |
| `app/lobby_access.py` | Who may read and write: one answer for every route (Facade, like `app/unlocks.py`) |
| `app/lobby_checks.py` | Word list, and the image and audio checker (Strategy) |
| `app/lobby_web.py`, `app/lobby_admin.py` | Public and portal routes |

Every message row has a `room_id` from the first day, with one room in it. Uploader groups later are more rows, not a migration. Images and voice are files beside the database, not in it; the backup script must learn to include them.

## Build order

Each step is tested first and can be merged alone. The lobby stays off throughout.

1. Nickname and default picture, on the account page.
2. Lobby with text, emoji, word list, switch, mute, remove and report.
3. Selling it: the tick box, and the page for people without a plan.
4. Voice, with the audio check and the queue. Recorded formats differ between iPhone and Android, so ffmpeg (already in the image) converts them. The site now blocks the microphone everywhere; only the lobby page gets it.
5. Uploader images and everyone's own pictures, with the image check.

## To settle before it opens to customers

- How members' identity is verified: the [group chat rules](https://www.cac.gov.cn/2017-09/07/c_1121623889.htm), Article 6, ask for it. The owner decides later. `lobby_access` is the one place it would be asked.
- The account agreement: it must name the messages, pictures and recordings kept.
- Before step 4: a Tencent Cloud content safety account, its prices, and that its audio check accepts short recordings directly.
- Recording on real phones, in WeChat's own browser too.
