/* Shared page renderer: the public page and the admin editor draw the same markup.
 * render(view, ctx) returns HTML for the profile page.
 * Rich fields arrive server-sanitised (<b>, <em>, <br> only); everything else is escaped.
 * data-field / data-kind / data-media-slot attributes are hooks for the inline editor. */
window.PDPage = (() => {
  'use strict';
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const lock = '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="4" y="10" width="16" height="10" rx="2.6"/><path d="M8 10V7a4 4 0 0 1 8 0v3"/></svg>';
  const check = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 6 9 17l-5-5"/></svg>';
  const chat = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20.5 11.5a7.5 7.5 0 0 1-10.9 6.7L4.5 19.5l1.3-4A7.5 7.5 0 1 1 20.5 11.5z"/></svg>';
  const image = '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="3" width="18" height="18" rx="3"/><circle cx="8.5" cy="8.5" r="1.5"/><path d="m21 15-5-5L5 21"/></svg>';
  const tagIcon = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20.6 13.4 13.4 20.6a2 2 0 0 1-2.8 0L3 13V3h10l7.6 7.6a2 2 0 0 1 0 2.8z"/><circle cx="7.5" cy="7.5" r="1.2" fill="currentColor"/></svg>';
  const headIcon = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 13a8 8 0 0 1 16 0"/><rect x="2.5" y="13" width="4" height="6" rx="1.5"/><rect x="17.5" y="13" width="4" height="6" rx="1.5"/></svg>';
  const badgeIcons = {tag: tagIcon, chat: headIcon};   // the names page.py accepts (HIGHLIGHT_ICONS)

  const play = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 5.5v13l11-6.5z"/></svg>';

  function yuan(cents) {
    if (cents == null) return '';   // not priced yet
    const n = Number(cents) / 100;
    return Number.isInteger(n) ? String(n) : n.toFixed(2);
  }
  // Plain text field: escaped. Rich field: trusted server-sanitised markup.
  function text(tag, cls, field, value, {rich = false, placeholder = ''} = {}) {
    return `<${tag} class="${cls}" data-field="${field}" data-kind="${rich ? 'rich' : 'plain'}" data-placeholder="${esc(placeholder)}">${rich ? (value || '') : esc(value)}</${tag}>`;
  }
  // Text inside <button> cannot take a caret in every browser, so the editor gets <div>s.
  const btn = ctx => ctx.editing ? 'div' : 'button';
  const blank = (v) => !String(v ?? '').replace(/<br>/g, '').trim();
  const show = (ctx, v) => ctx.editing || !blank(v);
  // The server keeps resized WebP copies: "avatar" (240px square), "thumb" (720px)
  // for tiles and small pictures, "display" (1600px) for full-width ones. Originals stay for downloads.
  const sized = (url, size) => url ? `${url}${url.includes('?') ? '&' : '?'}size=${size}` : '';

  // Unix seconds as Beijing time, "2030-01-01 20:00", whatever clock this computer keeps.
  const beijing = seconds => new Date((seconds + 8 * 3600) * 1000).toISOString().slice(0, 16).replace('T', ' ');
  const isOut = p => !p.waiting;   // its time has come; whether it is hidden besides is asked apart (page.py is_out is both)

  function avatar(view, ctx, lazy = false) {
    const id = view.profile.avatar;
    const initial = esc((view.profile.name || '·').trim().slice(0, 1));
    return id ? `<img src="${esc(sized(ctx.mediaUrl(id), 'avatar'))}" alt=""${lazy ? ' loading="lazy"' : ''} decoding="async">` : `<span class="avatar-initial">${initial}</span>`;
  }

  function cover(v, ctx) {
    const c = v.cover;
    return `<div class="cover" data-media-slot="cover.image" data-media-kind="public">
      ${c.image ? `<img class="cover-img" src="${esc(sized(ctx.mediaUrl(c.image), 'display'))}" alt="" fetchpriority="high">` : '<div class="cover-img cover-blank"></div>'}
      <div class="cover-inner">
        <div class="cover-top">${text('span', 'cover-kicker', 'cover.kicker', c.kicker, {placeholder: '封面小字'})}
          ${show(ctx, c.status) ? `<span class="cover-live"><i class="dot"></i>${text('span', '', 'cover.status', c.status, {placeholder: '状态'})}</span>` : ''}</div>
        <div class="cover-title">${text('span', 'cover-title-text', 'cover.title', c.title, {rich: true, placeholder: '封面标题'})}
          ${show(ctx, c.subtitle) ? text('small', '', 'cover.subtitle', c.subtitle, {placeholder: '封面副标题'}) : ''}</div>
      </div></div>`;
  }

  // Draft and removed creators have a page (demo, admin, earlier buyers) but nothing to buy.
  const sells = (v, ctx) => ctx.editing || v.for_sale !== false;

  function hero(v, ctx) {
    const p = v.profile;
    const side = p.side_button || {};
    // The editor shows the before-payment button; its after-payment label sits in the side-button card.
    const unlockBtn = ctx.wechat && !ctx.editing
      ? `<button class="btn btn-green" type="button" data-action="contact">${check}${esc(p.paid_label || '联系方式')}</button>`
      : !buyWechat(v, ctx) ? '' : `<${btn(ctx)} class="btn btn-green" type="button" ${buyWechat(v, ctx)}>${lock}${text('span', '', 'profile.unlock_label', p.unlock_label, {placeholder: '按钮文字'})}</${btn(ctx)}>`;
    const icon = side.icon ? `<img class="btn-icon" src="${esc(sized(ctx.mediaUrl(side.icon), 'thumb'))}" alt="" decoding="async">` : image;
    const sideBtn = show(ctx, side.label)
      ? `<${btn(ctx)} class="btn btn-dark" type="button" data-action="side-image">${icon}${text('span', '', 'profile.side_button.label', side.label, {placeholder: '按钮文字'})}</${btn(ctx)}>` : '';
    return `<header class="hero">
      <div class="hero-top">
        <div class="avatar" data-media-slot="profile.avatar" data-media-kind="public">${avatar(v, ctx)}</div>
        <div class="hero-cta">${unlockBtn}${sideBtn}</div>
      </div>
      <div class="name-row">${text('h1', '', 'profile.name', p.name, {placeholder: '名字'})}</div>
      ${show(ctx, p.handle) ? text('p', 'handle', 'profile.handle', p.handle, {placeholder: '名字下方小字'}) : ''}
      ${show(ctx, p.bio) ? text('p', 'bio', 'profile.bio', p.bio, {rich: true, placeholder: '写一段简介'}) : ''}
      <ul class="tags" data-tags>${(p.tags || []).map((t, i) => `<li data-field="profile.tags.${i}" data-kind="plain">${esc(t)}</li>`).join('')}</ul>
      ${highlights(v, ctx)}
    </header>`;
  }

  // Sell-point badges under the tags. They belong to the WeChat level: a tap opens its checkout,
  // or the contact card for someone who already has it.
  function highlights(v, ctx) {
    const items = v.profile.highlights || [], on = v.profile.highlights_on !== false;
    if (!items.length && !ctx.editing) return '';
    const action = ctx.editing ? '' : ctx.wechat ? 'data-action="contact"' : buyWechat(v, ctx);
    // The editor draws every badge, blank ones too: data-field positions must match the saved list.
    const tag = action ? 'button' : 'div';
    const badges = items.map((h, i) => `<${tag} class="hl" ${action && `type="button" ${action}`}>
          ${ctx.editing ? `<button type="button" class="hl-icon" data-edit="swap-highlight-icon" data-i="${i}" title="点击更换图标" aria-label="更换图标">${badgeIcons[h.icon] || tagIcon}</button>`
            : `<span class="hl-icon">${badgeIcons[h.icon] || tagIcon}</span>`}
          <span class="hl-text">${text('b', '', `profile.highlights.${i}.title`, h.title, {placeholder: '卖点标题'})}${show(ctx, h.sub) ? text('span', '', `profile.highlights.${i}.sub`, h.sub, {placeholder: '卖点说明'}) : ''}</span>
          ${ctx.editing ? `<button type="button" class="hl-del" data-edit="remove-highlight" data-i="${i}" aria-label="删除卖点">×</button>` : ''}
        </${tag}>`).join('');
    if (!ctx.editing) return `<div class="highlights">${badges}</div>`;
    return `<div class="highlights${on ? '' : ' is-off'}">
      <div class="hl-bar"><button type="button" class="hl-switch" data-edit="toggle-highlights" role="switch" aria-checked="${on}" aria-label="显示卖点徽章"><i></i></button><span>卖点徽章：${on ? '已开启，访客能看到' : '已关闭，访客看不到'}</span></div>
      ${badges}<button type="button" class="hl-add" data-edit="add-highlight">+ 卖点</button></div>`;
  }

  // The creator row, the same on every page: avatars + names linking to /c/<slug>, swiped sideways.
  // Its people are managed in the admin's 「UP主」 tab; only the heading belongs to this page.
  function peers(v, ctx) {
    const p = v.peers || {};
    const items = p.items || [];
    if (!items.length && !ctx.editing) return '';
    const cards = items.map(item => {
      const inner = `<span class="peer-ava">${avatar({profile: item}, ctx, true)}</span><span class="peer-name">${esc(item.name)}</span>`;
      return ctx.editing ? `<div class="peer">${inner}</div>`
        : `<a class="peer" href="/c/${encodeURIComponent(item.slug)}" aria-label="${esc(item.name)}的主页">${inner}</a>`;
    }).join('');
    return `<section class="section peers-sec"><div class="peers-card">
      <div class="peers-head">${text('h2', '', 'peers.title', p.title, {placeholder: '标题'})}${text('span', '', 'peers.note', p.note, {placeholder: '备注'})}</div>
      <div class="peers-row" data-peers>${cards || '<span class="peers-empty">还没有其他UP主</span>'}</div>
      ${ctx.editing ? '<p class="fine">所有主页共用这一排。<button type="button" class="tool-link" data-view="creators">管理UP主 →</button></p>' : ''}
    </div></section>`;
  }

  // The price card and locked posts sell level 1 ("content") when the admin
  // set its price; the green button and the badges at the top are then the only way to WeChat.
  // While the page sells by subscription its posts have one button, which opens the plans (app.js, subscribe.js).
  const subscribing = (v, ctx) => !ctx.editing && Boolean(v.subscribe?.on);
  const sellsPosts = (v, ctx) => sells(v, ctx) && (!subscribing(v, ctx) || v.subscribe.plans.length > 0);
  const buyPosts = (v, ctx) => subscribing(v, ctx) ? 'data-action="subscribe"' : `data-action="purchase" data-tier="${contentTier(v)}"`;
  // The way to her WeChat: by itself, in the plans that include it, or, sold nowhere, none.
  const buyWechat = (v, ctx) => !sells(v, ctx) ? '' : !subscribing(v, ctx) || v.subscribe.wechat_alone ? 'data-action="purchase" data-tier="wechat"'
    : v.subscribe.plans.some(p => p.features.includes('wechat')) ? 'data-action="subscribe"' : '';
  const contentTier = v => v.content_price_cents ? 'content' : 'wechat';
  const salePrice = v => v.content_price_cents || v.price_cents;
  // Editor: the price shown is the one edited (level 1 may be cleared = not offered).
  const priceField = (v, value) => v.content_price_cents
    ? `<span data-field="content_price" data-kind="price" data-price-path="content_price_cents">${esc(value)}</span>`
    : `<span data-field="price" data-kind="price" data-placeholder="填价格">${esc(value)}</span>`;

  function subscribeCard(v) {
    const t = v.subscribe, prices = t.plans.map(p => p.price_cents);
    return `<section class="section"><div class="pay-card"><div class="pay-inner">
      <div class="pay-top"><span class="pay-eyebrow">${lock}<span>${esc(t.eyebrow)}</span></span></div>
      <h2 class="pay-title">${esc(t.title)}</h2><p class="pay-desc">${esc(t.text)}</p>
      <div class="pay-main"><div class="pay-price"><i>¥</i>${esc(yuan(Math.min(...prices)))}${prices.length > 1 ? '<span class="pay-note">起</span>' : ''}</div></div>
      <button class="btn btn-primary pay-btn" type="button" data-action="subscribe">${esc(t.button)}</button>
    </div></div></section>`;
  }
  // Editor-only: the words of the page while it sells by subscription. Whether it does is switched in 「订阅」.
  function subscribeWords(v) {
    const line = (name, label) => `<p class="fine">${label}：${text('span', 'inline-edit', 'subscribe.' + name, v.subscribe[name], {placeholder: label})}</p>`;
    return `<section class="section"><div class="contact-card checkout-preview"><span class="edit-badge">订阅的文字（${v.subscribe.on ? '正在使用' : '还没有启用'}）</span>
      <p class="fine">在「订阅」里打开后，上面的价格卡、上锁动态和 AI 聊天都换成这些文字。头像旁的绿色按钮只卖微信，请检查它和「付款弹窗」的文字；在「订阅」里关闭单独卖微信后，它改为打开包含微信的套餐。</p>
      ${line('eyebrow', '价格卡小标签')}${line('title', '价格卡标题')}${line('text', '价格卡说明')}${line('button', '价格卡按钮')}${line('lock_button', '上锁动态按钮')}
      ${line('sheet_title', '套餐弹窗标题')}${line('sheet_text', '套餐弹窗说明')}${line('done', '付款成功标题')}${line('chat_text', 'AI 聊天说明')}${line('chat_button', 'AI 聊天按钮')}
    </div></section>`;
  }

  // Editor-only: the words of the buttons and marks for posts with a publishing time.
  function scheduleWords(v) {
    const line = (name, label) => `<p class="fine">${label}：${text('span', 'inline-edit', 'schedule.' + name, v.schedule[name], {placeholder: label})}</p>`;
    return `<section class="section"><div class="contact-card checkout-preview"><span class="edit-badge">定时发布的文字（只有后台能看到）</span>
      ${line('button', '动态上的按钮')}${line('title', '弹窗标题')}${line('text', '弹窗说明')}${line('save', '确定按钮')}${line('now', '立即发布按钮')}${line('cancel', '取消按钮')}
      ${line('badge', '动态上的标记')}${line('queue', '等待列表标题')}
    </div></section>`;
  }
  // Editor-only: what is still to come, soonest first.
  function queue(v) {
    const waiting = v.posts.filter(p => !isOut(p)).sort((a, b) => a.publish_at - b.publish_at);
    if (!waiting.length) return '';
    return `<div class="schedule-queue"><b>${esc(v.schedule.queue)}（${waiting.length}）</b><ol>${waiting.map(p =>
      `<li><time>${beijing(p.publish_at)}</time><span>${(p.text || '').replace(/<[^>]*>/g, ' ')}</span></li>`).join('')}</ol></div>`;
  }

  function offer(v, ctx) {
    if (subscribing(v, ctx)) return v.subscribe.plans.length ? subscribeCard(v) : '';
    const o = v.offer, on = o.on !== false;
    if (!on && !ctx.editing) return '';   // switched off: the locked posts and the button at the top still sell
    const bar = ctx.editing ? `<div class="hl-bar offer-bar"><button type="button" class="hl-switch" data-edit="toggle-offer" role="switch" aria-checked="${on}" aria-label="显示价格卡"><i></i></button><span>价格卡「${esc(o.button)}」：${on ? '已开启，访客能看到' : '已关闭，访客看不到'}${v.subscribe?.on ? '（现在卖订阅，访客看到的是订阅卡，不受这个开关影响）' : ''}</span></div>` : '';
    const count = v.payer_count;
    const label = o.count_label || '人已解锁';
    const countText = o.count_text ? o.count_text : count == null ? (ctx.editing ? '已隐藏解锁人数' : '')
      : count > 0 ? `${count.toLocaleString('en-US')} ${label}` : (ctx.editing ? `真实人数 · 目前 0 ${label}` : '');
    return `<section class="section${on ? '' : ' offer-off'}">${bar}<div class="pay-card"><div class="pay-inner">
      <div class="pay-top"><span class="pay-eyebrow">${lock}${text('span', '', 'offer.eyebrow', o.eyebrow, {placeholder: '小标签'})}</span>
        <span class="pay-count">${ctx.editing ? text('span', '', 'offer.count_text', o.count_text, {placeholder: `留空=真实人数（${count ?? 0} ${label}）· {n}=真实人数`}) : esc(countText)}</span></div>
      ${text('h2', 'pay-title', 'offer.title', o.title, {rich: true, placeholder: '标题'})}
      ${show(ctx, o.desc) ? text('p', 'pay-desc', 'offer.desc', o.desc, {placeholder: '说明'}) : ''}
      ${show(ctx, o.line) ? text('p', 'pay-line', 'offer.line', o.line, {placeholder: '补充一行'}) : ''}
      <div class="pay-main"><div class="pay-price"><i>¥</i>${priceField(v, yuan(salePrice(v)))}${text('span', 'pay-note', 'offer.price_note', o.price_note, {placeholder: '价格备注'})}</div>
        ${show(ctx, o.tag) ? text('span', 'pay-tag', 'offer.tag', o.tag, {placeholder: '角标'}) : ''}</div>
      <${btn(ctx)} class="btn btn-primary pay-btn" type="button" data-action="purchase" data-tier="${contentTier(v)}">${text('span', '', 'offer.button', o.button, {placeholder: '按钮文字'})}</${btn(ctx)}>
    </div></div></section>`;
  }

  // Buyers: the order number (support asks for it) and the whole set, on every later visit too.
  function purchased(ctx) {
    if (!ctx.orderReference && !ctx.downloadUrl) return '';
    return `<section class="section"><div class="contact-card owned-card">
      ${ctx.orderReference ? `<div class="receipt-row"><div><span class="receipt-label">已解锁 · 订单号</span><span class="order-reference">${esc(ctx.orderReference)}</span></div><button type="button" class="copy-btn" data-action="copy-order">复制</button></div>` : ''}
      ${ctx.downloadUrl ? `<a class="btn btn-ghost btn-block" href="${esc(ctx.downloadUrl)}" download>下载整套 ZIP</a>` : ''}
    </div></section>`;
  }

  // Editor-only preview of the payment pop-up and of labels that live outside the page body.
  function checkoutCard(v, ctx) {
    const c = v.checkout || {};
    return `<section class="section"><div class="contact-card checkout-preview"><span class="edit-badge">付款弹窗</span>
      ${text('h3', 'm-title', 'checkout.title', c.title, {placeholder: '弹窗标题'})}
      ${text('p', 'm-sub', 'checkout.subtitle', c.subtitle, {placeholder: '弹窗说明'})}
      <div class="m-price"><span class="mp-num"><i>¥</i><span data-field="price" data-kind="price" data-placeholder="填价格">${esc(yuan(v.price_cents))}</span></span><span class="mp-txt">${esc(v.offer.price_note)}<br>${text('b', '', 'checkout.note', c.note, {placeholder: '提示'})}</span></div>
      <p class="fine">上锁动态按钮：${text('span', 'inline-edit', 'feed.lock_button', v.feed.lock_button, {placeholder: '上锁动态按钮'})}</p>
    </div></section>`;
  }

  // Editor-only preview of the level-1 pop-up (paid posts, no WeChat). Empty price = not offered.
  function checkoutContentCard(v, ctx) {
    const c = v.checkout_content || {};
    const price = v.content_price_cents ? yuan(v.content_price_cents) : '';
    return `<section class="section"><div class="contact-card checkout-preview"><span class="edit-badge">解锁内容弹窗（不含微信）</span>
      ${text('h3', 'm-title', 'checkout_content.title', c.title, {placeholder: '弹窗标题'})}
      ${text('p', 'm-sub', 'checkout_content.subtitle', c.subtitle, {placeholder: '弹窗说明'})}
      <div class="m-price"><span class="mp-num"><i>¥</i><span data-field="content_price" data-kind="price" data-price-path="content_price_cents" data-placeholder="留空=不提供">${esc(price)}</span></span><span class="mp-txt">${text('b', '', 'checkout_content.note', c.note, {placeholder: '提示'})}</span></div>
      <p class="fine">只解锁付费动态，不含微信；需低于上面的解锁微信价格。设了这个价格后，价格卡和上锁动态的按钮都卖这一档，只有头像旁的小按钮卖微信；留空则所有按钮都打开解锁微信弹窗。</p>
    </div></section>`;
  }

  // Editor-only: what the two buttons beside the avatar show and open.
  function buttonsCard(v, ctx) {
    const p = v.profile;
    const side = p.side_button || {};
    return `<section class="section"><div class="contact-card checkout-preview"><span class="edit-badge">头像旁的按钮</span>
      <p class="fine">绿色按钮付款后显示：${text('span', 'inline-edit', 'profile.paid_label', p.paid_label, {placeholder: '联系方式'})}（付款前的文字直接点上方绿色按钮修改）</p>
      <p class="fine">黑色按钮：文字直接点上方按钮修改，清空就不显示。下面换它的小图标和点开后的大图。</p>
      <div class="slot-row">
        <div class="slot-box"><span class="slot-cap">按钮小图标</span><div class="icon-slot" data-media-slot="profile.side_button.icon" data-media-kind="public">${side.icon ? `<img src="${esc(ctx.mediaUrl(side.icon))}" alt="">` : image}</div></div>
        <div class="slot-box"><span class="slot-cap">点开后的大图</span><div class="popup-slot" data-media-slot="profile.side_button.image" data-media-kind="public">${side.image ? `<img src="${esc(ctx.mediaUrl(side.image))}" alt="">` : '<span class="qr-ph">点击上传</span>'}</div></div>
      </div>
    </div></section>`;
  }

  // Editor-only preview of the 联系客服 pop-up. Its QR is public: people who cannot pay or open the page need it.
  function supportCard(v, ctx) {
    const s = v.support || {};
    return `<section class="section"><div class="contact-card checkout-preview"><span class="edit-badge">客服弹窗</span>
      ${text('h3', 'm-title', 'support.title', s.title, {placeholder: '弹窗标题'})}
      ${text('p', 'm-sub', 'support.text', s.text, {placeholder: '弹窗说明'})}
      <div class="wx-card"><div class="qr-slot" data-media-slot="support.qr" data-media-kind="public">${s.qr ? `<img src="${esc(ctx.mediaUrl(s.qr))}" alt="客服二维码">` : '<span class="qr-ph">点击上传客服二维码</span>'}</div></div>
    </div></section>`;
  }

  function contact(v, ctx) {
    const c = v.contact;
    if (!c) return '';
    return `<section class="section" id="contactCard"><div class="contact-card">
      ${ctx.editing ? '<span class="edit-badge">付款后可见</span>' : ''}
      <div class="done-ico">${check}</div>
      ${text('h3', 'done-t', 'contact.title', c.title, {placeholder: '标题'})}
      ${show(ctx, c.subtitle) ? text('p', 'done-s', 'contact.subtitle', c.subtitle, {placeholder: '一句说明'}) : ''}
      <div class="wx-card">
        <div class="qr-slot" data-media-slot="contact.qr" data-media-kind="private">${c.qr ? `<img src="${esc(ctx.mediaUrl(c.qr))}" alt="联系二维码">` : (ctx.editing ? '<span class="qr-ph">点击上传二维码</span>' : '')}</div>
        ${show(ctx, c.wechat_id) ? `<div class="wx-id">${text('span', '', 'contact.wechat_id', c.wechat_id, {placeholder: '微信号'})}${ctx.editing ? '' : '<button class="copy-btn" type="button" data-action="copy-contact">复制</button>'}</div>` : ''}
      </div>
      ${show(ctx, c.notes) ? text('p', 'done-note', 'contact.notes', c.notes, {rich: true, placeholder: '备注，例如加好友时的说明'}) : ''}
    </div></section>`;
  }

  // A post picture is "<item id>" (from the collection), {media: id} (uploaded in the editor)
  // or {item: id, preview: true} (a collection picture shown before payment in a locked post).
  // Videos are drawn by videoTile below.
  function tile(entry, ctx) {
    if (entry && typeof entry === 'object' && entry.media) return {url: ctx.mediaUrl(entry.media), title: ''};
    const id = entry && typeof entry === 'object' ? entry.item : entry;
    return {url: ctx.itemUrl(id), title: (ctx.item(id) || {}).title || ''};
  }
  // Says "this is a video" at a glance, on covers and on locked tiles alike.
  const videoTag = '<span class="video-tag"><svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="6" width="12" height="12" rx="2.5"/><path d="m15 11 6-3.5v9L15 13z"/></svg>视频</span>';
  const clock = seconds => `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;
  // An uploaded video: {video: id, seconds, playable} (the editor adds status). The page only ever
  // loads its poster; the video itself is fetched when the lightbox plays it (app.js).
  function videoTile(entry, ctx, v, postIndex, j) {
    const at = `data-post="${postIndex}" data-tile="${j}"`;
    if (entry.status && entry.status !== 'ready') return `<div class="ph video-wait" ${at}>${entry.status === 'failed' ? '转换失败' : '处理中…'}</div>`;
    const url = ctx.videoUrl(entry.video);
    const badge = ctx.editing && entry.preview ? '<span class="preview-badge">仅封面</span>' : '';
    const poster = `${url}/poster?v=${entry.cover ?? 'blur'}`;   // null: thumbnail off. Each picture has its own address, for caching
    const inside = `<img src="${esc(sized(poster, 'thumb'))}" alt="" loading="lazy" decoding="async"><span class="video-play">${play}</span>${videoTag}<span class="video-time">${clock(entry.seconds)}</span>${badge}`;
    if (entry.playable) return `<${btn(ctx)} class="ph has-img" type="button" data-action="lightbox" data-src="${esc(url)}" data-title="" data-video="1" data-poster="${esc(poster)}" ${at} aria-label="播放视频">${inside}</${btn(ctx)}>`;
    return sellsPosts(v, ctx) ? `<button class="ph has-img" type="button" ${at} aria-label="解锁后观看视频" ${buyPosts(v, ctx)}>${inside}</button>`
      : `<div class="ph has-img" ${at}>${inside}</div>`;
  }
  const columns = n => n === 1 ? 1 : (n === 2 || n === 4) ? 2 : 3;
  function grid(entries, ctx, postIndex, v) {
    return entries.length ? `<div class="grid grid-${columns(entries.length)}">${tiles(entries, ctx, postIndex, v)}</div>` : '';
  }
  function tiles(entries, ctx, postIndex, v) {
    return entries.map((entry, j) => {
      if (entry && entry.video) return videoTile(entry, ctx, v, postIndex, j);
      const {url, title} = tile(entry, ctx);
      // Buyers see every picture, so the tag means nothing to them.
      const badge = (ctx.editing || !ctx.unlocked) && entry && typeof entry === 'object' && entry.preview ? '<span class="preview-tag">预览</span>' : '';
      return url ? `<${btn(ctx)} class="ph has-img" type="button" data-action="lightbox" data-src="${esc(url)}" data-title="${esc(title)}" data-post="${postIndex}" data-tile="${j}" aria-label="查看图片${title ? '：' + esc(title) : ''}"><img src="${esc(sized(url, 'thumb'))}" alt="${esc(title)}" loading="lazy" decoding="async">${badge}</${btn(ctx)}>` : '';
    }).join('');
  }

  // The previews, then a lock tile for each hidden picture, in one grid. Lock tiles stop
  // at 9 tiles in all; the last one says how many more are hidden.
  function lockedGrid(previews, n, videos = [], ctx, postIndex, v) {
    const shown = Math.min(n, Math.max(9 - previews.length, 1));
    const locks = Array.from({length: shown}, (_, i) => {
      const more = i === shown - 1 && n > shown ? `<span class="ph-more">+${n - shown + 1}</span>` : lock;
      return `<div class="ph ph-${'abcdef'[i % 6]}" aria-hidden="true">${more}${videos.includes(i) ? videoTag : ''}</div>`;
    }).join('');
    return `<div class="grid grid-${columns(previews.length + shown)} grid-locked">${tiles(previews, ctx, postIndex, v)}${locks}</div>`;
  }

  function post(v, ctx, p, i) {
    const showPaid = !p.locked || ctx.unlocked || ctx.editing;
    const head = `<div class="post-head"><div class="post-ava">${avatar(v, ctx)}</div><div class="post-meta"><span class="post-name">${esc(v.profile.name)}</span><span class="post-when">${text('span', 'post-time', `posts.${i}.time`, p.time, {placeholder: '时间，如 今天 08:42'})}${p.edited_at && !blank(v.feed.edited_label) ? `<span class="post-edited">${esc(v.feed.edited_label)}</span>` : ''}</span></div>${p.locked ? `<span class="post-lock ${showPaid ? 'open' : ''}">${showPaid ? check : lock}${p.locked && ctx.editing ? '付费' : showPaid ? '已解锁' : '付费'}</span>` : ''}</div>`;
    const wait = ctx.editing && !isOut(p) ? `<p class="schedule-mark"><span class="edit-badge">${esc(v.schedule.badge)} ${beijing(p.publish_at)}</span></p>` : '', hidden = ctx.editing && p.hidden ? `<p class="schedule-mark"><span class="edit-badge">${esc(ctx.hiddenBadge)}</span></p>` : '';
    const body = show(ctx, p.text) ? text('p', 'post-text', `posts.${i}.text`, p.text, {rich: true, placeholder: '写点什么'}) : '';
    let paid = '';
    if (showPaid) {
      if (p.locked && (ctx.editing || !blank(p.hidden_text))) paid += `<div class="paid-text">${ctx.editing ? '<span class="edit-badge">付款后可见的文字</span>' : ''}${text('p', 'post-text', `posts.${i}.hidden_text`, p.hidden_text, {rich: true, placeholder: '付款后才显示的文字（可留空）'})}</div>`;
      paid += grid(p.items, ctx, i, v);
      if (p.locked && ctx.editing) paid += `<p class="lock-note-edit">锁上时按钮下的小字：${text('span', 'inline-edit', `posts.${i}.note`, p.note, {placeholder: '可留空'})}</p>`;
    } else {
      // Previews the admin marked are shown; the rest stay behind the lock.
      // With no picture hidden there is still text to sell: the button then sits below the previews.
      const previews = p.items || [];
      const [above, behind] = p.locked_count ? ['', lockedGrid(previews, p.locked_count, p.locked_videos, ctx, i, v)] : [grid(previews, ctx, i, v), ''];
      paid = above + `<div class="locked">${behind}<div class="locked-mask">${sellsPosts(v, ctx) ? `<button class="lock-btn" type="button" ${buyPosts(v, ctx)}>${lock}${esc(subscribing(v, ctx) ? v.subscribe.lock_button : v.feed.lock_button || '解锁查看')}</button>` : '<span class="lock-tip">暂未开放</span>'}${p.note ? `<span class="lock-tip">${esc(p.note)}</span>` : ''}</div></div>`;
    }
    return `<article class="post${p.locked ? ' is-locked' : ''}${hidden ? ' is-hidden' : ''}" data-post-index="${i}">${hidden}${wait}${head}${body}${paid}</article>`;
  }

  function render(v, ctx) {
    // Drawn with their place in v.posts, which is how fields and buttons address a post.
    const drawn = pinned => (v.posts || []).map((p, i) => Boolean(p.pinned) === pinned ? post(v, ctx, p, i) : '').join('');
    const pinned = drawn(true), latest = drawn(false);
    return `<div class="phone">
      ${cover(v, ctx)}
      ${hero(v, ctx)}
      ${peers(v, ctx)}
      ${(!ctx.unlocked && sells(v, ctx)) || ctx.editing ? offer(v, ctx) : ''}
      ${(ctx.unlocked || ctx.orderReference) && !ctx.editing ? purchased(ctx) : ''}
      ${ctx.editing ? buttonsCard(v, ctx) : ''}
      ${ctx.editing ? checkoutCard(v, ctx) : ''}
      ${ctx.editing ? checkoutContentCard(v, ctx) : ''}
      ${ctx.editing ? subscribeWords(v) : ''}
      ${ctx.editing ? scheduleWords(v) : ''}
      ${ctx.wechat || ctx.editing ? contact(v, ctx) : ''}
      ${pinned ? `<section class="section">
        <div class="section-head"><h2>置顶</h2></div>
        <div class="timeline" data-pinned>${pinned}</div>
      </section>` : ''}
      ${latest || !pinned || ctx.editing ? `<section class="section">
        <div class="section-head">${text('h2', '', 'feed.title', v.feed.title, {placeholder: '动态标题'})}${text('span', '', 'feed.note', v.feed.note, {placeholder: '备注'})}</div>
        ${ctx.editing ? `<p class="fine">发布后改过正文或图片的动态显示：${text('span', 'inline-edit', 'feed.edited_label', v.feed.edited_label, {placeholder: '留空=不显示'})}</p>${queue(v)}` : ''}
        <div class="timeline" data-posts>${latest || '<p class="empty-feed">还没有动态。</p>'}</div>
      </section>` : ''}
      ${ctx.editing ? supportCard(v, ctx) : ''}
      <footer class="foot">
        <div class="foot-actions"><${btn(ctx)} class="kf-btn" type="button" data-action="support">${chat}${text('span', '', 'support.label', (v.support || {}).label || '联系客服', {placeholder: '联系客服'})}</${btn(ctx)}></div>
        ${text('b', '', 'footer.title', v.footer.title, {placeholder: '页脚标题'})}
        ${text('span', 'foot-text', 'footer.text', v.footer.text, {rich: true, placeholder: '页脚文字'})}
      </footer>
    </div>`;
  }

  return {render, yuan, esc, sized, badgeIcons, beijing, isOut};
})();
