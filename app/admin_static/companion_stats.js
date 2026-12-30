/* Portal screen 「效果数据」: does anyone want the AI chat? A funnel of people, how much they talk, whether they come
 * back, and what they pay. The numbers come ready from app/companion_stats.py; nothing anyone said is in them. */
window.PDCompanionStats = (() => {
  'use strict';
  const {esc, yuan} = window.PDPage;
  const ENOUGH = 30;   // people at the entrance below which a percentage says little
  const s = {root: null, ctx: null, data: null, days: 30, audience: 'customer', scope: 'all', asked: 0};
  const percent = (part, whole) => whole ? (part / whole * 100).toFixed(1) + '%' : '—';
  const share = (part, whole) => part > whole ? '—' : percent(part, whole);   // arrived another way, so not a share of them
  const count = n => Number(n).toLocaleString('en-US');

  async function open(root, ctx) { Object.assign(s, {root, ctx}); root.innerHTML = '<p class="stats-loading">正在加载数据…</p>'; await load(); }
  async function load() {
    const asked = ++s.asked;   // only the latest choice may draw
    try {
      const data = await s.ctx.api(`/api/companion/stats?days=${s.days}&audience=${s.audience}${s.scope === 'one' ? '&slug=' + encodeURIComponent(s.ctx.slug) : ''}`);
      if (asked === s.asked && s.ctx.active()) { s.data = data; draw(); }
    } catch (error) { if (asked === s.asked && s.ctx.active()) s.root.innerHTML = `<p class="stats-loading">${esc(error.message)}</p>`; }
  }

  const choice = (name, attribute, options, now) => `<div class="seg" role="group" aria-label="${name}">${options.map(([value, label]) =>
    `<button type="button" data-${attribute}="${value}" class="${String(value) === String(now) ? 'is-on' : ''}" aria-pressed="${String(value) === String(now)}">${label}</button>`).join('')}</div>`;
  const tile = (label, value, help) => `<div class="stat-tile" title="${help}"><span class="stat-label">${label}</span><span class="stat-value">${value}</span></div>`;

  /** What the funnel says in one sentence, or that it is too early to say anything. */
  function verdict(steps) {
    const first = steps[0].people;
    if (!first) return s.audience === 'customer' ? '还没有真实粉丝的数据。对粉丝开放以后，这里会显示。' : '这段时间还没有人试用手机预览。';
    if (first < ENOUGH) return `人数太少（${first} 人），先看个大概，不要下结论。`;
    let worst = 1;
    steps.forEach((step, i) => { if (i && steps[i - 1].people - step.people > steps[worst - 1].people - steps[worst].people) worst = i; });
    return `流失最多的一步：「${steps[worst - 1].label}」到「${steps[worst].label}」，${count(steps[worst - 1].people - steps[worst].people)} 人没有继续。`;
  }
  const step = (now, i, steps) => `<tr><th scope="row">${esc(now.label)}</th><td class="cs-bar"><progress class="share" max="1" value="${(steps[0].people ? now.people / steps[0].people : 0).toFixed(3)}" aria-hidden="true"></progress></td>
    <td>${count(now.people)}</td><td>${share(now.people, steps[0].people)}</td><td>${i ? share(now.people, steps[i - 1].people) : '—'}</td></tr>`;

  function draw() {
    const {steps, replies, typical_replies, returned, revenue_cents, days, uploaders, orders, mode, unlock_cents, chooser, trial, topics} = s.data;
    const at = Object.fromEntries(steps.map(one => [one.id, one.people]));
    const cells = (row, first = '') => first + steps.map(one => `<td>${count(row[one.id])}</td>`).join('') + `<td>¥${yuan(row.revenue_cents)}</td>`;
    const heads = steps.map(one => `<th scope="col">${esc(one.label)}</th>`).join('') + '<th scope="col">收入</th>';
    s.root.innerHTML = `<div class="stats-bar">${choice('看谁的数据', 'cs-audience', [['customer', '真实粉丝'], ['test', '后台测试']], s.audience)}
        ${choice('时间范围', 'cs-days', [[7, '近 7 天'], [30, '近 30 天'], [90, '近 90 天']], s.days)}${choice('范围', 'cs-scope', [['all', '全部UP主'], ['one', '只看当前UP主']], s.scope)}</div>
      ${s.audience === 'test' ? '<p class="cp-notice">这些是你们自己在手机预览里的试用，不代表粉丝的兴趣。</p>' : ''}${mode === 'demo' ? '<p class="stats-note">演示模式的数据，和正式数据分开统计，付款是模拟的。</p>' : ''}
      <div class="stat-tiles">${tile('点开率', percent(at.opened, at.seen), '看到入口的人里，点开的比例')}${tile('聊天人数', count(at.chatted), '至少收到过一条回复的人')}
        ${tile('人均回复', count(typical_replies), '每人收到的回复数，取中位数')}${tile('回头率', percent(returned, at.chatted), '聊过的人里，隔天又来聊的比例')}
        ${tile('解锁率', share(at.unlocked, at.viewed), '看过详情页的人里，解锁的比例')}${tile('续买率', share(at.paid, at.unlocked), '解锁的人里，又买了套餐的比例')}${trial.tried ? tile('试聊后解锁', percent(trial.unlocked, trial.tried), `${count(trial.tried)} 人试聊过，${count(trial.unlocked)} 人解锁了同一位UP主`) : ''}
        ${tile('收入', `¥${yuan(revenue_cents)}<small>解锁 ¥${yuan(unlock_cents)} · 套餐 ¥${yuan(revenue_cents - unlock_cents)}</small>`, '只算已确认的付款，不计入UP主结算，也不含订阅。订阅的收入在「数据」里')}</div>
      <h2 class="stats-title">从看到到付款</h2><p class="cs-verdict">${esc(verdict(steps))}</p>
      <table class="stats-table"><thead><tr><th scope="col">步骤</th><th scope="col"><span class="sr-only">占比图</span></th><th scope="col">人数</th><th scope="col">占看到的人</th><th scope="col">占上一步</th></tr></thead><tbody>${steps.map(step).join('')}</tbody></table>
      <h2 class="stats-title">聊什么</h2>${about(topics)}
      <h2 class="stats-title">选人页</h2>${chooser.saw ? `<div class="stat-tiles">${tile('看到选人页', count(chooser.saw), '人数')}${tile('选了一位', percent(chooser.picked, chooser.saw), '看到选人页的人里，点开某位UP主的比例')}${tile('选了别人', percent(chooser.elsewhere, chooser.saw), '看到选人页的人里，选了来源主页以外的UP主的比例')}</div>`
        : '<p class="stats-note">这段时间没有人看到选人页：选人页关着，或者只有一位UP主开启。</p>'}
      ${uploaders.length ? `<h2 class="stats-title">按UP主</h2><p class="stats-note">「看到入口」和「点开」算在来源主页，之后的步骤算在粉丝选中的UP主。</p><table class="stats-table"><thead><tr><th scope="col">UP主</th><th scope="col">被选中</th>${heads}</tr></thead><tbody>${uploaders.map(u => `<tr><th scope="row">${esc(u.name)}</th>${cells(u, `<td>${count(u.picked)}</td>`)}</tr>`).join('')}</tbody></table>` : ''}
      <h2 class="stats-title">每日明细</h2><table class="stats-table"><thead><tr><th scope="col">日期</th>${heads}</tr></thead><tbody>${[...days].reverse().map(d => `<tr><th scope="row">${esc(d.day.slice(5))}</th>${cells(d)}</tr>`).join('')}</tbody></table>
      <h2 class="stats-title">订单 <small>最近 50 笔</small></h2>
      <form class="cr-add" id="csFind"><input name="q" type="search" maxlength="254" autocomplete="off" aria-label="订单号或邮箱" placeholder="顾客给的订单号或邮箱"><button class="btn btn-ghost" type="submit">查找</button></form>
      <div id="csLink" role="status"></div>
      <div id="csOrders">${list(orders)}</div>
      <p class="stats-note">日期按北京时间。同一个人隔天再来，每天各算一次，合计只算一次。看了几位UP主，也只算一个人。这里只统计次数和人数，不包含任何聊天内容，一共 ${count(replies)} 条回复。</p>`;
  }

  /** Topics by how many talked about them. Only topics and counts ever leave the server. */
  function about({shown = [], hidden = 0, least = 0, other = null, missing = []} = {}) {
    const fits = other === null ? '' : `<p class="${other > 0.3 ? 'cp-notice' : 'stats-note'}">${other > 0.3 ? '话题分类不够用：' : ''}${percent(other, 1)} 的消息归到了「其他」。${missing.length ? `粉丝还常聊：${missing.map(esc).join('、')}。` : ''}${other > 0.3 ? '下面的比例先不要当真，请补充新的话题。' : ''}</p>`;
    const few = hidden ? `另有 ${hidden} 个话题不足 ${least} 人，没有显示。` : '';
    if (!shown.length) return `<p class="stats-note">还没有话题数据。${few || '粉丝同意新的隐私政策并开始聊天以后，这里会显示。'}</p>${fits}`;
    return `${fits}<table class="stats-table"><thead><tr>${['话题', '人数', '人均条数', '隔天又来', '买了套餐', '好评'].map(label => `<th scope="col">${label}</th>`).join('')}</tr></thead>
      <tbody>${shown.map(t => `<tr><th scope="row">${esc(t.label)}</th><td>${count(t.people)}</td><td>${count(t.replies)}</td><td>${percent(t.returned, t.people)}</td><td>${percent(t.paid, t.people)}</td><td>${percent(t.up, t.votes)}</td></tr>`).join('')}</tbody></table>
      <p class="stats-note">一个人可以聊几个话题。人均条数是粉丝发的，取中位数。后三列算的是聊过这个话题的人，不代表是话题让他们回来或付款。好评是这些人给过的全部评分。话题由 AI 判断，可能不准，不保存聊天原文。${few}</p>`;
  }

  /** For customer service: an order number or an email leads back to the order. */
  function list(orders) {
    const names = Object.fromEntries((s.data.uploaders || []).map(u => [u.id, u.name]));
    return orders.length ? `<table class="stats-table"><thead><tr>${['订单号', '时间', 'UP主', '买了什么', '金额', '状态', '邮箱', '客服'].map(label => `<th scope="col">${label}</th>`).join('')}</tr></thead>
      <tbody>${orders.map(o => `<tr><th scope="row"><button type="button" class="od-link" data-open-order="${esc(o.reference)}">${esc(o.reference)}</button></th><td>${new Date(o.created_at * 1000).toLocaleString('zh-CN', {timeZone: 'Asia/Shanghai', month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false})}</td><td>${esc(names[o.creator_id] || o.creator_id)}</td><td>${o.kind === 'unlock' ? '解锁，含 ' : '套餐 '}${o.replies} 条</td><td>¥${yuan(o.amount_cents)}</td><td>${o.status === 'paid' ? '已付款' : '待付款'}</td><td>${esc(o.email || '—')}</td><td class="cs-help">${o.person && o.status === 'paid' ? `<button type="button" data-cs-order="move" data-id="${esc(o.reference)}">恢复到新手机</button>` : ''}${o.person && o.underage ? `<button type="button" data-cs-order="adult" data-id="${esc(o.reference)}">解除未成年</button>` : ''}${o.person ? `<button type="button" data-cs-order="erase" data-id="${esc(o.reference)}">删除资料</button>` : ''}</td></tr>`).join('')}</tbody></table>` : '<p class="stats-note">没有订单。</p>';
  }
  /** What customer service can do for the person behind an order. Nothing they said is ever shown. */
  const HELP = {
    move: ['POST', '/move', '', got => { s.root.querySelector('#csLink').innerHTML = `<p class="lk-warn">把这个链接发给顾客，在新手机上打开，聊天和没用完的回复就会恢复。只能用一次，${got.days} 天内有效。请先确认对方是付款的本人。<input readonly value="${esc(got.url)}" aria-label="恢复链接"></p>`; }],
    adult: ['POST', '/adult', '确认这位顾客已满 18 周岁？\n\n系统因为对方说过自己未成年，停止了聊天。请先核实，再解除。', () => s.ctx.toast('已解除，可以继续聊天。')],
    erase: ['DELETE', '/person', '删除这位顾客的全部聊天、记忆和没用完的回复？\n\n不能恢复。付款记录会保留，但不再关联到本人。', () => s.ctx.toast('已删除。')],
  };
  document.addEventListener('click', async event => {
    const {csOrder, id} = event.target.closest('[data-cs-order]')?.dataset || {};
    if (!csOrder) return;
    const [method, path, question, done] = HELP[csOrder];
    if (question && !window.confirm(question)) return;
    try {
      const got = await s.ctx.api(`/api/companion/orders/${encodeURIComponent(id)}${path}`, {method});
      if (csOrder !== 'move') await load();
      done(got);
    } catch (error) { s.ctx.toast(error.message, true); }
  });
  document.addEventListener('submit', async event => {
    const form = event.target.closest('#csFind');
    if (!form) return;
    event.preventDefault();
    const q = form.elements.q.value.trim();
    try { s.root.querySelector('#csOrders').innerHTML = list(q ? (await s.ctx.api('/api/companion/orders/find', {method: 'POST', body: {q, audience: s.audience}})).orders : s.data.orders); }
    catch (error) { s.ctx.toast(error.message, true); }
  });
  document.addEventListener('click', event => {
    for (const [attribute, key] of [['cs-audience', 'audience'], ['cs-days', 'days'], ['cs-scope', 'scope']]) {
      const button = event.target.closest(`[data-${attribute}]`);
      if (button) { const value = button.dataset[{audience: 'csAudience', days: 'csDays', scope: 'csScope'}[key]]; s[key] = key === 'days' ? Number(value) : value; load(); return; }
    }
  });
  return {open};
})();
