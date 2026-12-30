/* Page B of the A/B test: a background, text boxes and a stack of price buttons on a
 * 9:16 frame, then a customer-service link. Deliberately plain: browser-default
 * buttons and links. Shared by the public page (app.js) and the admin editor (ab.js).
 *
 * The page's CSP forbids inline style attributes, so render() returns markup only and
 * layout() places each box through the CSSOM (element.style), which CSP allows. */
(() => {
  'use strict';
  const {esc, yuan} = window.PDPage;

  function render(page, {editing = false} = {}) {
    const texts = page.texts.map(t => `<div class="b-text${editing ? ' b-drag' : ''}" data-box="text" data-id="${esc(t.id)}">${t.html}</div>`).join('');
    const buttons = page.offers.map(o => o.tier === 'plans' ? `<button type="button" data-action="subscribe">${esc(o.label)}</button>` : `<button type="button" data-action="buy-offer" data-offer="${esc(o.id)}">${esc(o.label)} — ¥${esc(yuan(o.amount_cents))}</button>`).join('');
    return `<div class="bpage"><div class="b-frame">${texts}
      <div class="b-buttons${editing ? ' b-drag' : ''}" data-box="buttons">${buttons || (editing ? '<p>（还没有按钮）</p>' : '')}</div></div>
      <hr><p class="b-support"><a href="#" data-action="support">${esc(page.support_label)}</a></p></div>`;
  }

  function place(el, box) {
    el.style.left = box.x + '%';
    el.style.top = box.y + '%';
    el.style.width = box.w + '%';
  }

  function layout(root, page, mediaUrl) {
    const frame = root.querySelector('.b-frame');
    frame.style.backgroundImage = page.background ? `url("${mediaUrl(page.background)}")` : '';
    for (const t of page.texts) {
      const el = root.querySelector(`[data-box="text"][data-id="${CSS.escape(t.id)}"]`);
      place(el, t);
      el.style.fontSize = t.size + 'px';
      el.style.color = t.color;
      el.style.textAlign = t.align;
    }
    place(root.querySelector('[data-box="buttons"]'), page.buttons);
  }

  window.PDBPage = {render, layout, place};
})();
