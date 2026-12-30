/* Admin 「A/B 测试」 tab: test switch and split, the page-B editor (drag text boxes and
 * the button stack on a 9:16 frame, edit price buttons), and the A-vs-B dashboard.
 * editor.js owns login and the tab bar and hands this tab its container via PDAb.open.
 * The page is drawn by the same bpage.js the public site uses. Saved only on 保存. */
(() => {
  'use strict';
  const {esc, yuan} = window.PDPage;
  const B = window.PDBPage;
  const STATUS = [['running', '进行中'], ['paused', '暂停'], ['off', '关闭']];
  const s = {ctx: null, root: null, data: null, content: null, experiment: null, dirty: false, selected: null,
    days: 7, report: null};

  async function open(root, ctx) {
    s.root = root; s.ctx = ctx; s.selected = null; s.report = null;
    root.innerHTML = '<p class="stats-loading">正在加载…</p>';
    try { s.data = await ctx.api('/api/ab?slug=' + encodeURIComponent(ctx.slug)); }
    catch (error) { root.innerHTML = `<p class="stats-loading">${esc(error.message)}</p>`; return; }
    s.content = structuredClone(s.data.content);
    s.experiment = {...s.data.experiment};
    setDirty(false);
    draw();
    loadReport();
  }
  const isDirty = () => s.dirty;
  function setDirty(dirty) {
    s.dirty = dirty;
    const state = s.root?.querySelector('#abState');
    if (state) state.textContent = dirty ? '有未保存的修改' : '已保存';
    const save = s.root?.querySelector('#abSave');
    if (save) save.disabled = !dirty;
  }
  const mediaUrl = id => s.ctx.base + '/api/page-media/' + encodeURIComponent(id);
  const selectedText = () => s.content.texts.find(t => t.id === s.selected);

  // ---- drawing -------------------------------------------------------------
  function draw() {
    const e = s.experiment;
    s.root.innerHTML = `<div class="ab">
      <div class="ab-bar">
        <strong>A/B 测试</strong>
        ${STATUS.map(([value, label]) => `<label><input type="radio" name="abStatus" value="${value}" ${e.status === value ? 'checked' : ''}> ${label}</label>`).join('')}
        <label>B 页面比例 <input type="number" id="abShare" min="0" max="100" step="1" value="${esc(e.b_percent)}">%</label>
        <span class="save-state" id="abState"></span>
        <button class="btn btn-primary" id="abSave" type="button">保存</button>
      </div>
      <p class="ab-note">访客照常打开 <code>/c/${esc(s.data.collection.slug)}</code>。进行中时，新访客按比例分到 A（现在的页面）或 B（下面这个页面），之后一直看到同一个页面；改比例不会改变已分好的访客。暂停或关闭时所有人看到 A。已付款的人总是看到已解锁的内容。${s.data.mode === 'demo' ? ' 演示模式的数据和正式数据分开统计。' : ''}</p>
      <div class="ab-cols">
        <div class="ab-canvas" id="abCanvas"></div>
        <div class="ab-panel" id="abPanel"></div>
      </div>
      <section class="ab-stats" id="abStats"></section>
    </div>`;
    drawCanvas();
    drawPanel();
    drawReport();
    setDirty(s.dirty);
  }

  function drawCanvas() {
    const canvas = s.root.querySelector('#abCanvas');
    canvas.innerHTML = B.render(s.content, {editing: true});
    B.layout(canvas, s.content, mediaUrl);
    canvas.querySelectorAll('[data-box="text"]').forEach(el => el.classList.toggle('is-selected', el.dataset.id === s.selected));
  }

  function drawPanel() {
    const t = selectedText();
    const c = s.content;
    const collections = s.data.collections;
    s.root.querySelector('#abPanel').innerHTML = `
      <fieldset><legend>背景图片</legend>
        <button type="button" data-ab="bg-upload">选择图片</button>
        ${c.background ? '<button type="button" data-ab="bg-remove">移除背景</button>' : '<span class="ab-muted">（白色背景）</span>'}
      </fieldset>
      <fieldset><legend>文字框</legend>
        <button type="button" data-ab="add-text">+ 添加文字</button>
        ${t ? `<div class="ab-form">
          <label>文字（可用 &lt;b&gt;粗体&lt;/b&gt;、&lt;em&gt;斜体&lt;/em&gt;、&lt;br&gt;换行）<textarea rows="3" data-t="html">${esc(t.html)}</textarea></label>
          <label>字号 <input type="number" min="10" max="64" data-t="size" value="${t.size}"></label>
          <label>颜色 <input type="color" data-t="color" value="${esc(t.color)}"></label>
          <label>对齐 <select data-t="align">${[['left', '靠左'], ['center', '居中'], ['right', '靠右']].map(([v, l]) => `<option value="${v}" ${t.align === v ? 'selected' : ''}>${l}</option>`).join('')}</select></label>
          <label>宽度 <input type="number" min="10" max="100" data-t="w" value="${t.w}">%</label>
          <button type="button" data-ab="delete-text">删除这个文字框</button>
        </div>` : '<p class="ab-muted">点左边的文字选中它；按住拖动可以移动位置。</p>'}
      </fieldset>
      <fieldset><legend>价格按钮</legend>
        <table class="ab-offers"><thead><tr><th>按钮文字</th><th>金额（元）</th><th>付款后解锁</th><th>包含</th><th></th></tr></thead><tbody>
        ${c.offers.map((o, i) => `<tr>
          <td><input data-o="label" data-i="${i}" maxlength="40" value="${esc(o.label)}"></td>
          <td><input data-o="amount" data-i="${i}" inputmode="decimal" size="7" ${o.tier === 'plans' ? 'disabled placeholder="按套餐"' : ''} value="${o.amount_cents == null ? '' : esc(yuan(o.amount_cents))}"></td>
          <td><select data-o="unlock" data-i="${i}">${collections.map(col => `<option value="${esc(col.id)}" ${col.id === o.unlock ? 'selected' : ''}>${esc(col.title)}</option>`).join('')}</select></td>
          <td><select data-o="tier" data-i="${i}">${[['wechat', '内容 + 微信'], ['content', '只解锁内容'], ['plans', '打开订阅套餐']].map(([value, label]) => `<option value="${value}" ${(o.tier || 'wechat') === value ? 'selected' : ''}>${label}</option>`).join('')}</select></td>
          <td class="ab-row-tools"><button type="button" data-ab="offer-up" data-i="${i}" aria-label="上移">↑</button><button type="button" data-ab="offer-down" data-i="${i}" aria-label="下移">↓</button><button type="button" data-ab="offer-delete" data-i="${i}" aria-label="删除">✕</button></td>
        </tr>`).join('')}
        </tbody></table>
        <button type="button" data-ab="add-offer">+ 添加按钮</button>
        <label>按钮区宽度 <input type="number" min="10" max="100" data-buttons="w" value="${c.buttons.w}">%</label>
        <p class="ab-muted">按钮按上面的顺序从上往下排，在左边拖动整组按钮可以移动位置。买家付款后直接看到所选合集的已解锁内容。主页改为订阅后，至少要有一个「打开订阅套餐」按钮，B 页面才会显示；那时「内容 + 微信」只含微信，「只解锁内容」不显示。</p>
      </fieldset>
      <fieldset><legend>底部客服链接</legend>
        <input data-field="support_label" maxlength="40" value="${esc(c.support_label)}">
        <p class="ab-muted">点开后显示的客服内容和 A 页面「联系客服」相同。</p>
      </fieldset>`;
  }

  // ---- dashboard -----------------------------------------------------------
  const pct = v => v == null ? '—' : (v * 100).toFixed(1) + '%';
  const money = v => v == null ? '—' : '¥' + yuan(v);
  async function loadReport() {
    try { s.report = await s.ctx.api(`/api/ab/stats?slug=${encodeURIComponent(s.ctx.slug)}&days=${s.days}`); }
    catch (error) { s.report = {error: error.message}; }
    if (s.root?.querySelector('#abStats')) drawReport();
  }
  function verdict(r) {
    const v = r.verdict;
    if (!v.enough_data) return `数据还不够：每边至少需要 ${v.min_visitors} 位访客，才能判断差别是不是偶然。`;
    if (!v.leader) return `目前两边差别不明显（p = ${v.p_value}），可能只是偶然，继续观察。`;
    return `${v.leader === 'b' ? 'B' : 'A'} 页面转化率更高，差别大概率是真的（p = ${v.p_value}）。`;
  }
  function drawReport() {
    const box = s.root.querySelector('#abStats');
    const r = s.report;
    const days = `<div class="seg" role="group" aria-label="时间范围">${[7, 30, 90].map(n => `<button type="button" data-ab-days="${n}" class="${n === s.days ? 'is-on' : ''}">近 ${n} 天</button>`).join('')}</div>`;
    if (!r) { box.innerHTML = `<h2>A/B 数据</h2>${days}<p class="stats-loading">正在加载数据…</p>`; return; }
    if (r.error) { box.innerHTML = `<h2>A/B 数据</h2>${days}<p class="stats-loading">${esc(r.error)}</p>`; return; }
    const {a, b} = r.variants;
    const rows = [['分到的访客', 'visitors', String], ['点了付款按钮', 'tapped', String], ['下单', 'orders', String],
      ['付款成功的订单', 'paid', String], ['付款的访客', 'buyers', String], ['转化率（付款访客 ÷ 访客）', 'conversion', pct],
      ['收入', 'revenue_cents', money], ['每位访客带来的收入', 'revenue_per_visitor_cents', money]];
    box.innerHTML = `<h2>A/B 数据</h2>${days}
      <table class="stats-table"><thead><tr><th></th><th scope="col">A（现在的页面）</th><th scope="col">B（价格按钮）</th></tr></thead>
      <tbody>${rows.map(([label, key, f]) => `<tr><th scope="row">${label}</th><td>${f(a[key])}</td><td>${f(b[key])}</td></tr>`).join('')}</tbody></table>
      <p class="ab-verdict">${esc(verdict(r))}</p>
      <h3>B 页面各按钮</h3>
      ${r.offers.length ? `<table class="stats-table"><thead><tr><th scope="col">按钮</th><th scope="col">下单</th><th scope="col">付款</th><th scope="col">收入</th></tr></thead>
      <tbody>${r.offers.map(o => `<tr><th scope="row">${esc(o.label)}</th><td>${o.orders}</td><td>${o.paid}</td><td>${money(o.revenue_cents)}</td></tr>`).join('')}</tbody></table>` : '<p class="ab-muted">还没有订单。</p>'}
      <h3>每天</h3>
      <table class="stats-table"><thead><tr><th scope="col">日期</th><th scope="col">A 访客</th><th scope="col">A 付款</th><th scope="col">A 收入</th><th scope="col">B 访客</th><th scope="col">B 付款</th><th scope="col">B 收入</th></tr></thead>
      <tbody>${[...r.days].reverse().map(d => `<tr><th scope="row">${esc(d.day.slice(5))}</th><td>${d.a.visitors}</td><td>${d.a.paid}</td><td>${money(d.a.revenue_cents)}</td><td>${d.b.visitors}</td><td>${d.b.paid}</td><td>${money(d.b.revenue_cents)}</td></tr>`).join('')}</tbody></table>
      <p class="stats-note">日期按北京时间。访客按浏览器计算：换浏览器或清除缓存会算成新访客。B 页面有多个价格，所以除了转化率，也看「每位访客带来的收入」。只统计测试开始后、在测试中的访客下的订单。</p>`;
  }

  // ---- editing -------------------------------------------------------------
  function changed({panel = false} = {}) {
    setDirty(true);
    drawCanvas();
    if (panel) drawPanel();
  }
  const toCents = text => {
    const value = Number(String(text).trim());
    return Number.isFinite(value) && value > 0 ? Math.round(value * 100) : null;
  };

  function onInput(event) {
    const el = event.target;
    const t = selectedText();
    if (el.name === 'abStatus') { s.experiment.status = el.value; setDirty(true); return; }
    if (el.id === 'abShare') { s.experiment.b_percent = Math.round(Number(el.value)); setDirty(true); return; }
    if (el.dataset.t && t) {
      const key = el.dataset.t;
      t[key] = key === 'size' || key === 'w' ? Number(el.value) : el.value;
    } else if (el.dataset.o) {
      const offer = s.content.offers[Number(el.dataset.i)];
      if (el.dataset.o === 'amount') offer.amount_cents = toCents(el.value);
      else offer[el.dataset.o] = el.value;
      if (el.dataset.o === 'tier') drawPanel();   // a subscribe button has no price of its own
    } else if (el.dataset.buttons) s.content.buttons.w = Number(el.value);
    else if (el.dataset.field) s.content[el.dataset.field] = el.value;
    else return;
    changed();
  }

  function onClick(event) {
    const days = event.target.closest('[data-ab-days]');
    if (days) { s.days = Number(days.dataset.abDays); s.report = null; drawReport(); loadReport(); return; }
    if (event.target.closest('#abSave')) { save(); return; }
    const button = event.target.closest('[data-ab]');
    if (!button) return;
    const c = s.content;
    const i = Number(button.dataset.i);
    const action = button.dataset.ab;
    if (action === 'bg-upload') { chooseBackground(); return; }
    if (action === 'bg-remove') c.background = null;
    else if (action === 'add-text') {
      const id = 't-' + Math.random().toString(36).slice(2, 10);
      c.texts.push({id, html: '新文字', x: 10, y: 20, w: 80, size: 18, color: '#000000', align: 'center'});
      s.selected = id;
    } else if (action === 'delete-text') { c.texts = c.texts.filter(t => t.id !== s.selected); s.selected = null; }
    else if (action === 'add-offer') c.offers.push({id: '', label: '新按钮', amount_cents: null, unlock: s.data.collection.id, tier: 'wechat'});
    else if (action === 'offer-up' && i > 0) [c.offers[i - 1], c.offers[i]] = [c.offers[i], c.offers[i - 1]];
    else if (action === 'offer-down' && i < c.offers.length - 1) [c.offers[i + 1], c.offers[i]] = [c.offers[i], c.offers[i + 1]];
    else if (action === 'offer-delete') c.offers.splice(i, 1);
    else return;
    changed({panel: true});
  }

  // Drag a text box or the button stack; positions are % of the frame.
  function onPointerDown(event) {
    const el = event.target.closest('#abCanvas .b-drag');
    if (!el || event.button !== 0) return;
    event.preventDefault();
    const frame = el.closest('.b-frame').getBoundingClientRect();
    const box = el.dataset.box === 'text' ? s.content.texts.find(t => t.id === el.dataset.id) : s.content.buttons;
    const start = {x: event.clientX, y: event.clientY, bx: box.x, by: box.y};
    let moved = false;
    if (el.dataset.box === 'text' && s.selected !== el.dataset.id) { s.selected = el.dataset.id; drawPanel(); }
    s.root.querySelectorAll('#abCanvas [data-box="text"]').forEach(t => t.classList.toggle('is-selected', t.dataset.id === s.selected));
    el.setPointerCapture(event.pointerId);
    const clamp = v => Math.min(100, Math.max(0, Math.round(v * 10) / 10));
    const move = e => {
      box.x = clamp(start.bx + (e.clientX - start.x) / frame.width * 100);
      box.y = clamp(start.by + (e.clientY - start.y) / frame.height * 100);
      moved = moved || box.x !== start.bx || box.y !== start.by;
      B.place(el, box);
    };
    const up = () => {
      el.removeEventListener('pointermove', move);
      el.removeEventListener('pointerup', up);
      el.removeEventListener('pointercancel', up);
      if (moved) setDirty(true);
    };
    el.addEventListener('pointermove', move);
    el.addEventListener('pointerup', up);
    el.addEventListener('pointercancel', up);
  }

  function chooseBackground() {
    const input = document.createElement('input');
    input.type = 'file';
    input.accept = 'image/png,image/jpeg,image/webp,image/gif';
    input.addEventListener('change', async () => {
      const file = input.files[0];
      if (!file) return;
      if (file.size > 5 * 1024 * 1024) { s.ctx.toast('图片不能超过 5 MB。', true); return; }
      s.ctx.toast('正在上传…');
      try {
        const result = await s.ctx.api(`/api/uploads?slug=${encodeURIComponent(s.ctx.slug)}&kind=public`, {method: 'POST', raw: file, contentType: file.type});
        s.content.background = result.id;
        changed({panel: true});
        s.ctx.toast('已上传，保存后生效。');
      } catch (error) { s.ctx.toast(error.message, true); }
    });
    input.click();
  }

  async function save() {
    const button = s.root.querySelector('#abSave');
    button.disabled = true;
    button.textContent = '保存中…';
    try {
      const result = await s.ctx.api('/api/ab?slug=' + encodeURIComponent(s.ctx.slug), {method: 'PUT', body: {experiment: s.experiment, content: s.content}});
      s.content = result.content;
      s.experiment = result.experiment;
      s.data.content = structuredClone(result.content);
      if (s.selected && !s.content.texts.some(t => t.id === s.selected)) s.selected = null;
      setDirty(false);
      draw();
      s.ctx.toast('已保存，公开页已更新。');
      loadReport();
    } catch (error) {
      s.ctx.toast(error.status === 401 ? '登录已过期，请重新登录。' : error.message, true);
      button.disabled = false;
    } finally { button.textContent = '保存'; }
  }

  document.addEventListener('input', event => { if (s.root?.contains(event.target) && event.target.closest('.ab')) onInput(event); });
  document.addEventListener('change', event => { if (event.target.name === 'abStatus' && s.root?.contains(event.target)) onInput(event); });
  document.addEventListener('click', event => { if (s.root?.contains(event.target) && event.target.closest('.ab')) onClick(event); });
  document.addEventListener('pointerdown', event => { if (s.root?.contains(event.target)) onPointerDown(event); });

  window.PDAb = {open, isDirty};
})();
