/* Inline (WYSIWYG) page editor. Renders the same page as visitors see (render.js),
 * makes its text editable in place, swaps images on click, and manages posts.
 * Nothing is live until 保存: the server validates and sanitises every save. */
(() => {
  'use strict';
  const BASE = document.getElementById('editorScript').dataset.base;
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const {esc, yuan, beijing, isOut} = window.PDPage;
  const state = {csrf: '', slug: '', data: null, content: null, view: 'edit', dirty: false, drawing: false, switchArmed: false, uploadSlot: null};

  // ---- plumbing ------------------------------------------------------------
  async function api(path, {method = 'GET', body, raw, contentType} = {}) {
    const headers = {Accept: 'application/json'};
    if (method !== 'GET') headers['X-CSRF-Token'] = state.csrf;
    if (body !== undefined) headers['Content-Type'] = 'application/json';
    if (raw) headers['Content-Type'] = contentType || 'application/octet-stream';
    let response;
    try {
      response = await fetch(BASE + path, {method, headers, credentials: 'same-origin', cache: 'no-store',
        body: raw || (body !== undefined ? JSON.stringify(body) : undefined)});
    } catch { throw new Error('网络连接失败，请重试。'); }
    let result = {};
    try { result = await response.json(); } catch { /* empty body */ }
    if (!response.ok) {
      const error = new Error(typeof result.detail === 'string' ? result.detail : response.status === 429 ? '尝试次数太多，请 15 分钟后再试。' : '操作失败，请重试。');
      error.status = response.status;
      throw error;
    }
    return result;
  }
  let toastTimer;
  function toast(message, error = false) {
    const el = $('#toast');
    el.textContent = message;
    el.classList.toggle('error', error);
    el.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { el.hidden = true; }, error ? 6000 : 2400);
  }
  function setDirty(dirty) {
    state.dirty = dirty;
    state.switchArmed = false;
    $('#saveBtn').disabled = !dirty;
    $('#saveState').textContent = dirty ? '有未保存的修改' : '已保存';
    $('#saveState').classList.toggle('dirty', dirty);
  }
  // "profile.tags.0" -> content.profile.tags[0]
  function setPath(path, value) {
    const keys = path.split('.');
    let node = state.content;
    for (const key of keys.slice(0, -1)) node = node[key];
    node[keys.at(-1)] = value;
  }

  // ---- auth ----------------------------------------------------------------
  async function boot() {
    try {
      const me = await api('/api/me');
      state.csrf = me.csrf_token;
      await openEditor();
    } catch (error) {
      if (error.status !== 401) toast(error.message, true);
      $('#login').hidden = false;
      $('#username').focus();
    }
  }
  $('#loginForm').addEventListener('submit', async event => {
    event.preventDefault();
    const button = $('button[type="submit"]', event.target);
    const errorBox = $('#loginError');
    errorBox.hidden = true;
    button.disabled = true;
    try {
      const result = await api('/api/login', {method: 'POST', body: {username: $('#username').value.trim(), password: $('#password').value}});
      state.csrf = result.csrf_token;
      $('#password').value = '';
      $('#login').hidden = true;
      await openEditor();
    } catch (error) {
      errorBox.textContent = error.message;
      errorBox.hidden = false;
    } finally { button.disabled = false; }
  });
  $('#logoutBtn').addEventListener('click', async () => {
    if (state.dirty && !state.switchArmed) { state.switchArmed = true; toast('有未保存的修改，再点一次退出将放弃修改。', true); return; }
    try { await api('/api/logout', {method: 'POST'}); } catch { /* session may already be gone */ }
    location.reload();
  });

  // ---- load / save ---------------------------------------------------------
  async function openEditor(slug, view = state.view) {
    const data = await api('/api/page' + (slug ? '?slug=' + encodeURIComponent(slug) : ''));
    state.view = view;
    state.data = data;
    state.slug = data.collection.slug;
    state.content = structuredClone(data.content);
    if (!state.content.peers) state.content.peers = {title: '其他UP主', note: '点一下，去他们主页看看'};   // saved before the row existed
    drawChoices();
    $('#editor').hidden = false;
    setDirty(false);
    draw();
    watchVideos();
  }
  function drawChoices() {
    const select = $('#collectionSelect');
    select.innerHTML = state.data.collections.map(c => `<option value="${esc(c.slug)}">${esc(c.name)}</option>`).join('');
    select.value = state.slug;
    select.hidden = state.data.collections.length < 2;
    $('#openPublic').href = '/c/' + encodeURIComponent(state.slug);
    $('#openPublic').hidden = !state.data.collection.public;   // a draft has no public page in live mode
  }
  // The 「UP主」 tab changed the shared list: refresh what surrounds the open page, keep its unsaved edits.
  function creatorsChanged(list) {
    const me = list.find(c => c.id === state.data.collection.id);
    Object.assign(state.data.collection, {slug: me.slug, status: me.status, public: me.public});
    state.slug = me.slug;
    state.data.collections = list.filter(c => c.status !== 'removed' || c === me);
    state.data.peers = list.filter(c => c.public && c !== me).map(({name, slug, avatar}) => ({name, slug, avatar}));
    drawChoices();
  }
  async function editCreator(slug) {
    if (slug !== state.slug) {
      if (state.dirty && !state.switchArmed) {
        state.switchArmed = true;
        toast('当前主页有未保存的修改。再点一次将放弃这些修改。', true);
        return;
      }
      await openEditor(slug, 'edit');
    }
    showView('edit');
  }
  $('#collectionSelect').addEventListener('change', async event => {
    if ((state.dirty || (state.view === 'ab' && window.PDAb.isDirty())) && !state.switchArmed) {
      state.switchArmed = true;
      event.target.value = state.slug;
      toast('有未保存的修改。再切换一次将放弃这些修改。', true);
      return;
    }
    try { await openEditor(event.target.value); } catch (error) { toast(error.message, true); }
  });
  $('#saveBtn').addEventListener('click', async () => {
    const button = $('#saveBtn');
    button.disabled = true;
    button.textContent = '保存中…';
    try {
      const result = await api('/api/page?slug=' + encodeURIComponent(state.slug), {method: 'PUT', body: {content: state.content, known_posts: state.data.content.posts.map(post => post.id)}});
      state.content = result.content;
      state.data.content = structuredClone(result.content);
      setDirty(false);
      draw();
      toast('已保存，公开页已更新。');
    } catch (error) {
      if (error.status === 401) { toast('登录已过期，请复制好修改后重新登录。', true); }
      else toast(error.message, true);
      button.disabled = false;
    } finally { button.textContent = '保存'; }
  });
  window.addEventListener('beforeunload', event => { if (state.dirty || (state.view === 'ab' && window.PDAb.isDirty())) { event.preventDefault(); event.returnValue = ''; } });
  document.addEventListener('keydown', event => {
    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 's') {
      event.preventDefault();
      document.activeElement?.blur();   // finish the field being typed in, as a click on 保存 does
      if (state.dirty) $('#saveBtn').click();
    }
  });

  // ---- drawing -------------------------------------------------------------
  function items() { return new Map(state.data.collection.items.map(i => [i.id, i])); }
  const isPreview = entry => Boolean(entry && typeof entry === 'object' && entry.preview);
  const itemId = entry => typeof entry === 'string' ? entry : entry?.item;
  // In a locked post, mark or unmark a picture as visible before payment.
  function togglePreview(entry) {
    if (typeof entry === 'string') return {item: entry, preview: true};
    if (entry.item) return entry.preview ? entry.item : {item: entry.item, preview: true};
    const copy = entry.video ? {video: entry.video} : {media: entry.media};
    if (!entry.preview) copy.preview = true;
    return copy;
  }
  // Posts with a time are sorted by it when saved (page.py settled); a new one gets its time then.
  const timed = post => Boolean(post.publish_at || !post.id);
  // The post an arrow swaps with, among those without a time. The pinned one is shown apart, so the arrows step over it.
  function neighbour(i, step) {
    const posts = state.content.posts;
    if (posts[i].pinned || timed(posts[i])) return -1;
    let j = i + step;
    while (posts[j] && (posts[j].pinned || timed(posts[j]))) j += step;
    return posts[j] ? j : -1;
  }
  function viewModel(seen = state.view) {
    const c = state.content;
    const view = structuredClone(c);
    view.peers.items = state.data.peers;
    view.subscribe = {...view.subscribe, ...state.data.subscribe, mine: []};
    if (seen !== 'edit') view.posts = view.posts.filter(post => isOut(post) && !post.hidden);   // as the server does for everyone but the admin
    view.for_sale = c.price_cents != null;   // preview: how it looks once active
    view.payer_count = c.offer.show_count ? state.data.payer_count : null;
    if (seen !== 'edit') view.offer.count_text = (c.offer.count_text || '').replace('{n}', state.data.payer_count.toLocaleString('en-US'));
    if (seen !== 'edit' && c.profile.highlights_on === false) view.profile.highlights = [];
    if (seen !== 'buyer' && seen !== 'edit') view.contact = null;   // content buyers and visitors: no WeChat card
    // Videos carry what the server adds for visitors; only the editing view shows unfinished ones.
    for (const post of view.posts) {
      for (const entry of post.items) if (entry.video) {
        Object.assign(entry, state.data.videos[entry.video], {playable: !post.locked || seen !== 'visitor'});
      }
      if (seen !== 'edit') post.items = post.items.filter(entry => !entry.video || entry.status === 'ready');
    }
    if (seen === 'visitor') {
      view.contact = null;
      for (const post of view.posts) if (post.locked) {
        const shown = post.items.filter(isPreview);   // mirrors the server's for_viewer
        const hidden = post.items.filter(entry => !isPreview(entry));
        post.locked_count = hidden.length;
        post.locked_videos = hidden.flatMap((entry, i) => entry.video ? [i] : []);
        post.items = shown; delete post.hidden_text;
      }
    }
    return view;
  }
  function pageContext(seen = state.view) {
    const map = items();
    return {
      editing: seen === 'edit', hiddenBadge: state.data.words.hidden_badge, unlocked: seen !== 'visitor', wechat: seen === 'buyer', pending: false,
      mediaUrl: id => BASE + '/api/page-media/' + encodeURIComponent(id),
      videoUrl: id => BASE + '/api/videos/' + encodeURIComponent(id),
      item: id => map.get(id), itemUrl: id => map.get(id)?.url || '',
    };
  }
  function draw(reference) {   // an order number, for the 「订单」 tab
    // Page A's 保存 belongs to the page editor; the A/B tab (ab.js) has its own.
    // (style, not the hidden attribute: .btn sets display, which wins over [hidden])
    for (const id of ['#saveBtn', '#saveState']) $(id).style.display = ['ab', 'creators', 'social', 'direct', 'orders', 'users', 'plans', 'settlements', 'stats', 'companion'].includes(state.view) ? 'none' : '';
    if (state.view === 'ab') {
      $('#hint').hidden = true;
      $('#app').classList.remove('editing');
      window.PDAb.open($('#app'), {api, toast, base: BASE, slug: state.slug});
      return;
    }
    if (state.view === 'creators') {
      $('#hint').hidden = true;
      $('#app').classList.remove('editing');
      window.PDCreators.open($('#app'), {api, toast, base: BASE, edit: editCreator, changed: creatorsChanged,
        active: () => state.view === 'creators'});
      return;
    }
    if (state.view === 'orders') {
      $('#hint').hidden = true;
      $('#app').classList.remove('editing');
      window.PDOrders.open($('#app'), {api, toast, active: () => state.view === 'orders'}, reference);
      return;
    }
    if (state.view === 'users') {
      $('#hint').hidden = true;
      $('#app').classList.remove('editing');
      window.PDUsers.open($('#app'), {api, toast, active: () => state.view === 'users'});
      return;
    }
    if (state.view === 'social') {
      $('#hint').hidden = true;
      $('#app').classList.remove('editing');
      window.PDSocialAdmin.open($('#app'), {api, toast, base: BASE, active: () => state.view === 'social'});
      return;
    }
    if (state.view === 'direct') {
      $('#hint').hidden = true;
      $('#app').classList.remove('editing');
      window.PDDirect.open($('#app'), {api, toast, active: () => state.view === 'direct'});
      return;
    }
    if (state.view === 'plans') {
      $('#hint').hidden = true;
      $('#app').classList.remove('editing');
      window.PDPlans.open($('#app'), {api, toast, active: () => state.view === 'plans'});
      return;
    }
    if (state.view === 'settlements') {
      $('#hint').hidden = true;
      $('#app').classList.remove('editing');
      window.PDSettlements.open($('#app'), {api, toast, active: () => state.view === 'settlements'});
      return;
    }
    if (state.view === 'stats') {
      $('#hint').hidden = true;
      $('#app').classList.remove('editing');
      window.PDStats.open($('#app'), {api, toast, active: () => state.view === 'stats'});
      return;
    }
    if (state.view === 'companion') {
      $('#hint').hidden = true;
      $('#app').classList.remove('editing');
      window.PDCompanion.open($('#app'), {api, toast, slug: state.slug, active: () => state.view === 'companion', page: () => state.content,
        visitor: () => window.PDPage.render(viewModel('visitor'), pageContext('visitor')), media: pageContext().mediaUrl, upload: file => uploadOne(file, 'private')});
      return;
    }
    const ctx = pageContext(), {editing} = ctx;
    const view = viewModel();
    state.drawing = true;   // removing the focused field blurs it: see onFieldBlur
    try { $('#app').innerHTML = window.PDPage.render(view, ctx); } finally { state.drawing = false; }
    $('#app').classList.toggle('editing', editing);
    $('#hint').hidden = !editing;
    if (editing) decorate();
  }

  const PLAIN_ONLY = (() => { const d = document.createElement('div'); d.contentEditable = 'plaintext-only'; return d.contentEditable === 'plaintext-only'; })();
  function decorate() {
    const root = $('#app');
    for (const el of $$('[data-field]', root)) {
      const kind = el.dataset.kind;
      el.classList.toggle('placeholder-text', el.textContent.includes('占位符'));
      el.contentEditable = kind === 'rich' ? 'true' : PLAIN_ONLY ? 'plaintext-only' : 'true';
      el.spellcheck = false;
      el.classList.add('editable');
      el.addEventListener('keydown', onFieldKey);
      el.addEventListener('input', onFieldInput);
      el.addEventListener('blur', onFieldBlur);
      el.addEventListener('paste', onPaste);
    }
    for (const slot of $$('[data-media-slot]', root)) {
      const path = slot.dataset.mediaSlot;
      const has = Boolean(getPath(path));
      const bar = document.createElement('div');
      bar.className = 'media-bar';
      bar.innerHTML = `<button type="button" data-edit="upload">${has ? '换图' : '上传图片'}</button>${has ? '<button type="button" data-edit="remove-media">移除</button>' : ''}`;
      bar.dataset.slot = path;
      bar.dataset.kind = slot.dataset.mediaKind;
      slot.classList.add('media-slot');
      slot.appendChild(bar);
    }
    const tags = $('[data-tags]', root);
    if (tags) {
      tags.insertAdjacentHTML('beforeend', '<li class="tag-add"><button type="button" data-edit="add-tag">+ 标签</button></li>');
    }

    for (const article of $$('[data-post-index]', root)) {
      const i = Number(article.dataset.postIndex);
      const post = state.content.posts[i];
      const bar = document.createElement('div');
      bar.className = 'post-tools';
      bar.innerHTML = `<button type="button" data-edit="toggle-lock" data-i="${i}" class="${post.locked ? 'on' : ''}">${post.locked ? '🔒 付费' : '🔓 公开'}</button>
        <button type="button" data-edit="toggle-pin" data-i="${i}" class="${post.pinned ? 'on' : ''}">${post.pinned ? '取消置顶' : '置顶'}</button>
        <button type="button" data-edit="toggle-hidden" data-i="${i}" class="${post.hidden ? 'on' : ''}">${esc(state.data.words[post.hidden ? 'show_button' : 'hide_button'])}</button>
        <button type="button" data-edit="schedule" data-i="${i}" class="${isOut(post) ? '' : 'on'}">${esc(state.content.schedule.button)}</button>
        <button type="button" data-edit="add-images" data-i="${i}">+ 图片（${post.items.filter(entry => !entry.video).length} 张）</button>
        <button type="button" data-edit="add-video" data-i="${i}">+ 视频（${post.items.filter(entry => entry.video).length} 个）</button>
        ${timed(post) ? '' : `<button type="button" data-edit="up" data-i="${i}" ${neighbour(i, -1) < 0 ? 'disabled' : ''} aria-label="上移">↑</button>
        <button type="button" data-edit="down" data-i="${i}" ${neighbour(i, 1) < 0 ? 'disabled' : ''} aria-label="下移">↓</button>`}
        <button type="button" data-edit="delete" data-i="${i}" class="danger">删除</button>`;
      article.prepend(bar);
    }
    for (const tile of $$('[data-tile]', root)) {
      const tools = document.createElement('div');
      tools.className = 'media-bar';
      const [pi, tj] = [tile.dataset.post, tile.dataset.tile];
      const post = state.content.posts[Number(pi)];
      const previewBtn = post.locked ? `<button type="button" data-edit="toggle-preview" data-i="${pi}" data-j="${tj}">${isPreview(post.items[Number(tj)]) ? '取消预览' : '设为预览'}</button>` : '';
      const video = post.items[Number(tj)]?.video;
      const status = state.data.videos[video]?.status;
      const first = !video ? `<button type="button" data-edit="replace-image" data-i="${pi}" data-j="${tj}">换图</button>`
        : status === 'ready' ? `<a href="${esc(BASE + '/api/videos/' + video)}" target="_blank" rel="noopener">播放</a><button type="button" data-edit="toggle-cover" data-video="${esc(video)}">${state.data.videos[video].cover == null ? '显示封面' : '隐藏封面'}</button><button type="button" data-edit="video-cover" data-video="${esc(video)}">换封面</button>`
        : status === 'failed' ? `<button type="button" data-edit="retry-video" data-video="${esc(video)}">重试</button>` : '';
      tools.innerHTML = `${first}<button type="button" data-edit="remove-image" data-i="${pi}" data-j="${tj}">移除</button>${previewBtn}`;
      tile.classList.add('media-slot');
      tile.appendChild(tools);
    }
    $('[data-posts]', root)?.insertAdjacentHTML('afterend', '<div class="add-post"><button type="button" class="btn btn-ghost" data-edit="add-post">+ 新动态</button></div>');
  }
  function getPath(path) { return path.split('.').reduce((node, key) => node?.[key], state.content); }

  // ---- inline text ---------------------------------------------------------
  function fieldValue(el) {
    if (el.dataset.kind === 'rich') return el.innerHTML.replace(/&nbsp;/g, ' ');
    return el.innerText.replace(/\s+/g, ' ').trim();
  }
  function onFieldKey(event) {
    const el = event.currentTarget;
    if (event.key === 'Enter' && el.dataset.kind !== 'rich') { event.preventDefault(); el.blur(); }
    if (el.dataset.kind === 'rich' && (event.metaKey || event.ctrlKey) && ['b', 'i'].includes(event.key.toLowerCase())) {
      event.preventDefault();
      document.execCommand(event.key.toLowerCase() === 'b' ? 'bold' : 'italic');
      onFieldInput(event);
    }
  }
  function onFieldInput(event) {
    const el = event.currentTarget;
    if (el.dataset.kind === 'price') { setDirty(true); return; } // parsed on blur
    setPath(el.dataset.field, fieldValue(el));
    el.classList.toggle('placeholder-text', el.textContent.includes('占位符'));
    setDirty(true);
  }
  function onFieldBlur(event) {
    const el = event.currentTarget;
    if (el.dataset.kind === 'price') {
      // price_cents (unlock WeChat; empty = not priced yet) or content_price_cents (unlock content; empty = not offered)
      const path = el.dataset.pricePath || 'price_cents';
      const raw = el.innerText.replace(/[¥,\s]/g, '');
      if (!raw) {   // no main price: allowed until the creator is active (the server checks)
        if (state.content[path] != null) { state.content[path] = null; setDirty(true); }
        el.textContent = '';
        return;
      }
      const value = Number(raw);
      const cents = Math.round(value * 100);
      if (!Number.isFinite(value) || cents < 1 || cents > 100000000) {
        toast('价格请填写 0.01 到 1000000 之间的数字。', true);
        el.textContent = state.content[path] ? yuan(state.content[path]) : '';
        return;
      }
      if (cents !== state.content[path]) { state.content[path] = cents; setDirty(true); }
      el.textContent = yuan(cents);
      return;
    }
    // Blurred by a redraw: the content may already be the server's copy, where this position is another item.
    if (state.drawing) return;
    if (el.dataset.field.startsWith('profile.tags.') && !fieldValue(el)) {
      state.content.profile.tags = state.content.profile.tags.filter(Boolean);
      setDirty(true);
      draw();
    }
    if (el.dataset.field.startsWith('profile.highlights.')) {
      const parts = el.dataset.field.split('.');
      const idx = Number(parts[2]), key = parts[3];
      const hl = state.content.profile.highlights;
      if (hl && hl[idx] && key === 'title' && !fieldValue(el)) {
        hl.splice(idx, 1);
        setDirty(true);
        draw();
      }
    }
  }
  // Paste as plain text: formatting from other sites never reaches the page.
  function onPaste(event) {
    event.preventDefault();
    const text = (event.clipboardData || window.clipboardData).getData('text/plain');
    document.execCommand('insertText', false, text);
  }

  function showView(view, reference) {
    state.view = view;
    $$('.seg [data-view]').forEach(b => b.classList.toggle('is-on', b.dataset.view === view));
    window.scrollTo(0, 0);
    draw(reference);
  }

  // ---- structural edits ----------------------------------------------------
  document.addEventListener('click', async event => {
    const viewBtn = event.target.closest('[data-view]');
    if (viewBtn) {
      if (state.view === 'ab' && viewBtn.dataset.view !== 'ab' && window.PDAb.isDirty() && !state.switchArmed) {
        state.switchArmed = true;
        toast('A/B 页面有未保存的修改，再点一次将放弃这些修改。', true);
        return;
      }
      state.switchArmed = false;
      showView(viewBtn.dataset.view);
      return;
    }
    const {openOrder} = event.target.closest('[data-open-order]')?.dataset || {};   // an order number in any tab
    if (openOrder) { showView('orders', openOrder); return; }
    const target = event.target.closest('[data-edit]');
    if (!target || !$('#app').contains(target)) {
      // In edit mode, page buttons (purchase, lightbox…) do nothing.
      if (event.target.closest('#app [data-action]') && !event.target.closest('[contenteditable]')) event.preventDefault();
      return;
    }
    event.preventDefault();
    const action = target.dataset.edit;
    const i = Number(target.dataset.i);
    const posts = state.content.posts;
    if (action === 'upload') {
      const bar = target.closest('.media-bar');
      chooseFiles({path: bar.dataset.slot, kind: bar.dataset.kind});
      return;
    }
    if (action === 'add-images' || action === 'replace-image') {
      // Uploads follow the post: public in a free post, buyers-only in a locked one.
      const kind = posts[i].locked ? 'private' : 'public';
      chooseFiles(action === 'add-images' ? {post: i, kind} : {post: i, tile: Number(target.dataset.j), kind}, action === 'add-images');
      return;
    }
    if (action === 'schedule') { openScheduleWindow(i); return; }
    if (action === 'add-video') { openVideoWindow(i); return; }
    if (action === 'video-cover') { chooseFiles({cover: target.dataset.video}); return; }
    if (action === 'toggle-cover') {
      const video = state.data.videos[target.dataset.video];
      try {
        const {cover} = await api('/api/videos/' + encodeURIComponent(target.dataset.video) + '/cover', {method: 'PUT', body: {show: video.cover == null}});
        video.cover = cover;
        draw();
        toast(cover == null ? '封面已隐藏，访客只看到模糊背景。立即生效，无需保存。' : '封面已显示。立即生效，无需保存。');
      } catch (error) { toast(error.message, true); }
      return;
    }
    if (action === 'retry-video') {
      try {
        await api('/api/videos/' + encodeURIComponent(target.dataset.video) + '/retry', {method: 'POST'});
        state.data.videos[target.dataset.video].status = 'processing';
        draw();
        watchVideos();
      } catch (error) { toast(error.message, true); }
      return;
    }
    if (action === 'remove-media') setPath(target.closest('.media-bar').dataset.slot, null);
    else if (action === 'add-tag') {
      if (state.content.profile.tags.length >= 12) { toast('标签最多 12 个。', true); return; }
      state.content.profile.tags.push('#新标签');
    }
    else if (action === 'add-highlight') {
      const hl = state.content.profile.highlights || (state.content.profile.highlights = []);
      if (hl.length >= 4) { toast('卖点徽章最多 4 个。', true); return; }
      hl.push({icon: 'tag', title: '新卖点', sub: ''});
    }
    else if (action === 'swap-highlight-icon') {   // the next one, round and round
      const badge = state.content.profile.highlights[i], names = Object.keys(window.PDPage.badgeIcons);
      badge.icon = names[(names.indexOf(badge.icon) + 1) % names.length];
    }
    else if (action === 'toggle-highlights') state.content.profile.highlights_on = state.content.profile.highlights_on === false;
    else if (action === 'toggle-offer') state.content.offer.on = state.content.offer.on === false;
    else if (action === 'remove-highlight') {
      (state.content.profile.highlights || []).splice(i, 1);
    }
    else if (action === 'remove-image') posts[i].items.splice(Number(target.dataset.j), 1);
    else if (action === 'toggle-preview') {
      const j = Number(target.dataset.j);
      posts[i].items[j] = togglePreview(posts[i].items[j]);
    }
    else if (action === 'toggle-lock') {
      const post = posts[i];
      const preview = new Set(state.data.collection.items.filter(x => x.is_preview).map(x => x.id));
      if (post.items.some(entry => entry && typeof entry === 'object' && (entry.media || entry.video))) {
        toast('先移除这条动态里上传的图片和视频，切换后再重新上传：付费动态的内容只有买家能看到。', true);
        return;
      }
      if (post.locked && post.items.some(entry => !preview.has(itemId(entry)))) {
        toast('这条动态里有付费图片。先移除它们，才能改成公开。', true);
        return;
      }
      if (post.locked) post.items = post.items.map(itemId);   // free posts have no preview marks
      post.locked = !post.locked;
    }
    else if (action === 'toggle-pin') {   // one at most: pinning a post unpins the other
      const pin = !posts[i].pinned;
      for (const post of posts) post.pinned = false;
      posts[i].pinned = pin;
    }
    else if (action === 'toggle-hidden') {
      posts[i].hidden = !posts[i].hidden;
      toast(state.data.words.hide_save);
    }
    else if (action === 'up' || action === 'down') {
      const j = neighbour(i, action === 'up' ? -1 : 1);
      if (j < 0) return;
      [posts[i], posts[j]] = [posts[j], posts[i]];
    }
    else if (action === 'delete') {
      if (target.dataset.armed !== '1') { target.dataset.armed = '1'; target.textContent = '确认删除'; return; }
      posts.splice(i, 1);
    }
    else if (action === 'add-post') {
      if (posts.length >= 50) { toast('动态最多 50 条。', true); return; }
      posts.unshift({id: '', time: '刚刚', text: '新动态', locked: true, hidden_text: '', items: []});
    }
    else return;
    setDirty(true);
    draw();
  });

  function chooseFiles(slot, many = false) {
    state.uploadSlot = slot;
    const input = $('#fileInput');
    input.multiple = many;
    input.value = '';
    input.click();
  }
  async function uploadOne(file, kind) {
    if (file.size > 5 * 1024 * 1024) throw new Error(`${file.name}：图片不能超过 5 MB。`);
    const result = await api(`/api/uploads?slug=${encodeURIComponent(state.slug)}&kind=${kind}`, {method: 'POST', raw: file, contentType: file.type});
    return result.id;
  }
  $('#fileInput').addEventListener('change', async event => {
    const slot = state.uploadSlot;
    let files = [...event.target.files];
    if (!files.length || !slot) return;
    if (slot.cover) { await replaceCover(slot.cover, files[0]); return; }
    const post = slot.post === undefined ? null : state.content.posts[slot.post];
    toast('正在上传…');
    let done = 0;
    try {
      for (const file of files) {
        const id = await uploadOne(file, slot.kind);
        if (!post) setPath(slot.path, id);
        else {
          const replacing = slot.tile !== undefined;
          const preview = replacing && isPreview(post.items[slot.tile]);
          post.items[replacing ? slot.tile : post.items.length] = preview ? {media: id, preview: true} : {media: id};
        }
        done += 1;
      }
      toast(slot.kind === 'private' ? '已上传，买家付款后才能看到。要给所有人看，请点「设为预览」。保存后生效。' : '已上传，保存后生效。');
    } catch (error) { toast(error.message, true); }
    if (done) { setDirty(true); draw(); }
  });

  // ---- publishing time -----------------------------------------------------
  // The window works in Beijing time, like the statistics, wherever the admin is.
  let scheduling = 0;
  const HALF_HOUR = 1800;   // the server looks for due posts at :00 and :30 (page.py LOOK_EVERY)
  const JUST_NOW = '刚刚';   // the label a new post starts with
  const timeLabel = seconds => seconds ? beijing(seconds).slice(5) : JUST_NOW;
  function openScheduleWindow(i) {
    scheduling = i;
    const post = state.content.posts[i], words = state.content.schedule;
    $('#scheduleTitle').textContent = words.title;
    $('#scheduleText').textContent = words.text;
    for (const name of ['save', 'now', 'cancel']) $(`[data-edit-schedule="${name}"]`).textContent = words[name];
    $('[data-edit-schedule="now"]').hidden = isOut(post);
    $('#scheduleMessage').textContent = '';
    const nextHour = (Math.floor(Date.now() / 3600000) + 1) * 3600;
    $('#scheduleAt').value = beijing(isOut(post) ? nextHour : post.publish_at).replace(' ', 'T');
    $('#scheduleDialog').showModal();
  }
  document.addEventListener('click', event => {
    const button = event.target.closest('[data-edit-schedule]');
    if (!button) return;
    if (button.dataset.editSchedule !== 'cancel') {
      const post = state.content.posts[scheduling];
      let at = null;
      if (button.dataset.editSchedule === 'save') {
        at = Date.parse($('#scheduleAt').value + ':00+08:00') / 1000;
        if (!(at > Date.now() / 1000)) { $('#scheduleMessage').textContent = '请选择一个还没到的时间。'; return; }
        if (at % HALF_HOUR) { $('#scheduleMessage').textContent = '请选整点或半点，例如 20:00 或 20:30。'; return; }
      }
      // The label follows the time until the admin writes their own.
      if (['', JUST_NOW, timeLabel(post.publish_at)].includes(post.time || '')) post.time = timeLabel(at);
      post.publish_at = at;
      post.waiting = at !== null;
      setDirty(true);
      draw();
      toast(at ? `将在 ${beijing(at)} 发布。保存后生效。` : '保存后立即发布。');
    }
    $('#scheduleDialog').close();
  });

  // ---- videos --------------------------------------------------------------
  // One at a time through a small window that states the limits. fetch() cannot report
  // upload progress, so this one request uses XMLHttpRequest.
  const upload = {post: 0, request: null};
  function videoMessage(text, error = false) {
    $('#videoMessage').textContent = text;
    $('#videoMessage').classList.toggle('error', error);
  }
  function openVideoWindow(post) {
    upload.post = post;
    $('#videoLimits').textContent = state.data.video_limits.text;
    videoMessage('');
    uploading(false);
    $('#videoDialog').showModal();
  }
  function uploading(on) {
    $('#videoProgress').hidden = !on;
    $('#videoProgress').value = 0;
    $('#videoChoose').disabled = on;
  }
  $('#videoDialog').addEventListener('close', () => { upload.request?.abort(); upload.request = null; });
  document.addEventListener('click', event => {
    const button = event.target.closest('[data-edit-video]');
    if (!button) return;
    if (button.dataset.editVideo === 'cancel') $('#videoDialog').close();
    else { $('#videoInput').value = ''; $('#videoInput').click(); }
  });
  // Length in seconds, or null when this browser cannot read the format (the server checks again).
  function videoSeconds(file) {
    return new Promise(resolve => {
      const url = URL.createObjectURL(file);
      const probe = document.createElement('video');
      const done = seconds => { URL.revokeObjectURL(url); resolve(seconds); };
      probe.preload = 'metadata';
      probe.onloadedmetadata = () => done(Number.isFinite(probe.duration) ? probe.duration : null);
      probe.onerror = () => done(null);
      probe.src = url;
    });
  }
  function sendVideo(file, kind) {
    return new Promise((resolve, reject) => {
      const request = upload.request = new XMLHttpRequest();
      request.open('POST', `${BASE}/api/videos?slug=${encodeURIComponent(state.slug)}&kind=${kind}`);
      request.setRequestHeader('X-CSRF-Token', state.csrf);
      request.setRequestHeader('Content-Type', 'application/octet-stream');
      request.upload.onprogress = event => {
        if (!event.lengthComputable) return;
        const percent = Math.round(event.loaded / event.total * 100);
        $('#videoProgress').value = percent;
        videoMessage(percent < 100 ? `正在上传 ${percent}%` : '正在检查视频…');
      };
      request.onload = () => {
        let result = {};
        try { result = JSON.parse(request.responseText); } catch { /* nginx's own error page */ }
        if (request.status === 200) resolve(result.id);
        else reject(new Error(typeof result.detail === 'string' ? result.detail : request.status === 413 ? '视频太大，服务器没有接收。' : '上传失败，请重试。'));
      };
      request.onerror = () => reject(new Error('网络连接失败，请重试。'));
      request.onabort = () => resolve(null);
      request.send(file);
    });
  }
  $('#videoInput').addEventListener('change', async event => {
    const file = event.target.files[0];
    if (!file) return;
    const limits = state.data.video_limits;
    const post = state.content.posts[upload.post];
    if (file.size > limits.bytes) { videoMessage('这个视频超过 200 MB，请先压缩或剪短。', true); return; }
    uploading(true);
    videoMessage('正在读取视频…');
    try {
      const seconds = await videoSeconds(file);
      if (!$('#videoDialog').open) return;
      if (seconds > limits.seconds) throw new Error(`视频最长 60 秒，这个有 ${Math.round(seconds)} 秒。`);
      const id = await sendVideo(file, post.locked ? 'private' : 'public');
      if (!id) return;   // cancelled
      upload.request = null;
      state.data.videos[id] = {status: 'processing', seconds: Math.round(seconds || 0)};
      post.items.push({video: id});
      $('#videoDialog').close();
      setDirty(true);
      draw();
      watchVideos();
      toast('已上传，正在转换。记得保存。');
    } catch (error) { uploading(false); videoMessage(error.message, true); }
  });
  // Unlike page edits this is live at once: a cover belongs to the video, not to the page's text.
  async function replaceCover(id, file) {
    try {
      if (file.size > 5 * 1024 * 1024) throw new Error('图片不能超过 5 MB。');
      toast('正在上传封面…');
      const {cover} = await api('/api/videos/' + encodeURIComponent(id) + '/poster', {method: 'POST', raw: file, contentType: file.type});
      state.data.videos[id].cover = cover;
      draw();
      toast('封面已更换，立即生效，无需保存。');
    } catch (error) { toast(error.message, true); }
  }
  // Ask every few seconds while something is converting. Redrawing would take the caret away
  // from someone typing, so it waits until they are done.
  let videoTimer = null;
  const converting = () => Object.values(state.data.videos).some(v => v.status === 'processing');
  function watchVideos() {
    clearTimeout(videoTimer);
    if (converting()) videoTimer = setTimeout(checkVideos, 3000);
  }
  async function checkVideos() {
    const slug = state.slug;
    if (!document.activeElement?.isContentEditable) {
      try {
        const {videos} = await api('/api/videos?slug=' + encodeURIComponent(slug));
        if (slug !== state.slug) return;   // another page was opened; it watches its own
        const changed = Object.keys(videos).some(id => videos[id].status !== state.data.videos[id]?.status);
        state.data.videos = {...state.data.videos, ...videos};
        if (changed && ['edit', 'visitor', 'content', 'buyer'].includes(state.view)) draw();
      } catch { /* try again at the next tick */ }
    }
    watchVideos();
  }

  boot();
})();
