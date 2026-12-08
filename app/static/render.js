/* Shared page renderer: the public page and the admin editor draw the same markup.
 * render(view, ctx) returns HTML for the profile page; dock(view, ctx) the bottom bar.
 * Rich fields arrive server-sanitised (<b>, <em>, <br> only); everything else is escaped.
 * data-field / data-kind / data-media-slot attributes are hooks for the inline editor. */
window.PDPage = (() => {
  'use strict';
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const lock = '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="4" y="10" width="16" height="10" rx="2.6"/><path d="M8 10V7a4 4 0 0 1 8 0v3"/></svg>';
  const check = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 6 9 17l-5-5"/></svg>';
  const chat = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20.5 11.5a7.5 7.5 0 0 1-10.9 6.7L4.5 19.5l1.3-4A7.5 7.5 0 1 1 20.5 11.5z"/></svg>';
  const image = '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="3" width="18" height="18" rx="3"/><circle cx="8.5" cy="8.5" r="1.5"/><path d="m21 15-5-5L5 21"/></svg>';

  function yuan(cents) {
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

  function avatar(view, ctx, cls) {
    const id = view.profile.avatar;
    const initial = esc((view.profile.name || '·').trim().slice(0, 1));
    return id ? `<img src="${esc(ctx.mediaUrl(id))}" alt="" class="${cls || ''}">` : `<span class="avatar-initial">${initial}</span>`;
  }

  function cover(v, ctx) {
    const c = v.cover;
    return `<div class="cover" data-media-slot="cover.image" data-media-kind="public">
      ${c.image ? `<img class="cover-img" src="${esc(ctx.mediaUrl(c.image))}" alt="">` : '<div class="cover-img cover-blank"></div>'}
      <div class="cover-inner">
        <div class="cover-top">${text('span', 'cover-kicker', 'cover.kicker', c.kicker, {placeholder: '封面小字'})}
          ${show(ctx, c.status) ? `<span class="cover-live"><i class="dot"></i>${text('span', '', 'cover.status', c.status, {placeholder: '状态'})}</span>` : ''}</div>
        <div class="cover-title">${text('span', 'cover-title-text', 'cover.title', c.title, {rich: true, placeholder: '封面标题'})}
          ${show(ctx, c.subtitle) ? text('small', '', 'cover.subtitle', c.subtitle, {placeholder: '封面副标题'}) : ''}</div>
      </div></div>`;
  }

  function hero(v, ctx) {
    const p = v.profile;
    const side = p.side_button || {};
    const unlockBtn = ctx.unlocked
      ? `<button class="btn btn-green" type="button" data-action="contact">${check}联系方式</button>`
      : `<${btn(ctx)} class="btn btn-green" type="button" data-action="purchase">${lock}${text('span', '', 'profile.unlock_label', p.unlock_label, {placeholder: '按钮文字'})}</${btn(ctx)}>`;
    const sideBtn = show(ctx, side.label)
      ? `<${btn(ctx)} class="btn btn-dark" type="button" data-action="side-image" data-media-slot="profile.side_button.image" data-media-kind="public">${image}${text('span', '', 'profile.side_button.label', side.label, {placeholder: '按钮文字'})}</${btn(ctx)}>` : '';
    return `<header class="hero">
      <div class="hero-top">
        <div class="avatar" data-media-slot="profile.avatar" data-media-kind="public">${avatar(v, ctx)}</div>
        <div class="hero-cta">${unlockBtn}${sideBtn}</div>
      </div>
      <div class="name-row">${text('h1', '', 'profile.name', p.name, {placeholder: '名字'})}</div>
      ${show(ctx, p.handle) ? text('p', 'handle', 'profile.handle', p.handle, {placeholder: '名字下方小字'}) : ''}
      ${show(ctx, p.bio) ? text('p', 'bio', 'profile.bio', p.bio, {rich: true, placeholder: '写一段简介'}) : ''}
      <ul class="tags" data-tags>${(p.tags || []).map((t, i) => `<li data-field="profile.tags.${i}" data-kind="plain">${esc(t)}</li>`).join('')}</ul>
    </header>`;
  }

  function offer(v, ctx) {
    const o = v.offer;
    const count = v.payer_count;
    const label = o.count_label || '人已解锁';
    const countText = o.count_text ? o.count_text : count == null ? (ctx.editing ? '已隐藏解锁人数' : '')
      : count > 0 ? `${count.toLocaleString('en-US')} ${label}` : (ctx.editing ? `真实人数 · 目前 0 ${label}` : '');
    return `<section class="section"><div class="pay-card"><div class="pay-inner">
      <div class="pay-top"><span class="pay-eyebrow">${lock}${text('span', '', 'offer.eyebrow', o.eyebrow, {placeholder: '小标签'})}</span>
        <span class="pay-count">${ctx.editing ? text('span', '', 'offer.count_text', o.count_text, {placeholder: `留空=真实人数（${count ?? 0} ${label}）· {n}=真实人数`}) : esc(countText)}</span></div>
      ${text('h2', 'pay-title', 'offer.title', o.title, {rich: true, placeholder: '标题'})}
      ${show(ctx, o.desc) ? text('p', 'pay-desc', 'offer.desc', o.desc, {placeholder: '说明'}) : ''}
      ${show(ctx, o.line) ? text('p', 'pay-line', 'offer.line', o.line, {placeholder: '补充一行'}) : ''}
      <div class="pay-main"><div class="pay-price"><i>¥</i><span data-field="price" data-kind="price">${esc(yuan(v.price_cents))}</span>${text('span', 'pay-note', 'offer.price_note', o.price_note, {placeholder: '价格备注'})}</div>
        ${show(ctx, o.tag) ? text('span', 'pay-tag', 'offer.tag', o.tag, {placeholder: '角标'}) : ''}</div>
      <${btn(ctx)} class="btn btn-primary pay-btn" type="button" data-action="purchase">${text('span', '', 'offer.button', o.button, {placeholder: '按钮文字'})}</${btn(ctx)}>
    </div></div></section>`;
  }

  // Editor-only preview of the payment pop-up and of labels that live outside the page body.
  function checkoutCard(v, ctx) {
    const c = v.checkout || {};
    return `<section class="section"><div class="contact-card checkout-preview"><span class="edit-badge">付款弹窗</span>
      ${text('h3', 'm-title', 'checkout.title', c.title, {placeholder: '弹窗标题'})}
      ${text('p', 'm-sub', 'checkout.subtitle', c.subtitle, {placeholder: '弹窗说明'})}
      <div class="m-price"><span class="mp-num"><i>¥</i>${esc(yuan(v.price_cents))}</span><span class="mp-txt">${esc(v.offer.price_note)}<br>${text('b', '', 'checkout.note', c.note, {placeholder: '提示'})}</span></div>
      <p class="fine">底栏按钮：${text('span', 'inline-edit', 'offer.dock_button', v.offer.dock_button, {placeholder: '底栏按钮'})} · 上锁动态按钮：${text('span', 'inline-edit', 'feed.lock_button', v.feed.lock_button, {placeholder: '上锁动态按钮'})}</p>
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

  function grid(ids, ctx) {
    if (!ids.length) return '';
    const cols = ids.length === 1 ? 1 : (ids.length === 2 || ids.length === 4) ? 2 : 3;
    return `<div class="grid grid-${cols}">${ids.map(id => {
      const url = ctx.itemUrl(id);
      const meta = ctx.item(id) || {};
      return url ? `<button class="ph has-img" type="button" data-action="lightbox" data-item="${esc(id)}" aria-label="查看：${esc(meta.title)}"><img src="${esc(url)}" alt="${esc(meta.title)}" loading="lazy"></button>` : '';
    }).join('')}</div>`;
  }

  function lockedTiles(n) {
    const tiles = Array.from({length: Math.min(n, 9)}, (_, i) => `<div class="ph ph-${'abcdef'[i % 6]}" aria-hidden="true">${lock}</div>`).join('');
    const cols = n === 1 ? 1 : (n === 2 || n === 4) ? 2 : 3;
    return n ? `<div class="grid grid-${cols} grid-locked">${tiles}</div>` : '';
  }

  function post(v, ctx, p, i) {
    const showPaid = !p.locked || ctx.unlocked || ctx.editing;
    const head = `<div class="post-head"><div class="post-ava">${avatar(v, ctx)}</div><div class="post-meta"><span class="post-name">${esc(v.profile.name)}</span>${text('span', 'post-time', `posts.${i}.time`, p.time, {placeholder: '时间，如 今天 08:42'})}</div>${p.locked ? `<span class="post-lock ${showPaid ? 'open' : ''}">${showPaid ? check : lock}${p.locked && ctx.editing ? '付费' : showPaid ? '已解锁' : '付费'}</span>` : ''}</div>`;
    const body = show(ctx, p.text) ? text('p', 'post-text', `posts.${i}.text`, p.text, {rich: true, placeholder: '写点什么'}) : '';
    let paid = '';
    if (showPaid) {
      if (p.locked && (ctx.editing || !blank(p.hidden_text))) paid += `<div class="paid-text">${ctx.editing ? '<span class="edit-badge">付款后可见的文字</span>' : ''}${text('p', 'post-text', `posts.${i}.hidden_text`, p.hidden_text, {rich: true, placeholder: '付款后才显示的文字（可留空）'})}</div>`;
      paid += grid(p.items, ctx);
      if (p.locked && ctx.editing) paid += `<p class="lock-note-edit">锁上时按钮下的小字：${text('span', 'inline-edit', `posts.${i}.note`, p.note, {placeholder: '可留空'})}</p>`;
    } else {
      paid = `<div class="locked">${lockedTiles(p.locked_count || 0)}<div class="locked-mask"><button class="lock-btn" type="button" data-action="purchase">${lock}${esc(v.feed.lock_button || '解锁查看')}</button>${p.note ? `<span class="lock-tip">${esc(p.note)}</span>` : ''}</div></div>`;
    }
    return `<article class="post${p.locked ? ' is-locked' : ''}" data-post-index="${i}">${head}${body}${paid}</article>`;
  }

  function render(v, ctx) {
    const posts = v.posts || [];
    return `<div class="phone">
      ${cover(v, ctx)}
      ${hero(v, ctx)}
      ${!ctx.unlocked || ctx.editing ? offer(v, ctx) : ''}
      ${ctx.editing ? checkoutCard(v, ctx) : ''}
      ${ctx.unlocked || ctx.editing ? contact(v, ctx) : ''}
      <section class="section">
        <div class="section-head">${text('h2', '', 'feed.title', v.feed.title, {placeholder: '动态标题'})}${text('span', '', 'feed.note', v.feed.note, {placeholder: '备注'})}</div>
        <div class="timeline" data-posts>${posts.length ? posts.map((p, i) => post(v, ctx, p, i)).join('') : '<p class="empty-feed">还没有动态。</p>'}</div>
      </section>
      <footer class="foot">
        <div class="foot-actions"><button class="kf-btn" type="button" data-action="support">${chat}联系客服</button>${ctx.editing ? '' : '<button class="kf-btn" type="button" data-action="restore">找回已购</button>'}</div>
        ${text('b', '', 'footer.title', v.footer.title, {placeholder: '页脚标题'})}
        ${text('span', 'foot-text', 'footer.text', v.footer.text, {rich: true, placeholder: '页脚文字'})}
      </footer>
    </div>`;
  }

  function dock(v, ctx) {
    if (ctx.unlocked) {
      return `<div class="dock-info"><div class="dock-price">已解锁<em>可反复查看和下载</em></div><div class="dock-sub">订单号 ${esc(ctx.orderReference || '')}</div></div>
        ${ctx.downloadUrl ? `<a class="btn btn-ghost" href="${esc(ctx.downloadUrl)}" download>整套 ZIP</a>` : ''}
        <button class="btn btn-primary" type="button" data-action="contact">联系方式</button>`;
    }
    const count = v.offer.count_text ? `${v.offer.count_text} · ` : v.payer_count > 0 ? `${v.payer_count.toLocaleString('en-US')} ${v.offer.count_label || '人已解锁'} · ` : '';
    return `<div class="dock-info"><div class="dock-price"><i>¥</i><span>${esc(yuan(v.price_cents))}</span><em>${esc(v.offer.price_note)}</em></div>
      <div class="dock-sub">${esc(count)}${ctx.pending ? '有一笔订单等待确认' : esc(v.feed.note || '付款后立即解锁')}</div></div>
      <button class="btn btn-primary" type="button" data-action="${ctx.pending ? 'pending' : 'purchase'}">${ctx.pending ? '查询付款' : esc(v.offer.dock_button || '解锁')}</button>`;
  }

  return {render, dock, yuan, esc};
})();
