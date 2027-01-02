/* Admin 「新版」 tab: the new app's switch, whose posts come first, backgrounds waiting for a decision, the import key, publishing pictures on an uploader's page with the older posts without one, and every text.
 * Six parts drawn apart, so that using one never loses what was typed in another. */
window.PDSocialAdmin = (() => {
  'use strict';
  const {esc, beijing} = window.PDPage;
  const s = {root: null, ctx: null, data: null, posts: [], armed: '', draft: null, key: ''};
  const el = id => document.querySelector('#' + id);
  const tool = (action, label, id = '', cls = '') => `<button type="button" class="${cls}" data-so="${action}" data-id="${esc(id)}">${s.armed === action + id ? '确认' + label : label}</button>`;
  const STAGES = {off: ['未开放', '顾客看到的还是原来的首页。'], preview: ['预览中', '只有打开过预览链接的手机能看到新版，顾客看到的还是原来的首页。'], on: ['已开放', '网站首页就是新版。UP主的主页链接（/c/…）照旧打开原来的主页。']};

  async function open(root, ctx) {
    Object.assign(s, {root, ctx, data: null, posts: [], armed: '', draft: null, key: ''});
    root.innerHTML = '<p class="stats-loading">正在加载…</p>';
    try {
      const [data, {posts}] = await Promise.all([ctx.api('/api/social'), ctx.api('/api/social/gallery')]);
      if (!ctx.active()) return;
      Object.assign(s, {data, posts});
    } catch (error) { if (ctx.active()) root.innerHTML = `<p class="stats-loading">${esc(error.message)}</p>`; return; }
    root.innerHTML = '<div class="stats us"><section id="soStage"></section><section id="soTop"></section><section id="soBackgrounds"></section><section id="soImport"></section><section id="soGallery"></section><section id="soWords"></section></div>';
    fresh();
    stage(); top(); backgrounds(); imports(); gallery(); words();
  }

  function stage() {
    const now = s.data.stage, [name, text] = STAGES[now];
    el('soStage').innerHTML = `<h2 class="stats-title">新版网站</h2><p class="us-switch"><span class="cr-status${now === 'on' ? ' active' : ''}">${name}</span><span class="cr-tools">
      ${now === 'off' ? tool('preview', '开始预览', '', 'go') : ''}${now === 'on' ? '' : tool('on', '对所有人开放', '', now === 'preview' ? 'go' : '')}${now === 'off' ? '' : tool('off', '关闭', '', 'danger')}</span></p>
      <p class="stats-note">${text}</p>${s.data.preview ? `<p class="us-given">预览链接：<strong>${esc(location.origin + s.data.preview)}</strong> <button class="tool-link" type="button" data-so="copy">复制</button><br>在手机上打开它就能看到新版。关闭后再次预览会换一个新链接。</p>` : ''}${s.data.accounts_open ? '' : '<p class="us-warn">还不能注册：新版里会显示「登录 / 注册」，但没有账号的人注册不了，也不能订阅。请在「用户」里打开注册。</p>'}`;
  }

  function top() {
    const {top: {creators, posts}, top_most: most, uploaders} = s.data;
    el('soTop').innerHTML = `<h2 class="stats-title">动态页置顶的UP主 <small>${creators.length ? `${creators.length} 位` : '没有置顶'}</small></h2>
      <form class="us-form" id="soTopForm"><p class="stats-note">选中的UP主，最新几条动态排在动态页最前面；其他动态照旧按时间排列。没有可看图片的动态不会出现。最多选 ${most.creators} 位。</p>
        <div class="so-fields">${uploaders.map(her => `<label class="acct-tick"><input type="checkbox" name="her" value="${esc(her.id)}"${creators.includes(her.id) ? ' checked' : ''}> ${esc(her.name)}</label>`).join('')}</div>
        <label>每位放几条（1 到 ${most.posts}）<input class="text-input" type="number" name="posts" min="1" max="${most.posts}" value="${posts}" required></label>
        <p class="lk-save"><button class="btn btn-primary" type="submit">保存置顶</button></p></form>`;
  }

  function backgrounds() {
    const list = s.data.backgrounds;
    el('soBackgrounds').innerHTML = `<h2 class="stats-title">UP主的新背景 <small>${list.length ? `${list.length} 张等你决定` : '没有等待的'}</small></h2>
      ${list.map(b => `<div class="so-item"><img class="so-wide" src="${esc(s.ctx.base)}/api/page-media/${encodeURIComponent(b.picture)}?size=thumb" alt=""><div><b>${esc(b.name)}</b><p class="stats-note">由 ${esc(b.sent_by || '')} 在 ${esc(beijing(b.sent_at))} 上传</p><span class="cr-tools">${tool('agree', '通过', b.creator_id, 'go')}${tool('refuse', '不通过', b.creator_id, 'danger')}</span></div></div>`).join('')}
      <p class="stats-note">通过后所有人可见；不通过，继续显示原来的背景。还没有背景的UP主，显示她主页的封面图。</p>`;
  }

  // ---- the key an agent imports WeChat articles with (app/imports.py) -----------------------
  /** A new key stays in view until this tab is opened again: it cannot be read a second time. */
  function imports() {
    const {key} = s, {words: w, import_key_at: made, imported: hers = []} = s.data;
    el('soImport').innerHTML = `<h2 class="stats-title">${esc(w.import_title)}</h2><p class="us-switch"><span class="cr-status${made ? ' active' : ''}">${esc(made ? w.import_made.replace('{时间}', beijing(made)) : w.import_none)}</span><span class="cr-tools">
      ${made ? tool('rekey', esc(w.import_renew)) + tool('unkey', esc(w.import_stop), '', 'danger') : tool('key', esc(w.import_make), '', 'go')}</span></p>
      <p class="stats-note">${esc(w.import_text)}</p>${key ? `<p class="us-given"><strong>${esc(key)}</strong><br>${esc(w.import_once)}</p>` : ''}${hers.length ? `<b>${esc(w.import_hers)}</b><p class="stats-note">${esc(w.import_hers_text)}</p>
      ${hers.map(p => `<div class="so-item"><div><b>${esc(p.name)}</b> ${esc(p.text)}<p class="stats-note">${esc(beijing(p.publish_at))}${p.publish_at * 1000 > Date.now() ? ' · ' + esc(w.import_waits) : ''}${origin(p)}</p></div></div>`).join('')}` : ''}`;
  }
  const RIGHTS = {own: '自己的图片', agreed: '同意去掉标记', repost: '同意转载'};
  const origin = p => p.source ? ` · 来自 ${esc(p.account)}（${RIGHTS[p.rights]}） · <a class="tool-link" href="${esc(p.source)}" target="_blank" rel="noopener noreferrer">原文</a>` : '';

  // ---- posts without an uploader ----------------------------------------------------------
  const fresh = () => { s.draft = {id: '', her: '', text: '', pictures: [], at: ''}; };
  const giving = p => `<select class="so-to" id="soTo-${esc(p.id)}" aria-label="${esc(s.data.words.assign_choose)}"><option value="">${esc(s.data.words.assign_choose)}</option>${s.data.uploaders.map(her => `<option value="${esc(her.id)}">${esc(her.name)}</option>`).join('')}</select>${tool('assign', esc(s.data.words.assign_button), p.id)}`;
  const picture = id => `/page-media/${encodeURIComponent(id)}?size=thumb`;
  /** New ones always go to an uploader's page. Those without one are from before, and the list goes when none is left. */
  function gallery() {
    const d = s.draft, w = s.data.words, her = one => `<option value="${esc(one.id)}"${d.her === one.id ? ' selected' : ''}>${esc(one.name)}</option>`;
    el('soGallery').innerHTML = `<h2 class="stats-title">${esc(w.publish_title)}</h2>
      <form class="us-form" id="soPost"><b>${d.id ? '修改这一组' : '发布一组'}</b><p class="stats-note">${esc(d.id ? w.left_text : w.publish_text)}</p>
        ${d.id ? '' : `<label>${esc(w.publish_to)}<select class="text-input" name="her" required><option value="">${esc(w.assign_choose)}</option>${s.data.uploaders.map(her).join('')}</select></label>`}
        <div class="so-pictures">${d.pictures.map(id => `<span><img src="${picture(id)}" alt="">${tool('drop', '移除', id)}</span>`).join('')}<label class="so-add">＋ 添加图片<input type="file" id="soFiles" accept="image/png,image/jpeg,image/webp,image/gif" multiple hidden></label></div>
        <label>文字<textarea class="us-text" name="text" rows="3" maxlength="3000">${esc(d.text)}</textarea></label>
        <label>发布时间（北京时间，留空就是立即发布）<input class="text-input" type="datetime-local" name="at" value="${esc(d.at)}"></label>
        <p class="lk-save"><button class="btn btn-primary" type="submit">${d.id ? '保存修改' : '发布'}</button>${d.id ? '<button class="btn btn-ghost" type="button" data-so="leave">不改了</button>' : ''}</p></form>
      ${s.posts.length ? `<h2 class="stats-title">${esc(w.left_title)} <small>${s.posts.length} 组</small></h2><p class="stats-note">${esc(w.left_text)}</p>` : ''}
      ${s.posts.map(p => `<div class="so-item${p.hidden ? ' is-hidden' : ''}"><img src="${picture(p.pictures[0])}" alt=""><div><b>${esc(p.text || '（没有文字）')}</b><p class="stats-note">${p.pictures.length} 张 · ${esc(beijing(p.publish_at))}${p.publish_at * 1000 > Date.now() ? ' · 等待发布' : ''}${p.hidden ? ' · ' + esc(w.hidden_badge) : ''}${origin(p)}</p><span class="cr-tools">${tool('edit', '修改', p.id)}${p.hidden ? tool('show', esc(w.show_button), p.id, 'go') : tool('hide', esc(w.hide_button), p.id)}${tool('delete', '删除', p.id, 'danger')}${giving(p)}</span></div></div>`).join('')}`;
  }
  /** What is typed stays when a picture is added or taken away. */
  function keep() { const form = el('soPost'); Object.assign(s.draft, {her: form.elements.her?.value || '', text: form.elements.text.value, at: form.elements.at.value}); }
  const seconds = at => at ? Math.floor(Date.parse(at + ':00+08:00') / 1000) : null;

  // ---- every text ---------------------------------------------------------------------------
  function words() {
    const {fields, words: saved} = s.data, groups = [...new Set(fields.map(f => f.group))], changed = fields.filter(f => saved[f.name] !== f.usual);
    const field = f => `<label>${esc(f.label)}${saved[f.name] === f.usual ? '' : ` <button class="tool-link" type="button" data-so="usual" data-id="${esc(f.name)}">恢复默认</button>`}<input name="${esc(f.name)}" value="${esc(saved[f.name])}" maxlength="${f.longest}" placeholder="${esc(f.usual)}"></label>`;
    el('soWords').innerHTML = `<h2 class="stats-title">全部文字 <small>${changed.length ? `改了 ${changed.length} 条` : '全部是默认文字'}</small></h2><form id="soWordsForm" class="cp-settings">
      ${groups.map((group, n) => `<details class="us-group"${n < 2 ? ' open' : ''}><summary>${esc(group)}</summary><div class="so-fields">${fields.filter(f => f.group === group).map(field).join('')}</div></details>`).join('')}
      <p class="stats-note">全站共用一套文字，每一条都能改；留空就用默认。{ } 里的内容会自动换成真实的数字或名字，请保留。</p><p class="lk-save"><button class="btn btn-primary" type="submit">保存文字</button></p></form>`;
  }

  // ---- changes --------------------------------------------------------------------------------
  const ARMED = {on: '所有顾客的首页会立刻变成新版。再点一次确认。', off: '新版会立刻关闭，首页恢复原样。再点一次确认。', delete: '删除后不能恢复。再点一次确认。', refuse: '不通过会删除这张图片。再点一次确认。'};
  const put = async (path, body, done, method = 'PUT') => { const answer = await s.ctx.api('/api/social' + path, {method, body}); s.ctx.toast(done); return answer; };
  const hidden = async (id, on, done) => { s.posts = (await put(`/gallery/${encodeURIComponent(id)}/hidden`, {on}, done)).posts; keep(); gallery(); };
  const DO = {
    async preview() { s.data = await put('/stage', {stage: 'preview'}, '可以预览了。'); stage(); },
    async on() { s.data = await put('/stage', {stage: 'on'}, '新版已开放。'); stage(); },
    async off() { s.data = await put('/stage', {stage: 'off'}, '新版已关闭。'); stage(); },
    async copy() { try { await navigator.clipboard.writeText(location.origin + s.data.preview); s.ctx.toast('已复制。'); } catch { s.ctx.toast('复制失败，请手动选中复制。', true); } },
    async agree(id) { s.data = await put('/backgrounds/' + encodeURIComponent(id), {ok: true}, '已通过。'); backgrounds(); },
    async refuse(id) { s.data = await put('/backgrounds/' + encodeURIComponent(id), {ok: false}, '没有通过，原来的背景不变。'); backgrounds(); },
    async key() { const {key, ...data} = await put('/import-key', undefined, s.data.words.import_done, 'POST'); Object.assign(s, {data, key}); imports(); },
    rekey() { return DO.key(); },
    async unkey() { s.data = await put('/import-key', undefined, s.data.words.import_done, 'DELETE'); s.key = ''; imports(); },
    drop(id) { keep(); s.draft.pictures = s.draft.pictures.filter(one => one !== id); gallery(); },
    edit(id) { const post = s.posts.find(one => one.id === id); s.draft = {id, text: post.text, pictures: [...post.pictures], at: beijing(post.publish_at).replace(' ', 'T')}; gallery(); el('soPost').scrollIntoView({block: 'center'}); },
    leave() { fresh(); gallery(); },
    async delete(id) { s.posts = (await put('/gallery/' + encodeURIComponent(id), undefined, '已删除。', 'DELETE')).posts; if (s.draft.id === id) fresh(); gallery(); },
    async hide(id) { await hidden(id, true, s.data.words.hide_done); },
    async show(id) { await hidden(id, false, s.data.words.show_done); },
    async assign(id) {
      const {posts, imported} = await put(`/gallery/${encodeURIComponent(id)}/assign`, {creator_id: el('soTo-' + id).value}, s.data.words.assign_done, 'POST');
      s.posts = posts; s.data.imported = imported;
      if (s.draft.id === id) fresh(); else keep();
      gallery(); imports();
    },
    usual(name) { el('soWordsForm').elements[name].value = s.data.fields.find(f => f.name === name).usual; s.ctx.toast('已换回默认，保存后生效。'); },
  };
  document.addEventListener('click', async event => {
    const target = event.target.closest('[data-so]');
    if (!target) return;
    const {so, id = ''} = target.dataset, sure = s.armed === so + id;
    s.armed = '';
    if (so === 'assign' && !el('soTo-' + id).value) { s.ctx.toast(s.data.words.assign_none, true); return; }
    const warning = so === 'assign' ? s.data.words.assign_sure : ['rekey', 'unkey'].includes(so) ? s.data.words.import_ends : ARMED[so];
    if (warning && !sure) { s.armed = so + id; target.textContent = '确认' + target.textContent; s.ctx.toast(warning, true); return; }
    try { await DO[so](id); } catch (error) { s.ctx.toast(error.message, true); }
  });
  document.addEventListener('change', async event => {
    if (event.target.id !== 'soFiles') return;
    keep();
    for (const file of [...event.target.files]) {
      try { s.draft.pictures.push((await s.ctx.api('/api/social/pictures', {method: 'POST', raw: file, contentType: file.type})).id); } catch (error) { s.ctx.toast(`${file.name}：${error.message}`, true); }
    }
    if (s.ctx.active()) gallery();
  });
  document.addEventListener('submit', async event => {
    const {id} = event.target;
    if (!['soPost', 'soWordsForm', 'soTopForm'].includes(id)) return;
    event.preventDefault();
    try {
      if (id === 'soPost') {
        keep();
        const d = s.draft;
        s.posts = (await put('/gallery' + (d.id ? '/' + encodeURIComponent(d.id) : ''), {text: d.text, pictures: d.pictures, publish_at: seconds(d.at), ...(d.id ? {} : {creator_id: d.her})}, d.id ? '已保存。' : s.data.words.publish_done, d.id ? 'PUT' : 'POST')).posts;
        fresh(); gallery();
      } else if (id === 'soTopForm') {
        const form = new FormData(event.target);
        s.data = await put('/top', {creators: form.getAll('her'), posts: Number(form.get('posts'))}, '已保存，立刻生效。');
        top();
      } else {
        s.data = await put('/words', {words: Object.fromEntries(s.data.fields.map(({name}) => [name, event.target.elements[name].value]))}, '已保存，立刻生效。');
        words(); imports(); keep(); gallery();
      }
    } catch (error) { s.ctx.toast(error.message, true); }
  });
  return {open};
})();
