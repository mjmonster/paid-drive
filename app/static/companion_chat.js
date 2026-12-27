/* The page of an uploader's AI chat: for fans at /c/<her page>/chat, and for a logged-in admin as the phone preview, with
 * her page under it. The address says which; the server checks every request either way (app/companion_talks.py).
 * Her page with the small box, the notice, then the chat. Always labelled AI, easy to leave, copy and clear.
 * What the site says (packs, help, the end of the trial) never sounds like her: she neither sells nor holds anyone back. */
(() => {
  'use strict';
  const {esc} = window.PDPage, L = window.PDLook;
  const el = id => document.getElementById(id);
  const FANS = !location.pathname.includes('/companion-preview/');
  const [BASE, slug] = FANS ? ['', location.pathname.split('/')[2]] : location.pathname.split('/companion-preview/');
  const BREAK = 3 * 3600, REST = 2 * 3600 * 1000;   // a gap in the talk worth a time (s); a reminder to rest (ms)
  // The random wait before a reply, in ms. The model's own time counts towards it. Nothing a rule answers waits.
  const WAIT = {quiet: [400, 1500], typing: [800, 2000], letter: [40, 90], typingMost: 6000};
  const s = {csrf: '', fan: '', name: '', look: null, terms: null, termsVersion: null, minor: false, agreed: false, next: null, slug: '', entry: '', choosing: false, intro: null, avatar: null, unlocked: false, unlock: null, trial: 0, resting: false, talk: [], memories: [], greetings: true, left: null, packs: [], pack: null,
    purchase: '', email: '', order: null, simulated: true, polls: 0, told: new Set(), cancelled: false, busy: false, typing: false, help: false, closed: '', note: ''};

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
  const herPage = `/c/${slug}`;
  const media = (id, size = 'display') => `${FANS ? '/api/companion/media' : BASE + '/api/page-media'}/${encodeURIComponent(id)}?size=${size}`;
  const mine = tail => `/api/companion/fans/${s.fan}${tail}`;
  const UNDERAGE = '这个聊天只对成年人开放，我们就聊到这里吧。有烦心事的话，可以找爸爸妈妈或老师说说。';
  /** What the server knows about this fan replaces what the page thought. */
  function learn(state) {
    if (FANS) s.agreed = state.agreed;   // kept by the site, with the time
    Object.assign(s, {talk: state.messages, left: state.left, unlocked: state.unlocked, unlock: state.unlock, trial: state.trial_rounds, packs: state.packs, memories: state.memories || [], greetings: Boolean(state.fan.greetings), simulated: state.simulated, order: state.order?.status === 'pending' ? state.order : null});
    if (state.fan.underage) Object.assign(s, {closed: UNDERAGE, minor: true});
  }

  // ---- drawing ----
  /** For the statistics (app/companion_stats.py): that someone got this far, once per visit. Never holds anything up. */
  function tell(kind, fan = s.fan) { if (!s.told.has(fan + kind)) { s.told.add(fan + kind); api(`/api/companion/fans/${fan}/events`, 'POST', {kind}).catch(() => {}); } }

  const yuan = cents => String(cents / 100);
  const support = '<button class="ap-kf" type="button" data-do="support"><span>' + L.icon('chat', 14) + '联系客服</span></button>';
  function draw() {
    const out = s.left === 0 && !s.busy, chat = el('chat'), last = s.talk.at(-1);
    chat.classList.toggle('is-out', out && !s.closed);
    chat.classList.toggle('is-help', s.help);
    el('help').hidden = !s.help;
    el('log').hidden = s.help;
    el('left').textContent = s.left == null || s.closed ? '' : s.unlocked ? (s.left ? `还剩 ${s.left} 条回复` : '回复用完了') : s.left ? `试聊还剩 ${s.left} 条` : '试聊已用完';
    el('log').innerHTML = s.talk.map((m, i) => time(m, s.talk[i - 1]) + (m.rest ? `<p class="ap-rest">${esc(m.rest)}</p>`
      : `<p class="ac-msg ${m.role === 'user' ? 'is-me' : ''}">${esc(m.content)}</p>`)).join('')
      + (s.typing ? '<div class="ap-dots" role="img" aria-label="正在输入"><i></i><i></i><i></i></div>' : '')
      + (!s.busy && last?.role === 'assistant' && last.id && s.talk.at(-2)?.role === 'user' ? actions(last) : '');
    el('packs').innerHTML = out && !s.help && !s.closed ? offer() : '';
    el('note').textContent = s.note;
    el('send').hidden = Boolean(s.closed);
    el('closed').hidden = !s.closed;
    el('closed').innerHTML = s.closed ? `<p>${esc(s.closed)}</p><button class="ac-quiet" type="button" data-do="leave">关闭聊天</button>` : '';
    ready();
    el('log').scrollTop = el('log').scrollHeight;   // last: the parts below it have taken their room by now
  }
  function ready() { el('go').disabled = s.busy || !el('text').value.trim(); }
  function time(m, before) {
    if (!m.created_at || (before && m.created_at - (before.created_at || m.created_at) < BREAK)) return '';
    const at = new Date(m.created_at * 1000), clock = at.toLocaleTimeString('zh-CN', {hour: '2-digit', minute: '2-digit', hour12: false});
    return `<span class="ac-time">${at.toDateString() === new Date().toDateString() ? '今天' : `${at.getMonth() + 1}月${at.getDate()}日`} ${clock}</span>`;
  }
  const actions = m => `<div class="ap-acts">${[['up', '像她'], ['down', '不像她'], ['retry', '换一个']].map(([name, label]) =>
    `<button type="button" data-do="${name}" ${name === 'retry' ? '' : `aria-pressed="${m.vote === name}"`}><span>${L.icon(name === 'retry' ? 'redo' : name, 15)}${label}</span></button>`).join('')}</div>`;
  function offer() {
    if (!s.unlocked) return `<section class="ap-packs" aria-label="解锁"><p><b>试聊结束了。</b>解锁${esc(s.name)}，接着刚才的话聊。</p><button class="ac-main" type="button" data-do="unlock">${esc(L.price(s.unlock))}，含 ${s.unlock?.replies ?? 0} 条回复</button></section>`;
    if (!s.packs.length) return `<section class="ap-packs"><p>回复用完了。\n之前的聊天还在，可以复制或清空。</p><footer>${support}</footer></section>`;
    const head = s.cancelled ? (s.simulated ? '还没有付款，也没有扣款。' : '还没有收到付款。如果已经付了，稍等会自动到账，不用重复付。') + '\n想继续聊的话，可以购买回复：' : s.look.texts.ended;
    return `<section class="ap-packs" aria-label="购买回复"><p>${esc(head)}</p><div>${s.packs.map((p, i) =>
      `<button type="button" data-pack="${i}"><b>${p.replies} 条</b>¥${yuan(p.price_cents)}</button>`).join('')}</div>
      <footer><span>付一次，不会自动续费 · 不退款${s.simulated ? '<br>预览：模拟购买，不会扣款' : ''}</span>${support}</footer></section>`;
  }
  function sheet(title, body, close = 'close') {
    el('sheet').hidden = !title;
    el('sheet').innerHTML = title ? `<div class="ap-sheet"><button class="ap-x" type="button" data-do="${close}" aria-label="关闭">${L.icon('close')}</button><h2>${esc(title)}</h2>${body}</div>` : '';
  }
  let toastTimer;
  function toast(text) {
    Object.assign(el('toast'), {textContent: text, hidden: false});
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { el('toast').hidden = true; }, 2600);
  }
  /** The page instead of everything else: why it cannot be opened. */
  function say(text) {
    el('chat').hidden = el('gate').hidden = true;
    if (FANS) Object.assign(el('notice'), {innerHTML: `${esc(text)}<a href="${herPage}">返回主页</a>`, hidden: false});
    else Object.assign(el('notice'), {textContent: text, hidden: false});
  }
  /** Out of the chat: to her page, which for the admin's preview lies under it. */
  const home = () => FANS ? location.assign(herPage) : hideAll();

  // ---- waiting like someone who types ----
  const between = ([least, most]) => least + Math.random() * (most - least);
  const sleep = ms => new Promise(done => setTimeout(done, ms));
  /** Runs one thing at a time. `task` gets `slowly`, which holds an ordinary reply back until it could have been typed. */
  async function busy(task) {
    if (s.busy) return;
    const began = Date.now(), quiet = between(WAIT.quiet);
    Object.assign(s, {busy: true, note: ''});
    const slowly = async asking => {
      const dots = setTimeout(() => { if (s.busy) { s.typing = true; draw(); } }, quiet);
      try {
        const result = await asking;
        if (!result.guard) await sleep(began + quiet + Math.min(WAIT.typingMost, between(WAIT.typing) + result.reply.length * between(WAIT.letter)) - Date.now());
        return result;
      } finally { clearTimeout(dots); }
    };
    draw();
    try { await task(slowly); } catch (error) { s.note = error.message; }
    Object.assign(s, {busy: false, typing: false});
    draw();
  }

  // ---- doing ----
  function send(text) {
    const before = s.talk;
    s.help = false;
    s.talk = [...before, {role: 'user', content: text}];
    el('text').value = '';
    grow();
    const giveBack = () => { s.talk = before; el('text').value = text; grow(); };
    return busy(async slowly => {
      let result;
      try { result = await slowly(api(mine('/chat'), 'POST', {text})); } catch (error) { giveBack(); throw error; }
      if ('left' in result) s.left = result.left;
      if (result.guard === 'trial') { giveBack(); s.note = '回复已经用完，这条没有发送。'; return; }
      if (result.guard === 'crisis') { s.talk = before; s.help = true; return; }
      if (result.guard === 'minor') { Object.assign(s, {closed: result.reply, minor: true}); return; }
      s.talk = [...s.talk, {role: 'assistant', content: result.reply, id: result.id}];
    });
  }
  const another = () => busy(async slowly => {
    const result = await slowly(api(mine('/retry'), 'POST'));
    if (result.guard) { s.note = result.guard === 'trial' ? '回复已经用完，不能再换。' : '没换成，先保留原来这条。'; return; }
    learn(await api(mine('')));
  });
  async function vote(value) {
    const last = s.talk.at(-1);
    await api(`/api/companion/messages/${last.id}/rating`, 'PUT', {vote: value});
    last.vote = value;
    draw();
  }
  // 18+: asked once per device, before anything about the chat. Someone who said no is not asked again on this visit.
  function adult() { try { return s.adult || localStorage.getItem('chatAdult') === '1'; } catch { return Boolean(s.adult); } }
  function consented() { if (FANS) return s.agreed; try { return s.agreed || (s.termsVersion && localStorage.getItem('chatAgreed') === String(s.termsVersion)); } catch { return s.agreed; } }
  /** The rules come once before anything is paid or said, and again when the agreements change. */
  function agreed(next) { if (consented()) { tell('agreed'); return next(); } s.next = next; el('gate').hidden = false; }
  async function enter() {
    tell('opened');
    if (s.minor || !adult()) { el('age').innerHTML = s.minor ? L.farewell(s.terms) : L.question(s.terms); el('age').hidden = false; return; }
    await browse();
  }
  /** Whom to talk to. With nobody to choose between, or the page switched off, straight to the one whose page this is. */
  async function browse() {
    const {chooser, cards} = await api(`/api/companion/choose?slug=${encodeURIComponent(slug)}`, 'POST');
    s.choosing = chooser.on && cards.length > 1;
    if (!s.choosing) return meet(slug);
    el('choose').innerHTML = L.chooser(chooser, cards, media);
    L.aim(el('choose'));
    el('detail').hidden = el('chat').hidden = true;
    el('choose').hidden = false;
    tell('listed', s.entry);
  }
  /** Her introduction, with where this visitor stands with her now. */
  async function meet(whom) {
    if (whom !== s.slug) {
      if (s.busy) { toast('正在回复，稍等一下'); return; }   // the answer belongs to the one being left
      wear(await api(`/api/companion/enter?slug=${encodeURIComponent(whom)}`, 'POST'));
    } else learn(await api(mine('')));
    if (s.minor) { hideAll(); await enter(); return; }
    introduce();
    el('detail').hidden = false;
    el('detail').scrollTop = 0;
    tell('viewed');
    if (!s.order || s.simulated) return;
    await check(true).catch(() => {});   // paid while this page was away?
    if (s.order) { waiting(); s.polls = 0; poll(); }
  }
  function introduce() {
    el('detail').innerHTML = L.detail({name: s.name, avatar: s.avatar, intro: s.intro}, {unlocked: s.unlocked, left: s.left, unlock: s.unlock, talked: s.talk.length > 0}, media);
    L.aim(el('detail'));
  }
  const hideAll = () => { for (const id of ['choose', 'detail', 'chat', 'gate']) el(id).hidden = true; };
  async function talk() {
    sheet('');
    if (!s.resting) { s.resting = true; setInterval(() => { s.talk = [...s.talk, {rest: '你在和 AI 聊天，已经两个小时了，休息一下吧。'}]; draw(); }, REST); }
    el('leave').innerHTML = L.icon(s.choosing ? 'back' : 'close', 22);
    el('leave').ariaLabel = s.choosing ? '返回选人' : '关闭聊天';
    el('chat').hidden = false;
    draw();
    await busy(async () => {
      try { learn(await api(mine('/open'), 'POST')); } catch { s.closed = 'AI 分身在休息，晚点再来吧。'; }
    });
  }
  function leave() {
    sheet('');
    s.help = false;
    el('chat').hidden = true;
    if (s.minor) { home(); return; }
    if (s.choosing) return browse();
    home();
  }
  const row = (name, mark, label, extra = L.icon('right', 17), more = '') => `<button type="button" data-do="${name}" ${more}>${L.icon(mark)}<span>${label}</span>${extra}</button>`;
  const menu = () => sheet('聊天选项', `<div class="ap-rows">${row('memories', 'book', 'AI 记得的事')}
    ${row('greetings', 'bell', '主动问候', '<i class="ap-switch"></i>', `role="switch" aria-checked="${s.greetings}"`)}${row('copy', 'copy', '复制聊天', '')}
    ${row('ask-clear', 'trash', '清空聊天', '', 'class="is-risky"')}${row('about', 'info', '关于 AI 分身')}${row('agreement', 'book', '服务协议')}${row('privacy', 'book', '隐私政策')}${row('support', 'chat', '联系客服')}</div>`);
  const listMemories = () => sheet('AI 记得的事', s.memories.length ? `<ul class="ap-rows">${s.memories.map(m => `<li><span>${esc(m.text)}</span><button type="button" data-do="forget" data-id="${m.id}" aria-label="删除：${esc(m.text)}">${L.icon('trash')}</button></li>`).join('')}</ul>
    <p class="ap-fine">删除后，她不会再提起。健康、证件、住址和钱的事不会被记下。</p>` : '<p>还没有。聊到爱好、宠物、近况时会记下。</p>');
  /** The site writes down what it learnt only after a reply, so ask again. */
  async function memories() { s.memories = (await api(mine(''))).memories || []; listMemories(); }
  function pay() {
    const {kind, replies, price_cents} = s.pack, unlocking = kind === 'unlock';
    sheet(unlocking ? `解锁${s.name}` : `购买 ${replies} 条回复`, `<p>${unlocking ? `含 ${replies} 条回复，` : ''}只能和${esc(s.name)}的 AI 分身聊，不含微信和付费动态。</p>
      <div class="ap-price"><b><small>¥</small>${yuan(price_cents)}</b><span>一次付清<br><strong>付款后不退款，请确认后再购买。</strong></span></div>
      <label class="ap-email">邮箱（选填）<input id="email" type="email" inputmode="email" autocomplete="email" maxlength="254" value="${esc(s.email)}" placeholder="方便以后找回这笔订单"></label>
      <p class="ap-fine">支付方式</p><div class="ap-method">支付宝</div>
      <button class="ac-main" type="button" data-do="pay">去支付宝付款 ¥${yuan(price_cents)}</button>
      <p class="ap-fine">${s.simulated ? '预览：模拟购买，不会打开支付宝，也不会扣款。' : '将在新页面打开支付宝，付款完成后自动到账。'}</p>${support}`, 'cancel');
  }
  /** The same pack again keeps its purchase id: an earlier try may have gone through unseen. */
  function choose(pack) { if (JSON.stringify(pack) !== JSON.stringify(s.pack)) Object.assign(s, {pack, purchase: ''}); }
  async function unlock() {
    choose({kind: 'unlock', ...s.unlock});
    if (s.unlock.price_cents) { pay(); return; }
    learn(await placeOrder());   // nothing to pay
    s.purchase = '';
    introduce();
    toast(`已解锁${s.name}`);
    await talk();
  }
  /** There is no account to log in to, so the order number is the buyer's only proof. Said before Alipay and after. */
  const keep = order => `<div class="ap-order"><span>订单号<b>${esc(order.reference)}</b></span><button type="button" data-do="copy-order">复制订单号</button></div>
    <p class="ap-keep"><b>请截图保存，或复制订单号。</b>本站没有账号，换手机或清除浏览器后，需要凭订单号${s.email ? '或你留的邮箱' : ''}联系客服找回。</p>`;
  const waiting = () => sheet('正在等待付款确认', s.simulated ? `<p>正式环境里，这时会打开支付宝。</p>
    <button class="ac-main" type="button" data-do="paid">模拟：我已完成付款</button><button class="ac-quiet" type="button" data-do="cancel">模拟：没有付款</button>${support}`
    : `<p>在支付宝完成付款后，这里会自动更新，不用重复支付。</p><div class="ap-price"><b><small>¥</small>${yuan(s.order.amount_cents)}</b><span>${s.order.kind === 'unlock' ? `解锁${esc(s.name)}，含 ` : ''}${s.order.replies} 条回复<br>一次付清</span></div>${keep(s.order)}
    <button class="ac-main" type="button" data-do="check">我已完成付款，刷新状态</button><button class="ac-quiet" type="button" data-do="reopen">重新打开支付宝</button>${support}`, 'cancel');
  function placeOrder() {
    // One id per purchase, kept until it succeeds, so trying again after a lost connection cannot buy twice.
    s.purchase ||= [...crypto.getRandomValues(new Uint8Array(16))].map(n => n.toString(16).padStart(2, '0')).join('');
    return api(mine('/orders'), 'POST', {id: s.purchase, ...s.pack, ...(s.email && {email: s.email})});
  }
  /** The replies are there: say so, once. */
  function arrived({left, unlocked, order}) {
    Object.assign(s, {left, unlocked, order: null, receipt: order.reference, purchase: '', cancelled: false, note: ''});
    draw();
    if (s.help) { sheet(''); toast(`已到账，还剩 ${left} 条回复`); return; }   // never over the help page
    introduce();
    const opened = order.kind === 'unlock';
    sheet(opened ? `已解锁${s.name}` : '已到账', `<p>还剩 ${left} 条回复，可以${opened ? '开始聊天' : '继续聊'}了。</p>${keep(order)}<button class="ac-main" type="button" data-do="${opened ? 'talk' : 'close'}">${opened ? '开始聊天' : '继续聊天'}</button>${support}`);
  }
  /** `tab` must be opened inside the click, or browsers block it. Without one (common in WeChat) this page goes there
   * itself, and picks the order up again when it is opened next. */
  function cashier(tab) {
    const url = new URL(s.order.pay_url || '', location.origin || 'http://x');
    if (url.protocol !== 'https:') { tab?.close(); throw new Error('付款地址暂不可用，请联系客服。'); }
    if (tab && !tab.closed) { tab.opener = null; tab.location.href = url.href; } else location.assign(url.href);
  }
  async function startPaying() {
    s.email = el('email').value.trim();
    if (s.simulated) { waiting(); return; }
    const tab = window.open('', '_blank');
    let got;
    try { got = await placeOrder(); } catch (error) { tab?.close(); throw error; }
    if (got.order.status === 'paid') { tab?.close(); arrived(got); return; }
    s.order = got.order;
    cashier(tab);
    waiting();
    s.polls = 0;
    poll();
  }
  async function check(quiet = false) {
    if (!s.order) return;
    const {fan} = s, got = await api(`/api/companion/orders/${s.order.id}/refresh`, 'POST');
    if (s.fan !== fan || !s.order) return;   // another uploader was opened, or this was dealt with, meanwhile
    if (got.order.status === 'paid') arrived(got); else if (!quiet) toast('还没有收到付款，请稍后再试');
  }
  /** Ask every 3 seconds for 5 minutes; coming back to the page asks again. */
  function poll() {
    if (!s.order || s.polls++ >= 100) return;
    setTimeout(async () => { await check(true).catch(() => {}); poll(); }, 3000);
  }
  async function paid() {   // simulated only
    sheet('');
    await busy(async () => { arrived(await placeOrder()); });
  }
  const DO = {
    enter, leave, menu, memories, meet: async whom => { await meet(whom); if (s.slug === whom) tell('picked'); }, unlock: () => agreed(unlock), talk: () => agreed(talk),
    quit: home, back: () => s.choosing ? browse() : home(), pay: startPaying, paid, check: () => check(),
    reopen: () => cashier(window.open('', '_blank')),
    adult: () => { s.adult = true; try { localStorage.setItem('chatAdult', '1'); } catch { /* asked again next time */ } el('age').hidden = true; return enter(); },
    minor: () => { s.minor = true; try { sessionStorage.setItem('chatMinor', '1'); } catch { /* asked again */ } el('age').hidden = true; home(); },
    agreement: () => sheet('服务协议', `<p class="ap-paper">${esc(s.terms.agreement)}</p>`),
    privacy: () => sheet('隐私政策', `<p class="ap-paper">${esc(s.terms.privacy)}</p>`),
    decline: () => { el('gate').hidden = true; s.next = null; },
    dismiss: () => el('smallBox').remove(),
    close: () => sheet(''),
    cancel: () => { sheet(''); s.cancelled = true; draw(); },
    up: () => vote('up'), down: () => vote('down'), retry: another,
    newest: () => { el('log').scrollTop = el('log').scrollHeight; },
    forget: async id => { learn(await api('/api/companion/memories/' + id, 'DELETE')); listMemories(); },
    greetings: async () => { learn(await api(mine('/greetings'), 'PUT', {on: !s.greetings})); menu(); },
    copy: async () => {
      const text = s.talk.filter(m => m.content).map(m => `${m.role === 'user' ? '我' : 'AI 分身'}：${m.content}`).join('\n');
      sheet('');
      try { await navigator.clipboard.writeText(text); toast('聊天已复制'); } catch { toast('这个浏览器不允许复制'); }
    },
    'copy-order': async () => {
      try { await navigator.clipboard.writeText(s.order?.reference || s.receipt); toast('订单号已复制'); } catch { toast('这个浏览器不允许复制，请截图保存'); }
    },
    'ask-clear': () => sheet('清空全部聊天？', '<p>清空后不能恢复。已经用掉的回复不会退回，没用完的还在。</p><button class="ac-dark" type="button" data-do="clear">清空</button><button class="ac-quiet" type="button" data-do="close">取消</button>'),
    clear: async () => {
      sheet('');
      await busy(async () => { await api(mine('/messages'), 'DELETE'); learn(await api(mine('/open'), 'POST')); toast('聊天已清空'); });
    },
    about: () => sheet('关于 AI 分身', `<p class="ap-paper">${esc(s.look.texts.about.replaceAll('{名字}', s.name))}</p>${support}`),
    support: () => sheet(s.support.title, `<p class="ap-paper">${esc(s.support.text)}</p>${s.support.qr ? `<img class="ap-qr" src="${esc(s.support.qr)}" alt="客服二维码"><p class="ap-fine">可以截图保存，在微信扫一扫里从相册识别。</p>`
      : `<p class="ap-keep">${FANS ? '客服暂时联系不上，请晚点再来。' : '客服二维码还没有设置。请在后台「编辑」页面最下方的客服弹窗上传。'}</p>`}`),
  };

  // ---- starting ----
  function drawPage(shown) {
    if (shown.page) {
      const items = new Map(shown.items.map(item => [item.id, item]));
      el('page').innerHTML = window.PDPage.render(shown.page, {editing: false, unlocked: false, wechat: false, pending: false, mediaUrl: id => `${BASE}/api/page-media/${encodeURIComponent(id)}`,
        videoUrl: () => '', item: id => items.get(id), itemUrl: id => items.get(id)?.url || ''});
      const button = el('page').querySelector('[data-action="side-image"]'), chatButton = `${L.icon('chat', 15)}<span>AI 聊天</span>`;
      if (button) { button.innerHTML = chatButton; Object.assign(button.dataset, {action: '', do: 'enter'}); }
      else el('page').querySelector('.hero-cta')?.insertAdjacentHTML('beforeend', `<button class="btn btn-dark" type="button" data-do="enter">${chatButton}</button>`);
    }
    if (!shown.look.box.on) return;
    const parent = shown.look.box.follow ? el('follow') : el('page');
    parent.insertAdjacentHTML('beforeend', `<div class="ac-box" id="smallBox"><button class="ac-box-open" type="button" data-do="enter" aria-label="打开 AI 分身聊天">${L.box(shown.look.box, {...shown, free: shown.trial_rounds, media})}</button>
      <button class="ac-box-close" type="button" data-do="dismiss" aria-label="收起"><span>${L.icon('close', 12)}</span></button></div>`);
    L.place(el('smallBox'), shown.look.box, shown.gradients);
  }
  async function start() {
    try { s.csrf = (await api(FANS ? '/api/companion/session' : '/api/me')).csrf_token; } catch (error) { say(FANS ? error.message : error.status === 401 || error.status === 404 ? '请先在后台登录，再打开这个预览。' : error.message); return; }
    document.body.classList.toggle('is-public', FANS);
    const moving = FANS && /^#move=(.+)/.exec(location.hash || '');   // customer service's link for a new phone
    if (moving) {
      history.replaceState(null, '', location.pathname);
      try { await api('/api/companion/move', 'POST', {code: moving[1]}); toast('已经恢复到这部手机'); } catch (error) { say(error.message); return; }
    }
    let shown;
    try { shown = await api(`/api/companion/enter?slug=${encodeURIComponent(slug)}`, 'POST'); } catch (error) { say(error.message); return; }
    wear(shown);
    s.entry = s.fan;   // the one whose page this is: the entrance and the choosing page count as hers
    document.title = `${shown.name} · AI 分身`;
    if (FANS) {
      try { s.minor ||= sessionStorage.getItem('chatMinor') === '1'; } catch { /* asked again */ }
      await enter();
      el('notice').hidden = true;
      return;
    }
    drawPage(shown);
    el('notice').hidden = true;
    tell('seen');
  }
  /** Everything on the chat page that is hers: words, face, background, and where this visitor stands with her. */
  function wear(shown) {
    Object.assign(s, {slug: shown.slug, fan: shown.fan.id, name: shown.name, avatar: shown.avatar, intro: shown.intro, look: shown.look, terms: shown.terms, termsVersion: shown.terms_version, support: shown.support,
      closed: '', help: false, note: '', cancelled: false, pack: null, purchase: ''});
    learn(shown);
    const {texts, background} = shown.look;
    el('gateTitle').textContent = texts.title;
    el('gateLines').innerHTML = texts.lines.filter(line => shown.trial_rounds || !line.includes('{免费条数}')).map(line => `<li>${L.words(line, shown.trial_rounds)}</li>`).join('');
    el('agree').textContent = texts.button;
    Object.assign(el('text'), {placeholder: texts.placeholder, value: ''});
    el('name').textContent = shown.name;
    el('face').innerHTML = L.face(shown.name, shown.avatar, id => media(id, 'avatar'));
    el('more').innerHTML = L.icon('more', 22);
    el('go').innerHTML = L.icon('send', 21);
    const x = el('gate').querySelector('.ap-x');
    if (x) x.innerHTML = L.icon('close');
    el('chat').classList.toggle('is-dark', background.bubbles === 'dark');
    L.paint(el('back'), background, {...shown, media});
  }
  function grow() { const box = el('text'); box.style.height = '45px'; box.style.height = Math.min(114, Math.max(45, box.scrollHeight || 0)) + 'px'; ready(); }

  el('agree').addEventListener('click', async () => {
    const {next} = s;
    if (FANS) try { await api('/api/companion/agree', 'POST', {version: s.termsVersion}); } catch (error) { toast(error.message); return; }
    Object.assign(s, {agreed: true, next: null});
    try { localStorage.setItem('chatAgreed', String(s.termsVersion)); } catch { /* asked again next time */ }
    tell('agreed');
    el('gate').hidden = true;
    try { await next?.(); } catch (error) { toast(error.message); }
  });
  el('leave').addEventListener('click', () => Promise.resolve(leave()).catch(error => toast(error.message)));
  let atEnd = true;
  el('log').addEventListener('scroll', () => { const log = el('log'); atEnd = log.scrollHeight - log.scrollTop - log.clientHeight < 160; el('newest').hidden = atEnd; });
  /** The keyboard takes part of the screen: the chat keeps to what is left, still showing the newest message.
   * (An iPhone does not shrink the page for its keyboard, only what it calls the visual viewport.) */
  const view = window.visualViewport;
  (view || window).addEventListener('resize', () => {
    if (view) Object.assign(el('chat').style, {top: view.offsetTop + 'px', bottom: 'auto', height: view.height + 'px'});
    if (atEnd) el('log').scrollTop = el('log').scrollHeight;
  });
  el('text').addEventListener('input', grow);
  el('text').addEventListener('keydown', event => { if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) { event.preventDefault(); el('send').requestSubmit(); } });
  el('send').addEventListener('submit', async event => {
    event.preventDefault();
    const text = el('text').value.trim();
    if (text && !s.busy) await send(text);
  });
  document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible' && s.order && !s.simulated) check(true).catch(() => {}); });
  document.addEventListener('click', async event => {
    const chosen = event.target.closest('[data-pack]'), button = event.target.closest('[data-do]');
    if (chosen) { choose({kind: 'pack', ...s.packs[Number(chosen.dataset.pack)]}); tell('chose'); pay(); return; }
    if (button) { try { await DO[button.dataset.do]?.(button.dataset.id); } catch (error) { toast(error.message); } return; }
    if (event.target.closest('#page [data-action]')) toast('这是预览，只能试 AI 聊天');
  });
  start().catch(error => say(error.message));
})();
