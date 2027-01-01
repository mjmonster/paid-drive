/* Admin 「真人聊天」 tab: the test of the chat with a person, who takes part, and how much they may write. Nobody's messages are shown here. */
window.PDDirect = (() => {
  'use strict';
  const {esc} = window.PDPage;
  const s = {root: null, ctx: null, data: null};
  const LIMITS = {longest: ['一条消息最多多少字', 2000], a_minute: ['每人每分钟最多几条', 60], a_day: ['每人每天对每位UP主最多几条（北京时间 0 点重新计算）', 1000]};

  async function open(root, ctx) {
    Object.assign(s, {root, ctx, data: null});
    root.innerHTML = '<p class="stats-loading">正在加载…</p>';
    try { s.data = await ctx.api('/api/direct'); } catch (error) { if (ctx.active()) root.innerHTML = `<p class="stats-loading">${esc(error.message)}</p>`; return; }
    if (ctx.active()) draw();
  }
  function draw() {
    const {stage, testers, limits} = s.data, on = stage === 'test';
    s.root.innerHTML = `<div class="stats us">
      <section><h2 class="stats-title">真人聊天</h2><p class="us-switch"><span class="cr-status${on ? ' active' : ''}">${on ? '测试中' : '未开放'}</span><span class="cr-tools"><button type="button" class="${on ? 'danger' : 'go'}" data-di="${on ? 'off' : 'test'}">${on ? '停止测试' : '开始测试'}</button></span></p>
        <p class="stats-note">测试时，只有下面的账号能看到聊天按钮，顾客看不到任何变化。「新版」需要先开放，或者用预览链接打开。UP主账号在「我的」里打开「收件箱」回复。现在还不能对所有人开放：第一次聊天前的提示、内容检查和举报还没有做好。</p></section>
      <section><h2 class="stats-title">测试账号 <small>${testers.length} 个</small></h2>
        <form class="cr-add" id="diTester"><input name="username" maxlength="40" autocomplete="off" required aria-label="用户名" placeholder="用户名"><button class="btn btn-primary" type="submit">添加</button></form>
        ${testers.length ? `<table class="stats-table"><tbody>${testers.map(t => `<tr><th scope="row">${esc(t.username)}</th><td class="cr-tools"><button type="button" class="danger" data-di="remove" data-id="${esc(t.user_id)}">移除</button></td></tr>`).join('')}</tbody></table>` : '<p class="stats-note">还没有。先在网站上注册一个账号，再把用户名填在这里。</p>'}
        <p class="stats-note">不要用UP主账号测试自己的主页：自己不能和自己聊天。移除后，写过的消息还在，重新添加就能看到。</p></section>
      <section><h2 class="stats-title">限制</h2><form id="diLimits" class="cp-settings us-form">${Object.entries(LIMITS).map(([name, [label, most]]) => `<label>${label}<input name="${name}" type="number" min="1" max="${most}" step="1" required value="${limits[name]}"></label>`).join('')}
        <p class="lk-save"><button class="btn btn-primary" type="submit">保存</button></p></form></section></div>`;
  }

  async function change(method, path, body, done) {
    try {
      s.data = await s.ctx.api('/api/direct' + path, {method, body});
      s.ctx.toast(done);
      if (s.ctx.active()) draw();
    } catch (error) { s.ctx.toast(error.message, true); }
  }
  document.addEventListener('click', async event => {
    const {di, id} = event.target.closest('[data-di]')?.dataset || {};
    if (di === 'remove') await change('DELETE', '/testers/' + encodeURIComponent(id), undefined, '已移除。');
    else if (di) await change('PUT', '/stage', {stage: di}, di === 'test' ? '测试开始了。' : '测试已停止。');
  });
  document.addEventListener('submit', async event => {
    const {id, elements} = event.target;
    if (id !== 'diTester' && id !== 'diLimits') return;
    event.preventDefault();
    if (id === 'diTester') await change('POST', '/testers', {username: elements.username.value.trim()}, '已添加。');
    else await change('PUT', '/limits', Object.fromEntries(Object.keys(LIMITS).map(name => [name, Number(elements[name].value)])), '已保存。');
  });
  return {open};
})();
