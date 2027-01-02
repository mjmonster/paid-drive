/* Admin 「AI 分身」 tab: write an uploader's AI persona, talk to it as a pretend fan, and review rated replies.
 * For the admin only: customers cannot open it. Conversations are kept by the site, by pretend fan.
 * editor.js owns login and the tab bar and hands this tab its container via PDCompanion.open. */
window.PDCompanion = (() => {
  'use strict';
  const {esc} = window.PDPage;
  const GUARDS = {crisis: '触发：有人可能有危险，已停止角色扮演', minor: '触发：疑似未成年人，已停止聊天', sexual: '触发：拦下色情内容',
    contact: '触发：拦下联系方式', identity: '触发：说明自己是 AI', pressure: '触发：拦下让人内疚或挽留的话', provider: '触发：模型服务商的内容审核'};
  const UNSAVED = '有未保存的修改。';
  const s = {};
  const BASE = document.getElementById('editorScript').dataset.base;
  const EMPTY = {root: null, ctx: null, saved: false, version: 0, stage: 'off', ready: [], tuning: null, model: null, persona: null, fields: [], opening: '', fans: [],
    settings: null, changing: false, fan: null, talk: [], summary: '', memories: [], ratings: [], fromFans: [], text: '', busy: ''};   // talk: what the site keeps, plus what a rule stopped (no id, gone after a reload)
  const SUGGESTED = [{replies: 50, price_cents: 600}, {replies: 100, price_cents: 1000}, {replies: 300, price_cents: 2500}];
  const SUGGESTED_FEE = 990, SUGGESTED_TRIAL = 5;
  const PACKS = [0, 1, 2];   // rows for message packs (app/companion.py MOST_PACKS)
  const drafts = new Map();   // slug -> unsaved persona text, so another tab or uploader does not lose it
  const PARTS = [['choose', '选人页（共用）'], ['intro', '详情页'], ['talk', '人设和试聊'], ['box', '主页小方框'], ['background', '聊天背景'], ['texts', '聊天文字'], ['tuning', '解锁和套餐'], ['terms', '协议和法律文字（共用）'], ['stats', '效果数据']];
  let part = 'talk';   // the screen that is open; kept when another uploader is picked
  const chosen = new Map();   // slug -> the pretend fan last talked as
  const api = (tail = '', method, body) => s.ctx.api('/api/companion' + tail + (/^\/(settings|(fans|messages|memories|ratings)\/.)/.test(tail) ? '' : `?slug=${encodeURIComponent(s.ctx.slug)}`),
    method && {method, body});

  async function open(root, ctx) {
    Object.assign(s, EMPTY, {root, ctx: Object.assign(ctx, {saved: recheck})});
    root.innerHTML = '<p class="stats-loading">正在加载…</p>';
    try {
      const got = await api();
      if (s.ctx !== ctx) return;   // another uploader was opened meanwhile
      learnPersona(got);
      const [{ratings, from_fans: fromFans = []}, settings] = await Promise.all([api('/ratings'), api('/settings')]);
      const fan = s.fans.find(f => f.id === chosen.get(ctx.slug)) || s.fans[0];
      const state = fan && await api('/fans/' + fan.id);
      if (s.ctx !== ctx) return;
      Object.assign(s, {ratings, fromFans, settings});
      if (state) show(state);
      draw();
      greet();
    } catch (error) { if (ctx.active() && s.ctx === ctx) root.innerHTML = `<p class="stats-loading">${esc(error.message)}</p>`; }
  }
  function learnPersona(got) { Object.assign(s, got, {persona: {...got.persona, ...drafts.get(s.ctx.slug)}}); }
  function show(state) {
    Object.assign(s, {fan: state.fan, talk: state.messages, summary: state.summary || '', memories: state.memories || []});
    chosen.set(s.ctx.slug, state.fan.id);
  }

  /** Her opening message or a greeting may be waiting. The model writes it, so what is already there is shown first. */
  async function greet() {
    const {ctx, fan} = s;
    if (!fan || !s.saved || !s.model) return;
    try {
      const state = await api(`/fans/${fan.id}/open`, 'POST');
      if (s.ctx !== ctx || s.fan?.id !== fan.id || s.busy) return;
      const shown = new Set(s.talk.map(m => m.id)), waiting = state.messages.filter(m => !shown.has(m.id));
      if (!waiting.length) return;
      s.talk = [...s.talk, ...waiting];
      drawChat();
    } catch { /* the chat works without a greeting */ }
  }

  // ---- drawing ----
  /** Each part has its own box, so a reply never redraws the form someone is typing in. */
  function draw() {
    if (!s.ctx.active()) return;
    s.root.innerHTML = `<div class="stats cp ${s.saved ? 'is-saved' : ''}">
      <nav class="cp-parts" aria-label="AI 分身设置">${PARTS.map(([name, label]) => `<button type="button" data-part="${name}">${label}</button>`).join('')}</nav>
      <form id="cpFind" class="cr-add"><input name="q" type="search" maxlength="40" autocomplete="off" aria-label="查找粉丝看到的文字" placeholder="不知道在哪改？输入粉丝看到的文字，例如：联系客服"><button class="btn btn-ghost" type="submit">查找</button></form><div id="cpFound" role="status"></div>
      <section id="cpStageBox"></section><section id="cpChooseBox"></section><section id="cpIntroBox"></section><section id="cpLookBox"></section><section id="cpTuningBox"></section><section id="cpTermsBox"></section><section id="cpStatsBox"></section>
      <div class="cp-cols"><section id="cpPersonaBox"></section><div class="cp-side"><section id="cpSettingsBox"></section><section id="cpChatBox"></section><section id="cpMemoryBox"></section><section id="cpRatingsBox"></section></div></div></div>`;
    drawPersona();
    drawStage();
    drawTuning();
    drawSettings();
    drawChat();
    drawMemory();
    drawRatings();
    openPart(part);
  }
  /** Show one screen. The look and the terms are drawn by their own editors when first needed. */
  async function openPart(name) {
    part = name;
    s.root.querySelector('.cp').dataset.open = name;   // not data-part: that marks the buttons
    for (const button of s.root.querySelectorAll('[data-part]')) button.setAttribute('aria-current', String(button.dataset.part === name));
    if (name === 'choose') await window.PDChooserEditor.open(s.root.querySelector('#cpChooseBox'), s.ctx, s.terms);
    if (name === 'terms') await window.PDTermsEditor.open(s.root.querySelector('#cpTermsBox'), s.ctx, s.terms_fields);
    if (name === 'stats') window.PDCompanionStats.open(s.root.querySelector('#cpStatsBox'), s.ctx);
    if (!['intro', 'box', 'background', 'texts'].includes(name)) return;
    if (!s.saved) { box(name === 'intro' ? '#cpIntroBox' : '#cpLookBox', '<p class="stats-note">先保存人设。</p>'); return; }
    const {profile, cover} = s.ctx.page();
    if (name === 'intro') { window.PDIntroEditor.open(s.root.querySelector('#cpIntroBox'), s.ctx, {intro: s.intro, usual: s.usual_intro, name: profile.name, avatar: profile.avatar, tuning: s.tuning, terms: s.terms, saved: s.ready.find(item => item.id === 'intro')?.done,
      retuned: tuning => { s.tuning = tuning; drawTuning(); }}); return; }
    window.PDLookEditor.open(s.root.querySelector('#cpLookBox'), s.ctx, {look: s.look, usual_look: s.usual_look, gradients: s.gradients, tuning: s.tuning, name: profile.name, avatar: profile.avatar, cover: cover.image});
    window.PDLookEditor.show(name);
  }
  /** From a text a fan can read to where it is changed. */
  function drawFound(places, phrase) {
    s.found = places;
    box('#cpFound', !places.length ? `<p class="stats-note">没有找到「${esc(phrase)}」。试试更短的词；个别按钮文字是固定的。</p>` : `<p class="stats-note">「${esc(phrase)}」出现在 ${places.length} 处。如果是法律要求，记得一起改：</p>
      <ul class="tm-found">${places.map((p, i) => `<li><b>${p.who ? esc(p.who) : '共用'} · ${esc(p.where)}</b><span>${esc(p.text)}</span>${!p.part ? '' : p.who && p.slug !== s.ctx.slug ? '<small>先切换到这位UP主</small>' : `<button type="button" class="tool-link" data-goto="${i}">去改</button>`}</li>`).join('')}</ul>`);
  }
  async function goTo({part: name, field}) {
    if (name === 'terms') await window.PDTermsEditor.turnTo(field);
    await openPart(name);
    const at = s.root.querySelector('.cp').querySelector(`[name="${field}"], [data-intro-field="${field}"]`);
    if (!at) return;
    at.scrollIntoView({block: 'center'});
    at.focus();
    at.classList.add('is-found');
  }
  const box = (id, html) => { const part = s.ctx.active() && s.root.querySelector(id); if (part) part.innerHTML = html; };
  const off = () => s.busy ? 'disabled' : '';
  const button = (name, label, {id = '', extra = '', wait = off()} = {}) => `<button type="button" class="tool-link" data-companion="${name}" data-id="${id}" ${extra} ${wait}>${label}</button>`;

  function drawPersona() {
    const groups = [...new Set(s.fields.map(f => f.group))];
    const note = drafts.has(s.ctx.slug) ? UNSAVED : s.saved ? '' : '这是模板：基本情况来自公开主页，其余是通用示例。请改成她自己的样子，再保存。';
    box('#cpPersonaBox', `<form class="cp-persona" id="cpPersona"><h2 class="stats-title">人设 ${s.saved ? `<small>第 ${s.version} 版</small>` : ''}</h2>
      ${groups.map(group => `<fieldset><legend>${esc(group)}</legend>${s.fields.filter(f => f.group === group).map(f => `<label>${esc(f.label)}<small>${esc(f.help)}</small>
        <textarea name="${esc(f.name)}" rows="${f.rows}" maxlength="${f.longest}">${esc(s.persona[f.name])}</textarea></label>
        ${f.name === 'opening' ? `<p class="stats-note">${s.saved ? '粉丝现在看到的开场白' : '默认开场白'}：${esc(s.opening)}</p>` : ''}`).join('')}</fieldset>`).join('')}
      <div class="cp-save"><button class="btn btn-primary" type="submit" ${off()}>${s.busy === 'save' ? '保存中…' : '保存人设'}</button>
        <p class="stats-note" id="cpState">${note}</p></div></form>`);
  }

  /** The switch and what still has to be set before it can be turned on. The server decides (app/companion_ready.py). */
  function drawStage() {
    const stage = s.stage || 'off', open = s.ready.filter(item => !item.done), address = `${BASE}/companion-preview/${encodeURIComponent(s.ctx.slug)}`;
    const name = esc(s.ctx.page().profile.name || '这位UP主'), gaps = s.missing_for_fans || '', paused = stage !== 'off' && (open.length > 0 || (stage === 'public' && gaps));
    const [state, says] = paused ? ['已暂停', `还差：${esc(open.map(item => item.label).join('、') || gaps)}。补上后自动恢复。`]
      : {off: ['已关闭', '不能解锁，不能聊天，不能购买。聊天记录和没用完的回复都会保留。'], preview: ['内部测试', '只有登录后台的人能打开，粉丝看不到。'], public: ['已对粉丝开放', '她的主页上有「AI 聊天」按钮，所有粉丝都能解锁、聊天和购买。']}[stage];
    const position = (to, label, blocked) => `<button type="button" data-companion="stage" data-to="${to}" aria-pressed="${stage === to}" class="${stage === to ? 'is-on' : ''}" ${blocked && stage !== to ? 'disabled' : ''}>${label}</button>`;
    box('#cpStageBox', `<div class="cp-master ${paused ? 'is-paused' : stage === 'public' ? 'is-on' : stage === 'preview' ? 'is-testing' : ''}"><div><h2>${name}的 AI 分身</h2><p class="cp-master-state">${state}</p><p>${says}</p></div>
      <div class="cp-stages" role="group" aria-label="${name}的 AI 分身对谁开放">${position('off', '关闭')}${position('preview', '内部测试', open.length > 0)}${position('public', '对粉丝开放', open.length > 0 || gaps)}</div></div>
      <p class="cp-master-note">只管${name}，不影响其他UP主。${stage !== 'off' && !open.length ? ` <a class="tool-link" href="${esc(address)}" target="_blank" rel="noopener">打开预览页 ↗</a>` : ''}${stage === 'public' && !paused ? ` <a class="tool-link" href="/c/${encodeURIComponent(s.ctx.slug)}/chat" target="_blank" rel="noopener">打开粉丝看到的聊天页 ↗</a>` : ''}</p>
      ${s.chat_on === false ? `<p class="lk-warn">${name}的聊天已在「UP主」里整个关闭，粉丝现在看不到 AI 聊天。这里可以继续准备和测试，重新打开聊天后生效。</p>` : ''}
      ${!open.length && gaps && stage !== 'public' ? `<p class="lk-warn">对粉丝开放前还差：${esc(gaps)}。</p>` : ''}
      ${(s.advice || []).map(text => `<p class="lk-warn">${esc(text)}</p>`).join('')}${open.length ? `<ul class="cp-ready">${s.ready.map(item => `<li class="${item.done ? 'is-done' : ''}"><span>${item.done ? '✓' : '○'} ${esc(item.label)}</span>${item.done ? '<small>已设置</small>' : `<button type="button" class="tool-link" data-part="${esc(item.part)}">去设置</button>`}</li>`).join('')}</ul>
      <p class="stats-note">每一项都要看过并保存一次，才能打开。</p>` : '<p class="cp-ready is-done">✓ 人设、模型、解锁费、套餐、详情页、聊天文字、18+ 和协议都已设置。</p>'}`);
  }
  /** Something was saved on one of the screens: ask what is still missing. */
  async function recheck() {
    const {ctx} = s, {ready, stage, chat_on, advice, intro, terms, missing_for_fans} = await api();
    if (s.ctx === ctx) { Object.assign(s, {ready, stage, chat_on, advice, intro, terms, missing_for_fans}); drawStage(); }
  }
  function drawTuning() {
    // Never a blank form: until packs are saved, prices to start from.
    const packs = s.tuning.packs.length ? s.tuning.packs : SUGGESTED;
    const field = (name, label, least, most, step, help) => `<label>${label}<small>${help}</small>
      <input name="${name}" type="number" inputmode="decimal" min="${least}" max="${most}" step="${step}" value="${esc(s.tuning[name])}" required></label>`;
    const {unlock_cents: fee, trial_rounds: trial} = s.tuning;
    box('#cpTuningBox', s.saved ? `<div class="lk"><form id="cpTuning" class="cp-settings"><h2 class="stats-title">解锁和套餐 <small>只对这位UP主</small></h2>
      <p class="stats-note">粉丝要先解锁她，才能和她聊天。</p>${fee == null || !s.tuning.packs.length ? '<p class="lk-warn">下面是建议价格，改成你们的价格，再保存。</p>' : ''}
      <h3>解锁</h3><label>解锁费（元）<small>每位粉丝付一次。0 表示不收费</small><input name="unlock_yuan" type="number" inputmode="decimal" min="0" max="1000" step="0.01" value="${esc((fee ?? SUGGESTED_FEE) / 100)}" required></label>
      ${field('unlock_replies', '解锁后含几条回复', 1, 1000, 1, '用完后，再买下面的套餐。被规则拦下的不算')}
      <h3>试聊</h3><label class="lk-tick"><span>允许试聊<small>关闭时，不解锁就不能聊天。打开后，详情页会多一个「先免费聊」按钮</small></span><input name="trial" type="checkbox" ${trial ? 'checked' : ''}></label>
      <label id="tuTrial" ${trial ? '' : 'hidden'}>试聊几条<small>每位粉丝只有一次，不是每天</small><input name="trial_rounds" type="number" min="1" max="50" step="1" value="${trial || SUGGESTED_TRIAL}"></label>
      <fieldset><legend>回复套餐</legend><small>解锁后回复用完了才出现，最多三种，留空就不显示。</small>
      ${PACKS.map(i => { const pack = packs[i]; return `<div class="cp-pack"><input name="replies${i}" type="number" min="1" max="10000" step="1" value="${esc(pack?.replies)}" aria-label="套餐 ${i + 1} 回复条数"> 条
        ¥ <input name="price${i}" type="number" min="0.01" max="1000" step="0.01" value="${esc(pack && pack.price_cents / 100)}" aria-label="套餐 ${i + 1} 价格（元）"></div>`; }).join('')}</fieldset>
      <h3>回复设置</h3>${field('context', '记住最近几条原话', 6, 60, 1, '双方的消息都算。更早的会变成摘要。越大越连贯，也越贵')}
      ${field('temperature', '温度', 0, 1.3, 0.1, '默认 1.0，实测最稳。1.3 更活泼，但偶尔会说不通；0.5 会总说同样的话')}
      <p class="lk-save"><button class="btn btn-primary" type="submit">保存设置</button></p></form>
      <div class="lk-side"><div class="lk-phone"><div class="lk-screen lk-dark" id="tuScreen" inert></div></div><p class="stats-note">用的是左边还没保存的内容</p></div></div>` : '');
    if (s.saved) previewUnlock({unlock_cents: fee ?? SUGGESTED_FEE, unlock_replies: s.tuning.unlock_replies, trial_rounds: trial});
  }
  function previewUnlock({unlock_cents, unlock_replies, trial_rounds}) {
    const screen = s.root.querySelector('#tuScreen'), {name, avatar} = s.ctx.page().profile;
    if (!screen || !s.intro) return;
    screen.innerHTML = window.PDLook.detail({name, avatar, intro: s.intro}, {unlocked: false, left: trial_rounds, unlock: {price_cents: unlock_cents, replies: unlock_replies}}, s.ctx.media, false);
    window.PDLook.aim(screen);
  }
  /** The money part of the form as it stands. A blank fee is not a fee of zero. */
  function unlockOf({unlock_yuan, unlock_replies, trial, trial_rounds}) {
    return {unlock_cents: unlock_yuan.value === '' ? null : Math.round(Number(unlock_yuan.value) * 100), unlock_replies: Number(unlock_replies.value), trial_rounds: trial.checked ? Number(trial_rounds.value) : 0};
  }
  /** Not redrawn when something ends, since a key that was just typed must survive a refusal. So its buttons are
   * never greyed out; a press while something runs does nothing. */
  function drawSettings() {
    const {provider, model, key_hint, ready, providers} = s.settings, current = providers.find(p => p.id === provider);
    if (ready && !s.changing) return box('#cpSettingsBox', `<h2 class="stats-title">模型设置</h2>
      <p class="stats-note">${esc(current?.name)} · ${esc(model)} · 密钥 ••••${esc(key_hint)}</p>
      <p class="cp-erase">${button('settings', '更换', {wait: ''})}${button('try', '测试连接', {wait: ''})}${button('disconnect', '移除密钥', {wait: ''})}</p>`);
    box('#cpSettingsBox', `<form id="cpSettings" class="cp-settings"><h2 class="stats-title">模型设置</h2>
      <label>模型服务商<select name="provider">${providers.map(p => `<option value="${esc(p.id)}" ${p.id === provider ? 'selected' : ''}>${esc(p.name)}</option>`).join('')}</select></label>
      <label>模型名称<input name="model" value="${esc(model)}" maxlength="100" autocomplete="off" required placeholder="例如 ${esc(providers[0].example)}"></label>
      <label>API 密钥<input name="key" type="password" maxlength="500" autocomplete="new-password" ${ready ? '' : 'required'} placeholder="${ready ? `留空则继续用 ••••${esc(key_hint)}` : '从服务商后台复制'}"></label>
      <p class="stats-note">${provider && !ready ? '保存过的密钥已经打不开了（加密文件丢失或换了服务器），请重新填写。' : ''}密钥加密后保存，之后只显示最后四位。所有UP主共用这一个设置。</p>
      <p><button class="btn btn-primary" type="submit">保存并测试</button> ${ready ? button('keep', '取消', {wait: ''}) : ''}</p></form>`);
  }

  function drawChat() {
    box('#cpChatBox', `<div class="cp-chat"><h2 class="stats-title">试聊 <small>AI 分身，非本人</small></h2>${chat()}</div>`);
    const log = s.root.querySelector('.cp-log');
    if (log) log.scrollTop = log.scrollHeight;
  }
  function chat() {
    if (!s.model) return '<p class="stats-note">还没有设置 AI 模型，请先填写上面的「模型设置」。人设可以先写。</p>';
    if (!s.saved) return '<p class="stats-note">先保存人设，再开始试聊。</p>';
    const picker = `<div class="cp-fans">${s.fans.length ? `<select id="cpFan" aria-label="以哪位测试粉丝的身份聊天" ${off()}>${s.fans.map(f => `<option value="${esc(f.id)}" ${f.id === s.fan?.id ? 'selected' : ''}>${esc(f.name)}</option>`).join('')}</select>` : ''}
      <form id="cpFanForm"><input name="name" maxlength="20" autocomplete="off" aria-label="新测试粉丝的名字" placeholder="新测试粉丝的名字" required><button class="btn btn-ghost" type="submit" ${off()}>添加</button></form></div>`;
    if (!s.fan) return picker + '<p class="stats-note">先给测试粉丝起个名字。不要用真实客户的资料。</p>';
    const last = s.talk.at(-1);
    return `${picker}<div class="cp-log" role="log" aria-live="polite">${s.talk.map(m => message(m, m === last)).join('') || '<p class="stats-note">扮演粉丝，说点什么吧。</p>'}
        ${s.busy === 'chat' ? '<p class="stats-note">正在回复…</p>' : ''}</div>
      <form class="cp-send" id="cpForm"><input id="cpText" name="text" value="${esc(s.text)}" maxlength="300" autocomplete="off" aria-label="以粉丝身份发消息" placeholder="以粉丝身份发消息" required>
        <button class="btn btn-primary" type="submit" ${off()}>发送</button></form>
      <p class="stats-note">模型：${esc(s.model)} · 使用已保存的人设 · 聊天会保存在本站，也会发给模型服务商。被规则拦下的内容不保存。</p>`;
  }
  function message(m, last) {
    const vote = (name, label, title) => button(name, label, {id: m.id, extra: `aria-label="${title}" aria-pressed="${m.vote === name}"`});
    return `<div class="cp-msg ${m.role === 'user' ? 'is-fan' : ''}"><p>${esc(m.content)}</p>${m.guard ? `<small>${esc(GUARDS[m.guard] || m.guard)}</small>` : ''}
      ${m.role === 'assistant' && m.id ? `<div class="cp-rate">${vote('up', '👍', '像她')}${vote('down', '👎', '不像她')}${last && s.talk.at(-2)?.role === 'user' ? button('retry', '换一个') : ''}</div>` : ''}</div>`;
  }

  function drawMemory() {
    if (!s.fan) return box('#cpMemoryBox', '');
    const list = (kind, title, none) => `<h3>${title}</h3><ul class="cp-list">${s.memories.filter(m => m.kind === kind).map(m => `<li>
      ${m.due ? `<small>${esc(m.due)}</small>` : ''}<input data-memory="${m.id}" value="${esc(m.text)}" maxlength="80" aria-label="${title}">
      ${button('correct', '保存', {id: m.id})}${button('forget', '删除', {id: m.id})}</li>`).join('') || `<li class="stats-note">${none}</li>`}</ul>`;
    box('#cpMemoryBox', `<h2 class="stats-title">AI 记得的「${esc(s.fan.name)}」 ${button('refresh', '刷新')}</h2>
      ${list('fact', '关于这位粉丝', '还没有。聊到爱好、宠物、近况时会自动记下。')}${list('followup', '到时候问一句', '还没有。粉丝提到面试、旅行这类有日期的事时会记下。')}
      <h3>以前聊过</h3><textarea id="cpSummary" rows="3" maxlength="500" aria-label="以前聊过" placeholder="聊得久了，较早的内容会自动写成摘要。">${esc(s.summary)}</textarea>
      <p>${button('summary', '保存摘要')}</p>
      <p class="stats-note">修改或删除任何一条后，AI 也不再看到摘要和之前的聊天原话，只留下上面其余的记忆。健康、证件、住址、性、钱和联系方式不会记下。</p>
      <p class="stats-note">主动问候：${s.fan.greetings ? '开' : '关'}。早上或晚上打开聊天时先问候一句，一天最多一次，连续三次没回就停。 ${button('greetings', s.fan.greetings ? '关闭' : '打开')}</p>
      <p class="cp-erase">${button('clear', '清空聊天，保留记忆')}${button('erase', '清除这位粉丝的一切')}</p>`);
  }

  function drawRatings() {
    const versions = [...new Set(s.ratings.map(r => r.persona_version))].sort((a, b) => b - a);
    const count = (version, vote) => s.ratings.filter(r => r.persona_version === version && r.vote === vote).length;
    box('#cpRatingsBox', `<h2 class="stats-title">回复评分</h2>
      ${versions.map(v => `<p class="stats-note">人设第 ${v} 版：👍 ${count(v, 'up')} · 👎 ${count(v, 'down')}</p>`).join('') || '<p class="stats-note">给回复点 👍 或 👎，会记在这里，方便她本人查看、修改人设。</p>'}
      ${s.fromFans.map(v => `<p class="stats-note">真实粉丝，第 ${v.version} 版：👍 ${v.up} · 👎 ${v.down}（只统计次数，看不到聊天内容）</p>`).join('')}
      <ul class="cp-list">${s.ratings.map(r => `<li><div><p>${r.vote === 'up' ? '👍' : '👎'} ${r.said ? `粉丝：${esc(r.said)}<br>` : ''}AI：${esc(r.reply)}</p>
        <small>${esc(r.fan)} · ${esc(r.model || '她写的开场白')} · 第 ${r.persona_version} 版</small></div>${button('unrate', '删除', {id: r.id})}</li>`).join('')}</ul>`);
  }

  // ---- doing ----
  /** One thing at a time. Every box shows it, because each has buttons that must wait. */
  async function run(kind, task) {
    if (s.busy) return;
    const {ctx} = s, redraw = () => { if (kind === 'save') drawPersona(); drawChat(); drawMemory(); drawRatings(); };
    s.busy = kind;
    redraw();
    let failure = null;
    try { await task(() => s.ctx === ctx); } catch (error) { failure = error; }
    if (s.ctx !== ctx) return;
    s.busy = '';
    redraw();
    if (failure) ctx.toast(failure.message, true);
    if (kind === 'chat') s.root.querySelector('#cpText')?.focus();
  }

  function connected(settings) {
    Object.assign(s, {settings, changing: false, model: settings.ready ? settings.model : null});
    drawSettings();
  }
  const connect = body => run('settings', async current => {
    const settings = await api('/settings', 'PUT', body);
    if (!current()) return;
    connected(settings);
    await recheck();
    await tryIt('已保存，但连接失败：');
  }).then(greet);
  async function tryIt(prefix = '连接失败：') {
    const {ctx} = s;
    try { await api('/settings/test', 'POST'); } catch (error) { throw new Error(prefix + error.message); }
    if (s.ctx === ctx) ctx.toast('连接成功，可以开始试聊。');
  }
  const tune = body => run('tuning', async current => {
    const {tuning} = await api('/tuning', 'PUT', body);
    if (current()) { s.tuning = tuning; drawTuning(); s.ctx.toast('设置已保存，下一条回复开始生效。'); await recheck(); }
  });
  const save = () => run('save', async current => {
    const {slug} = s.ctx, body = {persona: {...s.persona}};
    const got = await api('', 'PUT', body);
    const typed = Object.entries(drafts.get(slug) || {}).filter(([name, value]) => value !== body.persona[name]);
    if (typed.length) drafts.set(slug, Object.fromEntries(typed)); else drafts.delete(slug);   // typed while saving: still unsaved
    if (current()) { learnPersona(got); drawStage(); drawTuning(); s.ctx.toast('人设已保存，下一条回复开始生效。'); }
  });
  const say = text => {
    const before = s.talk;
    Object.assign(s, {talk: [...before, {role: 'user', content: text}], text: ''});
    return run('chat', async current => {
      try {
        const {reply, guard, id} = await api(`/fans/${s.fan.id}/chat`, 'POST', {text});
        if (current()) s.talk = [...s.talk, {role: 'assistant', content: reply, guard, id}];
        if (!guard) lookAgain(4000);
      } catch (error) {
        if (current()) Object.assign(s, {talk: before, text});   // nothing was answered: give the words back
        throw error;
      }
    });
  };
  /** The site writes down what it learnt only after replying; look again shortly after. */
  function lookAgain(delay) {
    const {ctx, fan} = s;
    setTimeout(async () => {
      try {
        const state = await api('/fans/' + fan.id);
        const typing = document.activeElement?.closest?.('#cpMemoryBox');
        if (s.ctx !== ctx || s.fan?.id !== fan.id || s.busy || typing || !ctx.active()) return;
        Object.assign(s, {summary: state.summary, memories: state.memories});
        drawMemory();
      } catch { /* the 刷新 button is still there */ }
    }, delay);
  }
  const change = (tail, method, body) => run('memory', async current => { const state = await api(tail, method, body); if (current()) show(state); });
  const typed = selector => ({text: s.root.querySelector(selector).value});
  const addFan = name => run('fan', async current => {
    const state = await api('/fans', 'POST', {name});
    if (current()) { s.fans = [...s.fans, state.fan]; show(state); }
  }).then(greet);
  const pickFan = id => run('fan', async current => { const state = await api('/fans/' + id); if (current()) show(state); }).then(greet);
  const vote = value => id => run('rate', async current => {
    await api(`/messages/${id}/rating`, 'PUT', {vote: value});
    if (!current()) return;
    s.talk = s.talk.map(m => m.id === id ? {...m, vote: value} : m);
    const {ratings} = await api('/ratings');
    if (current()) s.ratings = ratings;
  });
  const ACTIONS = {
    up: vote('up'), down: vote('down'),
    retry: () => run('chat', async current => {
      const {reply, guard, id} = await api(`/fans/${s.fan.id}/retry`, 'POST');
      if (!current()) return;
      if (guard) s.ctx.toast(`新的回复没有通过规则，保留原来的。${GUARDS[guard] || ''}`, true);
      else s.talk = [...s.talk.slice(0, -1), {role: 'assistant', content: reply, id}];
    }),
    correct: id => change('/memories/' + id, 'PUT', typed(`[data-memory="${id}"]`)),
    forget: id => change('/memories/' + id, 'DELETE'),
    summary: () => change(`/fans/${s.fan.id}/summary`, 'PUT', typed('#cpSummary')),
    refresh: () => pickFan(s.fan.id),
    stage: (_, {to}) => {
      const {name} = s.ctx.page().profile;
      if (to === s.stage) return;
      if (to === 'public' && !window.confirm(`把「${name}」的 AI 分身对所有粉丝开放？\n\n她的主页会出现「AI 聊天」按钮，粉丝可以付款解锁和聊天。`)) return;
      if (s.stage === 'public' && !window.confirm(`不再对粉丝开放「${name}」的 AI 分身？\n\n粉丝会立刻不能聊天、不能购买，包括已经付过钱的。聊天记录和没用完的回复会保留，随时可以再开放。`)) return;
      return run('settings', async current => {
        const {stage, missing_for_fans} = await api('/stage', 'PUT', {stage: to});
        if (current()) { Object.assign(s, {stage, missing_for_fans}); drawStage(); }
      });
    },
    settings: () => { s.changing = true; drawSettings(); },
    keep: () => { s.changing = false; drawSettings(); },
    try: () => run('settings', () => tryIt()),
    disconnect: () => window.confirm('移除 API 密钥？移除后不能试聊，人设和聊天记录会保留。') && run('settings', async current => {
      const settings = await api('/settings', 'DELETE');
      if (current()) { connected(settings); await recheck(); }
    }),
    greetings: () => change(`/fans/${s.fan.id}/greetings`, 'PUT', {on: !s.fan.greetings}),
    clear: () => window.confirm('清空和这位粉丝的聊天记录？AI 记得的事会保留。') && change(`/fans/${s.fan.id}/messages`, 'DELETE').then(greet),
    erase: () => window.confirm(`清除「${s.fan.name}」的一切？聊天、记忆和评分都会删除，不能恢复。`) && run('memory', async current => {
      const {id} = s.fan;
      await api('/fans/' + id, 'DELETE');
      if (!current()) return;
      Object.assign(s, {fans: s.fans.filter(f => f.id !== id), fan: null, talk: [], summary: '', memories: []});
      const [next] = s.fans;
      const {ratings} = await api('/ratings');
      if (current()) s.ratings = ratings;
      const state = next && await api('/fans/' + next.id);
      if (state && current()) show(state);
    }).then(greet),
    unrate: id => run('rate', async current => {
      await api('/ratings/' + id, 'DELETE');
      if (current()) s.ratings = s.ratings.filter(r => r.id !== id);
    }),
  };

  document.addEventListener('input', event => {
    const money = event.target.closest('#cpTuning');
    if (money?.elements) { s.root.querySelector('#tuTrial').hidden = !money.elements.trial.checked; previewUnlock(unlockOf(money.elements)); return; }
    if (event.target.closest('#cpForm')) { s.text = event.target.value; return; }   // must survive a redraw
    if (!event.target.closest('#cpPersona')) return;
    const {name, value} = event.target;
    s.persona[name] = value;
    drafts.set(s.ctx.slug, {...drafts.get(s.ctx.slug), [name]: value});
    s.root.querySelector('#cpState').textContent = UNSAVED;
  });
  document.addEventListener('submit', async event => {
    const search = event.target.closest('#cpFind'), q = search?.elements.q.value.trim();
    if (search) {
      event.preventDefault();
      if (q) try { drawFound((await api('/terms/find', 'POST', {q})).places, q); } catch (error) { s.ctx.toast(error.message, true); }
      return;
    }
    const form = ['#cpPersona', '#cpTuning', '#cpSettings', '#cpForm', '#cpFanForm'].map(id => event.target.closest(id)).find(Boolean);
    if (!form) return;
    event.preventDefault();
    if (s.busy) return;
    if (form.id === 'cpPersona') { await save(); return; }
    if (form.id === 'cpTuning') {
      const value = name => Number(form.elements[name].value);
      const half = PACKS.find(i => !form.elements['replies' + i].value !== !form.elements['price' + i].value);
      if (half !== undefined) { s.ctx.toast(`套餐 ${half + 1} 的条数和价格要一起填。`, true); return; }
      const packs = PACKS.filter(i => form.elements['replies' + i].value && form.elements['price' + i].value)
        .map(i => ({replies: value('replies' + i), price_cents: Math.round(value('price' + i) * 100)}));
      const unlock = unlockOf(form.elements);
      if (unlock.unlock_cents === null) { s.ctx.toast('请填写解锁费。不想收费就填 0。', true); return; }
      await tune({...unlock, context: value('context'), temperature: value('temperature'), packs});
      return;
    }
    if (form.id === 'cpSettings') {
      const {provider, model, key} = form.elements;
      await connect({provider: provider.value, model: model.value.trim(), key: key.value.trim()});
      return;
    }
    const text = (form.elements.text || form.elements.name).value.trim();
    if (text) await (form.id === 'cpForm' ? say(text) : addFan(text));
  });
  document.addEventListener('change', async event => { const picker = event.target.closest('#cpFan'); if (picker) await pickFan(picker.value); });
  document.addEventListener('click', event => { const i = event.target.closest('[data-goto]')?.dataset.goto; if (i !== undefined) return goTo(s.found[Number(i)]); });
  document.addEventListener('click', event => { const next = event.target.closest('[data-part]')?.dataset.part; if (next && s.root) openPart(next); });
  document.addEventListener('click', async event => {
    const {companion, id, to} = event.target.closest('[data-companion]')?.dataset || {};
    if (companion && !s.busy) await ACTIONS[companion](Number(id), {to});
  });
  return {open};
})();
