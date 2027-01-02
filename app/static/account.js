/* The account page: register, log in, and what belongs to the account. Every word on a button comes from the portal's
 * 「用户」 tab. ?next= is where to go back to, #invite= an uploader's invitation. The password is never kept in the
 * browser: after registering it is shown once, to be copied or saved by the browser's own password manager. */
(() => {
  'use strict';
  const {esc} = window.PDPage;
  const KNOWN = 'pd-account';   // the last user name used here, so a returning person gets the login first
  const box = document.querySelector('#account');
  const s = {data: null, view: '', next: '', invite: '', page: null, fresh: null, busy: false, timer: 0, told: {}};
  const w = name => esc(s.data.words[name]);

  async function api(path, method = 'GET', body) {
    let response;
    try {
      response = await fetch('/api/account' + path, {method, credentials: 'same-origin', cache: 'no-store',
        headers: {'Content-Type': 'application/json', 'X-CSRF-Token': s.data?.csrf_token || ''}, body: body && JSON.stringify(body)});
    } catch { throw new Error('网络连接暂时不可用，请检查网络后重试。'); }
    const result = await response.json().catch(() => ({}));
    if (!response.ok) throw Object.assign(new Error(typeof result.detail === 'string' ? result.detail : '请检查填写的内容后重试。'), {status: response.status});
    return result;
  }
  function toast(text) {
    const node = document.querySelector('#toast');
    node.textContent = text; node.hidden = false;
    clearTimeout(s.timer);
    s.timer = setTimeout(() => { node.hidden = true; }, 2600);
  }
  const remembered = () => { try { return localStorage.getItem(KNOWN) || ''; } catch { return ''; } };
  function remember(name) { try { localStorage.setItem(KNOWN, name); } catch { /* the login then starts empty */ } }

  // ---- drawing ---------------------------------------------------------------------
  const button = (action, word, cls = 'text-button') => `<button class="${cls}" type="button" data-do="${action}">${w(word)}</button>`;
  const card = (title, body) => `<section class="contact-card acct-card"><h2>${title}</h2>${body}</section>`;
  const input = (label, name, type, complete, more = '') => `<label class="acct-field">${label}<input class="text-input" name="${name}" type="${type}" autocomplete="${complete}" autocapitalize="off" spellcheck="false" required ${more}></label>`;
  const error = '<p class="form-message form-error" id="accountError" role="alert" hidden></p>';
  const submit = word => `${error}<button class="btn btn-primary btn-block" type="submit">${w(word)}</button>`;

  function invitation() {
    if (!s.page) return '';
    return card(w('invite_title'), `<p>${w('invite_text').replace('{名字}', () => esc(s.page.name))}</p>${s.data.me ? button('accept', 'invite_button', 'btn btn-primary btn-block') : ''}`);
  }
  const canRegister = () => s.data.open || Boolean(s.page);
  const emailInput = value => `<label class="acct-field">邮箱<input class="text-input" name="email" type="email" autocomplete="email" maxlength="254" value="${esc(value)}"></label>`;
  /** Only where the server offers it (app/phones.py). */
  const LOOK = {label: 'acct-field', input: 'text-input', button: 'btn btn-ghost btn-block', said: 'fine'};
  const phoneFields = (purpose, must) => window.PDPhone.fields(s.data.words, purpose, LOOK, must);
  const phoneCard = me => me.phone ? card(w('phone_number'), `<p>${w('phone_mine').replace('{尾号}', () => esc(me.phone))}</p>`)
    : s.data.phone ? card(w('phone_title'), `<p>${w('phone_text')}</p><form data-form="phone">${phoneFields('register')}<button class="btn btn-primary btn-block" type="submit">${w('phone_button')}</button></form>`) : '';
  const VIEWS = {
    login: () => `${invitation()}${card(w('login_title'), `<form data-form="login">
      ${input('用户名', 'username', 'text', 'username', `maxlength="20" value="${esc(remembered())}"`)}${input('密码', 'password', 'password', 'current-password', 'maxlength="64"')}
      ${submit('login_button')}</form>${s.data.phone ? button('to-phone-reset', 'phone_forgot') : ''}${button('to-reset', 'to_reset')}<p class="fine center">${w('forgot')}</p>${canRegister() ? button('to-register', 'to_register') : ''}`)}`,
    reset: () => card(w('reset_title'), `<p>${w('reset_text')}</p><form data-form="reset">
      ${input(w('reset_who'), 'who', 'text', 'username', `maxlength="254" value="${esc(remembered())}"`)}${input('现在的密码', 'old', 'password', 'current-password', 'maxlength="64"')}${input('新密码（至少 8 位）', 'new', 'password', 'new-password', 'minlength="8" maxlength="64"')}
      ${submit('reset_button')}</form><p class="fine center">${w('forgot')}</p>${button('to-login', 'login_button')}`),
    'phone-reset': () => card(w('phone_reset_title'), `<p>${w('phone_reset_text')}</p><form data-form="phone-reset">${phoneFields('reset')}
      ${input('新密码（至少 8 位）', 'new', 'password', 'new-password', 'minlength="8" maxlength="64"')}${submit('phone_reset_button')}</form>${button('to-login', 'login_button')}`),
    register: () => `${invitation()}${card(w('register_title'), `<p>${w('register_text')}</p>
      <details class="acct-terms"><summary>${w('agree')}${w('agreement_name')}</summary><p>${esc(s.data.agreement.text)}</p></details>
      ${button('quick', 'quick_button', 'btn btn-primary btn-block')}<p class="fine center">自动生成用户名和密码，注册后可以复制。也可以自己填：</p>
      <form data-form="register">
      ${input('用户名', 'username', 'text', 'username', 'minlength="2" maxlength="20"')}<p class="fine">2 到 20 个字，可以用中文、字母、数字和 _。</p>
      ${input('密码（至少 8 位）', 'password', 'password', 'new-password', 'minlength="8" maxlength="64"')}
      ${s.data.phone ? `<div class="acct-more"><h2>${w('phone_title')}</h2><p>${w('phone_text')}</p>${phoneFields('register', false)}</div>` : ''}
      ${error}<button class="btn btn-ghost btn-block" type="submit">${w('register_button')}</button></form>${button('to-login', 'to_login')}`)}`,
    done: () => card(w('done_title'), `<p>${w('done_text')}</p><dl class="acct-new"><dt>用户名</dt><dd>${esc(s.fresh.username)}</dd><dt>密码</dt><dd>${esc(s.fresh.password)}</dd></dl>
      ${button('copy', 'copy_button', 'btn btn-ghost btn-block')}
      <form data-form="done" class="acct-more"><h2>${w('email_title')}</h2><p>${w('email_text')}</p>${emailInput('')}${submit('done_button')}</form>`),
    me: () => {
      const {me} = s.data, rows = list => `<ul class="acct-list">${list.join('')}</ul>`;
      const entry = (name, note) => `<li>${name}<span>${note}</span></li>`, link = (item, path, note) => entry(`<a href="/c/${encodeURIComponent(item.slug)}${path}">${esc(item.name)}</a>`, note);
      const loose = me.loose.purchases || me.loose.chats;
      return `<header class="acct-head"><h1>${w('mine')}</h1><p>${esc(me.username)}</p></header>${invitation()}
        ${loose ? card(w('merge_button'), `<p>${w('merge_text')}</p>${button('merge', 'merge_button', 'btn btn-primary btn-block')}`) : ''}
        ${me.pages.length ? card(w('pages_title'), rows(me.pages.map(p => link(p, '', '')))) : ''}
        ${me.subscriptions.length ? card(w('subscriptions_title'), `<ul class="acct-list">${window.PDSubscribe.terms(me.subscriptions)}</ul>`) : ''}
        ${card(w('purchases_title'), me.purchases.length ? rows(me.purchases.map(p => link(p, '', {wechat: '内容 + 微信', contact: '微信'}[p.level] || '内容'))) : `<p>${w('nothing')}</p>`)}
        ${me.chats.length ? card(w('chats_title'), rows(me.chats.map(c => c.open ? link(c, '/chat', `还剩 ${c.left} 条`) : entry(esc(c.name), `还剩 ${c.left} 条`)))) : ''}
        ${card(w('email_title'), `<p>${w('email_text')}</p><form data-form="email">${emailInput(me.email || '')}<button class="btn btn-ghost btn-block" type="submit">${w('email_button')}</button></form>`)}
        ${phoneCard(me)}
        ${card(w('password_title'), `<p>${w('password_text')}</p><form data-form="password">${input('现在的密码', 'old', 'password', 'current-password', 'maxlength="64"')}${input('新密码（至少 8 位）', 'new', 'password', 'new-password', 'minlength="8" maxlength="64"')}<button class="btn btn-ghost btn-block" type="submit">${w('password_button')}</button></form>`)}
        <p class="fine center">${w('logout_text')}</p>${button('logout', 'logout_button')}`;
    },
  };
  function show(view) {
    s.view = view;
    document.title = s.data.words[{login: 'login_title', register: 'register_title', reset: 'reset_title', done: 'done_title', me: 'mine', 'phone-reset': 'phone_reset_title'}[view]];
    box.innerHTML = (view === 'done' ? '' : `<p class="acct-back"><a href="${esc(s.next || '/')}"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="m14 5-7 7 7 7"/></svg>${w('back')}</a></p>`) + VIEWS[view]();
    window.scrollTo(0, 0);
    if (view === 'register' && !s.page) tell('opened');
    if (s.data.phone && !s.page && (view === 'register' || view === 'me' && !s.data.me.phone)) tell('phone_seen');
  }
  /** For the admin's 「数据」, once for each opening of the page; an invited uploader is no customer. */
  function tell(step) {
    if (s.told[step]) return;
    s.told[step] = true;
    api('/step', 'POST', {step}).catch(() => {});
  }
  function complain(text) {
    const place = document.querySelector('#accountError');
    if (place && s.view !== 'me') { place.textContent = text; place.hidden = false; } else toast(text);
  }

  // ---- what happens --------------------------------------------------------------------
  /** Logged in: back to where they came from, unless there is something here to decide first. */
  function arrived() {
    const {me} = s.data;
    if (s.next && !s.page && !me.loose.purchases && !me.loose.chats) { location.assign(s.next); return; }
    show('me');
  }
  const pick = (letters, n) => Array.from(crypto.getRandomValues(new Uint32Array(n)), v => letters[v % letters.length]).join('');
  const DO = {
    'to-login': () => show('login'), 'to-register': () => show('register'), 'to-reset': () => show('reset'), 'to-phone-reset': () => show('phone-reset'),
    async quick() {
      const letters = 'abcdefghjkmnpqrstuvwxyz23456789', made = () => join('用户_' + pick(letters, 6), pick(letters, 12));
      try { await made(); } catch (problem) { if (problem.status !== 409) throw problem; await made(); }   // the name was taken
    },
    async copy() {
      const text = `用户名：${s.fresh.username}\n密码：${s.fresh.password}`;
      try { await navigator.clipboard.writeText(text); toast('已复制，请粘贴保存。'); } catch { toast('复制失败，请截图保存。'); }
    },
    async merge() { s.data = await api('/merge', 'POST', {}); toast('已加入你的账号。'); show('me'); },
    async accept() { s.data = await api('/invite/accept', 'POST', {invite: s.invite}); forgetInvite(); toast('已接受邀请。'); show('me'); },
    async logout() { await api('/logout', 'POST', {}); s.data = await api(''); show('login'); },
  };
  const SEND = {
    async login({username, password}) {
      s.data = await api('/login', 'POST', {username: username.value, password: password.value});
      remember(s.data.me.username);
      arrived();
    },
    async reset(fields) {
      s.data = await api('/reset', 'POST', {who: fields.who.value.trim(), old: fields.old.value, new: fields.new.value});
      remember(s.data.me.username);
      toast('密码已修改。');
      arrived();
    },
    /** Going on after registering, with an email if they left one. */
    async done({email}) {
      if (email.value.trim()) s.data = await api('/email', 'PUT', {email: email.value.trim()});
      s.fresh = null;
      arrived();
    },
    /** With a phone number when one was typed; the field may not be there at all. */
    register: ({username, password, phone, code}) => join(username.value.trim(), password.value, phone?.value.trim() ? {phone: phone.value.trim(), code: code.value.trim()} : {}),
    async phone({phone, code}) { s.data = await api('/phone', 'PUT', {phone: phone.value.trim(), code: code.value.trim()}); toast(s.data.words.phone_done); show('me'); },
    async 'phone-reset'(fields) {
      s.data = await api('/phone/reset', 'POST', {phone: fields.phone.value.trim(), code: fields.code.value.trim(), new: fields.new.value});
      remember(s.data.me.username);
      toast('密码已修改。');
      arrived();
    },
    async email({email}) { s.data = await api('/email', 'PUT', {email: email.value}); toast(s.data.me.email ? '邮箱已保存。' : '邮箱已删除。'); show('me'); },
    async password(fields) { await api('/password', 'PUT', {old: fields.old.value, new: fields.new.value}); toast('密码已修改。'); show('me'); },
  };
  /** The button that led here says that it agrees to the agreement, whose id goes along. */
  async function join(username, password, more = {}) {
    const fresh = {username, password};
    s.data = await api('/register', 'POST', {...fresh, ...more, agreement: s.data.agreement.id, ...(s.page ? {invite: s.invite} : {})});
    s.fresh = fresh;
    remember(fresh.username);
    forgetInvite();
    show('done');
  }
  function forgetInvite() {
    if (!s.invite) return;
    Object.assign(s, {invite: '', page: null});
    history.replaceState(null, '', location.pathname + location.search);
  }
  async function run(work) {
    if (s.busy) return;
    s.busy = true;
    try { await work(); } catch (problem) { complain(problem.message); } finally { s.busy = false; }
  }
  document.addEventListener('click', event => {
    const action = event.target.closest('[data-do]')?.dataset.do;
    if (Object.hasOwn(DO, action || '')) return run(DO[action]);
  });
  document.addEventListener('submit', event => {
    const form = event.target.closest('form[data-form]');
    if (!form) return;
    event.preventDefault();
    return run(() => SEND[form.dataset.form](form.elements));
  });

  window.PDPhone?.start({api, words: () => s.data.words});
  async function start() {
    const next = new URLSearchParams(location.search).get('next') || '';
    s.next = /^\/(?:c\/[A-Za-z0-9_-]+(\/chat)?|chat(?:\/[A-Za-z0-9_-]+)?|inbox(?:\/[0-9a-f]+)?|me|u\/[A-Za-z0-9_-]+|p\/[A-Za-z0-9_-]+\/[A-Za-z0-9_-]+)?$/.test(next) ? next : '';   // only a page of this site
    s.invite = /^#invite=(.+)/.exec(location.hash || '')?.[1] || '';
    try { s.data = await api(''); } catch (problem) { box.innerHTML = `<p class="fine center">${esc(problem.message)}</p>`; return; }
    if (s.invite) try { s.page = await api('/invite', 'POST', {invite: s.invite}); } catch (problem) { toast(problem.message); }
    show(s.data.me ? 'me' : canRegister() && !remembered() ? 'register' : 'login');
  }
  start();
})();
