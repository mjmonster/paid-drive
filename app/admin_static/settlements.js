/* Admin 「结算」 tab: what each creator has earned, been paid, and is still owed.
 * The admin pays creators outside the site and records it here; nothing is transferred.
 * editor.js owns login and the tab bar and hands this tab its container via PDSettlements.open. */
window.PDSettlements = (() => {
  'use strict';
  const {esc} = window.PDPage;
  const s = {root: null, ctx: null, list: [], openId: '', detail: null, draft: null, armed: '', busy: false};
  const yuan = cents => '¥' + (cents / 100).toFixed(2);
  const when = seconds => new Date(seconds * 1000).toLocaleString('zh-CN', {timeZone: 'Asia/Shanghai', hour12: false});
  const newId = () => crypto.randomUUID().replaceAll('-', '');
  const path = id => '/api/earnings/' + encodeURIComponent(id);

  async function open(root, ctx) {
    Object.assign(s, {root, ctx, openId: '', detail: null, draft: null, armed: ''});
    root.innerHTML = '<p class="stats-loading">正在加载…</p>';
    try {
      s.list = (await ctx.api('/api/earnings')).creators;
      draw();
    } catch (error) { if (ctx.active()) root.innerHTML = `<p class="stats-loading">${esc(error.message)}</p>`; }
  }
  // Every answer about one creator carries everyone's balances too.
  function show(id, result) {
    Object.assign(s, {list: result.creators, openId: id, detail: result, armed: '', draft: {id: newId(), amount: '', note: ''}});
    draw();
  }

  function draw() {
    if (!s.ctx.active()) return;
    const sum = key => s.list.reduce((total, c) => total + c[key], 0);
    const tile = (label, key) => `<div class="stat-tile"><span class="stat-label">${label}</span><span class="stat-value">${yuan(sum(key))}</span></div>`;
    s.root.innerHTML = `<div class="stats">
      <div class="stat-tiles">${tile('待结算', 'owed_cents')}${tile('累计销售', 'earned_cents')}${tile('已结算', 'paid_out_cents')}${tile('本月销售', 'month_cents')}</div>
      <table class="stats-table st-table"><thead><tr><th scope="col">UP主</th><th scope="col">成交</th><th scope="col">本月销售</th><th scope="col">累计销售</th><th scope="col">已结算</th><th scope="col">待结算</th><th scope="col"></th></tr></thead>
        <tbody>${s.list.map(row).join('')}</tbody></table>
      <p class="stats-note">待结算 = 累计销售 − 已结算。这里只做记录，不会自动转账；客服处理的退款不会从这里扣除。</p></div>`;
  }
  function row(c) {
    const on = c.id === s.openId;
    return `<tr><th scope="row">${esc(c.name)}${c.status === 'removed' ? ' <span class="cr-status">已移除</span>' : ''}</th>
      <td>${c.sales}</td><td>${yuan(c.month_cents)}</td><td>${yuan(c.earned_cents)}</td><td>${yuan(c.paid_out_cents)}</td><td><strong>${yuan(c.owed_cents)}</strong></td>
      <td class="cr-tools"><button type="button" data-settle="${on ? 'close' : 'open'}" data-id="${esc(c.id)}" aria-expanded="${on}">${on ? '收起' : '结算 / 明细'}</button></td></tr>
      ${on ? `<tr class="st-detail"><td colspan="7">${detail(c)}</td></tr>` : ''}`;
  }
  function detail(c) {
    const {payouts, orders, orders_limit: limit} = s.detail;
    return `<form class="cr-add" id="payoutForm">
        <input name="amount" inputmode="decimal" autocomplete="off" placeholder="打款金额，最多 ${(c.owed_cents / 100).toFixed(2)}" aria-label="打款金额（元）" value="${esc(s.draft.amount)}" required maxlength="12">
        <input name="note" placeholder="备注，例如转账单号" aria-label="备注" value="${esc(s.draft.note)}" maxlength="200">
        <button class="btn btn-primary" type="submit" ${c.owed_cents > 0 ? '' : 'disabled'}>${s.armed === 'pay' ? '确认已打款' : '记录打款'}</button>
      </form>
      <h3>打款记录</h3>${payouts.length ? `<ul>${payouts.map(payout).join('')}</ul>` : '<p class="stats-note">还没有打款记录。</p>'}
      <h3>成交订单${orders.length === limit ? `（最近 ${limit} 笔）` : ''}</h3>${orders.length
        ? `<ul class="st-orders">${orders.map(o => `<li><span>${when(o.paid_at)}</span><button type="button" class="od-link" data-open-order="${esc(o.reference)}">${esc(o.reference)}</button><strong>${yuan(o.amount_cents)}</strong></li>`).join('')}</ul>`
        : '<p class="stats-note">还没有成交订单。</p>'}`;
  }
  const payout = p => `<li class="${p.cancelled_at ? 'is-cancelled' : ''}"><span>${when(p.created_at)}</span><span>${esc(p.note || '无备注')} · ${esc(p.created_by)}</span><strong>${yuan(p.amount_cents)}</strong>
    ${p.cancelled_at ? '<em>已撤销</em>' : `<span class="cr-tools"><button type="button" class="danger" data-settle="cancel" data-id="${esc(p.id)}">${s.armed === p.id ? '确认撤销' : '撤销'}</button></span>`}</li>`;

  async function run(task) {
    if (s.busy) return;
    s.busy = true;
    try { await task(); } catch (error) { s.armed = ''; s.ctx.toast(error.message, true); draw(); }
    finally { s.busy = false; }
  }

  document.addEventListener('click', async event => {
    const button = event.target.closest('[data-settle]');
    if (!button) return;
    const {settle: action, id} = button.dataset;
    if (action === 'close') { Object.assign(s, {openId: '', detail: null, armed: ''}); draw(); }
    else if (action === 'open') await run(async () => show(id, await s.ctx.api(path(id))));
    else if (s.armed !== id) { s.armed = id; draw(); s.ctx.toast('撤销后金额会回到待结算，记录仍会保留。再点一次确认。', true); }
    else await run(async () => { show(s.openId, await s.ctx.api(`/api/payouts/${encodeURIComponent(id)}/cancel`, {method: 'POST', body: {}})); s.ctx.toast('已撤销。'); });
  });
  document.addEventListener('submit', async event => {
    const form = event.target.closest('#payoutForm');
    if (!form) return;
    event.preventDefault();
    if (s.busy) return;
    const amount = form.elements.amount.value.trim(), note = form.elements.note.value.trim();
    const parts = /^(\d{1,9})(?:\.(\d{1,2}))?$/.exec(amount);
    const cents = parts ? Number(parts[1]) * 100 + Number((parts[2] || '').padEnd(2, '0')) : 0;
    const confirmed = s.armed === 'pay' && s.draft.amount === amount && s.draft.note === note;
    Object.assign(s.draft, {amount, note});
    if (!cents) { s.armed = ''; draw(); s.ctx.toast('请填写正确的金额，例如 128 或 128.50。', true); return; }
    if (!confirmed) {
      s.armed = 'pay';
      draw();
      s.ctx.toast(`将记录打款 ${yuan(cents)} 给${s.list.find(c => c.id === s.openId).name}。再点一次确认。`, true);
      return;
    }
    // The draft keeps its id until the server answers, so a retry cannot record the payout twice.
    await run(async () => {
      const id = s.openId;
      show(id, await s.ctx.api('/api/payouts', {method: 'POST', body: {id: s.draft.id, creator_id: id, amount_cents: cents, note}}));
      s.ctx.toast(`已记录打款 ${yuan(cents)}。`);
    });
  });
  return {open};
})();
