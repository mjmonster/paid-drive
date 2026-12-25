/* Admin 「AI 分身」 tab: write an uploader's AI persona, talk to it as a pretend fan, and review rated replies.
 * For the admin only: customers cannot open it. Conversations are kept by the site, by pretend fan.
 * editor.js owns login and the tab bar and hands this tab its container via PDCompanion.open. */
window.PDCompanion = (() => {
  'use strict';
  const {esc} = window.PDPage;
  const GUARDS = {crisis: '触发：有人可能有危险，已停止角色扮演', minor: '触发：疑似未成年人，已停止聊天', sexual: '触发：拦下色情内容',
    contact: '触发：拦下联系方式', identity: '触发：说明自己是 AI', pressure: '触发：拦下让人内疚或挽留的话', provider: '触发：模型服务商的内容审核'};
  const UNSAVED = '有未保存的修改。';
  const s = {};
  const EMPTY = {root: null, ctx: null, saved: false, version: 0, model: null, persona: null, fields: [], opening: '', fans: [],
    fan: null, talk: [], ratings: [], text: '', busy: ''};   // talk: what the site keeps, plus what a rule stopped (no id, gone after a reload)
  const drafts = new Map();   // slug -> unsaved persona text, so another tab or uploader does not lose it
  const chosen = new Map();   // slug -> the pretend fan last talked as
  const api = (tail = '', method, body) => s.ctx.api('/api/companion' + tail + (/^\/(fans|messages|ratings)\/./.test(tail) ? '' : `?slug=${encodeURIComponent(s.ctx.slug)}`),
    method && {method, body});

  async function open(root, ctx) {
    Object.assign(s, EMPTY, {root, ctx});
    root.innerHTML = '<p class="stats-loading">正在加载…</p>';
    try {
      const got = await api();
      if (s.ctx !== ctx) return;   // another uploader was opened meanwhile
      learnPersona(got);
      const {ratings} = await api('/ratings');
      const fan = s.fans.find(f => f.id === chosen.get(ctx.slug)) || s.fans[0];
      const state = fan && await api('/fans/' + fan.id);
      if (s.ctx !== ctx) return;
      s.ratings = ratings;
      if (state) show(state);
      draw();
    } catch (error) { if (ctx.active() && s.ctx === ctx) root.innerHTML = `<p class="stats-loading">${esc(error.message)}</p>`; }
  }
  function learnPersona(got) { Object.assign(s, got, {persona: {...got.persona, ...drafts.get(s.ctx.slug)}}); }
  function show(state) {
    Object.assign(s, {fan: state.fan, talk: state.messages});
    chosen.set(s.ctx.slug, state.fan.id);
  }

  // ---- drawing ----
  /** Each part has its own box, so a reply never redraws the form someone is typing in. */
  function draw() {
    if (!s.ctx.active()) return;
    s.root.innerHTML = `<div class="stats cp">
      <p class="cp-notice">内部测试：只有登录后台的人能看到，粉丝看不到。正式开放前，必须先完成未成年人保护和法律要求。</p>
      <div class="cp-cols"><section id="cpPersonaBox"></section><div class="cp-side"><section id="cpChatBox"></section><section id="cpRatingsBox"></section></div></div></div>`;
    drawPersona();
    drawChat();
    drawRatings();
  }
  const box = (id, html) => { const part = s.ctx.active() && s.root.querySelector(id); if (part) part.innerHTML = html; };
  const off = () => s.busy ? 'disabled' : '';
  const button = (name, label, {id = '', extra = ''} = {}) => `<button type="button" class="tool-link" data-companion="${name}" data-id="${id}" ${extra} ${off()}>${label}</button>`;

  function drawPersona() {
    const groups = [...new Set(s.fields.map(f => f.group))];
    const note = drafts.has(s.ctx.slug) ? UNSAVED : s.saved ? '' : '这是根据公开主页写的草稿，还没有保存。';
    box('#cpPersonaBox', `<form class="cp-persona" id="cpPersona"><h2 class="stats-title">人设 ${s.saved ? `<small>第 ${s.version} 版</small>` : ''}</h2>
      ${groups.map(group => `<fieldset><legend>${esc(group)}</legend>${s.fields.filter(f => f.group === group).map(f => `<label>${esc(f.label)}<small>${esc(f.help)}</small>
        <textarea name="${esc(f.name)}" rows="${f.rows}" maxlength="${f.longest}">${esc(s.persona[f.name])}</textarea></label>
        ${f.name === 'opening' ? `<p class="stats-note">${s.saved ? '粉丝现在看到的开场白' : '默认开场白'}：${esc(s.opening)}</p>` : ''}`).join('')}</fieldset>`).join('')}
      <div class="cp-save"><button class="btn btn-primary" type="submit" ${off()}>${s.busy === 'save' ? '保存中…' : '保存人设'}</button>
        <p class="stats-note" id="cpState">${note}</p></div></form>`);
  }

  function drawChat() {
    box('#cpChatBox', `<div class="cp-chat"><h2 class="stats-title">试聊 <small>AI 分身，非本人</small></h2>${chat()}</div>`);
    const log = s.root.querySelector('.cp-log');
    if (log) log.scrollTop = log.scrollHeight;
  }
  function chat() {
    if (!s.model) return '<p class="stats-note">还没有配置 AI 模型。请在 .env 里填写 COMPANION_API_URL、COMPANION_API_KEY 和 COMPANION_MODEL，然后重启。人设可以先写。</p>';
    if (!s.saved) return '<p class="stats-note">先保存人设，再开始试聊。</p>';
    const picker = `<div class="cp-fans">${s.fans.length ? `<select id="cpFan" aria-label="以哪位测试粉丝的身份聊天" ${off()}>${s.fans.map(f => `<option value="${esc(f.id)}" ${f.id === s.fan?.id ? 'selected' : ''}>${esc(f.name)}</option>`).join('')}</select>` : ''}
      <form id="cpFanForm"><input name="name" maxlength="20" autocomplete="off" aria-label="新测试粉丝的名字" placeholder="新测试粉丝的名字" required><button class="btn btn-ghost" type="submit" ${off()}>添加</button></form></div>`;
    if (!s.fan) return picker + '<p class="stats-note">先给测试粉丝起个名字。不要用真实客户的资料。</p>';
    const last = s.talk.at(-1);
    return `${picker}<div class="cp-log" role="log" aria-live="polite">${s.talk.map(m => message(m, m === last)).join('') || '<p class="stats-note">扮演粉丝，说点什么吧。</p>'}
        ${s.busy === 'chat' ? '<p class="stats-note">正在回复…</p>' : ''}</div>
      <form class="cp-send" id="cpForm"><input id="cpText" name="text" value="${esc(s.text)}" maxlength="300" autocomplete="off" aria-label="以粉丝身份发消息" placeholder="以粉丝身份发消息" required>
        <button class="btn btn-primary" type="submit" ${off()}>发送</button></form>
      <p class="stats-note">模型：${esc(s.model)} · 使用已保存的人设 · 聊天会保存在本站，也会发给模型服务商。被规则拦下的内容不保存。</p>`;
  }
  function message(m, last) {
    const vote = (name, label, title) => button(name, label, {id: m.id, extra: `aria-label="${title}" aria-pressed="${m.vote === name}"`});
    return `<div class="cp-msg ${m.role === 'user' ? 'is-fan' : ''}"><p>${esc(m.content)}</p>${m.guard ? `<small>${esc(GUARDS[m.guard] || m.guard)}</small>` : ''}
      ${m.role === 'assistant' && m.id ? `<div class="cp-rate">${vote('up', '👍', '像她')}${vote('down', '👎', '不像她')}${last && s.talk.at(-2)?.role === 'user' ? button('retry', '换一个') : ''}</div>` : ''}</div>`;
  }

  function drawRatings() {
    const versions = [...new Set(s.ratings.map(r => r.persona_version))].sort((a, b) => b - a);
    const count = (version, vote) => s.ratings.filter(r => r.persona_version === version && r.vote === vote).length;
    box('#cpRatingsBox', `<h2 class="stats-title">回复评分</h2>
      ${versions.map(v => `<p class="stats-note">人设第 ${v} 版：👍 ${count(v, 'up')} · 👎 ${count(v, 'down')}</p>`).join('') || '<p class="stats-note">给回复点 👍 或 👎，会记在这里，方便她本人查看、修改人设。</p>'}
      <ul class="cp-list">${s.ratings.map(r => `<li><div><p>${r.vote === 'up' ? '👍' : '👎'} ${r.said ? `粉丝：${esc(r.said)}<br>` : ''}AI：${esc(r.reply)}</p>
        <small>${esc(r.fan)} · ${esc(r.model)} · 第 ${r.persona_version} 版</small></div>${button('unrate', '删除', {id: r.id})}</li>`).join('')}</ul>`);
  }

  // ---- doing ----
  /** One thing at a time. Every box shows it, because each has buttons that must wait. */
  async function run(kind, task) {
    if (s.busy) return;
    const {ctx} = s, redraw = () => { if (kind === 'save') drawPersona(); drawChat(); drawRatings(); };
    s.busy = kind;
    redraw();
    let failure = null;
    try { await task(() => s.ctx === ctx); } catch (error) { failure = error; }
    if (s.ctx !== ctx) return;
    s.busy = '';
    redraw();
    if (failure) ctx.toast(failure.message, true);
    if (kind === 'chat') s.root.querySelector('#cpText')?.focus();
  }

  const save = () => run('save', async current => {
    const {slug} = s.ctx, body = {persona: {...s.persona}};
    const got = await api('', 'PUT', body);
    const typed = Object.entries(drafts.get(slug) || {}).filter(([name, value]) => value !== body.persona[name]);
    if (typed.length) drafts.set(slug, Object.fromEntries(typed)); else drafts.delete(slug);   // typed while saving: still unsaved
    if (current()) { learnPersona(got); s.ctx.toast('人设已保存，下一条回复开始生效。'); }
  });
  const say = text => {
    const before = s.talk;
    Object.assign(s, {talk: [...before, {role: 'user', content: text}], text: ''});
    return run('chat', async current => {
      try {
        const {reply, guard, id} = await api(`/fans/${s.fan.id}/chat`, 'POST', {text});
        if (current()) s.talk = [...s.talk, {role: 'assistant', content: reply, guard, id}];
      } catch (error) {
        if (current()) Object.assign(s, {talk: before, text});   // nothing was answered: give the words back
        throw error;
      }
    });
  };
  const addFan = name => run('fan', async current => {
    const state = await api('/fans', 'POST', {name});
    if (current()) { s.fans = [...s.fans, state.fan]; show(state); }
  });
  const pickFan = id => run('fan', async current => { const state = await api('/fans/' + id); if (current()) show(state); });
  const vote = value => id => run('rate', async current => {
    await api(`/messages/${id}/rating`, 'PUT', {vote: value});
    if (!current()) return;
    s.talk = s.talk.map(m => m.id === id ? {...m, vote: value} : m);
    const {ratings} = await api('/ratings');
    if (current()) s.ratings = ratings;
  });
  const ACTIONS = {
    up: vote('up'), down: vote('down'),
    retry: () => run('chat', async current => {
      const {reply, guard, id} = await api(`/fans/${s.fan.id}/retry`, 'POST');
      if (!current()) return;
      if (guard) s.ctx.toast(`新的回复没有通过规则，保留原来的。${GUARDS[guard] || ''}`, true);
      else s.talk = [...s.talk.slice(0, -1), {role: 'assistant', content: reply, id}];
    }),
    unrate: id => run('rate', async current => {
      await api('/ratings/' + id, 'DELETE');
      if (current()) s.ratings = s.ratings.filter(r => r.id !== id);
    }),
  };

  document.addEventListener('input', event => {
    if (event.target.closest('#cpForm')) { s.text = event.target.value; return; }   // must survive a redraw
    if (!event.target.closest('#cpPersona')) return;
    const {name, value} = event.target;
    s.persona[name] = value;
    drafts.set(s.ctx.slug, {...drafts.get(s.ctx.slug), [name]: value});
    s.root.querySelector('#cpState').textContent = UNSAVED;
  });
  document.addEventListener('submit', async event => {
    const form = ['#cpPersona', '#cpForm', '#cpFanForm'].map(id => event.target.closest(id)).find(Boolean);
    if (!form) return;
    event.preventDefault();
    if (s.busy) return;
    if (form.id === 'cpPersona') { await save(); return; }
    const text = (form.elements.text || form.elements.name).value.trim();
    if (text) await (form.id === 'cpForm' ? say(text) : addFan(text));
  });
  document.addEventListener('change', async event => { const picker = event.target.closest('#cpFan'); if (picker) await pickFan(picker.value); });
  document.addEventListener('click', async event => {
    const {companion, id} = event.target.closest('[data-companion]')?.dataset || {};
    if (companion && !s.busy) await ACTIONS[companion](Number(id));
  });
  return {open};
})();
