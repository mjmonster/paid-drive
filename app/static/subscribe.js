/* Choosing a plan and waiting for its payment, shared by her page (app.js) and her AI chat (companion_chat.js). Both draw
 * their own pop-ups; here are the list of plans, what someone already has (the account page shows it too), the order, and asking until ZPay has confirmed. */
window.PDSubscribe = (() => {
  'use strict';
  const {esc, yuan} = window.PDPage;
  const KEY = 'paiddrive.pendingSubscription';   // a phone may freeze this page while the cashier is open
  const day = seconds => new Date(seconds * 1000).toLocaleDateString('zh-CN', {timeZone: 'Asia/Shanghai'});
  const same = (plan, sub) => plan.creator_id === sub.creator_id && (plan.id === sub.plan_id || (plan.daily_replies === sub.daily_replies && plan.features.join() === sub.features.join()));

  /** What buying this plan means for someone who already has one. The server decides the same way (subscriptions.settle). */
  function effect(plan, mine) {
    const until = Math.max(0, ...mine.filter(sub => same(plan, sub)).map(sub => sub.expires_at));
    if (until) return `续费，从 ${day(until)} 开始算`;
    return mine.length ? '马上开始。现在的订阅照常到期，不折算差价' : '';
  }
  /** `attribute`: how the page marks its buttons, e.g. data-action. */
  const list = ({plans, mine}, attribute) => `${mine.length ? `<p class="sub-mine">${mine.map(sub => `已订阅「${esc(sub.name)}」，到 ${day(sub.expires_at)}`).join('<br>')}</p>` : ''}
    <div class="sub-plans">${plans.map(plan => `<article class="sub-plan">${plan.badge ? `<em>${esc(plan.badge)}</em>` : ''}
      <h4>${esc(plan.name)}</h4><p class="sub-price"><b><i>¥</i>${esc(yuan(plan.price_cents))}</b>${plan.original_cents ? `<s>¥${esc(yuan(plan.original_cents))}</s>` : ''}<span>${plan.days} 天 · ${plan.creator_id ? '只限她' : '全部UP主'}</span></p>
      <p class="sub-has">包含：${plan.includes.map(esc).join(' · ')}</p>
      ${plan.note ? `<p>${esc(plan.note)}</p>` : ''}${plan.needs ? `<p>${esc(plan.needs)}</p>` : ''}${effect(plan, mine) ? `<p class="sub-effect">${effect(plan, mine)}</p>` : ''}
      <button class="btn btn-primary btn-block" type="button" ${attribute}="choose-plan" data-id="${esc(plan.id)}">${esc(plan.button)}</button></article>`).join('')}</div>`;

  /** What someone has, as list items. One bought early begins when the one before it ends. */
  const terms = subs => subs.map(sub => {
    const later = sub.starts_at * 1000 > Date.now(), name = `${esc(sub.name)} · ${esc(sub.creator ? sub.creator.name : '全部UP主')}`;
    return `<li>${sub.creator ? `<a href="/c/${encodeURIComponent(sub.creator.slug)}">${name}</a>` : `<b>${name}</b>`}<span>${later ? `${day(sub.starts_at)} 起，` : ''}到 ${day(sub.expires_at)}</span></li>`;
  }).join('');

  const store = work => { try { return work(sessionStorage); } catch { return null; } };
  const parked = () => store(s => s.getItem(KEY)), unpark = () => store(s => s.removeItem(KEY));

  /** `ask(path, body)` posts and answers JSON. `tab` was opened inside the click, or is null. The order, paid or not. */
  async function buy(planId, slug, ask, tab) {
    let order;
    try {
      order = await ask('/api/subscriptions', {plan_id: planId, slug});
      if (order.status !== 'paid') { store(s => s.setItem(KEY, order.id)); cashier(order, tab); } else tab?.close();
    } catch (error) { tab?.close(); throw error; }
    return order;
  }
  function cashier(order, tab) {
    const url = new URL(order.pay_url || '', location.origin);
    if (url.protocol !== 'https:') throw new Error('付款地址暂不可用，请联系客服。');
    if (tab && !tab.closed) { tab.opener = null; tab.location.href = url.href; } else location.assign(url.href);
  }
  async function check(id, ask) {
    const order = await ask(`/api/subscriptions/${encodeURIComponent(id)}/refresh`, {});
    if (order.status === 'paid') unpark();
    return order;
  }
  /** Every 3 seconds for 5 minutes, until paid or `going()` says it no longer matters. */
  async function wait(id, ask, going) {
    for (let n = 0; n < 100; n += 1) {
      await new Promise(done => setTimeout(done, 3000));
      if (!going()) return null;
      try { const order = await check(id, ask); if (order.status === 'paid') return order; } catch { /* asked again */ }
    }
    return null;
  }
  return {list, terms, buy, cashier, check, wait, parked, unpark, day};
})();
