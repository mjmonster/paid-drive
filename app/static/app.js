/* Public page: loads the collection's profile page, drives Alipay checkout,
 * polling, recovery and support. Drawing is delegated to render.js (PDPage). */
(() => {
  'use strict';

  const $ = (selector, scope = document) => scope.querySelector(selector);
  const {esc} = window.PDPage;
  const icons = {
    arrow: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="M4 12h15m-6-6 6 6-6 6"/></svg>',
    check: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 6 9 17l-5-5"/></svg>',
    download: '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5"/></svg>',
    copy: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><rect x="8" y="8" width="12" height="13" rx="2"/><path d="M15 8V3H3v13h5"/></svg>',
    left: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="m14 5-7 7 7 7"/></svg>',
    right: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="m10 5 7 7-7 7"/></svg>',
    alipay: '<svg viewBox="0 0 24 24" fill="none" stroke="#1677ff" stroke-width="1.9" stroke-linecap="round" aria-hidden="true"><rect x="3" y="3" width="18" height="18" rx="4"/><path d="M7 14c3.5 1.6 7.5 1.2 10-1.2"/></svg>',
  };
  const state = {
    slug: getSlug(), data: null, latestOrder: null, modal: null, lightbox: [], lightboxIndex: 0,
    recoveryToken: '', recoveryPurpose: '', busy: false,
    toastTimer: null, pollTimer: null, pollCount: 0, previousFocus: null, returnRecovery: false,
    player: false, videoLink: '',
  };
  const arrival = cameFrom();   // read now: the page tidies its address before it reports the visit
  const modal = $('#modal');
  const modalContent = $('#modalContent');

  // What brought the visitor here: the link's ?src= tag and the site (host only) that linked to us.
  function cameFrom() {
    let referrer = null;
    try { referrer = new URL(document.referrer).hostname; } catch { /* opened directly, or the app does not say */ }
    if (location.pathname === '/payment/return' || (referrer && document.referrer.split('/')[2] === location.host)) referrer = null;
    return {src: new URLSearchParams(location.search).get('src')?.slice(0, 100) ?? null, referrer};
  }
  function getSlug() {
    const match = location.pathname.match(/^\/c\/([^/]+)/);
    if (!match) return null;
    try { return decodeURIComponent(match[1]); } catch { return null; }
  }
  function safeLocalUrl(value) {
    if (!value) return '';
    try {
      const url = new URL(value, location.origin);
      return url.origin === location.origin && /^https?:$/.test(url.protocol) ? url.pathname + url.search : '';
    } catch { return ''; }
  }
  function downloadUrl(value) {
    const local = safeLocalUrl(value);
    if (!local) return '';
    const url = new URL(local, location.origin);
    url.searchParams.set('download', '1');
    return url.pathname + url.search;
  }
  const unlocked = () => Boolean(state.data?.access.unlocked);
  // Price levels: 'content' (paid posts) or 'wechat' (posts + contact card).
  const wechat = () => state.data?.access.level === 'wechat';
  const owns = tier => tier === 'content' ? unlocked() : wechat();
  const tierPrice = tier => tier === 'content' ? state.data.page.content_price_cents : state.data.page.price_cents;
  const bought = () => unlocked() || wechat();   // WeChat may have been bought by itself
  function receiptReference() { return state.data?.access?.order_reference || state.latestOrder?.reference || ''; }
  function pendingOrder() { return state.latestOrder?.status === 'pending' ? state.latestOrder : null; }
  function itemsById() { return new Map((state.data?.collection.items || []).map(item => [item.id, item])); }

  async function request(path, options = {}) {
    const method = options.method || 'GET';
    const headers = {Accept: 'application/json'};
    if (method !== 'GET') {
      headers['Content-Type'] = 'application/json';
      headers['X-CSRF-Token'] = state.data?.csrf_token || '';
    }
    let response;
    try {
      response = await fetch(path, {method, headers, credentials: 'same-origin', cache: 'no-store', keepalive: Boolean(options.keepalive),
        ...(method !== 'GET' ? {body: JSON.stringify(options.body || {})} : {})});
    } catch { throw new Error('网络连接暂时不可用，请检查网络后重试。'); }
    let result;
    try { result = await response.json(); } catch { result = {}; }
    if (!response.ok) {
      let message = typeof result.detail === 'string' ? result.detail : '暂时无法完成操作，请稍后重试。';
      if (response.status === 429) message = '操作有点频繁，请稍等片刻再试。';
      if (response.status === 422) message = '请检查填写的信息后重试。';
      const error = new Error(message);
      error.status = response.status;
      throw error;
    }
    return result;
  }

  async function loadCollection({quiet = false} = {}) {
    if (!quiet) $('#loadingState').hidden = false;
    const query = new URLSearchParams();
    const isPaymentReturn = location.pathname === '/payment/return';
    const returnReference = isPaymentReturn ? (new URLSearchParams(location.search).get('out_trade_no') || '').trim() : '';
    const incompleteReturn = isPaymentReturn && !returnReference;
    // An incomplete return can only load public settings for recovery.
    if (incompleteReturn) state.returnRecovery = true;
    if (!incompleteReturn && state.slug && !state.returnRecovery) query.set('slug', state.slug);
    else if (isPaymentReturn && returnReference) query.set('order_reference', returnReference); // a selector, never proof of payment
    const selectingOrder = query.has('order_reference');
    let data;
    try {
      data = await request('/api/bootstrap' + (query.toString() ? '?' + query : ''));
      if (selectingOrder) state.returnRecovery = false;
    } catch (error) {
      if (!selectingOrder || error.status !== 404) throw error;
      data = await request('/api/bootstrap');
      state.returnRecovery = true;
    }
    state.data = data;
    state.slug = state.returnRecovery ? null : data.collection.slug;
    state.latestOrder = state.returnRecovery ? null : data.latest_order || null;
    document.title = state.returnRecovery ? '恢复购买访问' : (data.page.profile.name || data.collection.title);
    render();
    $('#loadingState').hidden = true;
    $('#app').setAttribute('aria-busy', 'false');
    return data;
  }

  function context() {
    const items = itemsById();
    return {
      editing: false,
      unlocked: unlocked(),
      wechat: wechat(),
      pending: Boolean(pendingOrder()),
      orderReference: state.data.access.order_reference,
      downloadUrl: safeLocalUrl(state.data.collection.download_url),
      mediaUrl: id => '/page-media/' + encodeURIComponent(id),
      videoUrl: id => '/video/' + encodeURIComponent(id),
      item: id => items.get(id),
      itemUrl: id => { const item = items.get(id); return item?.unlocked ? safeLocalUrl(item.url) : ''; },
    };
  }

  function render() {
    const banner = $('#environmentBanner');
    banner.hidden = state.data.site.mode !== 'demo';
    banner.innerHTML = '<span class="environment-dot"></span><strong>演示模式</strong> · 不会真实扣款';
    if (state.returnRecovery) { renderReturnRecovery(); return; }
    if (state.data.variant === 'b' && state.data.bpage) { renderB(); return; }
    const ctx = context();
    $('#app').innerHTML = window.PDPage.render(state.data.page, ctx);
    drawChatEntrance();
    drawAccountEntrance();
    updateScrollCue();
  }

  // ---- the account (a page of its own, account.js). Its words come from the portal's 「用户」 tab ----
  const accountUrl = () => '/account' + (state.slug ? '?next=' + encodeURIComponent('/c/' + state.slug) : '');
  function drawAccountEntrance() {
    const account = state.data.account || {};
    if (!account.open && !account.name) return;
    $('#app .cover-top')?.insertAdjacentHTML('beforeend', accountButton('acct-top'));
    $('#app .foot-actions')?.insertAdjacentHTML('beforeend', `<a class="kf-btn" href="${esc(accountUrl())}">${esc(account.name ? account.mine : account.entry)}</a>`);
    if (unlocked() && !account.name) $('#app .owned-card')?.insertAdjacentHTML('beforeend', `<a class="btn btn-ghost btn-block" href="${esc(accountUrl())}">${esc(account.save_prompt)}</a>`);
  }
  /** Top right on both pages: the way to the login, or to the panel of who is logged in. */
  function accountButton(cls) {
    const {name, top_entry, top_mine} = state.data.account;
    return name ? `<button class="${cls}" type="button" data-action="account">${esc(top_mine)}</button>` : `<a class="${cls}" href="${esc(accountUrl())}">${esc(top_entry)}</a>`;
  }
  /** Asked for when opened, so that an email never comes with the page itself. */
  async function openAccount() { showAccount(await request('/api/account')); }
  function showAccount({me, words}) {
    if (!me) { goLogIn(); return; }   // the login ended meanwhile
    const w = name => esc(words[name]);
    openModal('account', shell({title: words.mine, body: `<ul class="acct-list"><li><b>用户名</b><span>${esc(me.username)}</span></li>${me.email ? `<li><b>邮箱</b><span>${esc(me.email)}</span></li>` : ''}</ul>
      ${me.email ? '' : `<form class="acct-more" data-form="account-email"><h4>${w('email_title')}</h4><p>${w('email_text')}</p>
        <label class="acct-field">邮箱<input class="text-input" name="email" type="email" autocomplete="email" maxlength="254" required></label><button class="btn btn-ghost btn-block" type="submit">${w('email_button')}</button></form>`}
      <div class="acct-more"><h4>${w('subscriptions_title')}</h4>${me.subscriptions.length ? `<ul class="acct-list">${PLANS.terms(me.subscriptions)}</ul>` : `<p>${w('panel_none')}</p>`}</div>
      <div class="stack"><a class="btn btn-primary btn-block" href="${esc(accountUrl())}">${w('panel_all')}</a></div>`}));
  }
  async function saveEmail(form) {
    try { showAccount(await request('/api/account/email', {method: 'PUT', body: {email: form.elements.email.value.trim()}})); showToast('邮箱已保存。'); }
    catch (error) { if (error.status === 401) goLogIn(); else formMessage(error.message, true); }
  }
  // Buying needs a login once accounts are open. What they wanted is kept for the way back.
  const mustLogIn = () => Boolean(state.data.account?.required);
  function goLogIn(tier) {
    try { if (tier) sessionStorage.setItem('pd-buy', JSON.stringify({slug: state.slug, tier})); } catch { /* they tap again */ }
    location.assign(accountUrl());
  }
  function resumeBuying() {
    let wanted = null;
    try { wanted = JSON.parse(sessionStorage.getItem('pd-buy')); sessionStorage.removeItem('pd-buy'); } catch { /* nothing to resume */ }
    if (wanted?.slug === state.slug && wanted.tier === 'plans') { if (!mustLogIn() && !unlocked()) showPlans(); return; }
    if (wanted?.slug === state.slug && !mustLogIn() && !owns(wanted.tier) && state.data.page.for_sale) showCheckout(wanted.tier);
  }

  // The way into her AI chat, a page of its own: a button beside her avatar and, if the admin placed it, the small box.
  function drawChatEntrance() {
    const chat = state.data.companion, page = $('#app .phone') || $('#app');
    if (!chat || !state.slug) return;
    const L = window.PDLook, href = `/c/${encodeURIComponent(state.slug)}/chat`, link = `<a class="btn btn-dark" href="${href}">${L.icon('chat', 15)}<span>AI 聊天</span></a>`;
    const side = $('#app [data-action="side-image"]');
    if (side) side.outerHTML = link; else $('#app .hero-cta')?.insertAdjacentHTML('beforeend', link);
    if (chat.box.on && !state.boxClosed) {
      const box = unlocked() ? {...chat.box, text: chat.box.paid_text} : chat.box;
      const markup = `<div class="ac-box" id="chatBox"><a class="ac-box-open" href="${href}" aria-label="打开 AI 分身聊天">${L.box(box, {...chat, media: id => `/api/companion/media/${encodeURIComponent(id)}?size=display`})}</a>
        <button class="ac-box-close" type="button" data-action="close-chat-box" aria-label="收起"><span>${L.icon('close', 12)}</span></button></div>`;
      page.insertAdjacentHTML('beforeend', chat.box.follow ? `<div class="ap-follow">${markup}</div>` : markup);
      L.place($('#chatBox'), chat.box, chat.gradients);
    }
    if (!state.chatSeen) { state.chatSeen = true; request('/api/companion/seen', {method: 'POST', body: {slug: state.slug}}).catch(() => {}); }
  }

  // Bottom-right "下滑" pill: only on the first screen of the profile page, and gone
  // once the visitor scrolls down (it returns if they scroll back to the very top).
  let cueTick = false;
  function updateScrollCue() {
    cueTick = false;
    const cue = $('#scrollCue');
    if (!cue) return;
    const onProfile = Boolean(state.data) && !state.returnRecovery
      && !(state.data.variant === 'b' && state.data.bpage)
      && (state.data.page?.posts || []).length > 0;
    cue.hidden = !onProfile;
    cue.classList.toggle('is-on', onProfile && window.scrollY < 40 && !['.pay-btn', '.owned-card .btn'].some(b => covers(cue, $('#app ' + b))));
  }
  // On some screen heights the cue would sit on the pay (or ZIP) button and take its taps. The margin
  // also covers the cue's 8px entrance slide, so it is judged the same shown or hidden.
  function covers(cue, button) {
    if (!button) return false;
    const a = cue.getBoundingClientRect(), b = button.getBoundingClientRect();
    return a.left < b.right && a.right > b.left && a.top - 12 < b.bottom && a.bottom + 12 > b.top;
  }
  function scheduleScrollCue() {
    if (cueTick) return;
    cueTick = true;
    requestAnimationFrame(updateScrollCue);
  }

  // A/B test page B: same URL, same support panel and payment flow, plain price buttons.
  function renderB() {
    $('#app').innerHTML = window.PDBPage.render(state.data.bpage);
    window.PDBPage.layout($('#app'), state.data.bpage, id => '/page-media/' + encodeURIComponent(id));
    if (state.data.account?.open) $('#app .b-support')?.insertAdjacentHTML('beforeend', ` · <a href="${esc(accountUrl())}">${esc(state.data.account.name ? state.data.account.mine : state.data.account.entry)}</a>`);
    if (state.data.account?.open || state.data.account?.name) $('#app .bpage')?.insertAdjacentHTML('afterbegin', `<p class="b-account">${accountButton('')}</p>`);
    updateScrollCue();
  }

  function renderReturnRecovery() {
    updateScrollCue();
    $('#app').innerHTML = `<div class="phone"><section class="return-recovery">
      <p class="eyebrow">找回购买记录</p><h1>付款后，回到了另一个浏览器？</h1>
      <p>当前浏览器暂未识别到这笔购买。请先回到发起付款时的浏览器，打开原页面查询付款结果。</p>
      <p>已经换了设备？请联系客服，提供订单和付款信息。</p>
      <div class="stack"><button class="btn btn-primary btn-block" type="button" data-action="support">${esc(supportLabel())}</button>
      <button class="text-button" type="button" data-action="retry">重新检查当前浏览器</button></div>
      <p class="fine">返回链接本身不能证明购买成功。确认付款结果前，请勿重复支付。</p></section></div>`;
  }

  // ---- modal plumbing ------------------------------------------------------
  function shell({title, lead = '', body = ''}) {
    return `<div class="modal-panel"><button class="modal-x" type="button" data-action="close" aria-label="关闭">✕</button>
      <h3 class="m-title" id="modalTitle" tabindex="-1">${esc(title)}</h3>${lead ? `<p class="m-sub">${esc(lead)}</p>` : ''}${body}</div>`;
  }
  function openModal(name, html, {wide = false} = {}) {
    if (!modal.open) state.previousFocus = document.activeElement;
    releaseVideo();
    state.modal = name;
    modal.classList.toggle('lightbox', wide);
    modalContent.innerHTML = html;
    if (!modal.open) modal.showModal();
    document.body.style.overflow = 'hidden';
    requestAnimationFrame(() => (modal.querySelector('#modalTitle') || modal.querySelector('button'))?.focus({preventScroll: true}));
  }
  // A hidden <video> keeps downloading; taking its address away is what stops it.
  function releaseVideo() {
    if (!state.player) return;
    state.player = false;
    const video = $('video', modal);
    if (!video) return;
    video.pause(); video.removeAttribute('src'); video.load();
  }
  function closeModal() { if (!state.busy) modal.close(); }
  modal.addEventListener('close', () => {
    releaseVideo();
    state.modal = null;
    document.body.style.overflow = '';
    if (state.previousFocus?.isConnected) state.previousFocus.focus({preventScroll: true});
  });
  modal.addEventListener('cancel', event => { if (state.busy) event.preventDefault(); });
  // The dialog covers the whole screen and its panels sit inside it, so a click that lands on
  // the dialog itself (not on a panel) is a click on the grey area around the panel.
  modal.addEventListener('click', event => {
    if (event.target === modal || event.target.classList.contains('photo-panel')) closeModal();
  });
  function showToast(message, error = false) {
    clearTimeout(state.toastTimer);
    const toast = $('#toast');
    toast.textContent = message;
    toast.classList.toggle('error', error);
    toast.hidden = false;
    state.toastTimer = setTimeout(() => { toast.hidden = true; }, error ? 6500 : 3000);
  }
  function formMessage(message, error = false) {
    let box = $('.form-message', modal);
    if (!box) {
      box = document.createElement('div');
      ($('form', modal) || $('.modal-panel', modal)).appendChild(box);
    }
    box.setAttribute('role', error ? 'alert' : 'status');
    box.className = 'form-message' + (error ? ' form-error' : '');
    box.textContent = message;
  }
  function setBusy(busy, button, label) {
    state.busy = busy;
    if (!button) return;
    if (busy) { button.dataset.original = button.innerHTML; button.textContent = label || '请稍候…'; }
    else if (button.dataset.original) button.innerHTML = button.dataset.original;
    button.disabled = busy;
  }
  const supportLabel = () => state.data?.page?.support?.label || '联系客服';
  const receipt = (label, reference) => `<div class="receipt-row"><div><span class="receipt-label">${esc(label)}</span><span class="order-reference">${esc(reference)}</span></div><button type="button" class="copy-btn" data-action="copy-order" aria-label="复制订单号">${icons.copy}</button></div>`;

  // ---- purchase flow -------------------------------------------------------
  // Two pop-ups: 'content' (paid posts only) and 'wechat' (posts + WeChat, the page price).
  function showCheckout(tier = 'wechat') {
    if (owns(tier)) { scrollToContact(); return; }
    if (pendingOrder()) { showPending(); return; }
    const {page} = state.data;
    const co = (tier === 'content' ? page.checkout_content : page.checkout) || {};
    const amount = '¥' + window.PDPage.yuan(tierPrice(tier));
    openModal('checkout', shell({title: co.title || '解锁', lead: co.subtitle, body: `
      <div class="m-price"><span class="mp-num"><i>¥</i>${esc(window.PDPage.yuan(tierPrice(tier)))}</span><span class="mp-txt">${esc(page.offer.price_note)}<br><b>${esc(co.note || '付款后立即解锁')}</b></span></div>
      <p class="m-label">支付方式</p>
      <div class="pay-method">${icons.alipay}支付宝</div>
      <form data-form="checkout" data-tier="${tier}">
        <label class="buyer-email">邮箱（选填）<input class="text-input" name="email" type="email" inputmode="email" autocomplete="email" maxlength="254" placeholder="方便客服找到这笔订单"></label>
        <button class="btn btn-primary btn-block" type="submit">去支付宝付款 ${esc(amount)}</button>
        <p class="fine center">将在新页面打开支付宝，付款完成后本页自动解锁。</p>
      </form>`}));
  }

  // ---- subscriptions (subscribe.js) ------------------------------------------
  const PLANS = window.PDSubscribe, ask = (path, body) => request(path, {method: 'POST', body});
  function showPlans() {
    const t = state.data.page.subscribe;
    openModal('plans', shell({title: t.sheet_title, lead: t.sheet_text, body: PLANS.list(t, 'data-action')}));
  }
  /** The prices are shown to everyone; paying needs an account. */
  async function choosePlan(button) {
    if (mustLogIn()) { goLogIn('plans'); return; }
    const tab = state.data.site.mode === 'demo' ? null : window.open('', '_blank');   // claim the tab inside the click
    setBusy(true, button, '正在创建订单…');
    try {
      const order = await PLANS.buy(button.dataset.id, state.slug, ask, tab);
      setBusy(false, button);
      if (order.status === 'paid') { await subscribed(order); return; }
      state.subscription = order;
      showSubscriptionPending();
      awaitSubscription(order);
    } catch (error) { setBusy(false, button); if (error.status === 401) goLogIn('plans'); else formMessage(error.message, true); }
  }
  async function awaitSubscription(order) {
    const paid = await PLANS.wait(order.id, ask, () => state.subscription?.id === order.id);
    if (paid) await subscribed(paid);
  }
  function showSubscriptionPending() {
    openModal('pending', shell({title: '正在等待付款确认', lead: '在新打开的页面完成付款后，本页会自动更新，无需重复支付。', body: `
      ${receipt('订单号', state.subscription.reference)}
      <div class="stack"><button class="btn btn-primary btn-block" data-action="check-subscription" type="button">我已完成付款，刷新状态</button>
      <button class="btn btn-ghost btn-block" data-action="reopen-subscription" type="button">重新打开付款页面</button>
      <button class="text-button" data-action="support" type="button">${esc(supportLabel())}</button></div>`}));
  }
  /** Said once, by whichever of the button, the waiting and the return to this page hears of it first. */
  async function subscribed(order) {
    PLANS.unpark();
    if (state.thanked === order.id) return;
    Object.assign(state, {thanked: order.id, subscription: null});
    await loadCollection({quiet: true});
    openModal('success', shell({title: state.data.page.subscribe.done, lead: `${order.name}，到 ${PLANS.day(order.expires_at)}`, body: `${wechat() ? contactBlock() : ''}${receipt('订单号', order.reference)}
      <p class="fine">${esc(state.data.account.kept)}</p><div class="stack"><button class="btn btn-primary btn-block" type="button" data-action="close">开始看</button></div>`}));
  }
  async function checkSubscription(id = state.subscription?.id, quiet = false) {
    if (!id) return;
    const order = await PLANS.check(id, ask);
    if (order.status === 'paid') await subscribed(order);
    else if (!quiet) showToast('付款尚未确认，请稍后再次查询。');
  }

  function showPending() {
    const order = pendingOrder();
    if (!order) { showCheckout(); return; }
    openModal('pending', shell({title: '正在等待付款确认', lead: '在新打开的页面完成付款后，本页会自动解锁，无需重复支付。', body: `
      ${receipt('订单号', order.reference)}
      <div class="form-message" role="status">正在等待付款结果…</div>
      <div class="stack"><button class="btn btn-primary btn-block" data-action="check-payment" type="button">我已完成付款，刷新状态</button>
      ${order.pay_url ? '<button class="btn btn-ghost btn-block" data-action="continue-payment" type="button">重新打开付款页面</button>' : ''}
      <button class="text-button" data-action="support" type="button">${esc(supportLabel())}</button></div>`}));
  }

  function contactBlock() {
    const c = state.data.page.contact;
    if (!c || (!c.wechat_id && !c.qr)) return '';
    return `<div class="wx-card">${c.qr ? `<img class="qr-img" src="/page-media/${encodeURIComponent(c.qr)}" alt="联系二维码">` : ''}
      ${c.wechat_id ? `<div class="wx-id"><span>${esc(c.wechat_id)}</span><button class="copy-btn" type="button" data-action="copy-contact">复制</button></div>` : ''}</div>
      ${c.notes ? `<p class="done-note">${c.notes}</p>` : ''}`;
  }

  function showSuccess() {
    const {access: a, site, page} = state.data;
    const download = safeLocalUrl(state.data.collection.download_url);
    openModal('success', `<div class="modal-panel"><button class="modal-x" type="button" data-action="close" aria-label="关闭">✕</button>
      <div class="done-ico">${icons.check}</div>
      <h3 class="done-t" id="modalTitle" tabindex="-1">${site.mode === 'demo' ? '演示解锁完成' : '付款成功，已解锁'}${!wechat() ? '（内容）' : unlocked() ? '' : '（微信）'}</h3>
      <p class="done-s">${esc(page.contact?.subtitle || (unlocked() ? '全部内容已解锁，可反复查看和下载。' : '微信已解锁。'))}</p>
      ${contactBlock()}
      ${receipt('请保存订单号', state.latestOrder?.reference || a.order_reference)}
      <p class="fine">${state.data.account?.name ? esc(state.data.account.kept) : `当前浏览器会记住访问权限。换设备时，请${esc(supportLabel())}并提供订单号。`}</p>
      <div class="stack"><button class="btn btn-primary btn-block" type="button" data-action="close">${unlocked() ? '查看全部内容' : '好的'}</button>
      ${download ? `<a class="btn btn-ghost btn-block" href="${esc(download)}" download>${icons.download}下载整套 ZIP</a>` : ''}</div></div>`);
  }

  function cashierUrl(order) {
    const url = new URL(order?.pay_url || '', location.origin);
    if (url.protocol !== 'https:') throw new Error('付款地址暂不可用，请联系客服。');
    return url.href;
  }
  // `win` must be opened synchronously inside the click, or browsers block it as a popup.
  function openCashier(order, win) {
    let url;
    try { url = cashierUrl(order); } catch (error) { win?.close(); throw error; }
    if (win && !win.closed) { win.opener = null; win.location.href = url; return; }
    location.assign(url); // popup blocked (common in in-app browsers): the parked order is re-checked on return
  }
  // Parked from hand-off until settled: on mobile the cashier can freeze or discard
  // this tab, so the id is re-checked whenever the page returns to the foreground.
  const PARKED_KEY = 'paiddrive.pendingOrder';
  function parkOrder(id) { try { sessionStorage.setItem(PARKED_KEY, id); } catch { /* storage unavailable */ } }
  function unparkOrder() { try { sessionStorage.removeItem(PARKED_KEY); } catch { /* storage unavailable */ } }
  function parkedOrder() { try { return sessionStorage.getItem(PARKED_KEY); } catch { return null; } }

  async function refreshPayment({silent = false, orderId = state.latestOrder?.id} = {}) {
    if (!orderId) return false;
    const updated = await request('/api/orders/' + encodeURIComponent(orderId) + '/refresh', {method: 'POST'});
    // A parked order may belong to another creator's page: until it is paid it must not replace this page's checkout.
    if (updated.status !== 'paid' && orderId !== state.latestOrder?.id && updated.collection_slug !== state.slug) return false;
    state.latestOrder = updated;
    if (updated.collection_slug) state.slug = updated.collection_slug;
    if (updated.status === 'paid') {
      stopPolling();
      unparkOrder();
      if (location.pathname.startsWith('/c/')) history.replaceState(null, '', '/c/' + encodeURIComponent(state.slug));
      await loadCollection({quiet: true});
      if (bought()) { if (!state.busy) showSuccess(); return true; }
    } else if (!silent) showToast('付款尚未确认，请稍后再次查询。');
    return false;
  }
  function stopPolling() { clearTimeout(state.pollTimer); state.pollTimer = null; }
  function startPolling() {
    stopPolling();
    state.pollCount = 0;
    const tick = async () => {
      state.pollCount += 1;
      try { if (await refreshPayment({silent: true})) return; } catch { /* transient: keep polling */ }
      if (!pendingOrder()) return;
      if (state.pollCount < 40) state.pollTimer = setTimeout(tick, 3000);
      else if (modal.open) formMessage('仍未收到付款结果。付款完成后，请点击下方按钮刷新。');
    };
    state.pollTimer = setTimeout(tick, 3000);
  }
  async function recheckParked() {
    if (PLANS.parked() && state.data && !state.busy) await checkSubscription(PLANS.parked(), true).catch(error => { if (error.status === 404 || error.status === 401) PLANS.unpark(); });
    const id = parkedOrder();
    if (!id || !state.data || state.busy) return;
    try { await refreshPayment({silent: true, orderId: id}); }
    catch (error) { if (error.status === 404) unparkOrder(); }
  }

  async function unlockDemo(button, tier = 'wechat') {
    setBusy(true, button, '正在解锁…');
    try {
      state.latestOrder = await request('/api/orders', {method: 'POST', body: {collection_id: state.data.collection.id, tier}});
      await loadCollection({quiet: true});
      setBusy(false, button);
      showSuccess();
    } catch (error) { setBusy(false, button); showToast(error.message, true); }
  }

  // Page B: the button names its offer; the server reads amount and unlocked collection from it.
  async function buyOffer(button) {
    const payWindow = state.data.site.mode === 'demo' ? null : window.open('', '_blank'); // claim the tab inside the click
    setBusy(true, button, '正在创建订单…');
    try {
      let order;
      try { order = await request('/api/orders', {method: 'POST', body: {collection_id: state.data.collection.id, offer_id: button.dataset.offer}}); }
      catch (error) { payWindow?.close(); throw error; }
      state.latestOrder = order;
      setBusy(false, button);
      if (order.status === 'paid') { await showUnlocked(order); return; }
      parkOrder(order.id); openCashier(order, payWindow); showPending(); startPolling();
    } catch (error) { setBusy(false, button); showToast(error.message, true); }
  }
  // After paying, show the collection the order unlocked (a button may unlock another page's collection).
  async function showUnlocked(order) {
    unparkOrder();
    state.slug = order.collection_slug || state.slug;
    history.replaceState(null, '', '/c/' + encodeURIComponent(state.slug));
    await loadCollection({quiet: true});
    showSuccess();
  }

  // ---- other dialogs -------------------------------------------------------
  // Set in the editor; until a QR is uploaded there, the server's SUPPORT_QR_PATH (or placeholder) is used.
  function showSupport() {
    const {site} = state.data;
    const s = state.data.page?.support || {};
    const qr = s.qr ? '/page-media/' + encodeURIComponent(s.qr) : safeLocalUrl(site.support_qr_url);
    const placeholder = !s.qr && site.support_is_placeholder;
    const reference = state.returnRecovery ? '' : receiptReference();
    openModal('support', shell({title: s.title || '联系客服', lead: s.text, body: `
      ${qr ? `<img class="qr-img" src="${esc(qr)}" alt="${placeholder ? '客服二维码占位图，无法扫码' : '客服微信二维码'}">` : ''}
      ${placeholder ? '<p class="fine center">客服二维码待设置，当前为占位图。</p>' : '<p class="fine center">可截图保存二维码，在微信扫一扫中从相册识别。</p>'}
      ${reference ? receipt('订单号', reference) : ''}`}));
  }
  function showSideImage() {
    const side = state.data.page.profile.side_button;
    if (!side?.image) return;
    openModal('side', `<div class="photo-panel"><h3 class="sr-only" id="modalTitle" tabindex="-1">${esc(side.label)}</h3><img src="${esc(window.PDPage.sized('/page-media/' + encodeURIComponent(side.image), 'display'))}" alt="${esc(side.label)}"><button class="photo-cap" type="button" data-action="close">点一下关闭</button></div>`, {wide: true});
  }
  function showRedeem() {
    const verify = state.recoveryPurpose === 'verify';
    openModal('redeem', shell({title: verify ? '确认你的邮箱' : '欢迎回来', lead: verify ? '确认邮箱后即可启用找回功能，并在当前浏览器解锁。' : '使用这条找回链接，在当前浏览器重新解锁。', body: state.recoveryToken
      ? `<p class="fine">这条临时链接只能使用一次。</p><button class="btn btn-primary btn-block" type="button" data-action="redeem">${verify ? '验证邮箱并打开' : '恢复访问'}</button>`
      : `<div class="form-message form-error" role="alert">链接不完整，请${esc(supportLabel())}。</div><button class="btn btn-primary btn-block" type="button" data-action="support">${esc(supportLabel())}</button>`}));
  }

  function showLightbox(tile) {
    const tiles = [...document.querySelectorAll('#app [data-action="lightbox"]')];
    state.lightbox = tiles.map(el => ({url: el.dataset.src, title: el.dataset.title || '', video: Boolean(el.dataset.video), poster: el.dataset.poster})).filter(i => safeLocalUrl(i.url));
    state.lightboxIndex = Math.max(0, tiles.indexOf(tile));
    renderLightbox(true);
  }
  // `tapped`: the visitor chose this one, so a video starts; stepping onto one waits for its play button.
  function renderLightbox(tapped = false) {
    const item = state.lightbox[state.lightboxIndex];
    if (!item) return;
    const url = safeLocalUrl(item.url);
    const many = state.lightbox.length > 1;
    const {sized} = window.PDPage;
    const media = item.video
      ? `<video src="${esc(url)}" poster="${esc(sized(safeLocalUrl(item.poster), 'display'))}" controls playsinline webkit-playsinline preload="${tapped ? 'auto' : 'none'}"></video>`
      : `<img src="${esc(sized(url, 'display'))}" alt="${esc(item.title)}">`;
    const save = !unlocked() ? '' : item.video && inWeChat()
      ? `<button class="btn btn-ghost" type="button" data-action="video-link" data-src="${esc(url)}">${icons.download}下载</button>`
      : `<a class="btn btn-ghost" href="${esc(downloadUrl(url))}" download>${icons.download}下载</a>`;
    openModal('lightbox', `<div class="lightbox-shell">
      <div class="lightbox-head"><h3 id="modalTitle" tabindex="-1">${esc(item.title)}</h3><button class="modal-x" type="button" data-action="close" aria-label="关闭">✕</button></div>
      <div class="lightbox-stage">${media}${many ? `<button class="lightbox-nav prev" type="button" data-action="prev-image" aria-label="上一张">${icons.left}</button><button class="lightbox-nav next" type="button" data-action="next-image" aria-label="下一张">${icons.right}</button>` : ''}</div>
      <div class="lightbox-bottom"><span>${state.lightboxIndex + 1} / ${state.lightbox.length}</span>${save}</div></div>`, {wide: true});
    if (item.video) {
      state.player = true;
      if (tapped) $('video', modal)?.play()?.catch(() => {});   // refused: the controls are there
    }
  }
  const inWeChat = () => /MicroMessenger/i.test(navigator.userAgent);
  // WeChat's browser cannot save files, and the browser it opens has no purchase: hand over a link that works there.
  async function showVideoLink(button) {
    const src = safeLocalUrl(button.dataset.src);
    if (!src) return;
    const {url, minutes} = await request(src.replace(/^\/video\//, '/api/videos/') + '/link', {method: 'POST'});
    state.videoLink = url;
    openModal('video-link', shell({title: '用浏览器下载', lead: '微信里不能直接保存视频。复制下面的链接，粘贴到手机浏览器打开，就会开始下载。',
      body: `<p class="video-link">${esc(url)}</p><button class="btn btn-primary btn-block" type="button" data-action="copy-video-link">复制链接</button>
        <p class="fine">链接 ${minutes} 分钟内有效，请不要转发给别人。</p>`}));
  }
  function stepImage(delta) {
    if (!state.lightbox.length) return;
    state.lightboxIndex = (state.lightboxIndex + delta + state.lightbox.length) % state.lightbox.length;
    renderLightbox();
  }

  function scrollToContact() { closeModal(); $('#contactCard')?.scrollIntoView({behavior: 'smooth', block: 'center'}); }

  async function copyText(text, done) {
    if (!text) return;
    try {
      if (navigator.clipboard && window.isSecureContext) await navigator.clipboard.writeText(text);
      else {
        const field = document.createElement('textarea');
        field.value = text; field.readOnly = true; field.style.position = 'fixed'; field.style.opacity = '0';
        (modal.open ? modalContent : document.body).appendChild(field);
        field.select();
        const ok = document.execCommand('copy');
        field.remove();
        if (!ok) throw new Error('copy failed');
      }
      showToast(done);
    } catch { showToast('当前浏览器无法复制，请手动记下。', true); }
  }

  // Our own page statistics (admin 「数据」): fire-and-forget, never in the way of the page.
  function track(kind) {
    if (!state.data?.collection?.id || state.returnRecovery) return;
    request('/api/stats/event', {method: 'POST', body: {collection_id: state.data.collection.id, kind, ...arrival}}).catch(() => {});
  }

  // Time on the page, for the same statistics: seconds it is on screen and in use. Reported every 30 s
  // and on leaving, because apps such as WeChat may close a page without telling it.
  const STAY_REPORT = 30, STAY_IDLE_MS = 120000;
  let stayed = 0, lastTouch = 0;
  function measureStay() {
    const touched = () => { lastTouch = Date.now(); };
    touched();
    for (const type of ['pointerdown', 'touchmove', 'scroll', 'keydown']) document.addEventListener(type, touched, {passive: true, capture: true});
    setInterval(() => {
      if (document.visibilityState !== 'visible' || Date.now() - lastTouch > STAY_IDLE_MS) return;
      stayed += 1;
      if (stayed >= STAY_REPORT) reportStay();
    }, 1000);
    document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'hidden') reportStay(); else touched(); });
    window.addEventListener('pagehide', reportStay);
  }
  function reportStay() {
    if (!stayed) return;
    const seconds = stayed;
    stayed = 0;
    // keepalive: the browser still sends it while the page closes.
    request('/api/stats/stay', {method: 'POST', keepalive: true, body: {collection_id: state.data.collection.id, seconds}}).catch(() => {});
  }

  // ---- events --------------------------------------------------------------
  document.addEventListener('click', async event => {
    const button = event.target.closest('[data-action]');
    if (!button || !state.data) return;
    const action = button.dataset.action;
    if (state.busy && !['copy-order', 'copy-contact'].includes(action)) return;
    if (action === 'close') closeModal();
    else if (action === 'purchase') {
      const tier = button.dataset.tier === 'content' ? 'content' : 'wechat';
      if (!owns(tier)) track('pay_tap');
      if (!owns(tier) && mustLogIn()) { goLogIn(tier); return; }
      if (state.data.site.mode === 'demo' && !owns(tier)) await unlockDemo(button, tier);
      else showCheckout(tier);
    }
    else if (action === 'buy-offer') { event.preventDefault(); track('pay_tap'); if (mustLogIn()) goLogIn(); else await buyOffer(button); }
    else if (action === 'subscribe') { event.preventDefault(); track('pay_tap'); showPlans(); }
    else if (action === 'choose-plan') await choosePlan(button);
    else if (action === 'check-subscription') { try { await checkSubscription(); } catch (error) { showToast(error.message, true); } }
    else if (action === 'reopen-subscription') { try { PLANS.cashier(state.subscription, window.open('', '_blank')); } catch (error) { showToast(error.message, true); } }
    else if (action === 'contact') scrollToContact();
    else if (action === 'scroll-feed') {
      $('#app :is([data-pinned], [data-posts])')?.closest('.section')?.scrollIntoView({behavior: 'smooth', block: 'start'});
    }
    else if (action === 'support') { event.preventDefault(); showSupport(); }
    else if (action === 'account') { try { await openAccount(); } catch (error) { showToast(error.message, true); } }
    else if (action === 'side-image') showSideImage();
    else if (action === 'close-chat-box') { state.boxClosed = true; $('#chatBox')?.remove(); }
    else if (action === 'pending') showPending();
    else if (action === 'copy-order') await copyText(button.closest('.receipt-row')?.querySelector('.order-reference')?.textContent || receiptReference(), '订单号已复制');
    else if (action === 'copy-contact') await copyText(state.data.page.contact?.wechat_id, '已复制微信号');
    else if (action === 'lightbox') showLightbox(button);
    else if (action === 'video-link') { try { await showVideoLink(button); } catch (error) { showToast(error.message, true); } }
    else if (action === 'copy-video-link') await copyText(state.videoLink, '链接已复制，去浏览器粘贴打开');
    else if (action === 'prev-image') stepImage(-1);
    else if (action === 'next-image') stepImage(1);
    else if (action === 'retry') { try { await loadCollection(); } catch (error) { showToast(error.message, true); } }
    else if (action === 'check-payment') {
      setBusy(true, button, '正在查询付款…');
      try { const paid = await refreshPayment(); setBusy(false, button); if (paid) showSuccess(); }
      catch (error) { setBusy(false, button); formMessage(error.message, true); }
    } else if (action === 'continue-payment') {
      try { openCashier(state.latestOrder, window.open('', '_blank')); }
      catch (error) { formMessage(error.message, true); }
    } else if (action === 'redeem') {
      if (!state.recoveryToken) return;
      setBusy(true, button, '正在打开…');
      try {
        const result = await request('/api/access/redeem', {method: 'POST', body: {token: state.recoveryToken}});
        state.recoveryToken = '';
        state.returnRecovery = false;
        state.slug = result.collection_slug || state.slug;
        history.replaceState(null, '', '/c/' + encodeURIComponent(state.slug));
        await loadCollection({quiet: true});
        setBusy(false, button); closeModal(); showToast(result.message || '已恢复访问。');
      } catch (error) { setBusy(false, button); formMessage(error.message, true); }
    }
  });

  document.addEventListener('submit', async event => {
    const form = event.target.closest('form[data-form]');
    if (!form) return;
    event.preventDefault();
    if (state.busy || !form.reportValidity()) return;
    if (form.dataset.form === 'account-email') { await saveEmail(form); return; }
    const button = $('button[type="submit"]', form);
    const kind = form.dataset.form;
    if (kind !== 'checkout') return;
    setBusy(true, button, '正在创建订单…');
    try {
      if (kind === 'checkout') {
        const payWindow = window.open('', '_blank'); // claim the tab while the click still counts as user activation
        const body = {collection_id: state.data.collection.id, tier: form.dataset.tier === 'content' ? 'content' : 'wechat'};
        const email = form.elements.email?.value.trim();
        if (email) body.email = email;
        let order;
        try { order = await request('/api/orders', {method: 'POST', body}); }
        catch (error) { payWindow?.close(); throw error; }
        state.latestOrder = order;
        setBusy(false, button);
        render();
        if (order.status === 'paid') { payWindow?.close(); unparkOrder(); await loadCollection({quiet: true}); showSuccess(); }
        else { parkOrder(order.id); openCashier(order, payWindow); showPending(); startPolling(); }
      }
    } catch (error) {
      setBusy(false, button);
      if (error.status === 401) goLogIn(form.dataset.tier); else formMessage(error.message, true);   // accounts were opened, or the login ended, meanwhile
    }
  });

  document.addEventListener('keydown', event => {
    if (state.modal !== 'lightbox' || event.target.tagName === 'VIDEO') return;   // arrows seek inside a video
    if (event.key === 'ArrowLeft') { event.preventDefault(); stepImage(-1); }
    if (event.key === 'ArrowRight') { event.preventDefault(); stepImage(1); }
  });
  window.addEventListener('pageshow', event => {
    if (event.persisted && state.data) loadCollection({quiet: true}).catch(() => showToast('请刷新页面查看购买状态。', true));
    recheckParked();
  });
  window.addEventListener('scroll', scheduleScrollCue, {passive: true});
  window.addEventListener('resize', scheduleScrollCue);
  // Pictures and fonts move the pay button after the first draw.
  if (window.ResizeObserver) new ResizeObserver(scheduleScrollCue).observe($('#app'));
  document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') recheckParked(); });

  async function init() {
    if (/^\/(recover|verify-email)\/?$/.test(location.pathname)) {
      state.recoveryToken = new URLSearchParams(location.hash.slice(1)).get('token') || '';
      state.recoveryPurpose = location.pathname.startsWith('/verify-email') ? 'verify' : 'restore';
      history.replaceState(null, '', location.pathname);
    }
    try {
      await loadCollection();
      if (state.returnRecovery) return;
      track('view');
      measureStay();
      if (state.recoveryPurpose) showRedeem();
      else if (location.pathname === '/payment/return') {
        history.replaceState(null, '', '/c/' + encodeURIComponent(state.slug));
        if (pendingOrder()) { showPending(); startPolling(); }
        else if (bought()) showSuccess();
      }
      else resumeBuying();
    } catch (error) {
      $('#loadingState').hidden = true;
      $('#app').setAttribute('aria-busy', 'false');
      $('#app').innerHTML = `<div class="phone"><section class="return-recovery"><p class="eyebrow">稍等一下</p><h1>暂时无法打开。</h1><p>${esc(error.message)}</p><button class="btn btn-primary btn-block" data-action-reload type="button">重试</button></section></div>`;
      $('[data-action-reload]')?.addEventListener('click', () => location.reload());
    }
  }
  init();
})();
