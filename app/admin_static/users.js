/* Admin 「用户」 tab: the switch that opens accounts, uploader invitations, customers' accounts, and the words of the
 * account pages. Six parts drawn apart, so that using one never loses what was typed in another. */
window.PDUsers = (() => {
  'use strict';
  const {esc} = window.PDPage;
  const s = {root: null, ctx: null, data: null, found: null, q: '', armed: '', link: null, given: null, giving: null};   // giving: {id, user, plans, creators} while a plan is being opened for someone
  const el = id => document.querySelector('#' + id);
  const when = seconds => new Date(seconds * 1000).toLocaleString('zh-CN', {timeZone: 'Asia/Shanghai', hour12: false});
  const tool = (action, label, data = {}, cls = '') => {
    const key = [action, data.id, data.page].filter(Boolean).join(':');
    return `<button type="button" class="${cls}" data-us="${action}" ${Object.entries(data).map(([k, v]) => `data-${k}="${esc(v)}"`).join(' ')}>${s.armed === key ? '确认' + label : label}</button>`;
  };

  async function open(root, ctx) {
    Object.assign(s, {root, ctx, data: null, found: null, q: '', armed: '', link: null, given: null, giving: null});
    root.innerHTML = '<p class="stats-loading">正在加载…</p>';
    try {
      const [data, found] = await Promise.all([ctx.api('/api/accounts'), search()]);
      if (!ctx.active()) return;
      Object.assign(s, {data, found});
    } catch (error) { if (ctx.active()) root.innerHTML = `<p class="stats-loading">${esc(error.message)}</p>`; return; }
    root.innerHTML = '<div class="stats us"><section id="usAccess"></section><section id="usPhone"></section><section id="usSms"></section><section id="usUploaders"></section><section id="usList"></section><section id="usWords"></section></div>';
    access(); phone(); smsPart(); uploaders(); list(); words();
  }
  const search = (offset = 0) => s.ctx.api('/api/accounts/search', {method: 'POST', body: {q: s.q, offset}});

  function access() {
    const {open: on, outdated, promises, agreement_missing: missing} = s.data;
    el('usAccess').innerHTML = `<h2 class="stats-title">开放账号</h2>
      <p class="us-switch"><span class="cr-status${on ? ' active' : ''}">${on ? '已开放' : '未开放'}</span><span class="cr-tools">${tool('open', on ? '关闭' : '开放', {}, on ? 'danger' : 'go')}</span></p>
      <p class="stats-note">${on ? '顾客可以注册。购买和 AI 聊天都需要登录。以前买过内容的人不登录也能继续看。关闭后，恢复成不用登录就能购买和聊天，已有的账号仍能登录。'
        : '现在顾客不能注册，购买和 AI 聊天都不用登录。开放后，两者都需要登录。以前买过内容的人不登录也能继续看；用过 AI 聊天的人注册后，聊天和剩余条数会自动带过去。'}</p>
      ${outdated.length ? `<p class="us-warn">开放账号前，请先更新 AI 聊天的文字：${outdated.map(esc).join('；')}。请到「AI 分身」的「协议和法律文字」，里面已经填好新的写法，看过再保存。</p>` : ''}
      ${missing.length ? `<p class="us-warn">《账号协议》还没有写明网站现在的做法。请在下面的协议全文「我们保存什么」里加上，再保存：<strong>${missing.map(esc).join('<br>')}</strong></p>` : ''}
      ${promises.length ? `<p class="us-warn">这些主页上写着「无需注册」，开放账号后请在「编辑」里修改：${promises.map(esc).join('、')}。</p>` : ''}`;
  }

  const PURPOSES = {register: '绑定', reset: '重设密码'};
  /** While nothing is really sent, what would have been is shown here. */
  function phone() {
    const {stage, link, sent, bound, a_day: most, sms, chat_open: chat} = s.data.phone, test = stage === 'test', on = stage === 'on';
    const open = sms.real && !on ? tool('phone-on', '对所有人开放', {}, 'go') : '';
    el('usPhone').innerHTML = `<h2 class="stats-title">手机号验证 <small>${bound} 个账号已绑定</small></h2>
      <p class="us-switch"><span class="cr-status${stage === 'off' ? '' : ' active'}">${on ? '已开放' : test ? '测试中' : '未开放'}</span><span class="cr-tools">${open}${test ? tool('phone-off', '停止测试', {}, 'danger') : on ? tool('phone-close', '停止开放', {}, 'danger') : tool('phone-test', '开始测试', {}, sms.real ? '' : 'go')}</span></p>
      <p class="stats-note">${sms.real ? '短信已接入，验证码会真的发送，按条收费。' : '还没有接入短信，所以不会真的发送短信，也不能对所有人开放。测试时，验证码显示在这里。'}
        ${on ? `所有人都能在注册时和账号页里绑定手机号，也能用它重设密码。真人聊天前也要先绑定。`
          : '测试时，只有打开过测试链接的浏览器，以及「真人聊天」里的测试账号，能看到手机号。测试开始后，这些账号要先绑定手机号，才能在真人聊天里发消息。'}</p>
      ${chat ? `<p class="us-warn">真人聊天已经对所有人开放。${on ? '停止开放手机号验证后，顾客不用验证手机号就能聊。' : '现在顾客不用验证手机号就能聊。对所有人开放手机号验证后，没有绑定的人要先绑定才能继续发消息。'}</p>` : ''}
      ${sms.failed ? `<p class="us-warn">最近一条短信没有发出去（${when(sms.failed.at)}）：<strong>${esc(sms.failed.why)}</strong>。可以在腾讯云短信的错误码说明里查原因。</p>` : ''}
      ${test ? `<p class="us-given">测试链接，打开后 7 天内有效。停止测试后失效：<br><strong>${esc(link)}</strong> <button class="tool-link" type="button" data-us="phone-copy">复制</button></p>` : ''}
      ${test && !sms.real ? `<p class="us-switch"><b>最近的验证码</b><span class="cr-tools">${tool('phone-again', '刷新')}</span></p>
      ${sent.length ? `<table class="stats-table"><thead><tr>${['手机号', '用途', '验证码', '时间'].map(t => `<th scope="col">${t}</th>`).join('')}</tr></thead><tbody>${sent.map(m => `<tr><th scope="row">${esc(m.phone)}</th><td>${PURPOSES[m.purpose]}</td><td><strong>${esc(m.code)}</strong></td><td>${when(m.at)}</td></tr>`).join('')}</tbody></table>` : '<p class="stats-note">还没有。在网站上点「获取验证码」后，再点「刷新」。</p>'}` : ''}
      <form class="cr-add" id="usPhoneLimit"><label>全站 24 小时内最多发送多少条 <input name="a_day" type="number" min="1" max="10000" step="1" required value="${most}"></label><button class="btn btn-primary" type="submit">保存</button></form>`;
  }
  /** Drawn only when it changed: keys that were just typed must survive everything else. */
  function smsPart() {
    const {sms, stage} = s.data.phone, line = (name, label, help, more = '') => `<label>${label}<small> ${help}</small><input name="${name}" maxlength="20" required autocomplete="off" value="${esc(sms[name])}" ${more}></label>`;
    const key = (name, label) => `<label>${label}<input name="${name}" type="password" maxlength="100" autocomplete="new-password" ${sms.ready ? '' : 'required'} placeholder="${sms.ready ? `留空则继续用${name === 'secret_id' ? ` ••••${esc(sms.hint)}` : '已保存的'}` : '从腾讯云复制'}"></label>`;
    el('usSms').innerHTML = `<h2 class="stats-title">短信服务（腾讯云） <small>${sms.real ? '已接入' : sms.ready ? '已保存' : '未接入'}</small></h2><form id="usSmsForm" class="cp-settings us-form">
      ${key('secret_id', 'SecretId')}${key('secret_key', 'SecretKey')}
      ${line('app_id', 'SdkAppId', '短信控制台「应用管理」里的数字', 'inputmode="numeric"')}${line('sign_name', '签名内容', '审核通过的名字，不带【】')}${line('template_id', '模板 ID', '审核通过的验证码模板', 'inputmode="numeric"')}
      <label class="lk-tick"><span>模板里有两个变量<small>{1} 是验证码，{2} 是有效分钟数（5）。模板里只有验证码时，不要勾选</small></span><input type="checkbox" name="minutes"${sms.minutes ? ' checked' : ''}></label>
      <p class="stats-note">密钥加密保存，不会再显示。建议在腾讯云新建一个只能发短信的子账号密钥。${sms.live ? '' : '现在是演示模式，保存后也不会真的发送短信。'}</p>
      <p class="lk-save"><button class="btn btn-primary" type="submit">保存</button>${sms.ready && stage !== 'on' ? '<button class="btn btn-ghost" type="button" data-us="sms-remove">移除</button>' : ''}</p></form>`;
  }

  function uploaders() {
    const {creators, uploaders: people, invites} = s.data, name = id => esc(creators.find(c => c.id === id)?.name || id);
    el('usUploaders').innerHTML = `<h2 class="stats-title">UP主账号</h2>
      <div class="cr-add"><select id="usCreator" aria-label="选择UP主">${creators.map(c => `<option value="${esc(c.id)}">${esc(c.name)}</option>`).join('')}</select><button class="btn btn-primary" type="button" data-us="invite">生成邀请链接</button>
      ${s.link ? `<p class="us-given">邀请链接，${s.link.days} 天内有效，只能用一次，只显示这一次：<br><strong>${esc(s.link.url)}</strong> <button class="tool-link" type="button" data-us="copy-link">复制</button></p>` : ''}
      <p class="stats-note">只有收到邀请的人才能成为UP主。现在UP主账号只能登录和看到自己管理的主页，还不能编辑。主页仍由你编辑。</p></div>
      ${people.length || invites.length ? `<table class="stats-table"><thead><tr><th scope="col">UP主主页</th><th scope="col">账号</th><th scope="col">时间</th><th scope="col"></th></tr></thead><tbody>
        ${people.map(p => `<tr><th scope="row">${name(p.creator_id)}</th><td>${esc(p.username)}</td><td>${when(p.created_at)}</td><td class="cr-tools">${tool('remove', '取消关联', {id: p.user_id, page: p.creator_id}, 'danger')}</td></tr>`).join('')}
        ${invites.map(i => `<tr><th scope="row">${name(i.creator_id)}</th><td>等待接受邀请</td><td>${when(i.expires_at)} 过期</td><td class="cr-tools">${tool('cancel', '撤回邀请', {id: i.id}, 'danger')}</td></tr>`).join('')}</tbody></table>` : ''}`;
  }

  function list() {
    const {users, total} = s.found;
    el('usList').innerHTML = `<h2 class="stats-title">用户 <small>${total} 个</small></h2>
      <form class="cr-add" id="usFind"><input name="q" type="search" maxlength="254" autocomplete="off" value="${esc(s.q)}" aria-label="查找用户" placeholder="用户名、邮箱或完整手机号"><button class="btn btn-primary" type="submit">查找</button></form>
      ${s.given ? `<p class="us-given">「${esc(s.given.username)}」的新密码，只显示这一次：<strong>${esc(s.given.password)}</strong></p>` : ''}
      ${giving()}
      ${users.length ? `<table class="stats-table"><thead><tr>${['用户名', '邮箱', '手机号', '已购', '注册时间', '最近登录', ''].map(t => `<th scope="col">${t}</th>`).join('')}</tr></thead><tbody>${users.map(u =>
        `<tr><th scope="row">${esc(u.username)}${u.disabled ? ' <span class="cr-status">已停用</span>' : ''}</th><td>${esc(u.email || '没有留')}</td><td>${u.phone ? '尾号 ' + esc(u.phone) : '没有'}</td><td>${u.purchases}</td><td>${when(u.created_at)}</td><td>${when(u.last_login_at)}</td>
        <td class="cr-tools">${tool('give', '开通套餐', {id: u.id}, 'go')}${tool('reset', '重置密码', {id: u.id})}${u.email ? tool('free', '清除邮箱', {id: u.id}) : ''}${u.phone ? tool('unbind', '解绑手机号', {id: u.id}) : ''}${u.disabled ? tool('enable', '恢复', {id: u.id}) : tool('disable', '停用', {id: u.id}, 'danger')}</td></tr>`).join('')}</tbody></table>` : '<p class="stats-note">没有符合的用户。</p>'}
      ${users.length < total ? `<button class="btn btn-ghost" type="button" data-us="more">再显示一些（还有 ${total - users.length} 个）</button>` : ''}
      <p class="stats-note">邮箱是用户自己填的，没有验证过，一个邮箱只能用于一个账号。如果有人填了别人的邮箱，核对后可以清除。手机号经过验证，这里只显示最后 4 位。用户要求解绑，或者号码换了主人时，核对后可以解绑，因为拿着这个号码的人能重设密码。重置密码前，请先核对订单号等购买信息，确认是本人。重置或停用后，这个账号在所有设备上都会退出；停用不会删除任何内容。</p>`;
  }

  /** Opening a plan without a payment. The id is chosen once, so sending again after a lost answer opens it once. */
  function giving() {
    if (!s.giving) return '';
    const {user: who, plans, creators} = s.giving, whose = id => id ? creators.find(c => c.id === id)?.name || id : '全部UP主';
    return `<form id="usGive" class="cp-settings us-form"><h3>为「${esc(who.username)}」开通套餐</h3>
      <p class="stats-note">不收款，不计入收入。如果这位顾客已经付款，请先到「订单」里打开那笔订单，点「核实支付」：查到付款就会自动开通，不用在这里再开一次。</p>
      ${plans.length ? `<label>套餐<select name="plan_id">${plans.map(p => `<option value="${esc(p.id)}">${esc(p.name)} · ${esc(whose(p.creator_id))} · ${p.days} 天${p.on_sale ? '' : '（未上架）'}</option>`).join('')}</select></label>
      <label>原因<small> 必填，只有后台能看到</small><input name="reason" maxlength="200" required placeholder="例如：付款了但没有开通，支付单号…"></label>
      <p class="lk-save"><button class="btn btn-primary" type="submit">开通</button><button class="btn btn-ghost" type="button" data-us="give-close">取消</button></p>`
        : '<p class="stats-note">还没有套餐，请先在「订阅」里新建一个。</p><p class="lk-save"><button class="btn btn-ghost" type="button" data-us="give-close">关闭</button></p>'}</form>`;
  }

  function words() {
    const {fields, words: saved} = s.data, groups = [...new Set(fields.map(f => f.group))];
    const field = f => `<label>${esc(f.label)}${f.help ? `<small> ${esc(f.help)}</small>` : ''}${f.rows ? `<textarea class="us-text" name="${f.name}" rows="${f.rows}" maxlength="${f.longest}" required>${esc(saved[f.name])}</textarea>` : `<input name="${f.name}" maxlength="${f.longest}" value="${esc(saved[f.name])}" required>`}</label>`;
    el('usWords').innerHTML = `<h2 class="stats-title">按钮和文字 <small>所有主页共用</small></h2><form id="usWordsForm" class="cp-settings">
      ${groups.map(group => `<details class="us-group"${group === groups[0] ? ' open' : ''}><summary>${esc(group)}</summary>${fields.filter(f => f.group === group).map(field).join('')}</details>`).join('')}
      <p class="stats-note">协议是模板，写的是网站现在的做法，还没有经过律师确认。</p><p class="lk-save"><button class="btn btn-primary" type="submit">保存文字</button></p></form>`;
  }

  // ---- changes ------------------------------------------------------------------------
  const ARMED = {open: () => s.data.open ? '关闭后，不登录也能购买和聊天。再点一次确认。' : '开放后，购买和 AI 聊天都需要登录。再点一次确认。', reset: () => '这个账号会在所有设备上退出。再点一次确认。',
    'phone-on': () => '开放后，所有人都能绑定手机号，短信会按条收费。再点一次确认。', 'phone-close': () => '停止后，不能再绑定手机号，也不能用它重设密码。已绑定的保留。再点一次确认。', 'sms-remove': () => '移除后，不再发送真的短信。再点一次确认。',
    'phone-off': () => '停止后，测试链接失效，已绑定的手机号保留。再点一次确认。', unbind: () => '解绑后，不能再用手机号重设密码，真人聊天前需要重新绑定。再点一次确认。',
    free: () => '清除后，这个邮箱可以给别的账号用。再点一次确认。', disable: () => '停用后不能登录。再点一次确认。', remove: () => '取消后，这个账号不再管理这个主页。再点一次确认。', cancel: () => '撤回后，链接不能再用。再点一次确认。'};
  const user = id => '/api/accounts/users/' + encodeURIComponent(id);
  async function changed(path, method, body, done) { s.data = await s.ctx.api(path, {method, body}); s.ctx.toast(done); }
  async function copy(text) { try { await navigator.clipboard.writeText(text); s.ctx.toast('已复制。'); } catch { s.ctx.toast('复制失败，请手动选中复制。', true); } }
  const DO = {
    open: () => changed('/api/accounts/open', 'PUT', {on: !s.data.open}, s.data.open ? '已关闭。' : '已开放。'),
    async invite() { const creator_id = el('usCreator').value; s.data = s.link = await s.ctx.api('/api/accounts/invites', {method: 'POST', body: {creator_id}}); },
    'copy-link': () => copy(s.link.url), 'phone-copy': () => copy(s.data.phone.link),
    'phone-test': () => changed('/api/accounts/phone/stage', 'PUT', {stage: 'test'}, '测试开始了。'), 'phone-off': () => changed('/api/accounts/phone/stage', 'PUT', {stage: 'off'}, '测试已停止。'),
    'phone-on': () => changed('/api/accounts/phone/stage', 'PUT', {stage: 'on'}, '已对所有人开放。'), 'phone-close': () => changed('/api/accounts/phone/stage', 'PUT', {stage: 'off'}, '已停止开放。'),
    async 'sms-remove'() { await changed('/api/accounts/sms', 'DELETE', undefined, '已移除。'); smsPart(); },
    async 'phone-again'() { s.data = await s.ctx.api('/api/accounts'); },
    async unbind({id}) { await changed(user(id) + '/phone', 'DELETE', undefined, '已解绑手机号。'); s.found = await search(); },
    remove: ({id, page}) => changed(`/api/accounts/uploaders/${encodeURIComponent(id)}/${encodeURIComponent(page)}`, 'DELETE', undefined, '已取消关联。'),
    cancel: ({id}) => changed('/api/accounts/invites/' + encodeURIComponent(id), 'DELETE', undefined, '已撤回。'),
    async give({id}) {
      const {plans, creators} = await s.ctx.api('/api/subscriptions');
      s.giving = {id: crypto.randomUUID().replaceAll('-', ''), user: s.found.users.find(u => u.id === id), plans, creators};
    },
    'give-close': () => { s.giving = null; },
    async reset({id}) { s.given = await s.ctx.api(user(id) + '/password', {method: 'POST'}); },
    async free({id}) { await changed(user(id) + '/email', 'DELETE', undefined, '已清除邮箱。'); s.found = await search(); },
    async disable({id}) { await changed(user(id) + '/active', 'PUT', {on: false}, '已停用。'); s.found = await search(); },
    async enable({id}) { await changed(user(id) + '/active', 'PUT', {on: true}, '已恢复。'); s.found = await search(); },
    async more() { const next = await search(s.found.users.length); s.found = {total: next.total, users: [...s.found.users, ...next.users.filter(u => !s.found.users.some(old => old.id === u.id))]}; },
  };
  const redraw = () => { if (s.ctx.active()) { access(); phone(); uploaders(); list(); } };
  document.addEventListener('click', async event => {
    const target = event.target.closest('[data-us]');
    if (!target) return;
    const {us, id, page} = target.dataset, key = [us, id, page].filter(Boolean).join(':'), chosen = el('usCreator').value;
    const sure = s.armed === key;
    s.armed = '';
    if (ARMED[us] && !sure) { s.armed = key; s.ctx.toast(ARMED[us](), true); }
    else try { await DO[us]({id, page}); } catch (error) { s.ctx.toast(error.message, true); }
    redraw();
    if (chosen && el('usCreator')) el('usCreator').value = chosen;
  });
  document.addEventListener('submit', async event => {
    const find = event.target.closest('#usFind'), form = event.target.closest('#usWordsForm'), gift = event.target.closest('#usGive'), most = event.target.closest('#usPhoneLimit'), sms = event.target.closest('#usSmsForm');
    if (!find && !form && !gift && !most && !sms) return;
    event.preventDefault();
    try {
      if (gift) {
        const {id, user: who} = s.giving;
        await s.ctx.api('/api/subscriptions/given', {method: 'POST', body: {id, user_id: who.id, plan_id: gift.elements.plan_id.value, reason: gift.elements.reason.value.trim()}});
        s.giving = null;
        s.ctx.toast(`已开通。在「订阅」里可以查看和停止。`);
        redraw();
        return;
      }
      if (sms) {
        const e = sms.elements;
        await changed('/api/accounts/sms', 'PUT', {...Object.fromEntries(['secret_id', 'secret_key', 'app_id', 'sign_name', 'template_id'].map(name => [name, e[name].value.trim()])), minutes: e.minutes.checked}, '已保存。');
        smsPart(); redraw();
        return;
      }
      if (most) { await changed('/api/accounts/phone/limit', 'PUT', {a_day: Number(most.elements.a_day.value)}, '已保存。'); redraw(); return; }
      if (find) { s.q = find.elements.q.value.trim(); s.found = await search(); s.given = null; redraw(); return; }
      s.data = await s.ctx.api('/api/accounts/words', {method: 'PUT', body: Object.fromEntries(s.data.fields.map(({name}) => [name, form.elements[name].value.trim()]))});
      s.ctx.toast('已保存，立刻生效。');
    } catch (error) { s.ctx.toast(error.message, true); }
  });
  return {open};
})();
