# One-to-one chat: design

Status: **the owner agreed to this plan on 2027-01-01. Steps 1 to 6 of section 14 are built; the chat is closed to customers.** Code facts are as of that day.

Everything here is **decided**. The phone number (section 12) and opening to customers need the owner's go-ahead first.

## 1. The plan in short

A subscribed fan writes to an uploader. A person answers from an inbox in the app, perhaps hours later. The fan sees the answer when the chat is open, or as an unread number the next time they come.

The AI chat that runs today stays as it is. This is a second system beside it, with its own tables, pages and button.

The first version has text and emoji only. It opens to named test accounts first, then to one uploader.

## 2. The owner's answers

| # | Question | Answer of 2027-01-01 |
|---|---|---|
| 1 | Who types the replies? | Invited uploader accounts, in the app |
| 2 | Is chat sold as its own tick box on a plan? | Yes, 「真人聊天」 |
| 3 | How many messages may a fan send a day? | 30 to each uploader for now; to be looked at again later |
| 4 | Pictures and voice? | Not in the first version; uploader pictures next |
| 5 | How is a fan's identity verified? | By a phone number, optional when registering, possible to add later, and needed for chatting while phone numbers are switched on (section 14, step 8). See section 12 |

## 3. What is already decided

- A person answers now. The AI uses the existing system, which is not touched.
- People must subscribe to chat.
- The chat tab shows subscribed uploaders on top, then 「更多 UP主」, collapsed.
- It is a plain list. Each row has a round face, the name, the last message, and the chat button with that uploader's unread number.
- The 「聊天」 button at the bottom shows a red number for all unread messages from uploaders, up to 「99+」.
- Tapping an uploader opens their page first. The bubble button goes straight to the conversation.
- Both avatars show beside messages.
- The notice before the first message says who answers. There is no label under the name.
- Others see the nickname, never the username.
- Every text can be edited in the portal and starts from one shared default. Settings are in the portal, not in `.env`.

## 4. Who answers

**Decided: uploader accounts.** The invite links already exist (`app/uploaders.py`). One account can look after several pages, and several accounts can share one. They get no admin powers (principle of least privilege: only the access the job needs).

- The server checks `uploader_pages` on every request. Someone you remove loses the inbox at once.
- The conversation belongs to the uploader's page, not to the person typing. The next person continues with the full history.
- Two people may share an inbox. Every message records which account wrote it. Fans do not see that; the admin can.
- Nobody can chat as a fan with a page they look after.

**Who answers is said in the notice before the first message** (section 12). There is no label under the name.

The AI chat keeps its own label and its own button, so nobody mixes them up.

## 5. What is stored

Think of a folder for each pair of fan and uploader, with one line for every message.

**`direct_conversations`**, one row per pair:

| Column | Meaning |
|---|---|
| `id` | Random, so it cannot be guessed |
| `user_id`, `creator_id` | The pair. Unique together, so two taps cannot make two conversations |
| `fan_read_to`, `uploader_read_to` | The last message each side has seen |
| `revision` | Goes up when an older message is removed; see section 6 |
| `created_at` | When the fan first wrote |

**`direct_messages`**, one row per message:

| Column | Meaning |
|---|---|
| `id` | A number that only goes up and is never used twice (`AUTOINCREMENT`). It gives the order |
| `conversation_id` | Which folder |
| `side` | `fan` or `uploader`: whose bubble it is |
| `author_id` | The account that really typed it |
| `client_id` | The sender's own id for it, unique per conversation and author; see section 7 |
| `kind`, `text` | `text` for now; later also `image` and `voice` |
| `created_at` | The server's time |
| `removed_at`, `removed_by` | Set when the admin removes it |

- **Order comes from the id, not the time.** Phone clocks can be wrong, and two messages can share a second.
- **Messages are not edited.** Removing one hides it and keeps the row for the record.
- **A conversation starts when the fan writes first.** Uploaders cannot start one, so nobody can send mass messages.
- **New tables, not the AI ones.** In `companion_messages` the sender is `user` or `assistant`, and rows belong to an AI visitor. Sharing them would mean changing the AI chat.

## 6. How a message reaches the other phone

The fan's phone can always call the server. The server cannot call a phone by itself. There are four usual ways round that:

| Way | How it works | For | Against, on this server |
|---|---|---|---|
| **Polling** | The phone asks "anything new?" every few seconds | Simplest. Nothing stays open. Recovers by itself after a lost signal or a deploy | Up to 3 seconds late; most answers are "nothing" |
| **Long polling** | The phone asks, and the server waits before answering until there is something | Nearly instant | Many waiting requests to look after |
| **Server-sent events** | One connection stays open and the server writes into it | Instant; made for server to phone | nginx needs settings for it. Our nginx template has no HTTP/2, so each open tab uses up one of the few connections a browser allows |
| **WebSocket** | One open connection, both ways | Instant; suits typing signs and calls | The most to build: reconnecting, missed messages, login checks, nginx |

**Decided: polling.** A person may take hours to answer, so 3 seconds do not matter. All four need the same "give me everything after message 501" request to catch up after a lost signal. Polling is only that request, so the others can be added later without changing the stored data.

**Do we use "subscribe"?** No. In publish/subscribe, the phone opens a connection and subscribes to a channel, and the server pushes each new message into it. Long polling, server-sent events and WebSocket are often built that way. With polling nobody subscribes to anything: the message is saved in the table, and the other phone collects it at its next question. Even with publish/subscribe the table would still be needed, because a phone that was offline missed the push. (A paid subscription to an uploader is something else: it only decides who may chat.)

**How often:**

| Situation | The phone asks |
|---|---|
| Conversation open and in use | Every 3 seconds |
| Nothing new and nothing typed for a minute | Every 15 seconds |
| Chat tab or inbox open | Every 30 seconds |
| 「动态」 or 「我的」 open | Every 30 seconds, only the red number, and only for a logged-in fan who has a conversation |
| Page hidden or phone locked | Not at all; at once when it is back |

**What it costs.** 100 people with a busy conversation open ask about 33 times a second. A small answer from the real app was 692 bytes, so that is about 0.2 Mbps, or 6% of the 3 Mbps line. On the owner's Mac the app answered about 1,400 such requests a second. The server will be slower and has not been measured. The red number adds little: 300 such fans browsing ask about 10 times a second.

**Four details that are easy to get wrong:**

1. **Sending must not move the bookmark.** The phone remembers the last id it received by asking, say 501. 桃桃 writes 502, then 小糖 sends 503. If the phone now jumps to 503, it never asks for 502. Only the answers to "anything new?" move the bookmark.
2. **The same message can arrive twice**, once as the answer to sending and once by asking. The phone keeps one per id.
3. **A removed message has an old id**, so "after 501" never mentions it. That is what `revision` is for: when it changes, the phone loads the visible messages again.
4. **Asking must only read.** The site's usual `limit()` writes to the database on every call, and SQLite allows one writer at a time. Polling needs a counter in memory instead. That works because the site runs as one process.

Ids are a safe bookmark here because SQLite writes one transaction at a time, so 502 is never visible before 501. A move to PostgreSQL or MySQL would need another look at this.

## 7. Sending safely

小糖 taps send in a lift. The message reaches the server, but the answer gets lost. Her phone cannot tell whether it was saved. If it gives up, a message may be missing. If it sends again, there may be two.

**Decided:** the phone makes a random id before the first try and uses the same one for every retry. The server saves each `client_id` once. If it comes again, the server returns the message it already has. This is called an **idempotent** request: doing it twice has the same result as doing it once. ZPay's repeated payment notices are handled with the same idea.

| What 小糖 sees | When |
|---|---|
| The message with a small clock | Waiting for the server |
| The message as usual | Saved |
| A red mark and 「没发出去，点一下重试」 | Three tries failed |
| A red mark and the reason, no retry | The server refused it, for example a phone number |

- The check for a repeat comes before the limits, so a retry never counts twice.
- "Saved" means the server has it. It does not mean that 桃桃 has read it.
- Unsent messages are kept only while the page is open. Keeping them longer would leave private text on a shared phone.

## 8. Unread numbers and the chat list

Each side has a bookmark in the conversation. Unread means messages from the other side with a higher id.

Example: 小糖 has read up to 501. 桃桃 writes 530 and 531. The bubble shows 2. 小糖 opens the chat, the bookmark moves to 531, and the number disappears on all of 小糖's phones, because the server keeps it.

- The bookmark only moves forward, so a slow old request cannot bring the number back.
- It moves only when the conversation is really on screen.
- The unread number and the last message are worked out from the messages, not stored a second time (single source of truth: two copies can disagree).
- **Decided: fans do not see 「已读」.** "Read but not answered" upsets people who pay, and puts pressure on whoever answers.

**Where a fan sees it (decided):**

| Place | Number |
|---|---|
| The 「聊天」 button at the bottom | All unread messages from uploaders together |
| The chat button in an uploader's row | Only that uploader's messages |

- Both are hidden at 0 and show 「99+」 above 99. The total is the sum of the rows.
- The total changes while the app is open, also on 「动态」 and 「我的」, and right after reading.
- A row shows the last message. Before the first message, it shows the uploader's signature.
- Removed messages do not count. Fans' messages waiting for an uploader do not count either: those belong to the inbox (section 9).
- **Decided: an uploader with unread messages stays in the top part of the list after the subscription ends.** She may still answer then (section 10). Otherwise the red number would point at a message hidden in the collapsed 「更多 UP主」.

**No notifications in the first version.** When the app is closed, nobody is told about a new message. That matters more here than in the AI chat, because answers come late. An optional email is the likely next step, since the site already has code for sending mail (it must be switched on).

## 9. The inbox

A page in the app that only uploader accounts see.

- **List:** every conversation of the pages this account looks after. Those waiting for an answer come first, the longest wait on top.
- **Each row:** nickname, which uploader, last message, how long it has waited.
- **Conversation:** the same window as the fan's, with the sides swapped, and the days left on the subscription.
- **Not shown:** username, email, orders and payments.
- **No automatic answers.** A person writes every message.

A conversation is "waiting" when its last message is the fan's. That is worked out, so nobody has to tick anything off.

In the portal, the admin sees per uploader how many fans are waiting, how many for more than 24 hours, and the usual time to an answer. Without this, paying fans could wait for days and nobody would notice.

## 10. Who may chat

One module answers "may this person read, and may they write?" and every route asks it (Facade, like `app/unlocks.py`).

| Situation | Read | Write |
|---|---|---|
| Not logged in | No | No |
| No plan with 「真人聊天」, never chatted | No; sees the subscribe page | No |
| Plan with 「真人聊天」 for this uploader, or for all | Yes | Yes |
| Such a plan, but no verified phone number, while numbers are switched on | Yes | No; is asked for the number on the spot (section 12) |
| Subscription ended | Yes, the old messages | No; sees a renew button |
| Bought posts or WeChat for good, no subscription | No | No |
| Muted by the admin | Yes | No; sees why |
| Uploader switched off | Yes | No |

- 「真人聊天」 is one line in `FEATURES` (`app/subscriptions.py`) and becomes a tick box on every plan. Orders keep the plan as it was bought, so today's subscribers do not get it until they buy a plan that includes it.
- After a subscription ends, the uploader may still answer what was asked while it ran.
- Limits, all editable in the portal: 500 characters, 10 messages a minute, 30 a day to each uploader, new at midnight in Beijing.
- The site has one switch: off, test (only accounts you name), open. Each uploader has one too. An uploader can only be opened with at least one account that answers.

## 11. Pictures and voice, later

Not in the first version. The group chat decision (everyone may send voice, only uploaders send pictures) does not apply here unless you say so.

**Uploader pictures first.** They fit the product, and only people you invited can send them.

- The server makes its own smaller WebP copy, which also removes the location stored in phone photos.
- The file is never at a public address. Every request asks the module in section 10 first, and the answer is marked private so that no shared cache keeps it.
- Ordinary requests are limited to 16 KB, so uploading needs its own route and limit.
- If pictures are kept as files, the backup script must learn to include them.

**Voice later.** A word list cannot read it, so it needs a paid checking service. The site also blocks the microphone on every page today.

**Pictures from fans: not advised.** They are the hardest to check.

## 12. Safety

**Before the first message** the fan sees one short notice: who answers, who can read the chat, that it is for people over 18, and a link to the agreement. The button is the consent. The version and time are kept. It cannot reuse the AI chat's terms, because those say that the uploader cannot see the chat.

**What the server checks:**

| Text | What happens |
|---|---|
| Signs of self-harm | **Delivered.** The fan sees a help card at once (12356, 120, 110), also when a limit is reached or the subscription has ended. The conversation goes to the top of the inbox with a mark |
| The fan says they are under 18 | The chat closes with every uploader and the admin is told. Customer service can undo a mistake. It also counts when the message itself is refused |
| The uploader says she is under 18 | Refused |
| Contact details, links, sexual words | Refused, and the sender is told. This applies to both sides |
| The uploader writes the WeChat ID or the text of a locked post | Refused: fans pay for those |
| Words on your own list in the portal | Refused |

The patterns in `app/companion_rules.py` can be read from here without changing that file, as the new nicknames already do. Its answers cannot be reused, because they say 「我只是 AI」. Word lists miss many things. They are a minimum, not full protection. `app/direct_rules.py` adds more ways to write a contact (加v, 138-1234-5678, 一三八…, e-mail) or an age (我才16, 我10后).

**The rules are always on screen:** one line above the messages, with its own text for fans and for uploaders, both changed in 「新版」.

**Blocked messages** are counted for 30 days: who, why and how often, never the words (`app/direct_refusals.py`). The portal lists who tried most, and a fan can be muted from there.

Someone the AI chat already marked as under 18 cannot use this chat either. Whether a mark made here should also close the AI chat is open, because that would touch the AI system.

**Reporting.** Both sides can report a message. The admin then sees that message and the 20 around it, and can remove messages or mute the fan. The admin cannot open conversations that nobody reported, except to handle the self-harm and under-18 cases above. Every look is written to the audit log.

**Decided: messages are kept until 12 months after the last one** in a conversation, then deleted. The number can be changed, but not below 180 days. Backups keep them longer. The notice must say all this.

### Phone number check

**Status:** built on 2027-01-02 at the owner's word, and opened to customers by step 8 once messages really go out.

**Decided:**

- The phone number is an **optional** field when registering. The screen says that chatting needs one.
- Text messages are sent to verify a number (when registering or adding it later) and to reset a password, nothing else: no login by code, no advertising, no "you have a new message".
- The need for a phone number is shown before paying, on every plan with 「真人聊天」.
- The text message service exists already. The code follows the one in another project of the owner.
- A number can also be **added later**, in 「我的」 or when tapping chat, with the same kind of code as when registering. Otherwise people who already have an account, skipped the field or used the one-tap button could never chat without a new account.

- **One number, one account.** Mainland numbers only.
- **There is no page for changing a number.** Someone who loses theirs still logs in with the user name and password and can still chat, but can no longer reset the password by text message. Customer service helps.
- **Customer service can remove a number** from an account in the portal, for example when someone asks for it. This matters because operators give old numbers to new people: the new owner could otherwise reset the password of the old account.

**Texts** (drafts; all editable in the portal's 「用户」 tab, under 「手机号」):

When registering:

> 手机号（选填）
>
> 使用真人聊天需要绑定手机号。绑定后，忘记密码时也可以用手机号重设。

When someone without a number taps chat:

> **使用真人聊天前，请先绑定手机号**
>
> 根据国家相关法律法规，使用即时通讯服务需要验证真实身份信息。如需使用真人聊天，请先绑定并验证本人的手机号。
>
> 手机号仅用于身份验证和重设密码，不会向 UP主或其他用户展示。不绑定手机号，不影响你使用本站的其他功能。
>
> [绑定手机号]  [暂不使用]

On a plan, before paying:

> 真人聊天需要绑定手机号后使用。

The registration page, the page for guests and the agreement now say 「不填手机号也能注册」, and the agreement says what the number is used for. An agreement saved earlier never changes by itself: the portal shows the missing sentence once the test runs.

**How it works:**

1. **Registering.** Left empty, everything is as today. If a number is typed, a code must be entered too, because a number that nobody checked verifies nothing.
2. **Chatting without a number.** Whoever taps chat and has none is asked for it right there: the notice from the texts above, a field for the number, then the code. After the right code the conversation opens by itself, with no detour through 「我的」. With 「暂不使用」 they go back to where they were. Someone without a plan sees the subscribe page first, which already says that a number is needed. `direct_access` checks this on the server before anyone may write, so it cannot be skipped. Uploader accounts need one too, because they use the same chat.
3. **Forgotten password.** Today a reset needs the old password, or customer service. With a verified number: type the number, enter the code, choose a new password. All other phones are signed out, as with every password change today. The page gives the same answer whether or not the number has an account, so nobody can find out who is registered.

**What is taken from that project:**

| There | Here |
|---|---|
| `SMSProvider`, with a Tencent Cloud version and a stand-in for tests (Strategy, Dependency Inversion) | The same. The stand-in sends nothing and costs nothing |
| `SMSCodeService`: 6 digits, valid for 5 minutes, 60 seconds between two codes, each code tied to one purpose | The same, with only the purposes `register` (also for adding a number later) and `reset` |
| Real messages are refused on a developer's computer | The same |
| The log shows a masked number and never the code | The same |
| A hidden calculation in the browser before a code is sent (proof of work), so that bots cannot use up the paid messages | The same, plus a daily maximum for the whole site |

**What is done differently:**

- **Wrong codes are counted.** After 5 wrong tries a code is dead.
- **Codes are stored as a keyed hash,** not as readable text. Numbers are stored encrypted, with a keyed hash to find them again.
- **The Tencent keys go into the portal,** locked like the site's other keys (`app/secret_box.py`), because settings do not belong in `.env`.

| Table | Columns |
|---|---|
| `user_phones` | `user_id` (one per account), `phone_hash` (unique), `phone_locked`, `last4`, `verified_at` |
| `phone_codes` | `phone_hash`, `purpose`, `code_hash`, `tries`, `sent`, `expires_at`, `used_at`, `created_at` |
| `phone_settings` | the switch, the key of the test's link, the maximum for a day |

The portal shows only the last four digits. The inbox shows nothing.

**Added while building:**

- **One number gets at most 5 codes in 24 hours,** so that nobody can flood someone else's phone with messages.
- **A number with no account** waits and counts like any other when a password is reset, and its message goes out after the answer. So neither the answer nor its speed tells who is registered.
- **The test's link.** Registering and resetting happen without a login, so test accounts alone are not enough: a browser that opened the link from the portal sees the fields, and nobody else does.

**Before real messages:**

The name in front of each message, such as 【…】, and the approved text belong to the other project's setup. This site probably needs its own, or fans get a code from a name they do not know. Both are typed in the portal's 「用户」 tab with the keys (「短信服务（腾讯云）」).

## 13. Code

| Module | Responsibility |
|---|---|
| `app/direct_messages.py` | Conversations, messages and bookmarks (Repository: the only module that touches these tables) |
| `app/direct_access.py` | Who may read and write (Facade) |
| `app/direct_rules.py` | What may be said |
| `app/direct_settings.py` | Switches, limits and texts, with shared defaults |
| `app/direct_terms.py` | The notice before the first message and the agreement, kept word for word (Repository) |
| `app/direct_people.py` | Who agreed, who is under 18, who is muted (Repository) |
| `app/direct_cases.py` | Reports and other things customer service has to look at (Repository) |
| `app/direct_web.py` | Routes for fans and for the inbox |
| `app/direct_admin.py` | Portal routes |

Fans and uploaders share the code for reading and sending. What differs is which side they are on, and the server decides that (Strategy, like `Desk` in the AI chat).

**Routes:**

| Route | What it does | Step |
|---|---|---|
| `GET /api/direct/to/{slug}` | The fan's window: her, the fan, and the latest 50 messages. `?before=51` gives older ones. Only reads | 1, built |
| `POST /api/direct/to/{slug}` | The fan sends `{client_id, text}` and gets the saved message | 1, built |
| `GET /api/direct/inbox` | The conversations of the pages this account looks after, who waits longest first | 2, built |
| `GET` and `POST /api/direct/{conversation}/messages` | The uploader's side of one conversation | 2, built |
| `?after=501` and `revision` on both reads | What is new since the bookmark | 3, built |
| `POST …/read`, `GET /api/direct/unread` | Moves the bookmark of one side; the red number | 4, built |

A fan names the uploader, never a conversation. The server finds the conversation of whoever is logged in, so there is no number to guess.

**The red number (built).** `talks` in `app/direct_web.py` gives a fan's conversations with their last message and number. The list and the button both use it, so the button is always the sum of the rows. The app's pages get it handed in by `app/main.py` and do not know the chat's tables (Dependency Inversion). The phone asks `GET /api/direct/unread`, a small route of its own, because `GET /api/social` also returns all the app's texts.

**The two chat buttons (built).** For whoever may chat with a person, the bubble opens that conversation (`talk` in `app/social_uploaders.py`), and the uploader's page has a second button, 「AI 聊天」. For everyone else the bubble opens the AI chat, as before.

## 14. Build order

Each step is tested first and can be merged alone. The switch stays off for customers until the owner opens it with step 8.

| Step | What is built | It is done when |
|---|---|---|
| 1 | Tables, the switch with test accounts, the fan's window, sending with `client_id` | The same message sent twice is saved once, and nobody can open another person's conversation |
| 2 | The inbox and answering | A test fan and a test uploader can talk by reloading the page |
| 3 | Polling, waiting and failed messages | Answers appear by themselves, and nothing is lost or doubled when the connection drops |
| 4 | Unread numbers and last message: on the 「聊天」 button, in the chat list and in the inbox | The button's number is the sum of the rows, changes on 「动态」 too, and reading on one phone clears it on the other |
| 5 | The notice, rules, help card, reports, mutes, admin queue, deleting old messages | Every row of "What the server checks" in section 12 has a test |
| 6 | The tick box 「真人聊天」, the subscribe page, the ended state, the waiting-time figures, and the steps towards paying on the statistics page | Every row of the table in section 10 has a test |
| 7 (built, with the stand-in) | The phone number: optional when registering, possible to add later, needed for chat, and resetting a password with it. **Only after the owner's go-ahead** | Tapping chat without a number asks for it and then opens the conversation, nobody can write without one, the plan says so before paying, and a code dies after 5 wrong tries |
| 8 (switches built, not opened) | A test with your own accounts, then one uploader | The owner has given the go-ahead, and someone is named to answer every day |

After that, in this order: email about unread messages, uploader pictures, voice. Instant delivery only if fans ask for it.

**What step 1 can do:** the accounts named in the portal's 「真人聊天」 tab can write to any uploader, see what they wrote on every phone, and send again after a lost connection. The three limits are in the same tab. The switch has no "open for everyone". The red number, plans, the notice, the rules and the phone number come in their own steps.

**What step 2 adds:** an uploader account finds 「收件箱」 in 「我的」, with how many people wait. It answers in the same window as the fan, with the sides swapped. The daily limit is for fans only. Opening the inbox is work, so it does not count as a visit in 「数据」. How long fans wait comes to the portal with step 6.

**What step 3 adds:** new messages appear by themselves, and a message that does not get through is tried three times before it says so. `app/static/social_poll.js` asks, `app/meter.py` counts the questions in memory (120 a minute for one person). Three things the table in section 6 does not say:

- While the connection is bad the phone asks less and less often, at most every 30 seconds. A message that gets through ends that at once.
- A request without an answer is given up after 15 seconds, so that one lost request never holds up the next message.
- Who is reading older messages stays where they are and sees 「有新消息」.

**What step 4 adds:** the red number on 「聊天」, a number and the last message for each uploader, and a number on each row of the inbox. A message counts as read when it was on screen: the window open, the page not hidden, and scrolled to the end. In the inbox one bookmark serves everyone who answers on that page, and "seen" is not "answered": the fan goes on waiting.

**What step 5 adds:** everything in section 12 except the phone number.

- **Consent** is kept with a fingerprint of the words. Changing any of them, or the number of days messages are kept, asks everyone again.
- **「需要处理」** in the portal's 「真人聊天」 tab holds reports, signs of self-harm and fans who say they are under 18. The words are shown only after a tap, which is written to the audit log. A closed case cannot be opened again.
- **The help card** is shown even when the message itself is refused. A muted person's message is not delivered, so nobody is told about it.
- **Under 18:** the chat closes for both sides, and the fan no longer counts as waiting.
- **Old conversations** are deleted by a look at the start of the site and every six hours. One with an open case waits.
- **Removed messages** stay in the database, visible only in their case, until the conversation is deleted.

**What step 6 adds:** the chat is sold. `PERSON` in `app/subscriptions.py` is the tick box 「真人聊天」, and `standing` in `app/direct_access.py` answers the whole table of section 10, except the phone number.

- **A plan with the chat is invisible to customers during the test.** `on_sale` leaves it out for everyone but the test accounts, who see it, buy it and use it like customers later. Nobody can pay for a chat they cannot open.
- **Test accounts need such a plan too,** bought, or opened in 「用户」.
- **Each uploader is switched on** in 「真人聊天」, and only with an account that answers. When the last one is removed, she counts as switched off. A plan with the chat is offered only on the pages of uploaders who take part.
- **Before paying,** the page says that the chat is for people over 18. It does not say who answers: that is in the notice.
- **After it ended,** the messages stay, and the field becomes 「续订」. The uploader may still answer.
- **「哪些UP主可以聊」** shows for each uploader how many can chat, how many wait, how many for more than a day, and the usual time to an answer over 30 days: the middle one, because one forgotten fan would distort an average.
- **「数据」** has a new step, 「想聊天，还没订阅」, before the plans and the payment.

**What step 7 adds:** everything in "Phone number check", with a stand-in instead of a provider. `app/sms.py` is where a message would leave (Strategy), `app/phone_codes.py` has the codes and the work before one is sent (Repository), and `app/phones.py` is what the other modules ask (Facade).

- **The switch is in the portal's 「用户」 tab.** While the test runs, the codes stand there. Starting it also makes the chat ask its test accounts for a number; while it is off, the chat is as it was after step 6.
- **Who chatted before** and has no number reads everything, and finds 「绑定手机号」 in place of the field.
- **Customer service** finds an account by its whole number and can remove the number. The list shows the last four digits.
- **「数据」** has a new step, 「想聊天，还没绑定手机号」, and a table of its own: saw the field, asked for a code, added the number, reset the password.

**What step 8 adds:** the way to open it. Phone numbers wait for the SMS keys. The chat waits for nothing (owner, 2027-01-02, to try the site with customers before SMS is there):

1. **SMS keys** in 「用户」. `Messages` in `app/sms.py` (Proxy) sends with Tencent Cloud when there are keys and the site runs for real, and otherwise with the stand-in. A developer's computer never sends a real message.
2. **Phone numbers for everyone,** in 「用户」. Possible only while messages really go out. If the keys are lost later, people are told that the code was not sent; the stand-in never takes over.
3. **The chat for everyone,** in 「真人聊天」. Possible with or without phone numbers; the portal warns in both tabs while nobody is verified. Numbers opened later are asked for from then on, also from people who already chat: they read everything and write again once they added one. While numbers are only tested, only the test accounts are asked.

- **Guests** see the chat button and the plans once it is open, and log in to go on.
- **Going back to the test** closes the chat for customers, paid or not. Customer service handles the money.
- **A message that failed** shows Tencent's reason in the portal.

**Before opening it, outside the code:** the approved signature and text, one real message to your own phone, the texts and agreements confirmed, and someone named to answer every day.

**Smallest useful version:** steps 1 to 4 are enough to try it yourself. Steps 5 and 6 are needed before any customer uses it, and step 7 unless the owner says otherwise. Steps 1 to 6 do not wait for the phone question.

## 15. The biggest risk

**Nobody answers.** This is a promise of someone's time, every day. Start with one uploader and watch the waiting time.

## 16. Words to know

| Word | Meaning here |
|---|---|
| Conversation | Everything between one fan and one uploader |
| Polling | The phone asks again and again whether there is something new |
| Long polling | The same, but the server waits with its answer until there is something |
| Server-sent events (SSE) | A connection that stays open so that the server can write to the phone |
| WebSocket | A connection that stays open and works in both directions |
| Bookmark (cursor) | The id of the last message received or read |
| Idempotent | Doing it twice has the same result as doing it once |
| `client_id` | The id the phone gives a message before sending it, so that a retry is recognised |
| Inbox | The page where uploaders see and answer messages |
| Publish/subscribe | Phones subscribe to a channel and the server pushes new messages into it. Not used here |
| Mute | The admin stops someone from writing; they can still read |
