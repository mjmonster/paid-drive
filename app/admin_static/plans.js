/* Admin 「订阅」 tab: the plans on sale, who has one, and what the AI costs. Features are tick boxes made from the server's
 * list, so a new one needs nothing here. Parts are drawn apart: using one never loses what was typed in the form. */
window.PDPlans = (() => {
  'use strict';
  const {esc} = window.PDPage;
  const s = {root: null, ctx: null, data: null, found: null, q: '', armed: '', editing: null};   // editing: {id, plan}, id '' = new
  const el = id => document.querySelector('#' + id);
  const yuan = cents => '¥' + (cents / 100).toFixed(2);
  const when = seconds => new Date(seconds * 1000).toLocaleString('zh-CN', {timeZone: 'Asia/Shanghai', hour12: false});
  const whose = id => id ? s.data.creators.find(c => c.id === id)?.name || id : '全部UP主';
  const has = plan => plan.features.map(name => s.data.features[name] || name).join(' + ') + (plan.daily_replies ? `（每天 ${plan.daily_replies} 条）` : '');
  const tool = (action, label, id, cls = '', off = false) => `<button type="button" class="${cls}" data-pl="${action}" data-id="${esc(id)}" ${off ? 'disabled' : ''}>${s.armed === action + id ? '确认' + label : label}</button>`;
  const search = (offset = 0) => s.ctx.api('/api/subscriptions/search', {method: 'POST', body: {q: s.q, offset}});

  async function open(root, ctx) {
    Object.assign(s, {root, ctx, data: null, found: null, q: '', armed: '', editing: null});
    root.innerHTML = '<p class="stats-loading">正在加载…</p>';
    try {
      const [data, found] = await Promise.all([ctx.api('/api/subscriptions'), search()]);
      if (!ctx.active()) return;
      Object.assign(s, {data, found});
    } catch (error) { if (ctx.active()) root.innerHTML = `<p class="stats-loading">${esc(error.message)}</p>`; return; }
    root.innerHTML = '<div class="stats us"><section id="plList"></section><section id="plPages"></section><section id="plEdit"></section><section id="plPeople"></section><section id="plCost"></section></div>';
    list(); pagesList(); edit(); people(); cost();
  }

  function pagesList() {
    el('plPages').innerHTML = `<h2 class="stats-title">改为订阅的主页</h2>
      <p class="stats-note">打开后，这个主页的付费动态只能订阅，绿色按钮只卖微信（不含动态），可以用「单独卖微信」关掉，关掉后微信只能随套餐得到；有包含 AI 聊天的套餐时，她的 AI 聊天也改为订阅。以前买过的人不受影响。关闭就恢复原来的卖法。按钮文字在「编辑」页的「订阅的文字」里改。</p>
      <table class="stats-table"><thead><tr>${['主页', '在售套餐', '卖法', '单独卖微信', ''].map(t => `<th scope="col">${t}</th>`).join('')}</tr></thead><tbody>${s.data.creators.map(c => `<tr><th scope="row"><a href="/c/${encodeURIComponent(c.slug)}" target="_blank" rel="noopener">${esc(c.name)} ↗</a></th>
        <td>${c.offers || (c.subscribing ? '<span class="us-warn">没有，顾客买不到动态</span>' : 0)}</td><td><span class="cr-status${c.subscribing ? ' active' : ''}">${c.subscribing ? '订阅' : '一次付清'}</span></td>
        <td class="cr-tools">${!c.subscribing ? '—' : `<span class="cr-status${c.wechat_alone ? ' active' : ''}">${c.wechat_alone ? '开' : '关'}</span> ${c.wechat_alone ? tool('wechat-off', '关闭', c.id) : tool('wechat-on', '打开', c.id, 'go')}`}</td>
        <td class="cr-tools">${c.subscribing ? tool('once', '恢复一次付清', c.id) : tool('subscribe', '改为订阅', c.id, 'go')}</td></tr>`).join('')}</tbody></table>`;
  }

  function list() {
    const {plans, templates, accounts_open: on, cost: {per_reply: each}} = s.data;
    const full = p => p.daily_replies && each ? `<br><small>每天用满约 ¥${(each * p.daily_replies * p.days).toFixed(2)} 成本</small>` : '';
    el('plList').innerHTML = `<h2 class="stats-title">套餐</h2>
      ${on ? '' : '<p class="us-warn">账号还没有开放，所以现在不能订阅。请先在「用户」里开放账号。</p>'}
      ${s.data.outdated.length ? `<p class="us-warn">改为订阅前，请先更新 AI 聊天的文字：${s.data.outdated.map(esc).join('；')}。请到「AI 分身」的「协议和法律文字」，里面已经填好新的写法，看过再保存。</p>` : ''}
      ${plans.length ? `<table class="stats-table"><thead><tr>${['套餐', '适用', '价格', '时长', '包含', '状态', ''].map(t => `<th scope="col">${t}</th>`).join('')}</tr></thead><tbody>${plans.map((p, i) =>
        `<tr><th scope="row">${esc(p.name)}</th><td>${esc(whose(p.creator_id))}</td><td>${yuan(p.price_cents)}${p.original_cents ? ` <s>${yuan(p.original_cents)}</s>` : ''}</td><td>${p.days} 天</td><td>${esc(has(p))}${full(p)}</td>
        <td><span class="cr-status${p.on_sale ? ' active' : ''}">${p.on_sale ? '已上架' : '未上架'}</span></td>
        <td class="cr-tools">${tool('up', '↑', p.id, '', !i)}${tool('down', '↓', p.id, '', i === plans.length - 1)}${tool('edit', '编辑', p.id)}${tool('copy', '复制', p.id)}${p.on_sale ? tool('off', '下架', p.id) : tool('on', '上架', p.id, 'go')}${p.ordered ? '' : tool('delete', '删除', p.id, 'danger')}</td></tr>`).join('')}</tbody></table>` : '<p class="stats-note">还没有套餐。用下面的模板新建一个。</p>'}
      <p class="cr-tools pl-new">${templates.map((t, i) => tool('new', `+ 新建「${esc(t.name)}」`, String(i))).join('')}</p>
      <p class="stats-note">包含「真人聊天」的套餐，在真人聊天对所有人开放前，只有测试账号能看到和购买，而且只在打开了真人聊天的UP主主页上出现。修改或下架套餐，不会影响已经订阅的人：他们按购买时的内容用到到期。支付平台不支持自动续费，到期后需要顾客再次购买；提前续费会加在剩余时间后面。</p>`;
  }

  function edit() {
    if (!s.editing) { el('plEdit').innerHTML = ''; return; }
    const {id, plan: p} = s.editing, money = cents => cents ? String(cents / 100) : '';
    const text = (label, name, value, longest, help = '') => `<label>${label}${help ? `<small> ${help}</small>` : ''}<input name="${name}" maxlength="${longest}" value="${esc(value)}"></label>`;
    const number = (label, name, value, more, help = '') => `<label>${label}${help ? `<small> ${help}</small>` : ''}<input name="${name}" type="number" ${more} value="${esc(value)}"></label>`;
    el('plEdit').innerHTML = `<h2 class="stats-title">${id ? '编辑套餐' : '新建套餐'}</h2><form id="plForm" class="cp-settings us-form">
      ${text('名称', 'name', p.name, 20)}
      <label>适用<select name="creator_id"><option value="">全部UP主（包括以后新增的）</option>${s.data.creators.map(c => `<option value="${esc(c.id)}"${c.id === p.creator_id ? ' selected' : ''}>只限 ${esc(c.name)}</option>`).join('')}</select></label>
      ${number('时长（天）', 'days', p.days, 'min="1" max="3660" step="1"')}
      ${number('价格（元）', 'price', money(p.price_cents), 'min="0.01" step="0.01"')}
      ${number('原价（元）', 'original', money(p.original_cents), 'min="0.01" step="0.01"', '可留空。会划掉，显示在价格旁边')}
      <fieldset><legend>包含</legend><p class="stats-note">勾选「微信」时，订阅期间能看到联系方式，到期后不再显示，但已经加上的好友不会自动删除。适用「全部UP主」的套餐会打开所有UP主的微信。</p>${Object.entries(s.data.features).map(([name, label]) => `<label class="acct-tick"><input type="checkbox" name="feature:${esc(name)}"${p.features.includes(name) ? ' checked' : ''}><span>${esc(label)}</span></label>`).join('')}</fieldset>
      ${number('AI 聊天每天的回复条数', 'daily_replies', p.daily_replies, 'min="0" max="1000" step="1"', '北京时间每天 0 点重新计算，用不完不累计。「全部UP主」的套餐，所有UP主共用这个条数')}
      ${text('角标', 'badge', p.badge, 12, '可留空，例如：推荐')}${text('说明', 'note', p.note, 120, '可留空')}${text('按钮文字', 'button', p.button, 16)}
      <p class="lk-save"><button class="btn btn-primary" type="submit">保存</button><button class="btn btn-ghost" type="button" data-pl="close" data-id="">取消</button></p></form>`;
  }
  function read(fields) {
    const cents = value => value.trim() ? Math.round(Number(value) * 100) : null;
    const features = Object.keys(s.data.features).filter(name => fields['feature:' + name]?.checked);
    return {name: fields.name.value, creator_id: fields.creator_id.value || null, days: Number(fields.days.value), price_cents: cents(fields.price.value), original_cents: cents(fields.original.value),
      features, daily_replies: features.includes('companion') ? Number(fields.daily_replies.value) : 0, badge: fields.badge.value, note: fields.note.value, button: fields.button.value};
  }

  const state = o => o.revoked ? '已停止' : o.status !== 'paid' ? '未付款' : o.expires_at * 1000 < Date.now() ? '已到期' : o.starts_at * 1000 > Date.now() ? '还没开始' : '有效';
  /** Opened by customer service, without a payment (「用户」 tab). */
  const gifts = given => !given.length ? '' : `<h3 class="stats-title">客服开通 <small>不收款，不计入收入 · 最近 50 个</small></h3>
      <table class="stats-table"><thead><tr>${['用户', '套餐', '原因', '状态', '到期', '谁开通的', ''].map(t => `<th scope="col">${t}</th>`).join('')}</tr></thead><tbody>${given.map(g => { const now = state({...g, status: 'paid'}); return `<tr><th scope="row">${esc(g.username)}</th><td>${esc(g.name)}<br><small>${esc(whose(g.creator_id))} · ${g.days} 天</small></td><td>${esc(g.reason)}</td>
        <td><span class="cr-status${now === '有效' ? ' active' : ''}">${now}</span></td><td>${when(g.expires_at)}</td><td>${esc(g.given_by)}<br><small>${when(g.created_at)}</small></td><td class="cr-tools">${g.revoked ? tool('unend', '恢复', g.id) : tool('end', '停止', g.id, 'danger')}</td></tr>`; }).join('')}</tbody></table>`;
  function people() {
    const {subscriptions: orders, total, paid_cents: paid, active, given} = s.found;
    el('plPeople').innerHTML = `<h2 class="stats-title">订阅的人 <small>现在有效 ${active} 人 · 查到的订单共收款 ${yuan(paid)}</small></h2>
      <form class="cr-add" id="plFind"><input name="q" type="search" maxlength="100" autocomplete="off" value="${esc(s.q)}" aria-label="查找订阅" placeholder="用户名、订单号或支付单号"><button class="btn btn-primary" type="submit">查找</button></form>
      ${orders.length ? `<table class="stats-table"><thead><tr>${['用户', '套餐', '金额', '状态', '到期', '订单号', ''].map(t => `<th scope="col">${t}</th>`).join('')}</tr></thead><tbody>${orders.map(o =>
        `<tr><th scope="row">${esc(o.username)}</th><td>${esc(o.name)}<br><small>${esc(whose(o.creator_id))} · ${o.days} 天</small></td><td>${yuan(o.amount_cents)}</td><td><span class="cr-status${state(o) === '有效' ? ' active' : ''}">${state(o)}</span></td>
        <td>${o.expires_at ? when(o.expires_at) : '—'}</td><td><button type="button" class="od-link" data-open-order="${esc(o.reference)}">${esc(o.reference)}</button></td><td class="cr-tools">${o.status !== 'paid' ? '' : o.revoked ? tool('restore', '恢复', o.id) : tool('revoke', '停止', o.id, 'danger')}</td></tr>`).join('')}</tbody></table>` : '<p class="stats-note">没有符合的订单。</p>'}
      ${orders.length < total ? `<button class="btn btn-ghost" type="button" data-pl="more" data-id="">再显示一些（还有 ${total - orders.length} 笔）</button>` : ''}
      <p class="stats-note">「停止」只是立刻收回权限，退款由客服在站外处理。</p>${gifts(given)}`;
  }

  function cost() {
    const c = s.data.cost, r = c.rates;
    el('plCost').innerHTML = `<h2 class="stats-title">AI 成本 <small>近 ${c.days} 天</small></h2>
      <div class="stat-tiles">${[['AI 回复', c.replies], ['估计成本', '¥' + c.yuan.toFixed(2)], ['平均每条', c.per_reply == null ? '—' : '¥' + c.per_reply.toFixed(4)]].map(([label, value]) => `<div class="stat-tile"><span class="stat-label">${label}</span><span class="stat-value">${value}</span></div>`).join('')}</div>
      <form id="plRates" class="cp-settings us-form"><p class="stats-note">模型服务商的价格，每 100 万 token 多少元。</p>
      ${[['hit', '输入（缓存命中）'], ['miss', '输入（缓存未命中）'], ['output', '输出']].map(([name, label]) => `<label>${label}<input name="${name}" type="number" min="0" step="any" value="${r[name]}"></label>`).join('')}
      <p class="lk-save"><button class="btn btn-primary" type="submit">保存价格</button></p></form>
      <p class="stats-note">按服务商返回的用量计算，包含整理记忆的用量，以及后台试聊。DeepSeek 在工作日 9:00–12:00 和 14:00–18:00 收双倍价格，这里没有计算在内，所以实际会高一些。实际费用以服务商账单为准。</p>`;
  }

  // ---- changes --------------------------------------------------------------------------
  const path = id => '/api/subscriptions/plans/' + encodeURIComponent(id), find = id => s.data.plans.find(p => p.id === id);
  async function changed(where, method, body, done) { s.data = await s.ctx.api(where, {method, body}); s.ctx.toast(done); }
  const start = (id, plan) => { s.editing = {id, plan}; edit(); el('plEdit').scrollIntoView({block: 'start'}); };
  function move(id, by) {
    const ids = s.data.plans.map(p => p.id), from = ids.indexOf(id);
    [ids[from], ids[from + by]] = [ids[from + by], ids[from]];
    return changed('/api/subscriptions/plans/order', 'PUT', {ids}, '顺序已更新。');
  }
  const revoke = async (id, on) => { await changed(`/api/subscriptions/orders/${encodeURIComponent(id)}/revoked`, 'PUT', {on}, on ? '已停止。' : '已恢复。'); s.found = await search(); };
  const end = async (id, on) => { await changed(`/api/subscriptions/given/${encodeURIComponent(id)}/revoked`, 'PUT', {on}, on ? '已停止。' : '已恢复。'); s.found = await search(); };
  const page = (id, on) => changed('/api/subscriptions/pages/' + encodeURIComponent(id), 'PUT', {on}, on ? '已改为订阅，主页马上生效。' : '已恢复一次付清。');
  const wechat = (id, on) => changed(`/api/subscriptions/pages/${encodeURIComponent(id)}/wechat`, 'PUT', {on}, on ? '已打开，绿色按钮单独卖微信。' : '已关闭，微信只能随套餐得到。');
  const ARMED = {'wechat-off': '关闭后，微信只能随套餐得到；没有包含微信的套餐时，绿色按钮不显示。再点一次确认。', subscribe: '这个主页会马上改为订阅。再点一次确认。', once: '这个主页会马上恢复一次付清。再点一次确认。', delete: '删除后不能恢复。再点一次确认。', revoke: '这位用户会立刻失去这个套餐的权限。再点一次确认。', end: '这位用户会立刻失去这个套餐的权限。再点一次确认。'};
  const DO = {
    'wechat-on': id => wechat(id, true), 'wechat-off': id => wechat(id, false),
    subscribe: id => page(id, true), once: id => page(id, false),
    new(id) {   // one with WeChat starts with one uploader: for all, it would open everyone's
      const template = s.data.templates[Number(id)];
      start('', template.features.includes('wechat') ? {...template, creator_id: s.data.creators[0]?.id ?? null} : template);
    },
    edit: id => start(id, find(id)), copy: id => start('', find(id)), close: () => { s.editing = null; edit(); },
    up: id => move(id, -1), down: id => move(id, 1),
    on: id => changed(path(id) + '/sale', 'PUT', {on: true}, '已上架。'), off: id => changed(path(id) + '/sale', 'PUT', {on: false}, '已下架。已经订阅的人不受影响。'),
    delete: id => changed(path(id), 'DELETE', undefined, '已删除。'), revoke: id => revoke(id, true), restore: id => revoke(id, false), end: id => end(id, true), unend: id => end(id, false),
    async more() { const next = await search(s.found.subscriptions.length); s.found = {...next, subscriptions: [...s.found.subscriptions, ...next.subscriptions.filter(o => !s.found.subscriptions.some(old => old.id === o.id))]}; },
  };
  document.addEventListener('click', async event => {
    const {pl, id = ''} = event.target.closest('[data-pl]')?.dataset || {};
    if (!pl) return;
    const sure = s.armed === pl + id;
    s.armed = '';
    if (ARMED[pl] && !sure) { s.armed = pl + id; s.ctx.toast(ARMED[pl], true); }
    else try { await DO[pl](id); } catch (error) { s.ctx.toast(error.message, true); }
    if (s.ctx.active()) { list(); pagesList(); people(); }
  });
  document.addEventListener('submit', async event => {
    const [form, finding, rates] = ['#plForm', '#plFind', '#plRates'].map(name => event.target.closest(name));
    if (!form && !finding && !rates) return;
    event.preventDefault();
    try {
      if (form) {
        const {id} = s.editing;
        await changed(id ? path(id) : '/api/subscriptions/plans', id ? 'PUT' : 'POST', read(form.elements), id ? '已保存。' : '已新建。确认无误后点「上架」。');
        s.editing = null;
        edit();
      } else if (finding) { s.q = finding.elements.q.value.trim(); s.found = await search(); }
      else { await changed('/api/subscriptions/rates', 'PUT', Object.fromEntries(['hit', 'miss', 'output'].map(name => [name, Number(rates.elements[name].value)])), '价格已保存。'); cost(); }
      if (s.ctx.active()) { list(); pagesList(); people(); }
    } catch (error) { s.ctx.toast(error.message, true); }
  });
  return {open};
})();
