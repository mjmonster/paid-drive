# Subscriptions

Plans are made in the portal's 「订阅」 tab and sold to logged-in customers (`app/subscriptions.py`). Decided by the owner on 2026-12-29.

## Rules

- A plan is for **one uploader or all of them** (later ones too), for a number of days, at one price. ZPay takes single payments, so nothing renews by itself.
- **Features** are one line each in `FEATURES`; every line becomes a tick box on every plan. Today: paid posts, AI chat, chat with a person, WeChat (owner, 2026-12-30 and 2027-01-01). A plan with the chat with a person is shown and sold only to who can use it (`docs/CHAT_SYSTEM.md`, step 6). A plan of all uploaders with WeChat opens every uploader's. The card is shown while the plan lasts.
- An order keeps the plan **as it was bought**. Changing or withdrawing a plan changes nothing for those who have it.
- **Renewing** (the same plan, or the same things for the same uploaders) begins when the time left ends. Anything else begins at once, beside it: nothing is credited for an upgrade.
- What was **bought for good** stays when a subscription ends. A subscriber sees the files on sale now; a buyer keeps the version bought.
- Subscriptions are **not an uploader's sale** and never appear in 「结算」.
- `unlocked` (`app/unlocks.py`) answers what someone may open, by purchase or subscription.

## Pages that sell by subscription

One switch per uploader in 「订阅」, off as it starts (`subscribing`). It needs a plan with paid posts on sale, and accounts to be open; while they are closed the page sells as before.

- **Posts:** the price card and every locked post open the list of plans. The prices are shown before the login. One-time sale of posts ends.
- **WeChat** is a product of its own: level `contact`, the card without posts, at the page's WeChat price. Level `wechat`, bought before, keeps both. One switch per page (`wechat_alone`, on as it starts) ends this sale: the green button then opens the plans that include WeChat, or is not shown when none does. Who bought it keeps it.
- **AI chat:** offers the plans that include it. Without such a plan on sale it is unlocked for a fee as before. Who unlocked her before goes on, and can buy replies.
- **Page B** of an A/B test shows again when it has a 「打开订阅套餐」 button. Until then everyone sees page A, and orders are not counted for B.
- The words are the page's own, edited in 「编辑」 under 「订阅的文字」.

## When someone paid and has nothing

Customer service has two buttons in the portal (owner, 2027-01-01). Use them in this order.

1. **「核实支付」** in the details of an unpaid order in 「订单」, of any kind. It asks ZPay again and opens the order only on ZPay's yes, with the same checks as always: our merchant, our order, the right amount, a payment not used before. Pressing it twice adds nothing.
2. **「开通套餐」** beside a user in 「用户」, when ZPay cannot confirm a payment, or as a present. Any plan can be chosen, also one that is not on sale. A reason is required.

A plan opened this way:

- opens the same as a bought one, and renews and adds up with it;
- is kept in a table of its own, `given_plans`, because every row of `subscriptions` is money. It is no order, no income and no sale in 「订单」, 「数据」 or 「结算」, and not counted among the people who unlocked;
- is listed in 「订阅」 under 「客服开通」 with who opened it and why, and can be ended there;
- is refused when it includes the AI chat and the person said they are under 18.

If the payment is confirmed after a plan was opened by hand, the person has both, one after the other. End the one opened by hand.

## AI replies

- So many a day, new at midnight in Beijing, never saved up. A plan for all uploaders shares them between all; a plan for one uploader has its own.
- Used in this order: today's, free trial ones, bought ones. Bought ones never expire, also after the subscription.
- 「换一个」 costs one. Messages a rule answered cost none.

## Where they are counted

- **「订单」** lists them with the others (`subscription`), by the page they were bought on (`bought_on`), with the account that has them. Orders of one account belong together on every phone.
- **「数据」** counts them as sales of that page, with 「其中订阅」 beside the revenue, and so does its A/B test. A plan for all uploaders is a sale of the page that sold it.
- **The number of people who unlocked**, on her page, includes subscribers whose plan opens her posts, also after it is over. One person counts once.
- **The AI chat's funnel:** a tap on the subscribe button is 「点了解锁或订阅」, a plan with the chat is 「解锁或订阅了」. Its revenue stays unlocking and packs.

## Texts

The templates in `app/chat_terms.py` and `app/account_words.py` describe one-time fees, subscriptions and accounts. No lawyer has confirmed them. What fans agreed to never changes by itself: the portal's form opens with the new paragraphs filled in (`draft`), saving makes a new version, and fans agree again. `behind` lists what the saved texts still get wrong; the portal shows it in 「用户」, 「订阅」 and 「AI 分身」.

## What the AI costs

「订阅」 → 「AI 成本」 shows it, from the tokens the provider reports and the rates entered there. DeepSeek charges double at peak hours (weekdays 9-12 and 14-18 in Beijing), which is not included. A message is about two calls: the reply, and what is learnt from it. This repository is public, so the owner's cost estimates are not written down here.
