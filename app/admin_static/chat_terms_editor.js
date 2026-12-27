/* Portal form for the words a lawyer may want changed (app/chat_terms.py), one page per screen a fan sees: the 18+ notice,
 * the agreements, paying, running out of replies, the chat, and safety. Beside each page, that screen as the phone page
 * draws it: a click on a text there leads to its field. Pages and labels come from the server. One save for all pages. */
window.PDTermsEditor = (() => {
  'use strict';
  const {esc} = window.PDPage, L = window.PDLook;
  const s = {root: null, ctx: null, fields: [], saved: null, draft: null, page: '18+ 提示', at: ''};   // at: the field last used
  const el = id => document.getElementById(id);
  const pageOf = name => s.fields.find(f => f.name === name)?.group;
  const dirty = () => s.fields.some(({name}) => s.draft[name] !== s.saved[name]);

  async function open(root, ctx, fields) {
    const again = s.draft && dirty();   // shared by all uploaders, so picking another one must not lose what was typed
    Object.assign(s, {root, ctx, fields});
    try { s.saved = await ctx.api('/api/companion/terms'); } catch (error) { root.innerHTML = `<p class="stats-loading">${esc(error.message)}</p>`; return; }
    if (s.ctx !== ctx) return;
    if (!again) s.draft = {...s.saved};
    draw();
  }
  /** Show the page with this field, now or when the form is opened next. */
  function turnTo(name) { s.at = name; s.page = s.fields.length ? pageOf(name) || s.page : s.page; s.wanted = name; }

  const field = ({name, label, longest, rows, help}) => `<label>${esc(label)}${help ? `<small>${esc(help)}</small>` : ''}${rows ? `<textarea name="${name}" rows="${rows}" maxlength="${longest}">${esc(s.draft[name])}</textarea>` : `<input name="${name}" maxlength="${longest}" value="${esc(s.draft[name])}">`}</label>`;
  function draw() {
    if (s.wanted) { s.page = pageOf(s.wanted) || s.page; s.wanted = ''; }
    const pages = [...new Set(s.fields.map(f => f.group))], agreed = ['18+ 提示', '协议'].includes(s.page);
    s.root.innerHTML = `<h2 class="stats-title">协议和法律文字 <small>所有UP主共用</small></h2><p class="stats-note">按粉丝看到的画面分页。律师要求修改时在这里改，保存后立刻生效。</p>
      <nav class="tm-pages" aria-label="粉丝看到的画面">${pages.map(name => `<button type="button" data-terms-page="${esc(name)}" aria-current="${name === s.page}">${esc(name)}</button>`).join('')}</nav>
      <div class="lk"><form id="termsForm" class="cp-settings">${s.fields.filter(f => f.group === s.page).map(field).join('')}
      <p class="stats-note">${agreed ? '改这一页，粉丝下次聊天前要重新同意（「协议链接前的一句话」除外）。每个版本都会留底。' : '改这一页，粉丝不用重新同意。'}</p>
      <p class="lk-save"><button class="btn btn-primary" type="submit">保存</button><span class="stats-note" id="termsState"></span></p></form>
      <div class="lk-side"><div class="lk-phone"><div class="lk-screen"><div id="lkPage">${s.ctx.visitor()}</div><div class="lk-over" id="termsShown"></div></div></div><p class="stats-note">点手机上的文字，就会跳到对应的输入框。价格和条数是示例。</p></div></div>`;
    show();
  }
  const name = () => s.ctx.page().profile.name || 'UP主';
  const PHONES = {
    '18+ 提示': t => s.at === 'farewell' ? L.farewell(t) : L.question(t),
    '协议': t => ['agreement', 'privacy'].includes(s.at) ? `<div class="ap-sheet"><h2>${s.at === 'privacy' ? '隐私政策' : '服务协议'}</h2><p class="ap-paper">${esc(t[s.at])}</p></div>`
      : `<div class="ap-sheet"><h2>开始之前</h2><p class="stats-note">这里的五条在「聊天文字」里改，每位UP主可以不同。</p><button class="ac-main" type="button" tabindex="-1">同意并开始</button><p class="ap-fine"><span>${esc(t.consent)}</span>《服务协议》和《隐私政策》</p></div>`,
    '付款窗口': t => `<div class="ap-sheet"><h2>解锁${esc(name())}</h2>${L.conditions({kind: 'unlock', replies: 20, price_cents: 990}, name(), t)}<button class="ac-main" type="button" tabindex="-1">去支付宝付款 ¥9.9</button><p class="ap-fine">${esc(t.pay_after)}</p><p class="ap-keep">${esc(t.keep_order)}</p></div>`,
    '回复用完': t => s.at === 'none_left' ? `<div class="tm-wide"><section class="ap-packs"><p>${esc(t.none_left)}</p></section></div>`
      : `<div class="tm-wide">${L.offer('回复用完了。想继续和她聊，可以买回复：', [{replies: 50, price_cents: 600}, {replies: 100, price_cents: 1000}], t)}</div>`,
    '聊天窗口': t => `<div class="tm-wide tm-chat"><p>${esc(t.choose_label)}</p><header class="ap-head"><div>${L.face(name(), s.ctx.page().profile.avatar, s.ctx.media)}<p><strong>${esc(name())}</strong><small>${esc(t.label)}</small></p></div></header>
      <div class="ap-sheet"><h2>${s.at === 'clear_warning' ? '清空全部聊天？' : 'AI 记得的事'}</h2><p>${esc(s.at === 'clear_warning' ? t.clear_warning : t.memory_note)}</p></div></div>`,
    '安全': t => ['underage', 'rest'].includes(s.at) ? `<div class="ap-sheet"><p>${esc(t[s.at])}</p></div>`
      : `<div class="ap-help tm-wide"><p>来自网站，不是 AI 分身</p><h2>${esc(t.crisis_title)}</h2><p>${esc(t.crisis_text)}</p><p>☎ 12356　☎ 120　☎ 110</p><p>${esc(t.crisis_fine)}</p></div>`,
  };
  function show() {
    const shown = el('termsShown'), state = el('termsState');
    shown.classList.toggle('is-middle', s.page === '18+ 提示');
    shown.innerHTML = PHONES[s.page](s.draft);
    if (state) state.textContent = dirty() ? '有未保存的修改。' : '';
    // The smallest piece that holds a field's words is that field on the phone.
    for (const {name: field} of s.fields.filter(f => f.group === s.page)) {
      const words = s.draft[field].replaceAll('{名字}', name());
      const piece = [...shown.querySelectorAll('*')].filter(node => words && node.textContent.includes(words)).at(-1);
      if (piece) { piece.dataset.word = field; piece.classList.toggle('is-found', field === s.at); }
    }
  }

  document.addEventListener('input', event => {
    if (!event.target.closest('#termsForm') || !event.target.name) return;
    s.at = event.target.name;
    s.draft[s.at] = event.target.value;
    show();
  });
  document.addEventListener('focusin', event => { if (event.target.closest?.('#termsForm') && event.target.name && event.target.name !== s.at) { s.at = event.target.name; show(); } });
  document.addEventListener('click', event => {
    const page = event.target.closest('[data-terms-page]')?.dataset.termsPage, word = event.target.closest('#termsShown [data-word]')?.dataset.word;
    if (page) { Object.assign(s, {page, at: ''}); draw(); }
    if (word) { const field = s.root.querySelector(`[name="${word}"]`); field?.scrollIntoView({block: 'center'}); field?.focus(); }
  });
  document.addEventListener('submit', async event => {
    if (!event.target.closest('#termsForm')) return;
    event.preventDefault();
    const {ctx} = s;
    try {
      s.saved = await ctx.api('/api/companion/terms', {method: 'PUT', body: Object.fromEntries(s.fields.map(({name}) => [name, s.draft[name].trim()]))});
      s.draft = {...s.saved};
      if (s.ctx === ctx) draw();
      ctx.toast('已保存，立刻生效。');
      await ctx.saved?.();
    } catch (error) { ctx.toast(error.message, true); }
  });
  return {open, turnTo};
})();
