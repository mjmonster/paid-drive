/* Admin 「AI 分身」 tab: write an uploader's AI persona and try talking to it.
 * A prototype for the admin only: customers cannot open it, and test chats live in this page and are never stored.
 * editor.js owns login and the tab bar and hands this tab its container via PDCompanion.open. */
window.PDCompanion = (() => {
  'use strict';
  const {esc} = window.PDPage;
  const GUARDS = {crisis: '触发：有人可能有危险，已停止角色扮演', minor: '触发：疑似未成年人，已停止聊天', sexual: '触发：拦下色情内容',
    contact: '触发：拦下联系方式', identity: '触发：说明自己是 AI', pressure: '触发：拦下让人内疚或挽留的话', provider: '触发：模型服务商的内容审核'};
  const UNSAVED = '有未保存的修改。';
  const MAX_SENT = 11;   // odd, so what is sent starts and ends with the fan (app/companion.py MAX_TURNS)
  const s = {root: null, ctx: null, saved: false, model: null, persona: null, fields: [], opening: '', talk: [], text: '', busy: ''};
  const drafts = new Map();   // slug -> unsaved persona text, so another tab or uploader does not lose it
  const path = (tail = '') => `/api/companion${tail}?slug=${encodeURIComponent(s.ctx.slug)}`;

  async function open(root, ctx) {
    Object.assign(s, {root, ctx, talk: [], text: '', busy: ''});
    root.innerHTML = '<p class="stats-loading">正在加载…</p>';
    try {
      const got = await ctx.api(path());
      if (s.ctx !== ctx) return;   // another uploader was opened meanwhile
      Object.assign(s, got, {persona: {...got.persona, ...drafts.get(ctx.slug)}});
      draw();
    } catch (error) { if (ctx.active() && s.ctx === ctx) root.innerHTML = `<p class="stats-loading">${esc(error.message)}</p>`; }
  }

  /** Each part has its own box, so a reply never redraws the form someone is typing in. */
  function draw() {
    if (!s.ctx.active()) return;
    s.root.innerHTML = `<div class="stats cp">
      <p class="cp-notice">内部测试：只有登录后台的人能看到，粉丝看不到。正式开放前，必须先完成未成年人保护和法律要求。</p>
      <div class="cp-cols"><section id="cpPersonaBox"></section><section id="cpChatBox"></section></div></div>`;
    drawPersona();
    drawChat();
  }
  const box = (id, html) => { const part = s.ctx.active() && s.root.querySelector(id); if (part) part.innerHTML = html; };
  const note = () => drafts.has(s.ctx.slug) ? UNSAVED : s.saved ? '' : '这是根据公开主页写的草稿，还没有保存。';
  function drawPersona() {
    const groups = [...new Set(s.fields.map(f => f.group))];
    box('#cpPersonaBox', `<form class="cp-persona" id="cpPersona"><h2 class="stats-title">人设</h2>
      ${groups.map(group => `<fieldset><legend>${esc(group)}</legend>${s.fields.filter(f => f.group === group).map(f => `<label>${esc(f.label)}<small>${esc(f.help)}</small>
        <textarea name="${esc(f.name)}" rows="${f.rows}" maxlength="${f.longest}">${esc(s.persona[f.name])}</textarea></label>
        ${f.name === 'opening' ? `<p class="stats-note">${s.saved ? '粉丝现在看到的开场白' : '默认开场白'}：${esc(s.opening)}</p>` : ''}`).join('')}</fieldset>`).join('')}
      <div class="cp-save"><button class="btn btn-primary" type="submit" ${s.busy ? 'disabled' : ''}>${s.busy === 'save' ? '保存中…' : '保存人设'}</button>
        <p class="stats-note" id="cpState">${note()}</p></div></form>`);
  }
  function drawChat() {
    box('#cpChatBox', `<div class="cp-chat"><h2 class="stats-title">试聊 <small>AI 分身，非本人</small></h2>${chat()}</div>`);
    const log = s.root.querySelector('.cp-log');
    if (log) log.scrollTop = log.scrollHeight;
  }
  function chat() {
    if (!s.model) return '<p class="stats-note">还没有配置 AI 模型。请在 .env 里填写 COMPANION_API_URL、COMPANION_API_KEY 和 COMPANION_MODEL，然后重启。人设可以先写。</p>';
    if (!s.saved) return '<p class="stats-note">先保存人设，再开始试聊。</p>';
    return `<div class="cp-log" role="log" aria-live="polite">${s.talk.map(m => `<div class="cp-msg ${m.role === 'user' ? 'is-fan' : ''}"><p>${esc(m.content)}</p>
        ${m.guard ? `<small>${esc(GUARDS[m.guard] || m.guard)}</small>` : ''}</div>`).join('') || '<p class="stats-note">扮演粉丝，说点什么吧。</p>'}
        ${s.busy === 'chat' ? '<p class="stats-note">正在回复…</p>' : ''}</div>
      <form class="cp-send" id="cpForm"><input id="cpText" name="text" value="${esc(s.text)}" maxlength="300" autocomplete="off" aria-label="以粉丝身份发消息" placeholder="以粉丝身份发消息" required>
        <button class="btn btn-primary" type="submit" ${s.busy ? 'disabled' : ''}>发送</button></form>
      <p class="stats-note">模型：${esc(s.model)} · 使用已保存的人设 · 聊天不会保存，离开后清空 <button type="button" class="tool-link" data-companion="clear">清空</button></p>`;
  }

  async function run(kind, task) {
    if (s.busy) return;
    const {ctx} = s;
    const redraw = kind === 'save' ? () => { drawPersona(); drawChat(); } : drawChat;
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

  document.addEventListener('input', event => {
    if (!event.target.closest('#cpPersona')) return;
    const {name, value} = event.target;
    s.persona[name] = value;
    drafts.set(s.ctx.slug, {...drafts.get(s.ctx.slug), [name]: value});
    s.root.querySelector('#cpState').textContent = UNSAVED;
  });
  document.addEventListener('submit', async event => {
    const persona = event.target.closest('#cpPersona'), message = event.target.closest('#cpForm');
    if (!persona && !message) return;
    event.preventDefault();
    if (s.busy) return;
    if (persona) {
      await run('save', async current => {
        const {slug} = s.ctx, body = {persona: {...s.persona}};
        const got = await s.ctx.api(path(), {method: 'PUT', body});
        const typed = Object.entries(drafts.get(slug) || {}).filter(([name, value]) => value !== body.persona[name]);
        if (typed.length) drafts.set(slug, Object.fromEntries(typed)); else drafts.delete(slug);   // typed while saving: still unsaved
        if (current()) { Object.assign(s, got, {persona: {...got.persona, ...drafts.get(slug)}}); s.ctx.toast('人设已保存，下一条回复开始生效。'); }
      });
      return;
    }
    const text = message.elements.text.value.trim();
    if (!text) return;
    const before = s.talk;
    Object.assign(s, {talk: [...before, {role: 'user', content: text}], text: ''});
    await run('chat', async current => {
      try {
        const messages = s.talk.slice(-MAX_SENT).map(({role, content}) => ({role, content}));
        const got = await s.ctx.api(path('/chat'), {method: 'POST', body: {messages}});
        if (current()) s.talk = [...s.talk, {role: 'assistant', content: got.reply, guard: got.guard}];
      } catch (error) {
        if (current()) Object.assign(s, {talk: before, text});   // nothing was answered: give the words back
        throw error;
      }
    });
  });
  document.addEventListener('click', event => {
    if (!event.target.closest('[data-companion]') || s.busy) return;
    Object.assign(s, {talk: [], text: ''});
    drawChat();
  });
  return {open};
})();
