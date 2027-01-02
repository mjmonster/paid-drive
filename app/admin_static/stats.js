/* Admin 「数据」 tab: how many people visit, where they come from and how many buy,
 * for one creator's page or the whole site. The numbers come ready from app/stats.py.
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
  const STEPS = {posts: ['看动态', '打开「动态」瀑布流'], post: ['打开一条动态', '点开一条动态看大图'], uploader: ['看UP主主页', '打开UP主的新主页'], chat: ['看聊天页', '打开「聊天」'], talk_offer: ['想聊天，还没订阅', '点了真人聊天，看到需要订阅'], talk: ['打开真人聊天', '打开和某位UP主的真人聊天'], me: ['看我的', '打开「我的」'],
    plans: ['打开订阅窗口', '点了订阅，看到套餐'], pay: ['点付款', '在订阅窗口点了付款按钮']};
  const percent = value => value == null ? '—' : (value * 100).toFixed(1) + '%';
  const duration = value => value == null ? '—' : [Math.floor(value / 60) && Math.floor(value / 60) + ' 分', (value % 60 || value < 60) && value % 60 + ' 秒'].filter(Boolean).join(' ');
  const FORMATS = {conversion: percent, quick_leave: percent, stay_seconds: duration, revenue_cents: value => '¥' + yuan(value), subscription_cents: value => '¥' + yuan(value)};
  const show = (key, value) => (FORMATS[key] || (n => Number(n).toLocaleString('en-US')))(value);
  const heads = columns => columns.map(([, label, help]) => `<th scope="col" title="${esc(help)}">${label}</th>`).join('');
  const cells = (columns, row) => columns.map(([key]) => `<td>${show(key, row[key])}</td>`).join('');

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
      <div class="stat-tiles">${METRICS.map(([key, label, help]) => `<div class="stat-tile" title="${esc(help)}"><span class="stat-label">${label}</span><span class="stat-value">${show(key, totals[key])}</span></div>`).join('')}</div>
      <h2 class="stats-title">访客来源</h2>
      ${sources.length ? `<table class="stats-table"><thead><tr><th scope="col">来源</th><th scope="col">占比</th>${heads(SOURCES)}</tr></thead>
        <tbody>${sources.map(source).join('')}</tbody></table>` : '<p class="stats-note">这段时间还没有访客。</p>'}
      ${linkMaker()}
      ${appPart()}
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
        <tbody>${steps.map(r => `<tr><th scope="row" title="${esc(STEPS[r.step][1])}">${STEPS[r.step][0]}</th><td><progress class="share" max="1" value="${(r.visitors / visitors).toFixed(3)}" aria-hidden="true"></progress>${percent(r.visitors / visitors)}</td><td>${n(r.visitors)}</td><td>${n(r.times)}</td></tr>`).join('')}</tbody></table>
      ${posts.length ? `<h2 class="stats-title">新版：最多人打开的动态</h2>
      <table class="stats-table"><thead><tr><th scope="col">动态</th><th scope="col">UP主</th><th scope="col">访客</th><th scope="col" title="在这条动态里打开订阅窗口的访客">打开订阅窗口</th><th scope="col">点付款</th></tr></thead>
        <tbody>${posts.map(p => `<tr><th scope="row">${esc(p.text === null ? '（已删除）' : [...p.text].slice(0, 24).join('') || '（没有文字）')}</th><td>${esc(p.by || '—')}</td><td>${n(p.visitors)}</td><td>${n(p.plans)}</td><td>${n(p.pay)}</td></tr>`).join('')}</tbody></table>` : ''}`;
  }
  function source(row) {
    const share = s.data.totals.visitors ? row.visitors / s.data.totals.visitors : 0;
    return `<tr><th scope="row">${esc(row.label)}</th><td><progress class="share" max="1" value="${share.toFixed(3)}" aria-hidden="true"></progress>${percent(share)}</td>${cells(SOURCES, row)}</tr>`;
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
