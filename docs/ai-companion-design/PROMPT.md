# Design the AI companion chat (AI 分身) for our existing website

## What this is

PaidDrive is a live, Chinese-language, phone-first site. Each uploader (UP主) has one profile page, where fans read her posts and pay once to unlock locked posts and her WeChat. We are adding **AI 分身**: fans chat by text with an AI version of the uploader. It knows her personality and remembers what the fan told it. Each fan gets some free replies; after that, they buy message packs.

Design five things, as one family with the existing site:

1. An 18+ pop-up for the whole website.
2. How the chat appears on the existing profile page, and how we announce it to new and returning visitors.
3. The chat window itself, with every state.
4. The free trial, the message packs, and paying for them.
5. The admin controls, including a configurable chat background.

Customers use this on phones only. The admin uses a desktop browser.

This extends a live site; it is not a rebrand. Someone who knows our payment window should feel that the chat window came from the same hand, only warmer and more personal.

## Attachments

| File | Use |
|---|---|
| `current-profile-top.png`, `current-profile-feed.png` | The live profile page at 390 px. Extend this. |
| `current-payment-window.png` | The live payment window. The chat's sheets, buttons and close control follow it, and message packs are paid for in it. |
| `current-admin-companion-tab.png` | The admin tab that the new settings go into. Since this picture it has gained a section `试用和回复设置`, described in Part 5. |
| `background-doubao-cover.jpg` | **The default chat background** for 豆包不是沙包. It is her current page cover: a white plush bunny on a bed, city lights at night. 900 × 419, landscape. |
| `avatar-doubao.jpg` | Her avatar (220 × 220). |
| `avatar-peach.jpg`, `avatar-deer.jpg`, `avatar-gummy.jpg` | Avatars of 桃桃汽水, 晚风小鹿, 软糖日记. These three have no cover image. |

Use these real images in the mockups. Do not generate portraits or new pictures of her.

## Existing look to keep

- Column: 430 px maximum, centred on desktop with a 32 px radius. Page background `#f6f7f9`, cards `#fff`.
- Ink `#14161a`, secondary `#3d434d`, muted `#8a8f98`. Lines `#edeef1`.
- Brand gradient `linear-gradient(135deg,#ff7a45,#ff3d6e)`, for the one main action on a screen. Warm text `#c2410c` on `#fff4ed` with border `#ffe3d2`.
- Green `#07c160` means WeChat only. Blue `#1677ff` means Alipay only. Use neither for the AI.
- Radii: 20 cards, 14 large buttons, 10 inputs, 22 on the top corners of sheets. Card shadow `0 8px 30px rgba(20,22,26,.06)`.
- Type: PingFang SC / Noto Sans SC / Microsoft YaHei, system fonts only. Titles 15–18 px bold, body 14 px.
- Motion: sheets rise in 0.28 s with `cubic-bezier(.32,.72,0,1)`.

One correction: the live payment window sits narrower than the phone. New sheets fill the full width at the bottom of the phone. Show the payment window corrected the same way, with its content unchanged.

## Part 1. The 18+ pop-up, for the whole website

The website is for adults only. The first time a browser opens any page, this pop-up comes before everything else.

- Title: `本网站仅限年满 18 周岁的用户使用`
- Text: `请确认你的年龄。未满 18 周岁，请离开本网站。`
- Main button: `我已满 18 周岁，进入`
- Second button: `我未满 18 周岁，离开`. Full size and easy to read, not a faint link.

**How it behaves**
- It has no close button, and tapping outside does nothing. The two buttons are the only ways on.
- The page behind is covered well enough that its pictures and text cannot be made out.
- **进入** is remembered on that device, so the pop-up does not return on every visit.
- **离开** takes the visitor back to the page they came from. Many arrive from a link in Douyin or WeChat and have no previous page, so also design a plain page to land on: `本网站仅限年满 18 周岁的用户使用，你可以关闭这个页面了。` It has no pictures of uploaders and no way into the site.
- The admin can edit all of its text. There is one version for the whole site. The title and both buttons must mention 18, and the leave button cannot be removed.

## Part 2. Entry points and announcement

The page order today is: cover, profile, 其他UP主, payment card, posts, footer. The profile already has two buttons side by side: green 解锁微信 and dark 抖音.

**Permanent entry points**
- **The dark button beside her avatar opens the chat.** Today it says 抖音 and shows a picture. For uploaders with the AI switched on, the same button, in the same place, becomes the way into the chat. Label it `AI 聊天` with a chat icon, so nobody expects Douyin to open. For other uploaders it stays as it is. Check that both buttons still fit at 360 px.
- **A small box** on the profile page, 170 × 62 px by default, over the right side of the cover: her avatar with the "AI" mark, a title (`AI 分身来了`), one line (`先免费聊 20 条`) and a 新 label. Tapping it opens the chat. A small × closes it for good on that device; the button beside her avatar stays. The admin sets its position, size, text and background (Part 5). It never covers a payment.
- **A small "AI" mark** on the avatars in 其他UP主 for uploaders who have it.

**Announcement.** The small box is the announcement, for new and returning visitors alike. There is no pop-up and no large card. People who already paid see a different line in the box (`单独收费，可试聊`), plus a quiet row in the "已解锁" card.

## Part 3. The chat window

**How it opens.** It rises from the bottom like the payment window, then fills the phone screen. Closing returns to the same scroll position on the profile.

**Before the first chat: one sheet, one time.** It follows the payment window's structure: title, short text, one main button, small print.
- Title: `开始之前`
- `和你聊天的是 AI，不是她本人，她看不到你们的聊天。`
- `她的回复由 AI 生成，仅供娱乐，可能不准确，不能代替医生、律师等专业意见。`
- `请文明聊天，遵守法律法规。不要聊色情、赌博、毒品、暴力、诈骗等违法内容，违规会停止服务。`
- `先免费聊 20 条，之后可以购买回复。`
- `聊天会保存，并发给 AI 模型服务商处理。你可以随时复制或清空。`
- Button: `同意并开始`, and an equally easy way to leave. Age is not asked again here.
- Small print links to 《服务协议》 and 《隐私政策》. All of this is placeholder text until a lawyer confirms it. Do not claim that the service is approved or filed.

**Layout**
- **Header:** close, avatar with the "AI" mark, name, and a permanent second line `AI 分身 · 非本人`. A menu button. A small, quiet count of replies left (Part 4). No green "online" dot: she is not there.
- **Background:** the uploader's picture behind the whole conversation, including under the header and input, which are translucent over it.
- **Messages:** AI on the left, fan on the right. Bubbles stay solid enough to read over any photo. Group consecutive messages, show quiet time separators, and do not repeat the avatar on every line.
- **Under the newest AI reply only:** 👍 `像她`, 👎 `不像她`, 🔄 `换一个`, small and quiet. Older replies reveal the rating on tap.
- **Input:** one line that grows to four. Placeholder `说点什么…`. Send is disabled while empty. The limit is 300 characters; show a counter only near the end.
- **Text only.** No microphone, photo, gift, sticker or call buttons.

**Menu sheet:** `AI 记得的事` (a list of short facts, each deletable), `主动问候` on/off, `复制聊天`, `清空聊天` (asks first), `关于 AI 分身` (model name, filing number placeholder), and `联系客服`.

**Sample conversation.** Use this, so the design is judged on real text lengths:
- AI: `嗨～我是豆包不是沙包的 AI 分身，不是她本人，不过聊天我很在行。今天过得怎么样？`
- Fan: `刚下班，累`
- AI: `那先瘫五分钟，什么都别干`
- Fan: `哈哈好。我家猫把我的位置占了`
- AI: `那没办法，它先来的。猫叫什么？`
- Fan: `年糕，橘的，最近学会开冰箱了`
- AI: `会开冰箱的橘猫，你家零食危险了。建议给年糕单独留一层，写上名字，它会觉得自己被尊重了`

**States to draw**
1. First open: only the opening message, with plenty of background visible.
2. A long conversation, scrolled up, with a "back to newest" button.
3. Keyboard open on a small phone (360 × 640).
4. Waiting for a reply. The wait is random each time: a quiet pause of 0.4–1.5 seconds, then typing dots, longer for longer replies, up to 6 seconds. The model's own 1.5–3.5 seconds count towards it. Replies arrive whole, not word by word. The help card and other safety messages never wait.
5. Sending failed: the fan's words go back into the input, with a short reason and a retry.
6. 换一个: waiting, and "the new one failed, so the old one stays".
7. A returning fan: a morning or evening greeting is waiting after a time separator.
8. **Someone may be in danger.** The role-play stops. A calm card, clearly not from "her", with tap-to-call buttons for 12356 (心理援助热线), 120 and 110. No brand gradient, no playful styling, no background decoration competing with it.
9. The fan said they are under 18: the chat ends kindly, the input is closed, and no packs are offered.
10. A reminder after two hours of use: `你在和 AI 聊天，已经两个小时了，休息一下吧。`
11. Chat unavailable: `AI 分身在休息，晚点再来吧。`
12. After clearing: back to the opening message, with the background intact.

## Part 4. Free trial, message packs and payment

**The rules, already decided**
- Each fan gets a number of free replies, 20 by default, in total and not per day. Then they can buy a pack: a number of replies for a fixed price, paid once. It is not a subscription.
- Each uploader has up to three packs. The admin sets the replies and the price.
- Free replies are used first. Only replies from the AI count. 换一个 counts as one; a message stopped by a safety rule does not.
- Packs are offered only when nothing is left. No earlier pop-ups or reminders.

**The count of replies left:** `免费体验还剩 12 条回复`, later `还剩 86 条回复`. Informative, never alarming: no red, no countdown.

**When nothing is left**
- A panel above the input, from the website and not from her: `免费体验已经用完。想继续聊的话，可以购买回复：`, then the packs. She never sells, and never asks anyone to stay.
- Sample packs, **placeholder prices only**: `50 条 ¥6`, `100 条 ¥10`, `300 条 ¥25`. Also show one with a single pack, and one with no packs, which only says the trial has ended.
- No pack is preselected or marked "most popular", and there is no crossed-out price.
- The conversation stays readable, and can still be copied or cleared.
- **The input stays open**, because someone in danger must still get the help card at zero replies. Any other message is not sent: the words go back into the input with `回复已经用完，这条没有发送。`

**Paying** uses our existing payment window and Alipay, with the pack's own content:
- Title `购买 100 条回复`, one line `用于和豆包不是沙包的 AI 分身聊天，不含微信和付费动态。`, the price, 支付宝, and `去支付宝付款 ¥10`.
- No refunds. Say so plainly beside the price, before the button: `付款后不退款，请确认后再购买。`
- A `联系客服` button: in the payment window, in every payment state below, and in the pack panel. It opens the site's existing customer service window. Use the small, quiet style of the one in the page footer, so it never competes with the main button.

**Payment states to draw**
1. Trial running, and paid replies running.
2. Trial ended, with three packs, one pack and no packs.
3. The payment window for a pack.
4. Waiting: `正在等待付款确认`, with a way to check again and a way to reopen Alipay.
5. Paid: back in the same conversation, with a brief `已到账，还剩 100 条回复`. No message from her about it.
6. Not completed: back to the packs, nothing lost.
7. Bought replies used up: `回复已用完`, with the packs again.

## Part 5. The admin controls

**Trial and packs.** The section `试用和回复设置` already holds `免费回复条数`, `记住最近几条原话`, `温度`, and three rows of `回复套餐` (replies and price; an empty row is not shown). Restyle it to match the new sections, and add a small preview of the pack panel as fans see it.

**Chat background**

Uploaders have no login: our admin configures everything, per uploader. Add a section `聊天背景` to the same tab, in that tab's plain style.

**Source** (choose one)
- `跟随主页封面`: the default. It uses the uploader's current page cover, so 豆包不是沙包 gets the bunny picture with no work. If the cover changes, the chat changes.
- `上传图片`: JPG, PNG, WebP or GIF, up to 5 MB.
- `纯色渐变`: about six presets that suit the brand. Name and draw them.

**Controls:** a draggable focus point (which part survives the crop), 遮罩 (dimming), 模糊 (blur), and light or dark bubbles. Good defaults, so that most admins never touch them. Include `恢复默认`.

**Live preview:** a phone frame beside the controls, showing the sample conversation on the chosen background. Warn, without blocking, when the text would be hard to read.

**Hard cases to solve and show**
- The default is a small landscape picture on a tall screen: enlarged, it will look soft. Show how the crop, blur and dimming make it look deliberate, with the bunny still recognisable.
- No cover (桃桃汽水, 晚风小鹿, 软糖日记): fall back to a gradient or a heavily blurred avatar. Choose one.
- A very bright photo and a very busy photo: bubbles, header and time separators must all stay readable.

**The small box.** The admin drags it on a phone preview and drags its corner to resize it (124–280 × 52–160 px), or types the numbers. Warn when it covers a button. Per uploader: on/off (off by default), title, line, line for people who paid, 新 label, whether it follows the screen, and its own background (cover, upload or gradient).

**Chat texts.** Per uploader: the 开始之前 title, five lines and button, the input placeholder, and the text when replies run out. The first line must say it is an AI, and the third must mention the law. The `AI 分身 · 非本人` label, the help card and the no-refund line cannot be edited.

**18+ text.** Site-wide, on its own page, with a live preview.

## Rules that shape the design

- **It is always obviously an AI.** The label never scrolls away, is never hidden in a menu, and is never styled to be missed.
- **Friendly, not romantic.** No hearts, no intimacy levels, no relationship words, no streaks, no "she misses you", no red badge counting unread messages. Leaving is easy and never guilt-tripped.
- **Everyone depicted is an adult, and nothing is suggestive.** Leave the words `少女` and `#脚控` from the current page out of every mockup.
- **No invented numbers.** No "10,000 people are chatting", no fake ratings.
- **Honest about money.** The price and what it buys are clear before paying. She never mentions packs, and the chat never sells the WeChat unlock.
- **Readable over any photo:** text contrast at least 4.5:1, touch targets at least 44 px, visible keyboard focus, and a reduced-motion version.

## How it will be built

Plain HTML, CSS and JavaScript, no framework. The site blocks outside fonts, scripts, images and inline `style` attributes, so everything must work from our own files, as CSS classes and variables. Many visitors arrive in the built-in browsers of WeChat and Douyin on older Android phones: background blur must have a solid fallback. Respect the notch and the home bar.

## What to deliver

All interface text in Simplified Chinese. Phone frames at 390 × 844 unless stated.

1. **Chat window, two directions side by side**, on the bunny background: one airy, with the picture prominent; one calmer, with the text prominent. Say which you recommend and why, then use that one for everything else.
2. The 18+ pop-up over the covered page, and the page people land on after 离开.
3. The profile page with its new entry points: a new visitor, and someone who has paid, with the small box in several sizes. Add one 360 px frame.
4. The 开始之前 sheet, beside the corrected payment window, to prove they are one family.
5. All twelve chat states, and the menu sheet.
6. All seven payment states.
7. The background examples: bunny default, no cover, bright photo, busy photo.
8. The admin sections at 1280 px.
9. A clickable path: 18+ pop-up → profile → small box → 开始之前 → chat → trial ends → choose a pack → payment → chat continues.
10. A short spec: new colours, sizes, and component names as CSS variables, plus anything you changed from the existing style and why.
