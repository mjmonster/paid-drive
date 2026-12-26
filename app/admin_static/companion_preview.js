/* Phone prototype of the AI companion chat, for a logged-in admin only (app/companion_admin.py checks every request).
 * It exists to try the interaction before the design: agree first, always labelled AI, easy to leave, copy and clear. */
(() => {
  'use strict';
  const el = id => document.getElementById(id);
  const [BASE, slug] = location.pathname.split('/companion-preview/');
  const esc = text => String(text ?? '').replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`.replace('&#60;', '&lt;').replace('&#62;', '&gt;'));
  const s = {csrf: '', fan: '', talk: [], left: null, busy: false};

  async function api(path, method = 'GET', body) {
    let response;
    try {
      response = await fetch(BASE + path, {method, credentials: 'same-origin', cache: 'no-store',
        headers: {'Content-Type': 'application/json', 'X-CSRF-Token': s.csrf}, body: body && JSON.stringify(body)});
    } catch { throw new Error('网络连接失败，请重试。'); }
    const result = await response.json().catch(() => ({}));
    if (!response.ok) throw Object.assign(new Error(typeof result.detail === 'string' ? result.detail : '操作失败，请重试。'), {status: response.status});
    return result;
  }

  function draw(problem = '') {
    el('log').innerHTML = s.talk.map(m => `<p class="${m.role === 'user' ? 'me' : ''}">${esc(m.content)}</p>`).join('')
      + (s.busy ? '<p class="wait">正在输入…</p>' : '') + (problem ? `<p class="wait">${esc(problem)}</p>` : '');
    el('left').textContent = s.left == null ? '' : s.left ? `免费体验还剩 ${s.left} 条回复` : '免费体验已用完';
    el('log').scrollTop = el('log').scrollHeight;
  }
  /** The page instead of the chat: why it cannot be opened, or that it was left. */
  function say(text) {
    el('chat').hidden = el('gate').hidden = true;
    Object.assign(el('notice'), {textContent: text, hidden: false});
  }
  async function busy(task) {
    if (s.busy) return;
    let problem = '';
    s.busy = true;
    draw();
    try { await task(); } catch (error) { problem = error.message; }
    s.busy = false;
    draw(problem);
  }

  async function start() {
    try { s.csrf = (await api('/api/me')).csrf_token; } catch (error) { el('gate').hidden = true; say(error.status === 401 || error.status === 404 ? '请先在后台登录，再打开这个预览。' : error.message); return; }
    try {
      const shown = await api(`/api/companion/preview?slug=${encodeURIComponent(slug)}`, 'POST');
      Object.assign(s, {fan: shown.fan.id, talk: shown.messages, left: shown.left});
      el('name').textContent = shown.name;
      el('face').innerHTML = shown.avatar ? `<img src="${BASE}/api/page-media/${encodeURIComponent(shown.avatar)}?size=avatar" alt="">` : esc([...shown.name][0]);
      el('notice').hidden = true;
      el('gate').hidden = false;
    } catch (error) { say(error.message); }
  }
  const reopen = async () => { const {messages, left} = await api(`/api/companion/fans/${s.fan}/open`, 'POST'); Object.assign(s, {talk: messages, left}); };
  el('agree').addEventListener('click', async () => {
    el('gate').hidden = true;
    el('chat').hidden = false;
    await busy(reopen);
  });
  el('send').addEventListener('submit', async event => {
    event.preventDefault();
    const text = el('text').value.trim(), before = s.talk;
    if (!text || s.busy) return;
    s.talk = [...before, {role: 'user', content: text}];
    el('text').value = '';
    await busy(async () => {
      try {
        const {reply, guard, left} = await api(`/api/companion/fans/${s.fan}/chat`, 'POST', {text});
        s.left = left;
        if (guard === 'trial') throw new Error('免费体验已经用完，这条没有发送。之前的聊天还在，可以随时复制或清空。');
        s.talk = [...s.talk, {role: 'assistant', content: reply}];
      } catch (error) {
        s.talk = before;   // nothing was answered: give the words back
        el('text').value = text;
        throw error;
      }
    });
  });
  el('leave').addEventListener('click', () => say('已退出。刷新页面可以重新打开。'));
  el('copy').addEventListener('click', async () => {
    const text = s.talk.map(m => `${m.role === 'user' ? '我' : 'AI 分身'}：${m.content}`).join('\n');
    try { await navigator.clipboard.writeText(text); draw('聊天已复制。'); } catch { draw('这个浏览器不允许复制。'); }
  });
  el('clear').addEventListener('click', async () => {
    if (s.busy || !window.confirm('清空全部聊天？')) return;
    await busy(async () => {
      await api(`/api/companion/fans/${s.fan}/messages`, 'DELETE');
      await reopen();
    });
  });
  start();
})();
