/* Portal forms for what a fan meets before unlocking someone: her introduction (PDIntroEditor, per uploader) and the
 * page to choose on (PDChooserEditor, one for all). Each beside a phone drawn by companion_look.js, the phone page's own
 * code. companion.js opens them. */
(() => {
  'use strict';
  const {esc, yuan} = window.PDPage, L = window.PDLook;
  const el = id => document.getElementById(id);
  const phone = id => `<div class="lk-phone"><div class="lk-screen lk-dark" id="${id}" inert></div></div><p class="stats-note">用的是左边还没保存的内容</p>`;
  const foot = state => `<p class="lk-save"><button class="btn btn-primary" type="submit">保存</button><span class="stats-note">${state}</span></p>`;

  window.PDIntroEditor = (() => {
    const s = {root: null, ctx: null, about: null, intro: null, unlocked: false};
    const drafts = new Map();   // slug -> unsaved, so another tab or uploader does not lose it
    const field = (name, label, value, longest, help = '', rows = 0) => `<label>${label}${help ? `<small>${help}</small>` : ''}${rows
      ? `<textarea name="${name}" rows="${rows}" maxlength="${longest}">${esc(value)}</textarea>` : `<input name="${name}" type="text" maxlength="${longest}" value="${esc(value)}">`}</label>`;

    function open(root, ctx, about) {
      Object.assign(s, {root, ctx, about, intro: drafts.get(ctx.slug) || structuredClone(about.intro)});
      draw();
    }
    function draw() {
      const {intro, about} = s, picture = intro.media || about.avatar;
      s.root.innerHTML = `<div class="lk"><form id="introForm" class="cp-settings"><h2 class="stats-title">详情页 <small>只对这位UP主</small></h2><p class="stats-note">粉丝选了她以后、解锁之前看到的介绍。</p>
        ${about.saved ? '' : '<p class="lk-warn">下面已经用她的主页写好一份草稿。看过并保存一次，才能打开她的 AI 分身。</p>'}
        <fieldset><legend>大图</legend><small>${intro.media ? '正在用上传的图片。' : '现在跟着主页头像。'}至少 780 像素宽才清楚</small>
          ${picture ? '' : '<p class="stats-note">还没有头像，先用名字代替。</p>'}<label class="btn btn-ghost lk-file">上传图片<input type="file" id="introFile" accept="image/png,image/jpeg,image/webp,image/gif"></label>
          ${intro.media ? '<button type="button" class="tool-link" data-intro="avatar">改回头像</button>' : ''}
          <label class="lk-range"><span>上下位置</span><input name="y" type="range" min="0" max="100" value="${intro.y}"><output>${intro.y}%</output></label></fieldset>
        ${field('line', '一句话介绍', intro.line, 20, '选人页的卡片上也用这句，11 个字以内只占一行')}
        ${field('tags', '标签', intro.tags.join('，'), 60, '用逗号分开，最多 5 个，每个最多 10 个字。卡片上只显示前 2 个')}
        ${field('bio', '简介', intro.bio, 120, '她是什么样的人，适合聊什么', 4)}
        <fieldset><legend>聊天示例</legend><small>让粉丝解锁前知道她怎么说话。写成她平时的语气</small>${['粉丝', '她', '粉丝'].map((who, i) => field('talk.' + i, who, intro.talk[i], 40)).join('')}</fieldset>
        ${field('button', '解锁按钮', intro.button, 6, '价格会自动写在前面')}
        ${foot(drafts.has(s.ctx.slug) ? '有未保存的修改。' : '')}<p><button class="tool-link" type="button" data-intro="reset">恢复草稿</button></p></form>
        <div class="lk-side"><p class="lk-seen"><button type="button" class="tool-link" data-intro="locked">看还没解锁</button><button type="button" class="tool-link" data-intro="open">看已解锁</button></p>${phone('introScreen')}</div></div>`;
      preview();
    }
    function preview() {
      const {intro, about, unlocked} = s, {tuning} = about;
      el('introScreen').innerHTML = L.detail({name: about.name, avatar: about.avatar, intro}, {unlocked, left: unlocked ? 12 : tuning.trial_rounds, unlock: {replies: tuning.unlock_replies, price_cents: tuning.unlock_cents ?? 990}}, s.ctx.media, false);
      L.aim(el('introScreen'));
    }
    const changed = () => { drafts.set(s.ctx.slug, s.intro); };
    document.addEventListener('input', event => {
      const {target} = event;
      if (!target.closest('#introForm') || !target.name) return;
      const {name, value} = target;
      if (name === 'y') { s.intro.y = Math.round(Number(value)); const shown = target.closest('.lk-range')?.querySelector('output'); if (shown) shown.textContent = value + '%'; }
      else if (name === 'tags') s.intro.tags = value.split(/[,，、]/).map(tag => tag.trim()).filter(Boolean).slice(0, 5);
      else if (name.startsWith('talk.')) s.intro.talk[Number(name.slice(5))] = value;
      else s.intro[name] = value;
      changed();
      preview();
    });
    document.addEventListener('change', async event => {
      const [file] = event.target.closest('#introFile')?.files || [];
      if (!file) return;
      const {ctx, intro} = s;
      try {
        ctx.toast('正在上传…');
        intro.media = await ctx.upload(file);
        if (s.ctx === ctx) { changed(); draw(); }
        ctx.toast('图片已上传，保存后生效。');
      } catch (error) { ctx.toast(error.message, true); }
    });
    document.addEventListener('click', event => {
      const what = event.target.closest('[data-intro]')?.dataset.intro;
      if (what === 'avatar') { s.intro.media = null; changed(); draw(); }
      if (what === 'reset') { s.intro = structuredClone(s.about.usual); changed(); draw(); }
      if (what === 'locked' || what === 'open') { s.unlocked = what === 'open'; preview(); }
    });
    document.addEventListener('submit', async event => {
      if (!event.target.closest('#introForm')) return;
      event.preventDefault();
      const {ctx} = s;
      try {
        const got = await ctx.api(`/api/companion/intro?slug=${encodeURIComponent(ctx.slug)}`, {method: 'PUT', body: s.intro});
        drafts.delete(ctx.slug);
        if (s.ctx === ctx) { Object.assign(s.about, {intro: got.intro, saved: true}); s.intro = structuredClone(got.intro); draw(); }
        ctx.toast('已保存。');
        await ctx.saved?.();
      } catch (error) { ctx.toast(error.message, true); }
    });
    return {open};
  })();

  window.PDChooserEditor = (() => {
    const s = {root: null, ctx: null, chooser: null, saved: null, people: [], switching: false};
    async function open(root, ctx) {
      Object.assign(s, {root, ctx});
      root.innerHTML = '<p class="stats-loading">正在加载…</p>';
      try { const got = await ctx.api('/api/companion/chooser'); if (s.ctx === ctx) { learn(got); draw(); } } catch (error) { root.innerHTML = `<p class="stats-loading">${esc(error.message)}</p>`; }
    }
    const learn = ({chooser, uploaders}) => Object.assign(s, {chooser, saved: {...chooser}, people: uploaders});
    function draw() {
      const {title, text} = s.chooser;
      s.root.innerHTML = `<div class="lk"><form id="chooserForm" class="cp-settings"><h2 class="stats-title">选人页 <small>所有UP主共用</small></h2><p class="stats-note">点「AI 聊天」并确认 18+ 以后看到的第一页。</p>
        <div id="chooserSwitch"></div>
        <label>标题<input name="title" type="text" maxlength="12" value="${esc(title)}"></label><label>说明<textarea name="text" rows="2" maxlength="80">${esc(text)}</textarea></label>
        <h3>谁会出现，按什么顺序</h3><p class="stats-note">粉丝从谁的主页点进来，谁就排第一位。其余按这里的顺序。解锁费在各自的「解锁和套餐」里改。</p>
        <div id="chooserPeople"></div>${foot('')}</form><div class="lk-side">${phone('chooserScreen')}</div></div>`;
      show();
    }
    /** Works at once, like an uploader's own switch. What is being typed in the form stays unsaved. */
    async function flip() {
      if (s.switching) return;
      const {ctx, saved} = s;
      s.switching = true;
      try {
        const {chooser} = await ctx.api('/api/companion/chooser', {method: 'PUT', body: {...saved, on: !saved.on}});
        if (s.ctx === ctx) { s.saved = {...chooser}; s.chooser.on = chooser.on; show(); }
        ctx.toast(chooser.on ? '选人页已开启。' : '选人页已关闭，粉丝会直接看到她的解锁页。');
      } catch (error) { ctx.toast(error.message, true); } finally { s.switching = false; }
    }
    function show() {
      const {on} = s.chooser;
      el('chooserSwitch').innerHTML = `<div class="cp-master ${on ? 'is-on' : ''}"><div><h2>选人页</h2><p class="cp-master-state">${on ? '已开启' : '已关闭'}</p>
        <p>${on ? '粉丝先选一位UP主，再看她的解锁页。只有一位开启时，会自动跳过。' : '粉丝从谁的主页点进来，就直接打开谁的解锁页。'}</p></div>
        <button type="button" class="cp-master-switch" role="switch" aria-checked="${on}" aria-label="${on ? '关闭' : '开启'}选人页" data-chooser="on"><i></i><span>${on ? '开' : '关'}</span></button></div>`;
      el('chooserPeople').innerHTML = `<ul class="ch-list">${s.people.map((p, i) => `<li><span><b>${esc(p.name)}</b>
        <small class="${p.open ? 'is-good' : 'is-bad'}">${p.open ? `${p.live ? '已对粉丝开放' : '内部测试'} · ${p.unlock_cents ? '¥' + yuan(p.unlock_cents) : '免费'}，含 ${p.unlock_replies} 条` : p.missing ? '还差：' + esc(p.missing) : '开关是关闭的'}</small></span>
        <label><input type="checkbox" data-chooser="show" data-id="${esc(p.id)}" aria-label="显示${esc(p.name)}" ${p.open && p.shown ? 'checked' : ''} ${p.open ? '' : 'disabled'}>显示</label>
        <button type="button" data-chooser="up" data-id="${esc(p.id)}" aria-label="${esc(p.name)}上移" ${i ? '' : 'disabled'}>↑</button><button type="button" data-chooser="down" data-id="${esc(p.id)}" aria-label="${esc(p.name)}下移" ${i < s.people.length - 1 ? '' : 'disabled'}>↓</button></li>`).join('')}</ul>`;
      const cards = s.people.filter(p => p.open && p.shown).map(p => ({...p, ...p.card, unlocked: false, left: 0, unlock: {price_cents: p.unlock_cents, replies: p.unlock_replies}}));
      el('chooserScreen').innerHTML = !on ? instead()
        : cards.length ? L.chooser(s.chooser, cards, s.ctx.media, false) : '<p class="ch-none">还没有开启的 AI 分身。</p>';
      L.aim(el('chooserScreen'));
    }
    /** With the page off a fan lands on the introduction of whoever's page it was: shown for the uploader being edited. */
    function instead() {
      const p = s.people.find(one => one.slug === s.ctx.slug) || s.people[0];
      return p ? L.detail({name: p.name, avatar: p.avatar, intro: p.intro}, {unlocked: false, left: p.trial_rounds, unlock: {price_cents: p.unlock_cents ?? 990, replies: p.unlock_replies}}, s.ctx.media, false) : '';
    }
    const DO = {
      show: person => { person.shown = !person.shown; },
      up: (person, i) => { s.people.splice(i - 1, 0, ...s.people.splice(i, 1)); },
      down: (person, i) => { s.people.splice(i + 1, 0, ...s.people.splice(i, 1)); },
    };
    document.addEventListener('click', event => {
      const {chooser, id} = event.target.closest('[data-chooser]')?.dataset || {}, i = s.people.findIndex(p => p.id === id);
      if (chooser === 'on') { flip(); return; }
      if (chooser && i >= 0) { DO[chooser](s.people[i], i); show(); }
    });
    document.addEventListener('input', event => {
      const {target} = event;
      if (!target.closest('#chooserForm') || !target.name) return;
      s.chooser[target.name] = target.value;
      show();
    });
    document.addEventListener('submit', async event => {
      if (!event.target.closest('#chooserForm')) return;
      event.preventDefault();
      const {ctx, chooser, people} = s;
      try {
        const got = await ctx.api('/api/companion/chooser', {method: 'PUT', body: {on: chooser.on, title: chooser.title, text: chooser.text, order: people.map(p => p.id), hidden: people.filter(p => !p.shown).map(p => p.id)}});
        if (s.ctx === ctx) { learn(got); draw(); }
        ctx.toast('已保存。');
      } catch (error) { ctx.toast(error.message, true); }
    });
    return {open};
  })();
})();
