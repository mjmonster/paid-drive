/* Portal forms for what a fan meets before unlocking someone: her introduction (PDIntroEditor, per uploader) and the
 * page to choose on (PDChooserEditor, one for all). Each beside a phone drawn by companion_look.js, the phone page's own
 * code. companion.js opens them. */
(() => {
  'use strict';
  const {esc, yuan} = window.PDPage, L = window.PDLook;
  const el = id => document.getElementById(id);
  const phone = id => `<div class="lk-phone"><div class="lk-screen lk-dark" id="${id}" inert></div></div><p class="stats-note">用的是左边还没保存的内容</p>`;
  const foot = state => `<p class="lk-save"><button class="btn btn-primary" type="submit">保存</button><span class="stats-note">${state}</span></p>`;

  /** Her introduction is typed on the page itself, like the profile page in editor.js: click a text, change it, save. */
  window.PDIntroEditor = (() => {
    const s = {root: null, ctx: null, about: null, intro: null, money: null, unlocked: false, saving: false};
    const drafts = new Map();   // slug -> unsaved, so another tab or uploader does not lose it
    const TEXTS = {line: ['一句话介绍', 20], bio: ['简介', 120], button: ['解锁按钮', 6], tags: ['标签', 10], chat: ['聊天示例', 40], heading: ['小标题', 20], note: ['文字', 200]};   // as in app/companion_intro.py
    const moneyOf = ({unlock_cents, unlock_replies}) => ({unlock_cents, unlock_replies});
    const fee = cents => cents == null ? '' : String(cents / 100);

    function open(root, ctx, about) {
      const draft = drafts.get(ctx.slug);
      Object.assign(s, {root, ctx, about, intro: draft?.intro || structuredClone(about.intro), money: draft?.money || moneyOf(about.tuning)});
      draw();
    }
    function draw() {
      const {intro, about} = s;
      s.root.innerHTML = `<div class="in"><div class="in-bar"><div><h2 class="stats-title">详情页 <small>只对这位UP主</small></h2><p class="stats-note" id="introState"></p></div>
          <button type="button" class="tool-link" data-intro="view">${s.unlocked ? '看还没解锁' : '看已解锁'}</button><button type="button" class="tool-link" data-intro="reset">恢复草稿</button>
          <button type="button" class="btn btn-primary" data-intro="save">保存</button></div>
        ${about.saved ? '' : '<p class="lk-warn">下面已经用她的主页写好一份草稿。看过并保存一次，才能打开她的 AI 分身。</p>'}
        <p class="stats-note">点文字直接修改，包括价格和回复条数。名字在「编辑」里改。选人页的卡片也用这句介绍和前 2 个标签。</p>
        <div class="in-phone editing"><div id="introPage"></div>
          <div class="in-picture"><label class="lk-file">${intro.media || about.avatar ? '换图' : '上传图片'}<input type="file" id="introFile" aria-label="上传大图" accept="image/png,image/jpeg,image/webp,image/gif"></label>
            ${intro.media ? '<button type="button" data-intro="avatar">用头像</button>' : ''}<label>上下<input id="introY" type="range" min="0" max="100" value="${intro.y}" aria-label="图片上下位置"></label></div></div></div>`;
      page();
      note();
    }
    function page() {
      const {intro, about, money, unlocked} = s;
      el('introPage').innerHTML = L.detail({name: about.name, avatar: about.avatar, intro}, {unlocked, left: unlocked ? 12 : about.tuning.trial_rounds, unlock: {replies: money.unlock_replies, price_cents: money.unlock_cents}}, s.ctx.media, 'edit');
      L.aim(el('introPage'));
    }
    const note = (text = drafts.has(s.ctx.slug) ? '有未保存的修改。' : '') => { const at = el('introState'); if (at) at.textContent = text; };
    const changed = () => { drafts.set(s.ctx.slug, {intro: s.intro, money: s.money}); note(); };
    const typed = field => field.dataset.introField === 'note' ? field.innerText.replace(/\n{3,}/g, '\n\n').trim() : field.innerText.replace(/\s+/g, ' ').trim();   // only the free text has lines
    const limit = name => TEXTS[name.split('.')[0]];
    const put = (name, value) => { const [key, n] = name.split('.'); if (n === undefined) s.intro[key] = value; else if (key === 'chat') s.intro.chat[Number(n)].text = value; else s.intro[key][Number(n)] = value; };

    /** A price or a number is read when the field is left. What makes no sense is put back, and an empty price is not a free one. */
    function putMoney(field) {
      const name = field.dataset.introField, raw = field.innerText.replace(/[¥,\s]/g, ''), number = Number(raw);
      const [key, value, right, says] = name === 'price' ? ['unlock_cents', Math.round(number * 100), number >= 0 && number <= 1000, '解锁费请填 0 到 1000。不想收费就填 0。'] : ['unlock_replies', number, Number.isInteger(number) && number >= 1 && number <= 1000, '回复条数请填 1 到 1000。'];
      if (!raw || !right) { if (raw || s.money[key] != null) s.ctx.toast(says, true); }
      else if (value !== s.money[key]) { s.money[key] = value; changed(); }
      field.textContent = name === 'price' ? fee(s.money.unlock_cents) : String(s.money.unlock_replies);
    }
    /** The first thing that keeps it from being saved, by the name the admin knows it by. */
    function wrong() {
      for (const [name, value] of [['line', s.intro.line], ...s.intro.tags.map(tag => ['tags', tag]), ['bio', s.intro.bio], ...(s.intro.show === 'none' ? [] : [['heading', s.intro.heading]]),
        ...(s.intro.show === 'chat' ? s.intro.chat.map(said => ['chat', said.text]) : s.intro.show === 'text' ? [['note', s.intro.note]] : []), ['button', s.intro.button]]) {
        const [label, most] = TEXTS[name], length = [...value].length;
        if (!length) return `「${label}」还没有填。`;
        if (length > most) return `「${label}」最多 ${most} 个字，现在 ${length} 个。`;
      }
      if (s.intro.show === 'picture' && !s.intro.picture) return '还没有上传要展示的图片。';
      return s.intro.tags.length ? '' : '至少要有一个标签。';
    }
    async function save() {
      if (s.saving) return;
      const {ctx, about} = s, problem = wrong();
      if (problem) { ctx.toast(problem, true); return; }
      const at = `?slug=${encodeURIComponent(ctx.slug)}`, money = {...s.money}, before = moneyOf(about.tuning);
      s.saving = true;
      try {
        const {intro} = await ctx.api('/api/companion/intro' + at, {method: 'PUT', body: s.intro});
        Object.assign(about, {intro, saved: true});
        if (money.unlock_cents != null && (money.unlock_cents !== before.unlock_cents || money.unlock_replies !== before.unlock_replies)) {
          const {tuning} = await ctx.api('/api/companion/tuning' + at, {method: 'PUT', body: {...about.tuning, ...money}});
          about.tuning = tuning;
          about.retuned?.(tuning);
        }
        drafts.delete(ctx.slug);
        if (s.ctx === ctx) { Object.assign(s, {intro: structuredClone(intro), money: moneyOf(about.tuning)}); draw(); }
        ctx.toast('已保存。');
        await ctx.saved?.();
      } catch (error) { ctx.toast(error.message, true); } finally { s.saving = false; }
    }

    const fieldOf = event => event.target.closest?.('[data-intro-field]');
    document.addEventListener('input', event => {
      const slide = event.target.closest('#introY');
      if (slide) { s.intro.y = Math.round(Number(slide.value)); for (const img of el('introPage').querySelectorAll('[data-y]')) img.dataset.y = s.intro.y; L.aim(el('introPage')); changed(); return; }
      const field = fieldOf(event), name = field?.dataset.introField;
      if (!field || !limit(name)) return;   // numbers wait until the field is left
      const value = typed(field), [label, most] = limit(name), length = [...value].length;
      put(name, value);
      changed();
      field.classList.toggle('is-long', length > most);
      if (length > most) note(`「${label}」最多 ${most} 个字，现在 ${length} 个。`);
    });
    document.addEventListener('focusout', event => {
      const field = fieldOf(event), name = field?.dataset.introField;
      if (!field) return;
      if (!limit(name)) { putMoney(field); return; }
      if (name.startsWith('tags.') && !typed(field)) { s.intro.tags = s.intro.tags.filter(Boolean); changed(); page(); }
      if (name.startsWith('chat.') && !typed(field) && s.intro.chat.length > 1) { s.intro.chat = s.intro.chat.filter(said => said.text); changed(); page(); }
    });
    document.addEventListener('keydown', event => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 's' && event.target.closest?.('.in')) { event.preventDefault(); event.target.blur(); save(); return; }
      const field = fieldOf(event);
      if (field && event.key === 'Enter' && !event.isComposing && field.dataset.introField !== 'note') { event.preventDefault(); field.blur(); }
    });
    // Paste as plain text: formatting from other sites never reaches the page.
    document.addEventListener('paste', event => {
      if (!fieldOf(event)) return;
      event.preventDefault();
      document.execCommand('insertText', false, event.clipboardData.getData('text/plain'));
    });
    document.addEventListener('change', async event => {
      const extra = event.target.closest('#introExtra'), [file] = (extra || event.target.closest('#introFile'))?.files || [];
      if (!file) return;
      const {ctx, intro} = s;
      try {
        ctx.toast('正在上传…');
        intro[extra ? 'picture' : 'media'] = await ctx.upload(file);
        if (s.ctx === ctx) { changed(); draw(); }
        ctx.toast('图片已上传，保存后生效。');
      } catch (error) { ctx.toast(error.message, true); }
    });
    const cursor = name => el('introPage').querySelector(`[data-intro-field="${name}"]`)?.focus();
    const DO = {
      /** What was emptied in the part being left gets its usual words back, or it could not be saved and nobody would see why. */
      show: ({show}) => {
        const {intro, about: {usual}} = s;
        if (!intro.note) intro.note = usual.note;
        if (!intro.heading) intro.heading = usual.heading;
        intro.chat = intro.chat.filter(said => said.text);
        if (!intro.chat.length) intro.chat = structuredClone(usual.chat);
        intro.show = show;
        changed();
        page();
      },
      say: ({me}) => { s.intro.chat = [...s.intro.chat.filter(said => said.text), {me: Boolean(me), text: ''}]; page(); cursor('chat.' + (s.intro.chat.length - 1)); },
      side: ({n}) => { const said = s.intro.chat[Number(n)]; said.me = !said.me; changed(); page(); },
      drop: ({n}) => { s.intro.chat.splice(Number(n), 1); changed(); page(); },
      save, view: () => { s.unlocked = !s.unlocked; draw(); },
      avatar: () => { s.intro.media = null; changed(); draw(); },
      reset: () => { s.intro = structuredClone(s.about.usual); changed(); draw(); },
      tag: () => { s.intro.tags = [...s.intro.tags.filter(Boolean), '']; page(); cursor('tags.' + (s.intro.tags.length - 1)); },
    };
    document.addEventListener('click', event => { const data = event.target.closest('[data-intro]')?.dataset; if (data) return DO[data.intro]?.(data); });
    return {open};
  })();

  window.PDChooserEditor = (() => {
    const s = {root: null, ctx: null, chooser: null, saved: null, people: [], switching: false};
    async function open(root, ctx, terms) {
      Object.assign(s, {root, ctx, terms});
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
        : cards.length ? L.chooser({...s.chooser, label: s.terms?.choose_label}, cards, s.ctx.media, false) : '<p class="ch-none">还没有开启的 AI 分身。</p>';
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
