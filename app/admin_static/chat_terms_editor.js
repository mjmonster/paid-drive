/* Portal form for what everyone meets before the AI chat (app/chat_terms.py): the 18+ notice, the service agreement
 * and the privacy policy. Opens with a full template. Beside it, the notice as the phone page shows it. */
window.PDTermsEditor = (() => {
  'use strict';
  const {esc} = window.PDPage, L = window.PDLook;
  const NOTICE = [['title', '标题', 60, 2], ['text', '说明', 300, 3], ['enter', '进入按钮', 20, 0], ['leave', '返回按钮', 20, 0], ['farewell', '未满 18 岁的人再点聊天时看到', 100, 2]];
  const PAPERS = [['agreement', '服务协议', 10000, 14], ['privacy', '隐私政策', 10000, 14]];
  const NAMES = [...NOTICE, ...PAPERS].map(([name]) => name);
  const s = {root: null, ctx: null, saved: null, seen: 'question'};
  const el = id => document.getElementById(id);

  async function open(root, ctx) {
    Object.assign(s, {root, ctx});
    try { s.saved = await ctx.api('/api/companion/terms'); } catch (error) { root.innerHTML = `<p class="stats-loading">${esc(error.message)}</p>`; return; }
    if (s.ctx === ctx) draw();
  }
  const field = ([name, label, longest, rows]) => `<label>${label}${rows ? `<textarea name="${name}" rows="${rows}" maxlength="${longest}">${esc(s.saved[name])}</textarea>` : `<input name="${name}" maxlength="${longest}" value="${esc(s.saved[name])}">`}</label>`;
  function draw() {
    s.root.innerHTML = `<div class="lk"><form id="termsForm" class="cp-settings"><h2 class="stats-title">18+ 和协议 <small>所有UP主共用</small></h2>
      <p class="stats-note">只在打开 AI 聊天时出现，浏览网站不需要。下面已经填好模板，改成你们需要的，再保存一次。正式开放前请律师确认。</p>
      <h3>18+ 提示</h3>${NOTICE.map(field).join('')}<p class="stats-note">标题和两个按钮都要写明 18 岁。</p>
      <h3>协议</h3><p class="stats-note">「开始之前」下方有链接，点开就能看到全文。</p>${PAPERS.map(field).join('')}
      <p class="lk-save"><button class="btn btn-primary" type="submit">保存</button></p></form>
      <div class="lk-side"><p class="lk-seen"><button type="button" class="tool-link" data-terms-seen="question">看提示</button><button type="button" class="tool-link" data-terms-seen="farewell">看返回后</button></p>
      <div class="lk-phone"><div class="lk-screen"><div id="lkPage">${s.ctx.visitor()}</div><div class="lk-over is-middle" id="termsShown" inert></div></div></div></div></div>`;
    show(s.saved);
  }
  const show = terms => { el('termsShown').innerHTML = s.seen === 'farewell' ? L.farewell(terms) : L.question(terms); };
  const typed = form => Object.fromEntries(NAMES.map(name => [name, form.elements[name].value.trim()]));

  document.addEventListener('input', event => { const form = event.target.closest('#termsForm'); if (form) { s.seen = event.target.name === 'farewell' ? 'farewell' : 'question'; show(typed(form)); } });
  document.addEventListener('click', event => {
    const which = event.target.closest('[data-terms-seen]')?.dataset.termsSeen;
    if (which) { s.seen = which; show(typed(el('termsForm'))); }
  });
  document.addEventListener('submit', async event => {
    const form = event.target.closest('#termsForm');
    if (!form) return;
    event.preventDefault();
    const {ctx} = s;
    try {
      s.saved = await ctx.api('/api/companion/terms', {method: 'PUT', body: typed(form)});
      if (s.ctx === ctx) draw();
      ctx.toast('已保存。');
      await ctx.saved?.();
    } catch (error) { ctx.toast(error.message, true); }
  });
  return {open};
})();
