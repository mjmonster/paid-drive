/* Portal editor for how an uploader's AI chat looks: the small box on her page, the chat's background, and the words
 * around the chat. One form at a time beside a phone drawn by companion_look.js, the same code the phone page uses.
 * companion.js owns the tab: open() hands over what is saved, show() draws one part. */
window.PDLookEditor = (() => {
  'use strict';
  const {esc} = window.PDPage, L = window.PDLook;
  const PAGE = 390, PLACEABLE = 780, SIZE = {w: [124, 280], h: [52, 160]}, STEP = 4;   // as in app/companion_look.py
  const s = {root: null, ctx: null, look: null, usual: null, about: null, part: 'box', seen: 'gate', drag: null, saving: false};
  const drafts = new Map();   // slug -> unsaved look, so another tab or uploader does not lose it
  const el = id => document.getElementById(id);

  function open(root, ctx, about) {
    Object.assign(s, {root, ctx, about, usual: about.usual_look, look: drafts.get(ctx.slug) || structuredClone(about.look), drag: null});
  }
  const changed = () => { drafts.set(s.ctx.slug, s.look); const note = el('lkState'); if (note) note.textContent = '有未保存的修改。'; };

  // ---- the forms ----
  const field = (name, label, value, {help = '', rows = 0, longest = 80} = {}) => `<label>${label}${help ? `<small>${help}</small>` : ''}${rows
    ? `<textarea name="${name}" rows="${rows}" maxlength="${longest}">${esc(value)}</textarea>` : `<input name="${name}" type="text" maxlength="${longest}" value="${esc(value)}">`}</label>`;
  const number = (name, label, value, [least, most]) => `<label>${label}<small>${least}–${most}</small><input name="${name}" type="number" min="${least}" max="${most}" value="${value}"></label>`;
  const range = (name, label, value, most, unit = '%') => `<label class="lk-range"><span>${label}</span><input name="${name}" type="range" min="0" max="${most}" value="${value}"><output>${value}${unit}</output></label>`;
  const tick = (name, label, value, help) => `<label class="lk-tick"><span>${label}<small>${help}</small></span><input name="${name}" type="checkbox" ${value ? 'checked' : ''}></label>`;
  const radio = (name, value, now, label, help = '') => `<label class="lk-radio"><input name="${name}" type="radio" value="${value}" ${now === value ? 'checked' : ''}><span>${label}${help ? `<small>${help}</small>` : ''}</span></label>`;
  /** Where a picture comes from: the same choice for the chat and for the small box. */
  const source = (part, look) => `<fieldset><legend>${part === 'box' ? '方框背景' : '图片来源'}</legend>
    ${radio(part + '.source', 'cover', look.source, '跟随主页封面', '封面换了，这里也跟着换。没有封面时用头像虚化')}
    ${radio(part + '.source', 'upload', look.source, '上传图片', 'JPG、PNG、WebP 或 GIF，最大 5 MB')}
    ${look.source === 'upload' ? `<label class="btn btn-ghost lk-file">${look.media ? '更换图片' : '选择图片'}<input type="file" data-look-file="${part}" accept="image/png,image/jpeg,image/webp,image/gif"></label>` : ''}
    ${radio(part + '.source', 'gradient', look.source, '纯色渐变', '不用图片')}
    ${look.source === 'gradient' ? `<div class="lk-colours">${Object.entries(s.about.gradients).map(([name, g]) => `<label><input name="${part}.gradient" type="radio" value="${name}" ${look.gradient === name ? 'checked' : ''}><i data-gradient="${name}"></i>${g.label}</label>`).join('')}</div>` : ''}</fieldset>`;
  const TITLES = {box: ['主页小方框', '在手机上直接拖动，拖右下角的圆点改大小。目前只在手机预览里出现，粉丝看不到。'],
    background: ['聊天背景', '右边就是粉丝在手机上会看到的样子。'], texts: ['聊天文字', '开场白在「人设」里改。写 {免费条数} 会自动换成这位UP主的数字。']};
  const FORMS = {
    box: ({box}) => `${tick('box.on', '显示小方框', box.on, '默认关闭')}
      <div class="lk-numbers">${number('box.x', '左边', box.x, [0, PAGE])}${number('box.y', '上边', box.y, [0, PLACEABLE])}${number('box.w', '宽', box.w, SIZE.w)}${number('box.h', '高', box.h, SIZE.h)}</div>
      <p class="lk-warn" id="lkWarn" role="status" hidden></p>
      ${field('box.title', '标题', box.title, {longest: 30})}${field('box.text', '说明', box.text, {help: '方框太窄时不显示'})}${field('box.paid_text', '已付款的人看到的说明', box.paid_text)}
      ${tick('box.is_new', '显示「新」标', box.is_new, '')}${tick('box.follow', '跟着屏幕走', box.follow, '关闭时固定在页面上，往下滑就离开。打开时一直浮在屏幕上，可能挡住内容')}${source('box', box)}`,
    background: ({background: back}) => `${source('background', back)}
      ${back.source === 'gradient' ? '' : range('background.x', '焦点左右', back.x, 100) + range('background.y', '焦点上下', back.y, 100) + range('background.blur', '模糊', back.blur, 20, ' px')}
      ${range('background.dim', '遮罩', back.dim, 70)}<p class="lk-warn" id="lkWarn" role="status" hidden></p>
      <fieldset class="lk-inline"><legend>她的气泡</legend>${radio('background.bubbles', 'light', back.bubbles, '浅色')}${radio('background.bubbles', 'dark', back.bubbles, '深色')}</fieldset>`,
    texts: ({texts}) => `<h3>开始之前</h3>${field('texts.title', '标题', texts.title, {longest: 20})}
      ${texts.lines.map((line, i) => field('texts.lines.' + i, `第${'一二三四五'[i]}条`, line, {rows: 2, longest: 200, help: {0: '必须写明对方是 AI', 2: '必须提醒遵守法律'}[i]})).join('')}
      ${field('texts.button', '按钮', texts.button, {longest: 16})}<h3>聊天窗口</h3>
      ${field('texts.placeholder', '输入框里的提示', texts.placeholder, {longest: 20})}${field('texts.ended', '免费体验用完时', texts.ended, {rows: 2})}
      <h3>菜单</h3>${field('texts.about', '关于 AI 分身', texts.about, {rows: 4, longest: 500, help: '必须写明她是 AI。{名字} 会换成她的名字'})}
      <p class="stats-note">不能改的：「AI 分身 · 非本人」、求助页和「付款后不退款」。每位UP主都一样。</p>`,
  };

  // ---- the phone beside the form ----
  const media = id => s.ctx.media(id);
  const sample = (text, me) => `<p class="ac-msg ${me ? 'is-me' : ''}">${text}</p>`;
  const head = () => `<header class="ap-head"><div><button type="button" tabindex="-1" aria-hidden="true">${L.icon('close', 22)}</button>${L.face(s.about.name, s.about.avatar, media)}
    <p><strong>${esc(s.about.name)}</strong><small>AI 分身 · 非本人</small></p></div><p class="ap-left">免费体验还剩 12 条回复</p></header>`;
  const phoneChat = (end = '') => `<div class="ap-chat lk-chat ${s.look.background.bubbles === 'dark' ? 'is-dark' : ''}"><div class="ac-back" id="lkBack"></div>${head()}
    <div class="ac-log ap-log">${sample('刚下班，累', true)}${sample('那先瘫五分钟，什么都别干')}${sample('哈哈好。我家猫把我的位置占了', true)}${sample('那没办法，它先来的。猫叫什么？')}</div>
    ${end}<div class="ap-send"><div><textarea rows="1" tabindex="-1" aria-label="示例输入框" readonly placeholder="${esc(s.look.texts.placeholder)}"></textarea></div></div></div>`;
  const PHONES = {
    box: () => `<div id="lkPage">${s.ctx.visitor()}</div><div class="ac-box lk-edit" id="lkBox"><div id="lkInside"></div>
      <button type="button" class="lk-move" data-grab="move" aria-label="拖动小方框，也可以用方向键"></button><button type="button" class="lk-size" data-grab="size" aria-label="拖动改变大小，也可以用方向键"></button></div>`,
    background: () => phoneChat(),
    texts: () => s.seen === 'about' ? phoneChat() + `<div class="lk-over"><div class="ap-sheet"><h2>关于 AI 分身</h2><p class="ap-paper">${esc(s.look.texts.about.replaceAll('{名字}', s.about.name))}</p></div></div>` : s.seen === 'chat' ? phoneChat(`<section class="ap-packs"><p>${esc(s.look.texts.ended)}</p><div><button type="button" tabindex="-1"><b>100 条</b>¥10</button></div></section>`)
      : `<div id="lkPage">${s.ctx.visitor()}</div><div class="lk-over"><div class="ap-sheet"><h2>${esc(s.look.texts.title)}</h2><ul class="ap-lines">${s.look.texts.lines.map(line => `<li>${words(line)}</li>`).join('')}</ul>
        <button class="ac-main" type="button" tabindex="-1">${esc(s.look.texts.button)}</button><button class="ac-quiet" type="button" tabindex="-1">先不聊了</button></div></div>`,
  };
  const words = text => L.words(text, s.about.tuning.free_rounds);
  function drawBox() {
    const {box} = s.look, frame = el('lkBox');
    el('lkInside').innerHTML = L.box(box, {...s.about, free: s.about.tuning.free_rounds, media});
    L.place(frame, {...box, follow: false}, s.about.gradients);
    frame.hidden = !box.on;
    warn(box.on ? covered(frame) : '');
  }
  /** The button or link the box lies on, if any, by what is really drawn. */
  function covered(frame) {
    const a = frame.getBoundingClientRect();
    const under = [...el('lkPage').querySelectorAll('button, a')].find(part => {
      const r = part.getBoundingClientRect();
      return r.width && a.left < r.right && a.right > r.left && a.top < r.bottom && a.bottom > r.top;
    });
    return under ? `小方框挡住了「${under.textContent.trim().slice(0, 12) || '一个按钮'}」。换个位置，或者改小一点。` : '';
  }
  function warn(text) { const note = el('lkWarn'); if (note) Object.assign(note, {textContent: text, hidden: !text}); }
  function phone() {
    el('lkScreen').innerHTML = PHONES[s.part]();
    if (s.part === 'box') drawBox();
    else if (el('lkBack')) L.paint(el('lkBack'), s.look.background, {...s.about, media});
    if (s.part === 'background') warn(s.look.background.dim < 10 && s.look.background.source !== 'gradient' ? '遮罩很低，图片会和文字抢注意力。建议 15% 以上。仍然可以保存。' : '');
  }
  function show(part) {
    s.part = part;
    s.root.innerHTML = `<div class="lk"><form id="cpLook" class="cp-settings"><h2 class="stats-title">${TITLES[part][0]} <small>只对这位UP主</small></h2><p class="stats-note">${TITLES[part][1]}</p>
      ${FORMS[part](s.look)}<p class="lk-save"><button class="btn btn-primary" type="submit">保存</button><button class="btn btn-ghost" type="button" data-look="reset">恢复默认</button><span class="stats-note" id="lkState">${drafts.has(s.ctx.slug) ? '有未保存的修改。' : ''}</span></p></form>
      <div class="lk-side">${part === 'texts' ? '<p class="lk-seen"><button type="button" class="tool-link" data-look="gate">看「开始之前」</button><button type="button" class="tool-link" data-look="chat">看聊天窗口</button><button type="button" class="tool-link" data-look="about">看「关于」</button></p>' : ''}<div class="lk-phone"><div class="lk-screen" id="lkScreen"></div></div></div></div>`;
    for (const chip of s.root.querySelectorAll('[data-gradient]')) { const g = s.about.gradients[chip.dataset.gradient]; chip.style.background = `linear-gradient(160deg, ${g.from}, ${g.to})`; }
    phone();
  }

  // ---- doing ----
  /** Put one form field into the look. "texts.lines.0" names a place in it. */
  function take({name, type, value, checked}) {
    const steps = name.split('.'), last = steps.pop(), at = steps.reduce((part, step) => part[step], s.look);
    at[last] = type === 'checkbox' ? checked : type === 'number' || type === 'range' ? Math.round(Number(value)) : value;
  }
  const within = (value, least, most) => Math.round(Math.min(most, Math.max(least, value)));
  function fit(box) {
    const w = within(box.w, ...SIZE.w), h = within(box.h, ...SIZE.h);
    return {w, h, x: within(box.x, 0, PAGE - w), y: within(box.y, 0, PLACEABLE - h)};
  }
  /** Move or resize by this many page pixels from where it was. A resize keeps the top left corner. */
  function shift(from, grab, dx, dy) {
    Object.assign(s.look.box, grab === 'move' ? fit({...from, x: from.x + dx, y: from.y + dy})
      : fit({...from, w: Math.min(from.w + dx, PAGE - from.x), h: Math.min(from.h + dy, PLACEABLE - from.y)}));
    for (const name of ['x', 'y', 'w', 'h']) { const input = s.root.querySelector(`[name="box.${name}"]`); if (input) input.value = s.look.box[name]; }
    changed();
    drawBox();
  }
  async function save() {
    if (s.saving) return;
    const {ctx} = s;
    s.saving = true;
    if (s.part === 'box') Object.assign(s.look.box, fit(s.look.box));   // typed numbers may be off the page
    try {
      const got = await ctx.api(`/api/companion/look?slug=${encodeURIComponent(ctx.slug)}`, {method: 'PUT', body: s.look});
      drafts.delete(ctx.slug);
      if (s.ctx === ctx) { s.look = structuredClone(got.look); s.about.look = got.look; show(s.part); }
      ctx.toast('已保存。');
      await ctx.saved?.();
    } catch (error) { ctx.toast(error.message, true); } finally { s.saving = false; }
  }
  document.addEventListener('input', event => {
    const {target} = event;
    if (!target.closest('#cpLook') || !target.name) return;
    take(target);
    changed();
    if (/\.source$/.test(target.name)) { show(s.part); return; }   // other fields appear
    const shown = target.closest('.lk-range')?.querySelector('output');
    if (shown) shown.textContent = target.value + (target.name.endsWith('blur') ? ' px' : '%');
    if (s.part === 'texts') s.seen = /placeholder|ended/.test(target.name) ? 'chat' : /about/.test(target.name) ? 'about' : 'gate';
    if (s.part === 'box') drawBox(); else phone();
  });
  document.addEventListener('submit', async event => { if (event.target.closest('#cpLook')) { event.preventDefault(); await save(); } });
  document.addEventListener('change', async event => {
    const input = event.target.closest('[data-look-file]'), [file] = input?.files || [];
    if (!file) return;
    const {ctx, look} = s;
    try {
      ctx.toast('正在上传…');
      Object.assign(look[input.dataset.lookFile], {media: await ctx.upload(file), source: 'upload'});
      if (s.ctx === ctx) { changed(); show(s.part); }
      ctx.toast('图片已上传，保存后生效。');
    } catch (error) { ctx.toast(error.message, true); }
  });
  document.addEventListener('click', event => {
    const what = event.target.closest('[data-look]')?.dataset.look;
    if (what === 'reset') { s.look[s.part] = structuredClone(s.usual[s.part]); changed(); show(s.part); }
    else if (what) { s.seen = what; phone(); }
  });
  document.addEventListener('pointerdown', event => {
    const handle = event.target.closest('[data-grab]');
    if (!handle) return;
    event.preventDefault();
    handle.focus();
    handle.setPointerCapture(event.pointerId);
    const scale = el('lkBox').getBoundingClientRect().width / s.look.box.w;   // the phone is drawn smaller than life
    s.drag = {grab: handle.dataset.grab, from: {...s.look.box}, x: event.clientX, y: event.clientY, scale};
  });
  document.addEventListener('pointermove', event => { const d = s.drag; if (d) shift(d.from, d.grab, (event.clientX - d.x) / d.scale, (event.clientY - d.y) / d.scale); });
  for (const type of ['pointerup', 'pointercancel']) document.addEventListener(type, () => { s.drag = null; });
  document.addEventListener('keydown', event => {
    const handle = event.target.closest?.('[data-grab]'), step = {ArrowLeft: [-STEP, 0], ArrowRight: [STEP, 0], ArrowUp: [0, -STEP], ArrowDown: [0, STEP]}[event.key];
    if (handle && step) { event.preventDefault(); shift(s.look.box, handle.dataset.grab, ...step); }
  });
  return {open, show};
})();
