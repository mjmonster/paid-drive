/* Inline (WYSIWYG) page editor. Renders the same page as visitors see (render.js),
 * makes its text editable in place, swaps images on click, and manages posts.
 * Nothing is live until 保存: the server validates and sanitises every save. */
(() => {
  'use strict';
  const BASE = document.getElementById('editorScript').dataset.base;
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const {esc, yuan} = window.PDPage;
  const state = {csrf: '', slug: '', data: null, content: null, view: 'edit', dirty: false, switchArmed: false, uploadSlot: null};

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
  async function openEditor(slug) {
    const data = await api('/api/page' + (slug ? '?slug=' + encodeURIComponent(slug) : ''));
    state.data = data;
    state.slug = data.collection.slug;
    state.content = structuredClone(data.content);
    const select = $('#collectionSelect');
    select.innerHTML = data.collections.map(c => `<option value="${esc(c.slug)}">${esc(c.title)}</option>`).join('');
    select.value = state.slug;
    select.hidden = data.collections.length < 2;
    $('#openPublic').href = '/c/' + encodeURIComponent(state.slug);
    $('#editor').hidden = false;
    setDirty(false);
    draw();
  }
  $('#collectionSelect').addEventListener('change', async event => {
    if (state.dirty && !state.switchArmed) {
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
      const result = await api('/api/page?slug=' + encodeURIComponent(state.slug), {method: 'PUT', body: {content: state.content}});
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
  window.addEventListener('beforeunload', event => { if (state.dirty) { event.preventDefault(); event.returnValue = ''; } });
  document.addEventListener('keydown', event => {
    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 's') { event.preventDefault(); if (state.dirty) $('#saveBtn').click(); }
  });

  // ---- drawing -------------------------------------------------------------
  function items() { return new Map(state.data.collection.items.map(i => [i.id, i])); }
  function viewModel() {
    const c = state.content;
    const view = structuredClone(c);
    view.payer_count = c.offer.show_count ? state.data.payer_count : null;
    if (state.view !== 'edit') view.offer.count_text = (c.offer.count_text || '').replace('{n}', state.data.payer_count.toLocaleString('en-US'));
    if (state.view === 'visitor') {
      view.contact = null;
      for (const post of view.posts) if (post.locked) { post.locked_count = post.items.length; post.items = []; delete post.hidden_text; }
    }
    return view;
  }
  function draw() {
    const map = items();
    const editing = state.view === 'edit';
    const ctx = {
      editing, unlocked: state.view !== 'visitor', pending: false,
      mediaUrl: id => BASE + '/api/page-media/' + encodeURIComponent(id),
      item: id => map.get(id), itemUrl: id => map.get(id)?.url || '',
    };
    const view = viewModel();
    $('#app').innerHTML = window.PDPage.render(view, ctx);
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
      bar.innerHTML = `<button type="button" data-edit="toggle-lock" data-i="${i}" class="${post.locked ? 'on' : ''}">${post.locked ? '🔒 付费' : '🔓 免费'}</button>
        <button type="button" data-edit="pick" data-i="${i}">图片 ${post.items.length}/9</button>
        <button type="button" data-edit="up" data-i="${i}" ${i === 0 ? 'disabled' : ''} aria-label="上移">↑</button>
        <button type="button" data-edit="down" data-i="${i}" ${i === state.content.posts.length - 1 ? 'disabled' : ''} aria-label="下移">↓</button>
        <button type="button" data-edit="delete" data-i="${i}" class="danger">删除</button>`;
      article.prepend(bar);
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
      const value = Number(el.innerText.replace(/[¥,\s]/g, ''));
      const cents = Math.round(value * 100);
      if (!Number.isFinite(value) || cents < 1 || cents > 100000000) {
        toast('价格请填写 0.01 到 1000000 之间的数字。', true);
        el.textContent = yuan(state.content.price_cents);
        return;
      }
      if (cents !== state.content.price_cents) { state.content.price_cents = cents; setDirty(true); }
      el.textContent = yuan(cents);
      return;
    }
    if (el.dataset.field.startsWith('profile.tags.') && !fieldValue(el)) {
      state.content.profile.tags = state.content.profile.tags.filter(Boolean);
      setDirty(true);
      draw();
    }
  }
  // Paste as plain text: formatting from other sites never reaches the page.
  function onPaste(event) {
    event.preventDefault();
    const text = (event.clipboardData || window.clipboardData).getData('text/plain');
    document.execCommand('insertText', false, text);
  }

  // ---- structural edits ----------------------------------------------------
  document.addEventListener('click', async event => {
    const viewBtn = event.target.closest('[data-view]');
    if (viewBtn) {
      state.view = viewBtn.dataset.view;
      $$('[data-view]').forEach(b => b.classList.toggle('is-on', b === viewBtn));
      draw();
      return;
    }
    const target = event.target.closest('[data-edit]');
    if (!target || !$('#app').contains(target) && !$('#picker').contains(target)) {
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
      state.uploadSlot = {path: bar.dataset.slot, kind: bar.dataset.kind};
      $('#fileInput').value = '';
      $('#fileInput').click();
      return;
    }
    if (action === 'remove-media') setPath(target.closest('.media-bar').dataset.slot, null);
    else if (action === 'add-tag') {
      if (state.content.profile.tags.length >= 12) { toast('标签最多 12 个。', true); return; }
      state.content.profile.tags.push('#新标签');
    }
    else if (action === 'toggle-lock') {
      const post = posts[i];
      const preview = new Set(state.data.collection.items.filter(x => x.is_preview).map(x => x.id));
      if (post.locked && post.items.some(id => !preview.has(id))) {
        toast('这条动态里有付费图片。先在「图片」里移除它们，才能改成免费。', true);
        return;
      }
      post.locked = !post.locked;
    }
    else if (action === 'up' && i > 0) [posts[i - 1], posts[i]] = [posts[i], posts[i - 1]];
    else if (action === 'down' && i < posts.length - 1) [posts[i + 1], posts[i]] = [posts[i], posts[i + 1]];
    else if (action === 'delete') {
      if (target.dataset.armed !== '1') { target.dataset.armed = '1'; target.textContent = '确认删除'; return; }
      posts.splice(i, 1);
    }
    else if (action === 'add-post') {
      if (posts.length >= 50) { toast('动态最多 50 条。', true); return; }
      posts.unshift({id: '', time: '刚刚', text: '新动态', locked: true, hidden_text: '', items: []});
    }
    else if (action === 'pick') { openPicker(i); return; }
    else if (action === 'picker-done') { applyPicker(); return; }
    else if (action === 'picker-close') { $('#picker').close(); return; }
    else return;
    setDirty(true);
    draw();
  });

  $('#fileInput').addEventListener('change', async event => {
    const file = event.target.files[0];
    const slot = state.uploadSlot;
    if (!file || !slot) return;
    if (file.size > 4 * 1024 * 1024) { toast('图片不能超过 4 MB。', true); return; }
    toast('正在上传…');
    try {
      const result = await api(`/api/uploads?slug=${encodeURIComponent(state.slug)}&kind=${slot.kind}`, {method: 'POST', raw: file, contentType: file.type});
      setPath(slot.path, result.id);
      setDirty(true);
      draw();
      toast(slot.kind === 'private' ? '已上传，买家付款后才能看到。保存后生效。' : '已上传，保存后生效。');
    } catch (error) { toast(error.message, true); }
  });

  // ---- image picker for a post --------------------------------------------
  function openPicker(index) {
    const post = state.content.posts[index];
    const chosen = new Set(post.items);
    const list = state.data.collection.items.map(item => {
      const disabled = !post.locked && !item.is_preview;
      return `<label class="pick ${disabled ? 'disabled' : ''}"><input type="checkbox" value="${esc(item.id)}" ${chosen.has(item.id) ? 'checked' : ''} ${disabled ? 'disabled' : ''}>
        <img src="${esc(item.url)}" alt="" loading="lazy"><span>${esc(item.title)}${item.is_preview ? ' · 免费预览' : ''}</span></label>`;
    }).join('');
    $('#pickerContent').innerHTML = `<div class="modal-panel picker-panel" data-index="${index}">
      <button class="modal-x" type="button" data-edit="picker-close" aria-label="关闭">✕</button>
      <h3 class="m-title" id="pickerTitle">选择图片（最多 9 张）</h3>
      <p class="m-sub">${post.locked ? '这是付费动态：付款后才能看到这些图片。' : '这是免费动态：只能选免费预览图片。付费图片请放进上锁的动态。'}</p>
      <div class="pick-grid">${list}</div>
      <button class="btn btn-primary btn-block" type="button" data-edit="picker-done">完成</button></div>`;
    $('#picker').showModal();
  }
  function applyPicker() {
    const panel = $('.picker-panel');
    const index = Number(panel.dataset.index);
    const post = state.content.posts[index];
    const checked = $$('input:checked', panel).map(input => input.value);
    if (checked.length > 9) { toast('每条动态最多 9 张。', true); return; }
    const kept = post.items.filter(id => checked.includes(id));
    post.items = [...kept, ...checked.filter(id => !kept.includes(id))]; // keep existing order, append new picks
    $('#picker').close();
    setDirty(true);
    draw();
  }
  document.addEventListener('click', event => {
    const picker = $('#picker');
    if (event.target === picker) picker.close();
  });

  boot();
})();
