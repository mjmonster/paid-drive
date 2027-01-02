/* Admin 「真人聊天」 tab: what has to be looked at, the test of the chat with a person, and its rules. What people wrote is shown only for
 * an open case, and every look is written down. Parts are drawn apart: using one never loses what was typed in another. */
window.PDDirect = (() => {
  'use strict';
  const {esc, beijing} = window.PDPage;
  const s = {root: null, ctx: null, data: null, armed: '', look: null};
  const el = id => document.querySelector('#' + id);
  const LIMITS = {longest: ['一条消息最多多少字', 2000], a_minute: ['每人每分钟最多几条', 60], a_day: ['每人每天对每位UP主最多几条（北京时间 0 点重新计算）', 1000]};
  const KINDS = {crisis: '可能想伤害自己', minor: '说自己未满 18 岁，聊天已自动关闭', report: '举报'};
  const tool = (action, label, id, cls = '', message = '') => `<button type="button" class="${cls}" data-di="${action}" data-id="${esc(id)}" data-message="${esc(message)}">${s.armed === action + id + message ? '确认' + label : label}</button>`;

  async function open(root, ctx) {
    Object.assign(s, {root, ctx, data: null, armed: '', look: null});
    root.innerHTML = '<p class="stats-loading">正在加载…</p>';
    try { s.data = await ctx.api('/api/direct'); } catch (error) { if (ctx.active()) root.innerHTML = `<p class="stats-loading">${esc(error.message)}</p>`; return; }
    if (!ctx.active()) return;
    root.innerHTML = `<div class="stats us">${['Cases', 'Blocked', 'Uploaders', 'Stage', 'Testers', 'People', 'Limits', 'Banned', 'Terms'].map(name => `<section id="ds${name}"></section>`).join('')}</div>`;
    lists(); limits(); banned(); terms();
  }
  const lists = () => { cases(); blocked(); uploaders(); stage(); testers(); people(); };

  const mutable = c => c.kind === 'report' && c.by_side === 'uploader';   // never who reported, nor who may be in danger
  const WHY = '<label class="di-why">禁言原因（粉丝会看到）<input class="text-input" id="diWhy" maxlength="40" value="违反聊天规则"></label>';
  function cases() {
    const all = s.data.cases, who = c => c.kind === 'report' ? (c.by_side === 'fan' ? `${c.username} 举报了 ${c.uploader}` : `${c.uploader} 举报了 ${c.username}`) : `${c.username}，在和 ${c.uploader} 的聊天里`;
    el('dsCases').innerHTML = `<h2 class="stats-title">需要处理 <small>${all.length ? `${all.length} 件` : '没有'}</small></h2>
      ${all.map(c => `<div class="us-form"><b>${KINDS[c.kind]}</b><p class="stats-note">${esc(who(c))} · ${esc(beijing(c.created_at))}${c.reason ? `<br>原因：${esc(c.reason)}` : ''}</p>
        ${s.look?.id === c.id ? `<ul class="di-said">${s.look.messages.map(m => `<li class="${m.about ? 'is-about' : ''}"><small>${esc(m.author)}${m.side === 'uploader' ? '（UP主）' : ''} · ${esc(beijing(m.at))}</small><span>${esc(m.text)}</span><span class="cr-tools">${m.removed ? '已删除' : tool('message', '删除', c.id, 'danger', String(m.id))}</span></li>`).join('')}</ul>` : ''}
        <span class="cr-tools">${s.look?.id === c.id ? '' : tool('look', '查看消息', c.id, 'go')}${mutable(c) ? tool('mute', '禁言这位粉丝', c.user_id, 'danger') : ''}${c.kind === 'minor' ? tool('adult', '是误会，恢复聊天', c.user_id) : ''}${tool('close', '处理完了', c.id)}</span></div>`).join('')}
      ${all.some(mutable) ? WHY : ''}
      <p class="stats-note">点「查看消息」会显示这条消息和前后各 10 条，并记录是谁看的。没有人举报的聊天，这里看不到。UP主账号有问题时，请在「用户」里取消关联。可能想伤害自己的消息，粉丝当时已经看到求助电话，收件箱里也会排在最前面。</p>`;
  }
  const REASONS = {refused_contact: '联系方式或链接', refused_sexual: '色情内容', refused_paid: '付费内容', refused_word: '后台列出的词', refused_young: '说自己未满 18 岁'};
  /** The reason for muting has one field: with the cases, or here when none of them needs it. */
  function blocked() {
    const all = s.data.blocked, muted = new Set(s.data.people.filter(p => p.muted_at).map(p => p.user_id)), can = p => p.side === 'fan' && !muted.has(p.user_id);
    el('dsBlocked').innerHTML = `<h2 class="stats-title">被拦下的消息 <small>${all.length ? `近 30 天，${all.length} 人` : '近 30 天没有'}</small></h2>
      ${all.length ? `<table class="stats-table"><tbody>${all.map(p => `<tr><th scope="row">${esc(p.username)}${p.side === 'uploader' ? '（UP主）' : ''}</th><td>${p.times} 次：${Object.entries(p.why).map(([why, times]) => `${esc(REASONS[why] || why)} ${times}`).join('，')}<br><small>最近 ${esc(beijing(p.last_at))}</small></td>
        <td class="cr-tools">${can(p) ? tool('mute', '禁言', p.user_id, 'danger') : muted.has(p.user_id) ? '已禁言' : ''}</td></tr>`).join('')}</tbody></table>` : ''}
      ${all.some(can) && !s.data.cases.some(mutable) ? WHY : ''}
      <p class="stats-note">系统没有发出这些消息，对方看不到。这里只记次数和原因，不保存内容，30 天后删除。次数多的粉丝可以禁言；UP主账号请在「用户」里取消关联。</p>`;
  }
  const wait = seconds => seconds < 3600 ? `${Math.max(1, Math.round(seconds / 60))} 分钟` : seconds < 86400 ? `${Math.round(seconds / 360) / 10} 小时` : `${Math.round(seconds / 8640) / 10} 天`;
  function uploaders() {
    el('dsUploaders').innerHTML = `<h2 class="stats-title">哪些UP主可以聊</h2><table class="stats-table"><thead><tr>${['UP主', '能聊的订阅', '在等回复', '通常多久回复', '近 30 天在聊', ''].map(t => `<th scope="col">${t}</th>`).join('')}</tr></thead><tbody>${s.data.uploaders.map(u =>
      `<tr><th scope="row">${esc(u.name)} <span class="cr-status${u.on ? ' active' : ''}">${u.on ? '已打开' : '未打开'}</span>${u.chat_on ? '' : '<br><small>她的聊天已在「UP主」里整个关闭，这里的设置暂时不起作用</small>'}${u.answering ? '' : '<br><small>没有人回复：先在「用户」里邀请UP主账号</small>'}${u.on && !u.plans ? '<br><small class="us-warn">没有上架包含「真人聊天」的套餐</small>' : ''}</th>
      <td>${u.subscribers}</td><td>${u.waiting}${u.long ? `<br><small class="us-warn">${u.long} 人超过一天</small>` : ''}</td><td>${u.usual_wait == null ? '—' : wait(u.usual_wait)}</td><td>${u.talking}</td><td class="cr-tools">${u.on ? tool('leave', '关闭', u.id, 'danger') : tool('join', '打开', u.id, 'go')}</td></tr>`).join('')}</tbody></table>
      <p class="stats-note">只有打开的UP主，才会卖和显示「真人聊天」。关闭后，以前的消息还能看，但粉丝不能再发，已经付的钱由客服处理。最后一个UP主账号被取消关联时，会自动当作关闭。通常多久回复，是从粉丝第一条没回复的消息算起，取中间值。</p>`;
  }
  function stage() {
    const at = s.data.stage, checked = s.data.phones_open, button = (action, label, cls) => `<button type="button" class="${cls}" data-di="${action}">${s.armed === action ? '确认' + label : label}</button>`;
    el('dsStage').innerHTML = `<h2 class="stats-title">真人聊天</h2><p class="us-switch"><span class="cr-status${at === 'off' ? '' : ' active'}">${{off: '未开放', test: '测试中', on: '已开放'}[at]}</span>
      <span class="cr-tools">${at !== 'on' ? button('on', '对所有人开放', 'go') : ''}${{off: button('test', '开始测试'), test: button('off', '停止测试', 'danger'), on: button('shut', '停止开放，回到测试', 'danger')}[at]}</span></p>
      <p class="stats-note">${at === 'on' ? `所有人都能在打开了真人聊天的UP主那里看到聊天按钮和套餐，${checked ? '订阅并绑定手机号' : '订阅'}后可以聊。请每天查看收件箱和上面的「需要处理」。停止开放后，已经订阅的顾客也不能再聊，钱由客服处理。`
        : `测试时，只有下面的账号能看到聊天按钮，顾客看不到任何变化。UP主账号在「我的」里打开「收件箱」回复。对所有人开放前，请确认：打开的UP主每天都有人回复，套餐和价格没有问题，协议和提示已经确认过。`} 「新版」需要先开放，或者用预览链接打开。</p>
      ${checked ? '' : `<p class="us-warn">手机号验证没有对所有人开放，顾客${at === 'on' ? '现在' : '将'}不用验证手机号就能真人聊天。以后在「用户」里开放手机号验证，没有绑定的人就要先绑定才能继续发消息，以前的消息还能看。</p>`}`;
  }
  function testers() {
    const all = s.data.testers;
    el('dsTesters').innerHTML = `<h2 class="stats-title">测试账号 <small>${all.length} 个</small></h2>
      <form class="cr-add" id="diTester"><input name="username" maxlength="40" autocomplete="off" required aria-label="用户名" placeholder="用户名"><button class="btn btn-primary" type="submit">添加</button></form>
      ${all.length ? `<table class="stats-table"><tbody>${all.map(t => `<tr><th scope="row">${esc(t.username)}</th><td class="cr-tools"><button type="button" class="danger" data-di="remove" data-id="${esc(t.user_id)}">移除</button></td></tr>`).join('')}</tbody></table>` : '<p class="stats-note">还没有。先在网站上注册一个账号，再把用户名填在这里。</p>'}
      <p class="stats-note">测试账号也需要包含「真人聊天」的套餐：在「订阅」里新建并上架，测试账号就能看到和购买，没有对所有人开放时，顾客看不到；或者在「用户」里直接开通。不要用UP主账号测试自己的主页：自己不能和自己聊天。移除后，写过的消息还在，重新添加就能看到。</p>`;
  }
  function people() {
    const all = s.data.people;
    el('dsPeople').innerHTML = `<h2 class="stats-title">禁言和未成年 <small>${all.length ? `${all.length} 人` : '没有'}</small></h2>
      ${all.length ? `<table class="stats-table"><tbody>${all.map(p => `<tr><th scope="row">${esc(p.username)}</th><td>${[p.muted_at ? `禁言：${esc(p.muted_reason)}（${esc(p.muted_by)}，${esc(beijing(p.muted_at))}）` : '', p.underage_at ? `说自己未满 18 岁（${esc(beijing(p.underage_at))}）` : ''].filter(Boolean).join('<br>')}</td>
        <td class="cr-tools">${p.muted_at ? tool('unmute', '解除禁言', p.user_id) : ''}${p.underage_at ? tool('adult', '是误会，恢复聊天', p.user_id) : ''}</td></tr>`).join('')}</tbody></table>` : ''}
      <p class="stats-note">对所有UP主生效。禁言的人还能看以前的消息。AI 聊天里说过自己未成年的人，这里也不能聊；要恢复，请在「AI 分身」里操作。</p>`;
  }
  function limits() {
    el('dsLimits').innerHTML = `<h2 class="stats-title">限制</h2><form id="diLimits" class="cp-settings us-form">${Object.entries(LIMITS).map(([name, [label, most]]) => `<label>${label}<input name="${name}" type="number" min="1" max="${most}" step="1" required value="${s.data.limits[name]}"></label>`).join('')}
      <p class="lk-save"><button class="btn btn-primary" type="submit">保存</button></p></form>`;
  }
  function banned() {
    el('dsBanned').innerHTML = `<h2 class="stats-title">不能发送的词</h2><form id="diBanned" class="cp-settings us-form"><label>每行一个<small> 双方都不能发。联系方式、链接和常见色情词已经自动拦截，不用填</small><textarea class="us-text" name="words" rows="5" maxlength="5000">${esc(s.data.banned)}</textarea></label>
      <p class="lk-save"><button class="btn btn-primary" type="submit">保存</button></p></form>`;
  }
  function terms() {
    const {fields, terms: saved} = s.data;
    el('dsTerms').innerHTML = `<h2 class="stats-title">第一次聊天前的提示</h2><form id="diTerms" class="cp-settings us-form">
      ${fields.map(f => `<label>${esc(f.label)}${f.help ? `<small> ${esc(f.help)}</small>` : ''}${f.rows ? `<textarea class="us-text" name="${f.name}" rows="${f.rows}" maxlength="${f.longest}" required>${esc(saved[f.name])}</textarea>` : `<input name="${f.name}" maxlength="${f.longest}" required value="${esc(saved[f.name])}">`}</label>`).join('')}
      <label>最后一条消息后保存多少天<small> 180 到 3650，到期自动删除整个对话</small><input name="keep_days" type="number" min="180" max="3650" step="1" required value="${saved.keep_days}"></label>
      <p class="stats-note">这是模板，写的是网站现在的做法，还没有经过律师确认。改动任何内容后，所有人下次聊天前都要重新同意。</p><p class="lk-save"><button class="btn btn-primary" type="submit">保存</button></p></form>`;
  }

  // ---- changes ----------------------------------------------------------------------------------
  async function change(method, path, body, done, part = () => {}) {
    s.data = await s.ctx.api('/api/direct' + path, {method, body});
    s.ctx.toast(done);
    if (s.ctx.active()) { lists(); part(); }
  }
  const one = encodeURIComponent;
  const ARMED = {on: '开放后，所有顾客都能购买包含真人聊天的已上架套餐。再点一次确认。', shut: '停止后，已经订阅的顾客也不能再聊。再点一次确认。', leave: '关闭后，已经订阅的粉丝也不能再发消息。再点一次确认。', message: '删除后，双方都看不到这条消息。再点一次确认。', mute: '这位粉丝不能再给任何UP主发消息。再点一次确认。', close: '处理完后，不能再查看这件事的消息。再点一次确认。', unmute: '解除后，马上可以发消息。再点一次确认。', adult: '请先确认对方已满 18 岁。再点一次确认。'};
  const DO = {
    join: id => change('PUT', '/uploaders/' + one(id), {on: true}, '已打开。'), leave: id => change('PUT', '/uploaders/' + one(id), {on: false}, '已关闭。'),
    on: () => change('PUT', '/stage', {stage: 'on'}, '已对所有人开放。'), shut: () => change('PUT', '/stage', {stage: 'test'}, '已停止开放，回到测试。'),
    test: () => change('PUT', '/stage', {stage: 'test'}, '测试开始了。'), off: () => change('PUT', '/stage', {stage: 'off'}, '测试已停止。'),
    remove: id => change('DELETE', '/testers/' + one(id), undefined, '已移除。'),
    async look(id) { s.look = {id, ...await s.ctx.api(`/api/direct/cases/${one(id)}/look`, {method: 'POST'})}; cases(); },
    async message(id, message) { await change('POST', `/cases/${one(id)}/remove`, {message_id: Number(message)}, '已删除。'); if (s.look?.id === id) await DO.look(id); },
    mute: id => change('POST', `/people/${one(id)}/mute`, {reason: el('diWhy').value.trim()}, '已禁言。'), unmute: id => change('DELETE', `/people/${one(id)}/mute`, undefined, '已解除禁言。'),
    adult: id => change('POST', `/people/${one(id)}/adult`, undefined, '已恢复。'), close: id => change('POST', `/cases/${one(id)}/close`, undefined, '已处理。'),
  };
  document.addEventListener('click', async event => {
    const {di, id = '', message = ''} = event.target.closest('[data-di]')?.dataset || {};
    if (!di) return;
    const key = di + id + message, sure = s.armed === key;
    s.armed = '';
    if (ARMED[di] && !sure) { s.armed = key; s.ctx.toast(ARMED[di], true); const why = el('diWhy')?.value; lists(); if (why && el('diWhy')) el('diWhy').value = why; return; }
    try { await DO[di](id, message); } catch (error) { s.ctx.toast(error.message, true); }
  });
  const SAVE = {
    diTester: e => change('POST', '/testers', {username: e.username.value.trim()}, '已添加。'),
    diLimits: e => change('PUT', '/limits', Object.fromEntries(Object.keys(LIMITS).map(name => [name, Number(e[name].value)])), '已保存。', limits),
    diBanned: e => change('PUT', '/banned', {words: e.words.value}, '已保存，立刻生效。', banned),
    diTerms: e => change('PUT', '/terms', {...Object.fromEntries(s.data.fields.map(f => [f.name, e[f.name].value])), keep_days: Number(e.keep_days.value)}, '已保存。改动过的话，所有人会重新看到提示。', terms),
  };
  document.addEventListener('submit', async event => {
    const save = SAVE[event.target.id];
    if (!save) return;
    event.preventDefault();
    try { await save(event.target.elements); } catch (error) { s.ctx.toast(error.message, true); }
  });
  return {open};
})();
