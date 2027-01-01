/* Admin 「订单」 tab: every order of the site, photos and WeChat as well as the AI chat, with who bought it and from where.
 * The one thing to do here is asking ZPay again about an order nobody heard back about. editor.js owns login and the tab bar, and opens this tab with an order number when one is clicked elsewhere. */
window.PDOrders = (() => {
  'use strict';
  const {esc} = window.PDPage;
  const FEATURES = {wechat: '解锁微信（含全部付费动态）', content: '解锁内容（付费动态，不含微信）', contact: '只解锁微信（不含动态）', unlock: 'AI 聊天：解锁', pack: 'AI 聊天：回复套餐', subscription: '订阅'};
  const METHODS = {alipay: '支付宝', demo: '模拟支付（没有真实收款）'};
  const TOLD = {accepted: '确认付款', ignored: '重复或未付款的通知，没有处理', rejected: '没有通过核对', failed: '查询失败'};
  const REASONS = {amount_mismatch: '金额不一致', bad_signature: '签名不正确', trade_conflict: '支付单号已用于别的订单', other_merchant: '不是本站的商户号',
    reference_mismatch: '订单号不一致', no_trade_no: '没有支付单号', already_paid: '之前已经到账', not_paid: '还没有付款', unpaid: '支付平台说还没有付款', unreachable: '连不上支付平台', gateway_error: '支付平台没有正常回答'};
  const s = {root: null, ctx: null, filters: {}, found: null, openId: '', detail: null, asked: 0};
  const yuan = cents => '¥' + (cents / 100).toFixed(2);
  const when = seconds => new Date(seconds * 1000).toLocaleString('zh-CN', {timeZone: 'Asia/Shanghai', hour12: false});
  const bought = o => o.plan ? `订阅「${esc(o.plan)}」` : FEATURES[o.feature] + (o.replies ? `，${o.replies} 条` : '');
  const state = o => o.revoked ? '已撤销' : o.status === 'paid' ? '已付款' : '未付款';

  async function open(root, ctx, reference = '') {
    Object.assign(s, {root, ctx, filters: {q: reference, feature: '', status: '', creator_id: '', since: '', until: ''}, found: null, openId: '', detail: null});
    root.innerHTML = '<p class="stats-loading">正在加载…</p>';
    await load();
    if (reference && s.found?.orders.some(o => o.reference === reference)) await show(reference);
  }
  async function load(more = false) {
    const asked = ++s.asked;   // only the latest choice may draw
    const chosen = Object.fromEntries(Object.entries(s.filters).filter(([, value]) => value));
    try {
      const found = await s.ctx.api('/api/orders/search', {method: 'POST', body: {...chosen, offset: more ? s.found.orders.length : 0}});
      if (asked !== s.asked || !s.ctx.active()) return;
      if (more) found.orders = [...s.found.orders, ...found.orders.filter(o => !s.found.orders.some(old => old.reference === o.reference))];
      else Object.assign(s, {openId: '', detail: null});
      s.found = found;
      draw();
    } catch (error) {
      if (asked !== s.asked || !s.ctx.active()) return;
      if (s.found) s.ctx.toast(error.message, true); else s.root.innerHTML = `<p class="stats-loading">${esc(error.message)}</p>`;
    }
  }
  async function show(reference) {
    try {
      const detail = await s.ctx.api('/api/orders/' + encodeURIComponent(reference));
      if (s.ctx.active()) { Object.assign(s, {openId: reference, detail}); draw(); }
    } catch (error) { s.ctx.toast(error.message, true); }
  }

  /** Asks ZPay about an unpaid order. Only its yes opens anything; the server decides. */
  async function check(reference) {
    try {
      const {outcome, reason, order} = await s.ctx.api(`/api/orders/${encodeURIComponent(reference)}/check`, {method: 'POST'});
      if (!s.ctx.active()) return;
      const row = s.found.orders.find(o => o.reference === reference);
      if (row && row.status !== order.status) { s.found.paid_cents += order.amount_cents; Object.assign(row, {status: order.status, paid_at: order.paid_at}); }
      if (s.openId === reference) s.detail = order;
      draw();
      if (outcome === 'accepted') s.ctx.toast(reason === 'already_paid' ? '这笔订单之前已经到账。' : '支付平台已确认付款，已经开通。');
      else s.ctx.toast(`没有开通：${REASONS[reason] || reason}。`, true);
    } catch (error) { s.ctx.toast(error.message, true); }
  }

  const choice = (name, label, options) => `<select data-od-filter="${name}" aria-label="${label}">${[['', label], ...options].map(([value, text]) =>
    `<option value="${esc(value)}"${value === s.filters[name] ? ' selected' : ''}>${esc(text)}</option>`).join('')}</select>`;
  const today = (back = 0) => new Date(Date.now() + 8 * 3600e3 - back * 86400e3).toISOString().slice(0, 10);   // in Beijing
  const span = days => days ? {since: today(days - 1), until: today()} : {since: '', until: ''};
  const days = () => `<div class="seg" role="group" aria-label="下单日期">${[[0, '全部日期'], [1, '今天'], [7, '近 7 天'], [30, '近 30 天']].map(([n, text]) => {
    const {since, until} = span(n), on = since === s.filters.since && until === s.filters.until;
    return `<button type="button" data-od-days="${n}" class="${on ? 'is-on' : ''}" aria-pressed="${on}">${text}</button>`; }).join('')}</div>
    <span class="od-dates"><input type="date" data-od-filter="since" aria-label="从哪天" value="${esc(s.filters.since)}" max="${esc(s.filters.until)}"> 至 <input type="date" data-od-filter="until" aria-label="到哪天" value="${esc(s.filters.until)}" min="${esc(s.filters.since)}"></span>`;
  const tile = (label, value) => `<div class="stat-tile"><span class="stat-label">${label}</span><span class="stat-value">${value}</span></div>`;

  function draw() {
    const {orders, total, paid_cents: paid, creators} = s.found;
    s.root.innerHTML = `<div class="stats od">
      <form class="cr-add" id="odFind"><input name="q" type="search" maxlength="254" autocomplete="off" value="${esc(s.filters.q)}" aria-label="查找订单" placeholder="用户名、订单号、支付单号、邮箱、IP 或顾客编号"><button class="btn btn-primary" type="submit">查找</button></form>
      <div class="stats-bar">${choice('creator_id', '全部UP主', creators.map(c => [c.id, c.name]))}${choice('feature', '全部商品', Object.entries(FEATURES))}${choice('status', '全部状态', [['paid', '已付款'], ['pending', '未付款']])}</div>
      <div class="stats-bar">${days()}</div>
      <div class="stat-tiles">${tile('订单', total)}${tile('已付款金额', yuan(paid))}</div>
      ${orders.length ? `<table class="stats-table od-table"><thead><tr>${['下单时间', 'UP主', '买了什么', '金额', '状态', '顾客', ''].map(label => `<th scope="col">${label}</th>`).join('')}</tr></thead><tbody>${orders.map(row).join('')}</tbody></table>`
        : '<p class="stats-note">没有符合的订单。</p>'}
      ${orders.length < total ? `<button class="btn btn-ghost" type="button" data-od="more">再显示一些（还有 ${total - orders.length} 笔）</button>` : ''}
      <p class="stats-note">时间按北京时间。有账号的顾客显示用户名；没有账号的显示编号，编号按浏览器区分，换手机或清除浏览器后会变成新编号。订阅算在购买时所在的主页。地区由 IP 推算，手机流量和 VPN 可能不准。退款由客服在站外处理，这里不会显示。</p></div>`;
  }
  function row(o) {
    const on = o.reference === s.openId;
    return `<tr><th scope="row">${when(o.created_at)}</th><td>${esc(o.creator.name)}</td><td>${bought(o)}</td><td>${yuan(o.amount_cents)}</td>
      <td><span class="cr-status${o.status === 'paid' && !o.revoked ? ' active' : ''}">${state(o)}</span></td><td>${buyer(o)}</td>
      <td class="cr-tools"><button type="button" data-od="${on ? 'close' : 'open'}" data-id="${esc(o.reference)}" aria-expanded="${on}">${on ? '收起' : '详情'}</button></td></tr>
      ${on ? `<tr class="st-detail"><td colspan="7">${detail(s.detail)}</td></tr>` : ''}`;
  }
  const buyer = o => o.tester != null ? '后台测试' : `${o.username ? `<b>${esc(o.username)}</b>` : o.customer || '资料已删除'}${o.region ? `<small>${esc(o.region)}</small>` : ''}`;

  /** Lines of [name, value as HTML]; null leaves the line out. */
  const block = (title, lines) => `<section><h3>${title}</h3><dl>${lines.filter(([, value]) => value != null).map(([name, value]) => `<dt>${name}</dt><dd>${value}</dd>`).join('')}</dl></section>`;
  const link = (creator, path = '') => creator.slug ? `<a href="/c/${encodeURIComponent(creator.slug)}${path}" target="_blank" rel="noopener">${esc(creator.name)} ↗</a>` : esc(creator.name);
  function detail(o) {
    const {customer: c, page, chat} = o, ai = o.feature === 'unlock' || o.feature === 'pack', gone = ai && o.tester == null && !c.number, before = !c.ip && !gone;
    const unknown = gone ? '资料已删除' : '没有记录';
    return `<div class="od-cols">
      ${block('买了什么', [['UP主', link(o.creator)], ['商品', bought(o)], ['适用', o.term ? (o.term.for_all ? '全部UP主' : '只限这位UP主') : null], ['有效期', o.term?.expires_at ? `${when(o.term.starts_at)} 至 ${when(o.term.expires_at)}` : null], ['回复条数', o.replies ? `${o.replies} 条` : null],
        ['现在的聊天', chat ? `${chat.unlocked ? '已解锁' : '还没有解锁'} · 累计买了 ${chat.bought} 条 · 还剩 ${chat.left} 条` : ai ? unknown : null],
        ['下单页面', page ? `${link(page)} · ${page.variant === 'b' ? 'B' : 'A'} 页面${page.button ? `，按钮「${esc(page.button)}」` : ''}` : null],
        ['访问权限', ai || o.status !== 'paid' ? null : o.revoked_at ? `已撤销（${when(o.revoked_at)}）` : '有效']])}
      ${block('付款', [['订单号', esc(o.reference)], ['金额', yuan(o.amount_cents)], ['状态', state(o)], ['下单时间', when(o.created_at)], ['付款时间', o.paid_at ? when(o.paid_at) : '—'],
        ['付款方式', esc(METHODS[o.method] || o.method)], ['支付单号', esc(o.trade_no || '—')],
        ['没有到账？', o.status === 'pending' && o.method !== 'demo' ? `<span class="cr-tools"><button type="button" class="go" data-od="check" data-id="${esc(o.reference)}">核实支付</button></span><small>向支付平台查询。确认付过款才会开通。</small>` : null]])}
      ${o.tester != null ? block('顾客', [['身份', `后台测试${o.tester ? `：${esc(o.tester)}` : ''}`], ['IP', esc(c.ip || unknown)]])
        : block('顾客', [['账号', o.username ? esc(o.username) : null], ['账号的邮箱', c.account_email ? `${esc(c.account_email)}（未验证）` : null], ['顾客编号', esc(c.number || unknown)], ['邮箱', c.email ? `${esc(c.email)}${ai ? '' : c.email_verified ? '（已验证）' : '（未验证）'}` : gone ? unknown : '没有留'],
          ['下单时填的邮箱', c.email_typed && c.email_typed !== c.email ? esc(c.email_typed) : null],
          ['IP', esc(c.ip || unknown)], ['地区', esc(c.region || (c.ip ? '查不到' : unknown))], ['设备', esc(c.device || unknown)], ['来源', esc(c.source || unknown)]])}
      ${o.trail.length ? `<section><h3>支付平台的消息</h3><ul>${o.trail.map(e => `<li><span>${when(e.at)}</span><span>${e.source === 'notify' ? '平台通知' : '主动查询'}：${esc(TOLD[e.outcome] || e.outcome)}${e.reason ? `（${esc(REASONS[e.reason] || e.reason)}）` : ''}</span></li>`).join('')}</ul></section>` : ''}</div>
      ${before ? '<p class="stats-note">这笔订单早于「订单」功能，当时没有保存 IP 和设备。</p>' : ''}
      <h3>这位顾客的其他订单${o.others.length ? `（${o.others.length}）` : ''}</h3>${o.others.length ? `<ul>${o.others.map(other => `<li><span>${when(other.created_at)}</span><span>${esc(other.creator.name)} · ${bought(other)} · ${state(other)}</span><strong>${yuan(other.amount_cents)}</strong>
        <span class="cr-tools"><button type="button" data-open-order="${esc(other.reference)}">查看</button></span></li>`).join('')}</ul>` : '<p class="stats-note">没有。按同一个账号、浏览器或邮箱查找。</p>'}`;
  }

  document.addEventListener('click', async event => {
    const {od, id} = event.target.closest('[data-od]')?.dataset || {};
    if (od === 'open') await show(id);
    else if (od === 'close') { Object.assign(s, {openId: '', detail: null}); draw(); }
    else if (od === 'check') await check(id);
    else if (od === 'more') await load(true);
  });
  document.addEventListener('click', async event => {
    const {odDays} = event.target.closest('[data-od-days]')?.dataset || {};
    if (odDays !== undefined) { Object.assign(s.filters, span(Number(odDays))); await load(); }
  });
  document.addEventListener('change', async event => {
    const field = event.target.closest('[data-od-filter]');
    if (field) { s.filters[field.dataset.odFilter] = field.value; await load(); }
  });
  document.addEventListener('submit', async event => {
    const form = event.target.closest('#odFind');
    if (!form) return;
    event.preventDefault();
    s.filters.q = form.elements.q.value.trim();
    await load();
  });
  return {open};
})();
