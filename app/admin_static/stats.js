/* Admin 「数据」 tab: how many people visit, where they come from and how many buy,
 * for one creator's page or the whole site. The numbers come ready from app/stats.py
 * and, for registered users, app/user_stats.py.
 * editor.js owns login and the tab bar and hands this tab its container via PDStats.open. */
window.PDStats = (() => {
  'use strict';
  const {esc, yuan} = window.PDPage;
  const s = {root: null, ctx: null, data: null, days: 7, page: '', asked: 0, channel: ''};
  const METRICS = [
    ['visitors', '访客', '来过的浏览器，整段时间内每个只算一次'], ['new_visitors', '新访客', '第一次来的访客'],
    ['views', '访问次数', '页面被打开的次数'],
    ['stay_seconds', '停留时长', '一位访客一天内实际使用页面的时间，取中位数：一半的人比它长，一半比它短'],
    ['quick_leave', '很快离开', '不到 10 秒就离开的访问占比，越低越好'],
    ['tapped', '点了付款', '点过付款按钮的访客'],
    ['orders', '下单', '创建的订单'], ['buyers', '付款人数', '付过款的浏览器，买几次都算一个'], ['conversion', '转化率', '访客中付了款的比例'],
    ['revenue_cents', '收入', '付款成功的金额，包含订阅，不含 AI 聊天的解锁和回复套餐'], ['subscription_cents', '其中订阅', '收入里来自订阅的部分，算在购买时所在的主页'],
  ];
  const DAILY = METRICS.filter(([key]) => key !== 'subscription_cents');   // the tables are as wide as the page already
  const SOURCES = DAILY.filter(([key]) => !['views', 'orders'].includes(key));
  const STEPS = {posts: ['看动态', '打开「动态」瀑布流'], post: ['打开一条动态', '点开一条动态看大图'], uploader: ['看UP主主页', '打开UP主的新主页'], chat: ['看聊天页', '打开「聊天」'], talk_offer: ['想聊天，还没订阅', '点了真人聊天，看到需要订阅'], talk_phone: ['想聊天，还没绑定手机号', '有套餐，看到需要绑定手机号'], talk: ['打开真人聊天', '打开和某位UP主的真人聊天'], me: ['看我的', '打开「我的」'],
    plans: ['打开订阅窗口', '点了订阅，看到套餐'], pay: ['点付款', '在订阅窗口点了付款按钮']};
  const USERS = [
    ['registered', '注册用户', '全部账号，不含受邀的UP主'], ['new', '新注册', '这段时间里注册的账号'],
    ['active_today', '今日活跃', '今天登录着打开过页面或操作过的账号，几台设备只算一个'], ['active_week', '7 天活跃', '最近 7 天里用过本站的账号'], ['active_month', '30 天活跃', '最近 30 天里用过本站的账号'],
    ['paying', '付过款', '付过款的账号，包含 AI 聊天的解锁和回复套餐'], ['never_bought', '从未付款', '注册了但从没付过款'],
    ['repeat', '多次付款', '付过两次或更多的账号'], ['average_cents', '人均消费', '付过款的账号，平均每个一共付了多少，包含 AI 聊天'],
    ['subscribers', '订阅中', '现在有订阅的账号，包含客服开通的'], ['new_subscribers', '新订阅用户', '这段时间里第一次付款订阅的账号'], ['expiring', '7 天内到期', '订阅会在 7 天内结束，还没有续订的账号'],
    ['renewal', '续订率', '这段时间里到期的订阅中，又买了同一位UP主或全部UP主套餐的比例。到期后再买也算，所以以后可能上升'],
  ];
  const USER_DAYS = [USERS[1], ['active', '活跃用户', '当天用过本站的账号'], ['buyers', '付款用户', '当天付过款的账号'], USERS[10]];
  const USER_SOURCES = [['registered', '注册', '这段时间里注册的账号'], ['paying', '其中付过款', ''], ['revenue_cents', '付款金额', '这些账号到现在一共付了多少，包含 AI 聊天']];
  const USER_STEPS = [['visitors', '来过网站', '来过的浏览器'], ['opened', '打开注册页', '看到注册表单'], ['tried', '点了注册', '点过注册按钮，包括没有成功的'], ['done', '注册成功', ''], ['paid', '注册后付款', '注册以后付过款']];
  const USER_PHONE = [['phone_seen', '看到手机号一栏', '注册页、账号页或聊天里'], ['phone_sent', '获取验证码', '点了获取验证码，并且通过了检查'], ['phone_done', '绑定成功', ''], ['phone_forgot', '忘记密码，获取验证码', ''], ['phone_reset', '用手机号重设了密码', '']];
  const percent = value => value == null ? '—' : (value * 100).toFixed(1) + '%';
  const duration = value => value == null ? '—' : [Math.floor(value / 60) && Math.floor(value / 60) + ' 分', (value % 60 || value < 60) && value % 60 + ' 秒'].filter(Boolean).join(' ');
  const FORMATS = {conversion: percent, renewal: percent, average_cents: value => value == null ? '—' : '¥' + yuan(value), quick_leave: percent, stay_seconds: duration, revenue_cents: value => '¥' + yuan(value), subscription_cents: value => '¥' + yuan(value)};
  const show = (key, value) => (FORMATS[key] || (n => n == null ? '—' : Number(n).toLocaleString('en-US')))(value);
  const heads = columns => columns.map(([, label, help]) => `<th scope="col" title="${esc(help)}">${label}</th>`).join('');
  const cells = (columns, row) => columns.map(([key]) => `<td>${show(key, row[key])}</td>`).join('');

  const tiles = (metrics, totals) => `<div class="stat-tiles">${metrics.map(([key, label, help]) => `<div class="stat-tile" title="${esc(help)}"><span class="stat-label">${label}</span><span class="stat-value">${show(key, totals[key])}</span></div>`).join('')}</div>`;
  const share = part => `<td><progress class="share" max="1" value="${part.toFixed(3)}" aria-hidden="true"></progress>${percent(part)}</td>`;

  async function open(root, ctx) {
    Object.assign(s, {root, ctx});
    root.innerHTML = '<p class="stats-loading">正在加载数据…</p>';
    await load();
  }
  async function load() {
    const asked = ++s.asked;   // only the latest choice may draw
    try {
      const data = await s.ctx.api(`/api/stats?days=${s.days}${s.page ? '&page=' + encodeURIComponent(s.page) : ''}`);
      if (asked === s.asked) { s.data = data; draw(); }
    } catch (error) {
      if (asked === s.asked && s.ctx.active()) s.root.innerHTML = `<p class="stats-loading">${esc(error.message)}</p>`;
    }
  }

  function draw() {
    if (!s.ctx.active()) return;
    const {pages, totals, days, sources, mode} = s.data;
    s.root.innerHTML = `<div class="stats">
      <div class="stats-bar">
        <select data-stats-page aria-label="选择主页"><option value="">全部主页（${pages.length}）</option>${pages.map(p => `<option value="${esc(p.id)}" ${p.id === s.page ? 'selected' : ''}>${esc(p.title)}</option>`).join('')}</select>
        <div class="seg" role="group" aria-label="时间范围">${[7, 30].map(n => `<button type="button" data-stats-days="${n}" class="${n === s.days ? 'is-on' : ''}">近 ${n} 天</button>`).join('')}</div>
        ${mode === 'demo' ? '<span class="stats-note">演示模式的数据，和正式数据分开统计</span>' : ''}
      </div>
      ${tiles(METRICS, totals)}
      <h2 class="stats-title">访客来源</h2>
      ${sources.length ? `<table class="stats-table"><thead><tr><th scope="col">来源</th><th scope="col">占比</th>${heads(SOURCES)}</tr></thead>
        <tbody>${sources.map(source).join('')}</tbody></table>` : '<p class="stats-note">这段时间还没有访客。</p>'}
      ${linkMaker()}
      ${notesPart()}
      ${appPart()}
      ${usersPart()}
      <h2 class="stats-title">每日明细</h2>
      <table class="stats-table"><thead><tr><th scope="col">日期</th>${heads(DAILY)}</tr></thead>
        <tbody>${[...days].reverse().map(d => `<tr><th scope="row">${esc(d.day.slice(5))}</th>${cells(DAILY, d)}</tr>`).join('')}</tbody></table>
      <p class="stats-note">日期按北京时间。访客按浏览器计算：换浏览器或清除缓存会算成新访客。同一访客隔天再来，每天各算一次，但总数只算一次，所以每日相加会大于总数。停留时长只算页面在屏幕上且有人操作的时间，切到后台或两分钟没有操作就停止计时；本功能上线前的访问没有记录，显示为 —。来源以访客第一次来时为准。收入来自订单记录，不扣除客服处理的退款。</p>
    </div>`;
  }
  /** The new app, step by step; not there at all before anyone used it. */
  function appPart() {
    const {visitors, steps, posts} = s.data.app, n = value => show('', value);
    if (!visitors) return '';
    return `<h2 class="stats-title">新版：访客走到了哪一步</h2>
      <table class="stats-table"><thead><tr><th scope="col">步骤</th><th scope="col" title="占新版全部访客的比例">占比</th><th scope="col">访客</th><th scope="col">次数</th></tr></thead>
        <tbody>${steps.map(r => `<tr><th scope="row" title="${esc(STEPS[r.step][1])}">${STEPS[r.step][0]}</th>${share(r.visitors / visitors)}<td>${n(r.visitors)}</td><td>${n(r.times)}</td></tr>`).join('')}</tbody></table>
      ${posts.length ? `<h2 class="stats-title">新版：最多人打开的动态</h2>
      <table class="stats-table"><thead><tr><th scope="col">动态</th><th scope="col">UP主</th><th scope="col">访客</th><th scope="col" title="在这条动态里打开订阅窗口的访客">打开订阅窗口</th><th scope="col">点付款</th></tr></thead>
        <tbody>${posts.map(p => `<tr><th scope="row">${esc(p.text === null ? '（已删除）' : [...p.text].slice(0, 24).join('') || '（没有文字）')}</th><td>${esc(p.by || '—')}</td><td>${n(p.visitors)}</td><td>${n(p.plans)}</td><td>${n(p.pay)}</td></tr>`).join('')}</tbody></table>` : ''}`;
  }
  /** Registered users, by account instead of by browser. */
  function usersPart() {
    const {users} = s.data, title = '<h2 class="stats-title">注册用户</h2>';
    if (!users) return `${title}<p class="stats-note">账号属于整个网站，不属于某个主页。请在上方选择「全部主页」查看。</p>`;
    const {since, totals, steps, returned, sources, days, phone} = users;
    return `${title}${tiles(USERS, totals)}
      ${steps ? `<h2 class="stats-title">注册用户：从访问到付款</h2>
      <table class="stats-table"><thead><tr><th scope="col">步骤</th><th scope="col" title="占来过网站的浏览器的比例">占比</th><th scope="col">浏览器</th></tr></thead>
        <tbody>${USER_STEPS.map(([key, label, help]) => `<tr><th scope="row" title="${esc(help)}">${label}</th>${share(steps.visitors ? steps[key] / steps.visitors : 0)}<td>${show('', steps[key])}</td></tr>`).join('')}</tbody></table>
      <p class="stats-note">从 ${esc(steps.since)} 算起，按浏览器计算。</p>` : ''}
      ${phone ? `<h2 class="stats-title">注册用户：手机号</h2>
      <table class="stats-table"><thead><tr><th scope="col">步骤</th><th scope="col">浏览器</th></tr></thead>
        <tbody>${USER_PHONE.map(([key, label, help]) => `<tr><th scope="row" title="${esc(help)}">${label}</th><td>${show('', phone[key])}</td></tr>`).join('')}</tbody></table>` : ''}
      ${sources.length ? `<h2 class="stats-title">注册用户：来自哪个渠道</h2>
      <table class="stats-table"><thead><tr><th scope="col">来源</th>${heads(USER_SOURCES)}</tr></thead>
        <tbody>${sources.map(r => `<tr><th scope="row" class="src-name">${esc(r.label)}</th>${cells(USER_SOURCES, r)}</tr>`).join('')}</tbody></table>` : ''}
      <h2 class="stats-title">注册用户：注册后还回来吗</h2>
      <table class="stats-table"><thead><tr><th scope="col">注册后</th><th scope="col" title="正好在那一天又用过本站">回来的比例</th><th scope="col">回来了</th><th scope="col">已到那一天的用户</th></tr></thead>
        <tbody>${returned.map(r => `<tr><th scope="row">${r.after} 天后</th><td>${percent(r.users ? r.back / r.users : null)}</td><td>${show('', r.back)}</td><td>${show('', r.users)}</td></tr>`).join('')}</tbody></table>
      <h2 class="stats-title">注册用户：每日明细</h2>
      <table class="stats-table"><thead><tr><th scope="col">日期</th>${heads(USER_DAYS)}</tr></thead>
        <tbody>${[...days].reverse().map(d => `<tr><th scope="row">${esc(d.day.slice(5))}</th>${cells(USER_DAYS, d)}</tr>`).join('')}</tbody></table>
      <p class="stats-note">这一部分按账号计算，同一个人用手机和电脑只算一位，不含受邀的UP主。${since ? `活跃和回访从 ${esc(since)} 开始记录，更早的显示为 —。` : '活跃和回访还没有记录。'}「注册后还回来吗」看最近 90 天，不随上方的时间范围变化。金额不扣除客服处理的退款。</p>`;
  }
  function source(row) {
    return `<tr><th scope="row" class="src-name">${esc(row.label)}${['direct', 'unrecorded'].includes(row.source) ? '' : ' ' + noteButton(row.source)}</th>${share(s.data.totals.visitors ? row.visitors / s.data.totals.visitors : 0)}${cells(SOURCES, row)}</tr>`;
  }

  // ---- tagged links ----------------------------------------------------------
  function link() {
    const page = s.data.pages.find(p => p.id === s.page);
    const channel = s.channel.trim().toLowerCase();
    return /^[\p{L}\p{N}_-]{1,32}$/u.test(channel) ? `${location.origin}${page ? '/c/' + encodeURIComponent(page.slug) : '/'}?src=${encodeURIComponent(channel)}` : '';
  }
  function linkMaker() {
    return `<form class="cr-add" id="sourceLink">
      <input name="channel" value="${esc(s.channel)}" placeholder="渠道名，例如 douyin 或 群公告1" aria-label="渠道名" maxlength="32" autocapitalize="off" autocomplete="off" spellcheck="false">
      <button class="btn btn-primary" type="submit">复制推广链接</button>
      <p class="stats-note" id="sourceLinkText">每个渠道发一个专用链接，就能看到各渠道带来的访客和收入。链接指向上方选中的主页。</p>
    </form>`;
  }

  // ---- what a tag stands for -------------------------------------------------
  const noteButton = source => `<button class="tool-link" type="button" data-source-note="${esc(source)}">备注</button>`;
  function notesPart() {
    const notes = Object.entries(s.data.source_notes);
    return `<form class="cr-add" id="sourceNote">
      <input name="source" placeholder="渠道名，例如 01" aria-label="要备注的渠道名" maxlength="100" autocapitalize="off" autocomplete="off" spellcheck="false">
      <input name="note" placeholder="代表什么，例如 小红书第一篇笔记" aria-label="渠道备注" maxlength="60" autocomplete="off">
      <button class="btn btn-primary" type="submit">保存备注</button>
      <p class="stats-note">备注只在后台显示，访客看不到。备注留空再保存，就会删除。</p>
    </form>
    ${notes.length ? `<table class="stats-table"><thead><tr><th scope="col">渠道名</th><th scope="col">备注</th><th scope="col">修改</th></tr></thead>
      <tbody>${notes.map(([source, note]) => `<tr><th scope="row">${esc(source)}</th><td class="src-name">${esc(note)}</td><td>${noteButton(source)}</td></tr>`).join('')}</tbody></table>` : ''}`;
  }
  document.addEventListener('click', event => {
    const button = event.target.closest('[data-source-note]');
    if (!button) return;
    const {source, note} = s.root.querySelector('#sourceNote').elements;
    source.value = button.dataset.sourceNote;
    note.value = s.data.source_notes[source.value] || '';
    note.focus();
  });
  document.addEventListener('submit', async event => {
    const form = event.target.closest('#sourceNote');
    if (!form) return;
    event.preventDefault();
    const {source, note} = form.elements;
    try {
      await s.ctx.api('/api/sources/note', {method: 'PUT', body: {source: source.value.trim(), note: note.value}});
      s.ctx.toast(note.value.trim() ? '备注已保存。' : '备注已删除。');
      await load();
    } catch (error) { s.ctx.toast(error.message, true); }
  });

  document.addEventListener('click', event => {
    const range = event.target.closest('[data-stats-days]');
    if (!range) return;
    s.days = Number(range.dataset.statsDays);
    load();
  });
  document.addEventListener('change', event => {
    const page = event.target.closest('[data-stats-page]');
    if (page) { s.page = page.value; load(); }
  });
  document.addEventListener('submit', async event => {
    const form = event.target.closest('#sourceLink');
    if (!form) return;
    event.preventDefault();
    s.channel = form.elements.channel.value;
    const url = link();
    if (!url) { s.ctx.toast('渠道名只能用文字、数字、- 和 _，不能有空格。', true); return; }
    form.querySelector('#sourceLinkText').textContent = url;
    try { await navigator.clipboard.writeText(url); s.ctx.toast('推广链接已复制。'); }
    catch { s.ctx.toast('当前浏览器无法自动复制，请手动复制下方链接。', true); }
  });
  return {open};
})();
