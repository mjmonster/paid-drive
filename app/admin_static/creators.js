/* Admin 「UP主」 tab: the one list of creators behind every page's creator row. Add, link,
 * order, activate / pause, remove / restore; each action is saved at once. A creator's name,
 * avatar, price and posts are edited on their own page (编辑主页).
 * editor.js owns login and the tab bar and hands this tab its container via PDCreators.open. */
window.PDCreators = (() => {
  'use strict';
  const {esc, yuan} = window.PDPage;
  const STATUS = {active: '已启用', draft: '未启用', removed: '已移除'};
  const s = {root: null, ctx: null, list: [], mode: '', armed: '', busy: false};

  async function open(root, ctx) {
    Object.assign(s, {root, ctx, armed: ''});
    root.innerHTML = '<p class="stats-loading">正在加载…</p>';
    try {
      const data = await ctx.api('/api/creators');
      s.mode = data.mode;
      show(data.creators);
    } catch (error) { if (ctx.active()) root.innerHTML = `<p class="stats-loading">${esc(error.message)}</p>`; }
  }
  function show(list) { s.list = list; s.ctx.changed(list); draw(); }   // draw() is a no-op once another tab is open

  function draw() {
    if (!s.ctx.active()) return;
    s.root.innerHTML = `<div class="cr">
      <form class="cr-add" id="creatorAdd">
        <input name="name" placeholder="名字，例如 小夏" aria-label="名字" required maxlength="40">
        <span class="cr-link">/c/<input name="slug" placeholder="xiaoxia" aria-label="主页链接" required maxlength="80" autocapitalize="off" spellcheck="false"></span>
        <button class="btn btn-primary" type="submit">+ 添加UP主</button>
      </form>
      <p class="cr-note">这份名单显示在每个主页的「其他UP主」一排，顺序相同，自动去掉本人。排在最前的已启用主页也是网站首页。${s.mode === 'demo' ? '演示模式下，未启用的主页也能打开，但不能购买。' : '未启用的主页访客打不开。'}「关闭聊天」后，她的主页照常开放，只是没有 AI 聊天和真人聊天。「聊天可用」时，两种聊天各自在「AI 分身」和「真人聊天」里设置。</p>
      ${s.list.map(item).join('')}</div>`;
  }
  function item(c, i) {
    const button = (action, label, cls = '', off = false, title = '') =>
      `<button type="button" class="${cls}" data-creator="${action}" data-id="${esc(c.id)}" ${off ? 'disabled' : ''} ${title ? `title="${esc(title)}"` : ''}>${label}</button>`;
    const gaps = c.missing.length ? '还差：' + c.missing.join('、') : '';
    return `<div class="cr-item is-${c.status}">
      <div class="cr-ava">${c.avatar ? `<img src="${esc(s.ctx.base + '/api/page-media/' + encodeURIComponent(c.avatar) + '?size=avatar')}" alt="" loading="lazy">` : esc(c.name.slice(0, 1))}</div>
      <div class="cr-main">
        <div class="cr-name"><strong>${esc(c.name)}</strong><span class="cr-status ${c.status}">${STATUS[c.status]}</span><span class="cr-status${c.chat_on ? ' active' : ''}">${c.chat_on ? '聊天可用' : '聊天已关闭'}</span><span>${c.price_cents == null ? '未定价' : '¥' + esc(yuan(c.price_cents))}</span></div>
        <label class="cr-link">/c/<input value="${esc(c.slug)}" data-creator-slug="${esc(c.id)}" aria-label="${esc(c.name)}的主页链接" maxlength="80" autocapitalize="off" spellcheck="false"></label>
        ${c.status === 'draft' && gaps ? `<span class="cr-gaps">${esc(gaps)}</span>` : ''}
        ${c.nothing_to_sell ? `<span class="cr-gaps">她的主页改为订阅了，但现在没有可买的付费动态套餐${c.chat_on ? '' : '：包含聊天的套餐已经跟着聊天一起隐藏'}。请在「订阅」里上架一个。</span>` : ''}
      </div>
      <div class="cr-tools">
        ${button('up', '↑', '', i === 0, '前移')}${button('down', '↓', '', i === s.list.length - 1, '后移')}
        ${c.status === 'removed' ? button('draft', '恢复') : button('edit', '编辑主页')
          + (c.status === 'active' ? button('draft', '停用') : button('active', '启用', 'go', Boolean(gaps), gaps))
          + (c.chat_on ? button('chat-off', '关闭聊天') : button('chat-on', '打开聊天', 'go')) + button('removed', '移除', 'danger')}
      </div></div>`;
  }

  // One request at a time: every answer is the whole new list.
  async function save(path, method, body, done) {
    if (s.busy) return;
    s.busy = true;
    try {
      const result = await s.ctx.api(path, {method, body});
      show(result.creators);
      s.ctx.toast(done);
    } catch (error) { s.ctx.toast(error.message, true); draw(); }
    finally { s.busy = false; }
  }
  const change = (id, body, done) => save('/api/creators/' + encodeURIComponent(id), 'PATCH', body, done);

  document.addEventListener('click', async event => {
    const button = event.target.closest('[data-creator]');
    if (!button) return;
    const {creator: action, id} = button.dataset;
    const armed = s.armed;
    s.armed = '';
    if (action === 'edit') {
      try { await s.ctx.edit(s.list.find(c => c.id === id).slug); } catch (error) { s.ctx.toast(error.message, true); }
    } else if (action === 'up' || action === 'down') {
      const ids = s.list.map(c => c.id);
      const from = ids.indexOf(id), to = from + (action === 'up' ? -1 : 1);
      [ids[from], ids[to]] = [ids[to], ids[from]];
      await save('/api/creators/order', 'PUT', {ids}, '顺序已更新。');
    } else if (action === 'chat-on') {
      await change(id, {chat: true}, '聊天已打开。AI 聊天和真人聊天回到各自原来的设置。');
    } else if (action === 'chat-off' && armed !== action + id) {
      s.armed = action + id;
      button.textContent = '确认关闭聊天';
      s.ctx.toast('关闭后，她的 AI 聊天和真人聊天会立刻停止，按钮、收件箱和包含聊天的套餐都不再显示，包括已经付过钱的粉丝。聊天记录和没用完的回复会保留。再点一次确认。', true);
    } else if (action === 'chat-off') {
      await change(id, {chat: false}, '聊天已关闭，主页不受影响。');
    } else if (action === 'removed' && armed !== id) {
      s.armed = id;
      button.textContent = '确认移除';
      s.ctx.toast('移除后主页关闭、停止出售，已付款的买家仍可查看。再点一次确认。', true);
    } else {
      await change(id, {status: action}, {active: '已启用，主页已公开。', removed: '已移除，可随时恢复。', draft: '已设为未启用。'}[action]);
    }
  });
  document.addEventListener('change', event => {
    const input = event.target.closest('[data-creator-slug]');
    if (input) change(input.dataset.creatorSlug, {slug: input.value}, '链接已更新，旧链接仍然有效。');
  });
  document.addEventListener('submit', async event => {
    const form = event.target.closest('#creatorAdd');
    if (!form) return;
    event.preventDefault();
    if (s.busy) return;
    s.busy = true;
    try {
      const {creator} = await s.ctx.api('/api/creators', {method: 'POST', body: Object.fromEntries(new FormData(form))});
      show((await s.ctx.api('/api/creators')).creators);
      s.ctx.toast(`已添加${creator.name}。点「编辑主页」填写内容和价格，再启用。`);
    } catch (error) { s.ctx.toast(error.message, true); }
    finally { s.busy = false; }
  });
  return {open};
})();
