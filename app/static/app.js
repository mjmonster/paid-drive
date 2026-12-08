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
    checkoutEmail: '', recoveryToken: '', recoveryPurpose: '', busy: false,
    toastTimer: null, pollTimer: null, pollCount: 0, previousFocus: null, returnRecovery: false,
  };
  const modal = $('#modal');
  const modalContent = $('#modalContent');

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
  const price = () => '¥' + window.PDPage.yuan(state.data?.page.price_cents);
  const unlocked = () => Boolean(state.data?.access.unlocked);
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
      response = await fetch(path, {method, headers, credentials: 'same-origin', cache: 'no-store',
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
      pending: Boolean(pendingOrder()),
      orderReference: state.data.access.order_reference,
      downloadUrl: safeLocalUrl(state.data.collection.download_url),
      mediaUrl: id => '/page-media/' + encodeURIComponent(id),
      item: id => items.get(id),
      itemUrl: id => { const item = items.get(id); return item?.unlocked ? safeLocalUrl(item.url) : ''; },
    };
  }

  function render() {
    const banner = $('#environmentBanner');
    banner.hidden = state.data.site.mode !== 'demo';
    banner.innerHTML = '<span class="environment-dot"></span><strong>演示模式</strong> · 不会真实扣款';
    if (state.returnRecovery) { renderReturnRecovery(); return; }
    const ctx = context();
    $('#app').innerHTML = window.PDPage.render(state.data.page, ctx);
    const dock = $('#dock');
    dock.innerHTML = window.PDPage.dock(state.data.page, ctx);
    dock.hidden = false;
  }

  function renderReturnRecovery() {
    $('#dock').hidden = true;
    $('#app').innerHTML = `<div class="phone"><section class="return-recovery">
      <p class="eyebrow">找回购买记录</p><h1>付款后，回到了另一个浏览器？</h1>
      <p>当前浏览器暂未识别到这笔购买。请先回到发起付款时的浏览器，打开原页面查询付款结果。</p>
      <p>已经换了设备？验证过邮箱的可以用邮箱恢复；没有邮箱也可以联系客服，提供订单和付款信息。</p>
      <div class="stack"><button class="btn btn-primary btn-block" type="button" data-action="restore">邮箱恢复访问</button>
      <button class="btn btn-ghost btn-block" type="button" data-action="support">联系客服</button>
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
    state.modal = name;
    modal.classList.toggle('lightbox', wide);
    modalContent.innerHTML = html;
    if (!modal.open) modal.showModal();
    document.body.style.overflow = 'hidden';
    requestAnimationFrame(() => (modal.querySelector('#modalTitle') || modal.querySelector('button'))?.focus({preventScroll: true}));
  }
  function closeModal() { if (!state.busy) modal.close(); }
  modal.addEventListener('close', () => {
    state.modal = null;
    document.body.style.overflow = '';
    if (state.previousFocus?.isConnected) state.previousFocus.focus({preventScroll: true});
  });
  modal.addEventListener('cancel', event => { if (state.busy) event.preventDefault(); });
  modal.addEventListener('click', event => {
    if (event.target !== modal || state.busy) return;
    const r = modal.getBoundingClientRect();
    if (event.clientX < r.left || event.clientX > r.right || event.clientY < r.top || event.clientY > r.bottom) closeModal();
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
  const demoMail = () => state.data.site.mail_mode === 'file';
  const demoMailNote = () => demoMail() ? '<p class="demo-note">仅本地演示：不会发送邮件，链接保存在本地 data/outbox/。</p>' : '';
  const receipt = (label, reference) => `<div class="receipt-row"><div><span class="receipt-label">${esc(label)}</span><span class="order-reference">${esc(reference)}</span></div><button type="button" class="copy-btn" data-action="copy-order" aria-label="复制订单号">${icons.copy}</button></div>`;

  // ---- purchase flow -------------------------------------------------------
  function showCheckout() {
    if (unlocked()) { scrollToContact(); return; }
    if (pendingOrder()) { showPending(); return; }
    const {page, site} = state.data;
    const co = page.checkout || {};
    openModal('checkout', shell({title: co.title || '解锁', lead: co.subtitle, body: `
      <div class="m-price"><span class="mp-num"><i>¥</i>${esc(window.PDPage.yuan(page.price_cents))}</span><span class="mp-txt">${esc(page.offer.price_note)}<br><b>${esc(co.note || '付款后立即解锁')}</b></span></div>
      <p class="m-label">支付方式</p>
      <div class="pay-method">${icons.alipay}支付宝</div>
      <form data-form="checkout">
        <label class="m-label" for="checkoutEmail">找回邮箱（选填）</label>
        <input class="text-input" id="checkoutEmail" name="email" type="email" autocomplete="email" maxlength="254" placeholder="you@example.com" ${site.email_enabled ? '' : 'disabled'} value="${esc(state.checkoutEmail)}">
        <p class="fine">${site.email_enabled ? '验证邮箱后，可以在其他设备恢复访问。无需注册。' : '请保存订单号，丢失访问时可联系客服。'}</p>
        <button class="btn btn-primary btn-block" type="submit">去支付宝付款 ${esc(price())}</button>
        <p class="fine center">将在新页面打开支付宝，付款完成后本页自动解锁。</p>
      </form>`}));
  }

  function showPending() {
    const order = pendingOrder();
    if (!order) { showCheckout(); return; }
    openModal('pending', shell({title: '正在等待付款确认', lead: '在新打开的页面完成付款后，本页会自动解锁，无需重复支付。', body: `
      ${receipt('订单号', order.reference)}
      <div class="form-message" role="status">正在等待付款结果…</div>
      <div class="stack"><button class="btn btn-primary btn-block" data-action="check-payment" type="button">我已完成付款，刷新状态</button>
      ${order.pay_url ? '<button class="btn btn-ghost btn-block" data-action="continue-payment" type="button">重新打开付款页面</button>' : ''}
      <button class="text-button" data-action="support" type="button">联系客服</button></div>`}));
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
      <h3 class="done-t" id="modalTitle" tabindex="-1">${site.mode === 'demo' ? '演示解锁完成' : '付款成功，已解锁'}</h3>
      <p class="done-s">${esc(page.contact?.subtitle || '全部内容已解锁，可反复查看和下载。')}</p>
      ${contactBlock()}
      ${receipt('请保存订单号', a.order_reference)}
      <p class="fine">${a.email_verified ? '已验证的邮箱可在其他设备恢复访问。' : '当前浏览器会记住访问权限。添加并验证邮箱，可在其他设备找回。'}</p>
      ${site.email_enabled && !a.email_verified ? '<button class="text-button" type="button" data-action="attach">添加找回邮箱</button>' : ''}
      <div class="stack"><button class="btn btn-primary btn-block" type="button" data-action="close">查看全部内容</button>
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
    state.latestOrder = updated;
    if (updated.collection_slug) state.slug = updated.collection_slug;
    if (updated.status === 'paid') {
      stopPolling();
      unparkOrder();
      await loadCollection({quiet: true});
      if (unlocked()) { if (!state.busy) showSuccess(); return true; }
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
    const id = parkedOrder();
    if (!id || !state.data || state.busy) return;
    try { await refreshPayment({silent: true, orderId: id}); }
    catch (error) { if (error.status === 404) unparkOrder(); }
  }

  async function unlockDemo(button) {
    setBusy(true, button, '正在解锁…');
    try {
      state.latestOrder = await request('/api/orders', {method: 'POST', body: {collection_id: state.data.collection.id}});
      await loadCollection({quiet: true});
      setBusy(false, button);
      showSuccess();
    } catch (error) { setBusy(false, button); showToast(error.message, true); }
  }

  // ---- other dialogs -------------------------------------------------------
  function showRestore() {
    const enabled = state.data.site.email_enabled;
    openModal('restore', shell({title: '恢复访问', lead: '填写购买时验证过的邮箱，我们会发送临时链接，在当前浏览器重新解锁。', body: enabled
      ? `${demoMailNote()}<form data-form="restore"><label class="m-label" for="restoreEmail">已验证的找回邮箱</label><input class="text-input" id="restoreEmail" name="email" type="email" autocomplete="email" placeholder="you@example.com" maxlength="254" required><button class="btn btn-primary btn-block" type="submit">${demoMail() ? '生成演示找回链接' : '发送找回链接'}</button></form><p class="fine center">没有填写邮箱？<button type="button" class="text-button" data-action="support">联系客服</button></p>`
      : '<p class="fine">邮箱找回暂未开放。请联系客服，并提供订单和付款信息。</p><button class="btn btn-primary btn-block" data-action="support" type="button">联系客服</button>'}));
  }
  function showAttach() {
    if (!unlocked() || !state.data.site.email_enabled) return;
    openModal('attach', shell({title: '添加找回邮箱', lead: '完成邮件验证后，即可在其他设备恢复访问。', body: `${demoMailNote()}<form data-form="attach"><label class="m-label" for="attachEmail">找回邮箱</label><input class="text-input" id="attachEmail" name="email" type="email" autocomplete="email" maxlength="254" required placeholder="you@example.com" value="${esc(state.checkoutEmail)}"><button class="btn btn-primary btn-block" type="submit">${demoMail() ? '生成演示验证链接' : '发送验证链接'}</button></form>`}));
  }
  function showSupport() {
    const {site} = state.data;
    const qr = safeLocalUrl(site.support_qr_url);
    const reference = state.returnRecovery ? '' : receiptReference();
    openModal('support', shell({title: '联系客服', lead: '遇到付款或访问问题，可通过微信联系我们，并提供订单和付款信息。', body: `
      ${qr ? `<img class="qr-img" src="${esc(qr)}" alt="${site.support_is_placeholder ? '客服二维码占位图，无法扫码' : '客服微信二维码'}">` : ''}
      ${site.support_is_placeholder ? '<p class="fine center">客服二维码待设置，当前为占位图。</p>' : '<p class="fine center">可截图保存二维码，在微信扫一扫中从相册识别。</p>'}
      ${reference ? receipt('订单号', reference) : ''}`}));
  }
  function showSideImage() {
    const side = state.data.page.profile.side_button;
    if (!side?.image) return;
    openModal('side', `<div class="photo-panel"><h3 class="sr-only" id="modalTitle" tabindex="-1">${esc(side.label)}</h3><img src="/page-media/${encodeURIComponent(side.image)}" alt="${esc(side.label)}"><button class="photo-cap" type="button" data-action="close">点一下关闭</button></div>`, {wide: true});
  }
  function showRedeem() {
    const verify = state.recoveryPurpose === 'verify';
    openModal('redeem', shell({title: verify ? '确认你的邮箱' : '欢迎回来', lead: verify ? '确认邮箱后即可启用找回功能，并在当前浏览器解锁。' : '使用这条找回链接，在当前浏览器重新解锁。', body: state.recoveryToken
      ? `<p class="fine">这条临时链接只能使用一次。</p><button class="btn btn-primary btn-block" type="button" data-action="redeem">${verify ? '验证邮箱并打开' : '恢复访问'}</button>`
      : '<div class="form-message form-error" role="alert">链接不完整，请重新申请找回链接，或联系客服。</div><button class="btn btn-primary btn-block" type="button" data-action="restore">重新申请链接</button>'}));
  }

  function showLightbox(itemId) {
    const items = itemsById();
    state.lightbox = [...document.querySelectorAll('[data-action="lightbox"]')].map(el => items.get(el.dataset.item)).filter(i => i?.unlocked);
    state.lightboxIndex = Math.max(0, state.lightbox.findIndex(i => i.id === itemId));
    renderLightbox();
  }
  function renderLightbox() {
    const item = state.lightbox[state.lightboxIndex];
    if (!item) return;
    const url = safeLocalUrl(item.url);
    const many = state.lightbox.length > 1;
    openModal('lightbox', `<div class="lightbox-shell">
      <div class="lightbox-head"><h3 id="modalTitle" tabindex="-1">${esc(item.title)}</h3><button class="modal-x" type="button" data-action="close" aria-label="关闭">✕</button></div>
      <div class="lightbox-stage"><img src="${esc(url)}" alt="${esc(item.title)}">${many ? `<button class="lightbox-nav prev" type="button" data-action="prev-image" aria-label="上一张">${icons.left}</button><button class="lightbox-nav next" type="button" data-action="next-image" aria-label="下一张">${icons.right}</button>` : ''}</div>
      <div class="lightbox-bottom"><span>${state.lightboxIndex + 1} / ${state.lightbox.length}</span>${unlocked() ? `<a class="btn btn-ghost" href="${esc(downloadUrl(url))}" download>${icons.download}下载</a>` : ''}</div></div>`, {wide: true});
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

  // ---- events --------------------------------------------------------------
  document.addEventListener('click', async event => {
    const button = event.target.closest('[data-action]');
    if (!button || !state.data) return;
    const action = button.dataset.action;
    if (state.busy && !['copy-order', 'copy-contact'].includes(action)) return;
    if (action === 'close') closeModal();
    else if (action === 'purchase') {
      if (state.data.site.mode === 'demo' && !unlocked()) await unlockDemo(button);
      else showCheckout();
    }
    else if (action === 'contact') scrollToContact();
    else if (action === 'restore') showRestore();
    else if (action === 'attach') showAttach();
    else if (action === 'support') showSupport();
    else if (action === 'side-image') showSideImage();
    else if (action === 'pending') showPending();
    else if (action === 'copy-order') await copyText(receiptReference(), '订单号已复制');
    else if (action === 'copy-contact') await copyText(state.data.page.contact?.wechat_id, '已复制微信号');
    else if (action === 'lightbox') showLightbox(button.dataset.item);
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
    const email = String(new FormData(form).get('email') || '').trim();
    const button = $('button[type="submit"]', form);
    const kind = form.dataset.form;
    setBusy(true, button, kind === 'checkout' ? '正在创建订单…' : '正在发送…');
    try {
      if (kind === 'checkout') {
        state.checkoutEmail = email;
        const payWindow = window.open('', '_blank'); // claim the tab while the click still counts as user activation
        const body = {collection_id: state.data.collection.id};
        if (email) body.email = email;
        let order;
        try { order = await request('/api/orders', {method: 'POST', body}); }
        catch (error) { payWindow?.close(); throw error; }
        state.latestOrder = order;
        setBusy(false, button);
        render();
        if (order.status === 'paid') { payWindow?.close(); unparkOrder(); await loadCollection({quiet: true}); showSuccess(); }
        else { parkOrder(order.id); openCashier(order, payWindow); showPending(); startPolling(); }
      } else if (kind === 'restore') {
        const result = await request('/api/access/request', {method: 'POST', body: {email}});
        setBusy(false, button);
        formMessage(demoMail() ? '没有发送真实邮件。如果该邮箱关联了已验证的购买，演示链接会保存在 data/outbox/。' : result.message || '如果该邮箱关联了已验证的购买，我们会发送找回链接。');
      } else if (kind === 'attach') {
        state.checkoutEmail = email;
        const result = await request('/api/email/attach', {method: 'POST', body: {purchase_id: state.data.access.purchase_id, email}});
        setBusy(false, button);
        formMessage(demoMail() ? '演示验证邮件已保存到 data/outbox/，没有发送真实邮件。' : result.message || '请查看邮箱，打开验证链接完成设置。');
      }
    } catch (error) { setBusy(false, button); formMessage(error.message, true); }
  });

  document.addEventListener('keydown', event => {
    if (state.modal !== 'lightbox') return;
    if (event.key === 'ArrowLeft') { event.preventDefault(); stepImage(-1); }
    if (event.key === 'ArrowRight') { event.preventDefault(); stepImage(1); }
  });
  window.addEventListener('pageshow', event => {
    if (event.persisted && state.data) loadCollection({quiet: true}).catch(() => showToast('请刷新页面查看购买状态。', true));
    recheckParked();
  });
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
      if (state.recoveryPurpose) showRedeem();
      else if (location.pathname === '/payment/return') {
        history.replaceState(null, '', '/c/' + encodeURIComponent(state.slug));
        if (pendingOrder()) { showPending(); startPolling(); }
        else if (unlocked()) showSuccess();
      }
    } catch (error) {
      $('#loadingState').hidden = true;
      $('#app').setAttribute('aria-busy', 'false');
      $('#app').innerHTML = `<div class="phone"><section class="return-recovery"><p class="eyebrow">稍等一下</p><h1>暂时无法打开。</h1><p>${esc(error.message)}</p><button class="btn btn-primary btn-block" data-action-reload type="button">重试</button></section></div>`;
      $('[data-action-reload]')?.addEventListener('click', () => location.reload());
    }
  }
  init();
})();
