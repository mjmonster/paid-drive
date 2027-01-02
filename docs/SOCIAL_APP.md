# The new app (动态 / 聊天 / 我的)

Built on 2027-01-01 after the owner's design. It stays closed until the admin opens it in the portal's 「新版」 tab.

## What is where

| Address | What | Code |
|---|---|---|
| `/` | 动态: posts of all uploaders and of the site with at least one picture to see, newest first | `app/social_posts.py` |
| `/p/<uploader>/<post>` | One post, over the feed. `-` as the uploader: a post without one | `app/social_posts.py` |
| `/chat` | 聊天: subscribed uploaders, then the others | `app/social_uploaders.py` |
| `/chat/<uploader>` | The chat with a person, for test accounts | `app/direct_*.py`, `app/static/social_talk.js` |
| `/inbox`, `/inbox/<conversation>` | Where uploader accounts answer, while the chat is being tested | the same |
| `/u/<uploader>` | Her page: background, signature, latest pictures | `app/social_uploaders.py`, `app/backgrounds.py` |
| `/me` | 我的: nickname, subscriptions, account | `app/nicknames.py` |
| `/c/<uploader>` | Her page from before, unchanged, with a way back | `app/page.py` |

The routes are in `app/social_web.py` and `app/social_admin.py`; the pages in `app/static/social*`.

## Rules

- **Switch:** off, preview (only who opened the preview link), on. Each preview has a new link.
- **Chat of one uploader:** 「关闭聊天」 in 「UP主」 leaves her page as it is and takes away her AI chat and her chat with a person: the buttons, the inbox, and on her page the plans that include a chat (`creators.chat_on`). The switches in 「AI 分身」 and 「真人聊天」 stay as they were and count again once it is on. A new way into a chat must ask `open_to_fans` or `direct_access`, which ask this switch.
- **Registration:** while it is closed, the portal warns beside the switch: visitors could then neither register nor subscribe.
- **Former addresses:** links with an uploader's old address keep working, as on `/c/` (`creators.at`).
- **Who sees what** is decided where it always was (`unlocked`, `page.for_viewer`). A locked picture is a number, nothing else. Posts without a picture to see are left out.
- **On top:** the admin ticks up to 10 uploaders in 「新版」; the latest few posts of each (3 unless changed) come first (`app/social_top.py`).
- **Texts:** one set for the whole site. A new text is one line in `app/social_words.py`; a test fails when a page has a text of its own.
- **Nickname:** 2 to 20 characters, 3 changes a day, never an uploader's name. Until one is chosen it is made up, such as 粉丝4821.
- **Background:** an uploader sends her own; it is shown after the admin agreed. Until then, and without one, it is her page's cover.
- **Every new post belongs to an uploader**, also one published in 「新版」 or imported. Posts without one are from before 2027-01-02; they are free, and the list in 「新版」 goes when none is left.
- **Hidden posts:** 「隐藏」 in 「编辑」 (after saving) and beside the older posts takes a post away from everyone but the admin, buyers included, until 「显示」. The one rule is `page.is_out`; a scheduled post can be hidden too. A free picture whose own address someone already has still opens, as with scheduled posts.
- **Given to an uploader:** 「放进她的主页」 beside such a post in 「新版」 makes it a free post of her page, with the same id, time, pictures and numbers in 「数据」 (`imports.assign`). It counts towards her 50, a link shared before still opens it, and from then on it is edited on her page.
- **WeChat articles** become free posts on the page of one uploader through an agent: the skill `.agents/skills/wechat-import` (Claude Code finds it by the link in `.claude/skills`) collects, shows a preview and schedules. It uses the import key from 「新版」, which opens only `/api/import/*` (`app/imports.py`, `app/import_web.py`). An article is taken once; deleting its post frees it. Where a post came from is shown in the portal only. The lower 8% of each picture, where an account's mark stands, is cut off unless its `crop` is switched off.
- **Imported** (`--uploader` is required): a post in her page like those written in the editor, so it is on `/c/` too, comes out on the full or half hour, and counts towards her 50. `imported_posts` keeps where it came from. The editor says which posts it was opened with, so saving an editor that was open meanwhile does not remove an imported one (`page.with_unseen`).
- **Paying:** plans are bought in the app. WeChat, and posts sold once, lead to her old page with the payment window open.

- **Way back:** every page but 动态, 聊天 and 我的 has a back button. Her old page has one while the new app is open. How far back it can go is kept with each page in the browser's history. The AI chat keeps its own close button.

## Statistics

Opening a page of the app is a visit like any other (`app/stats.py`): her page and her posts count for her, the rest for the site. 「数据」 also shows each step (看动态 → 打开动态 → 订阅窗口 → 点付款) and the posts opened most, with how many opened the plans from them (`app/social_stats.py`, table `social_steps`). Closing a post is not a new visit to 动态. What brought a visitor and time in use are measured by `app/static/visits.js`, on the old pages too. 51.la runs on the new pages as on the old front page, but only sees the first page of a visit.

A new page or step: call `arrived` or `note` in `social.js`, add it to `STEPS` in `app/social_stats.py` and name it in `app/admin_static/stats.js`.

## Pictures

The server sends each picture's size and main colour first, so nothing moves while pictures load. The feed asks for copies of at most 560 px, 20 posts at a time. Over the server's 3 Mbps line that is still the limit when many visitors come at once: free pictures could go to a CDN.

## Speed

- **Posts:** each request puts all posts in order but writes out only the 20 it sends. What an uploader's page holds is kept in memory with what it was made from, and compared on every request, so a saved page shows at once (`_Views` in `app/social_posts.py`). Subscribers and strangers have separate copies.
- **Compression:** nginx compresses `/assets/` and the list of posts, nothing else (`deploy/nginx.conf.example`). It works after `scripts/deploy.sh https` has installed the new file; `update` does not do that.

## Not in it yet

- Most of the one-to-one chat with a person (`docs/CHAT_SYSTEM.md`): only named test accounts see it, at `/chat/<uploader>`. For everyone else the chat button opens the AI chat, and is not shown for an uploader without one. The red number on 聊天 stays hidden for who has no such conversation.
