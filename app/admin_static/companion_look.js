/* How an uploader's AI chat looks: the chat background and the small box on her page. Shared by the phone page
 * (companion_preview.js) and the portal's editor (companion_look_editor.js), so the preview is the real thing.
 * The CSP forbids inline style attributes, so markup is returned plain and places and colours go through element.style. */
window.PDLook = (() => {
  'use strict';
  const {esc} = window.PDPage;
  const WIDE_ENOUGH = 150, PAGE = 390;   // pixels: the box's line of text needs this; the page width sizes are given for
  const PATHS = {
    close: 'M6 6l12 12M18 6L6 18', more: 'M5 12h.01M12 12h.01M19 12h.01', send: 'M12 19V5M6 11l6-6 6 6', right: 'M9 5l7 7-7 7',
    chat: 'M20 12a7.5 7.5 0 0 1-11 6.6L4 20l1.4-4.5A7.5 7.5 0 1 1 20 12z', redo: 'M20 11a8 8 0 1 0-2.3 6M20 5v6h-6',
    up: 'M7 11v9H4v-9zm0 0l4-8c1.600 0 2.500 1 2.200 2.600L12.600 9H18a2 2 0 0 1 2 2.300l-1.200 7A2 2 0 0 1 16.800 20H7',
    down: 'M17 13V4h3v9zm0 0l-4 8c-1.600 0-2.500-1-2.200-2.600L11.400 15H6a2 2 0 0 1-2-2.300l1.200-7A2 2 0 0 1 7.200 4H17',
    trash: 'M5 7h14M10 7V4h4v3M7 7l1 13h8l1-13', copy: 'M9 9h11v11H9zM15 9V4H4v11h5', bell: 'M6 16V11a6 6 0 0 1 12 0v5l2 2H4zM10 21h4',
    info: 'M12 11v6M12 7.500h.01M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z', book: 'M5 4h11a3 3 0 0 1 3 3v13H8a3 3 0 0 1-3-3zM9 9h6M9 13h6',
  };
  const icon = (name, size = 20) => `<svg class="ac-icon" aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="${name === 'more' ? 3 : 1.9}" stroke-linecap="round" stroke-linejoin="round"><path d="${PATHS[name]}"/></svg>`;

  /** Which picture to show, and whether only as a blur. Without a cover her avatar stands in; null means colours only. */
  function picture({source, media}, {cover, avatar}) {
    if (source === 'upload') return {id: media, soft: false};
    if (source !== 'cover') return null;
    if (cover) return {id: cover, soft: false};
    return avatar ? {id: avatar, soft: true} : null;
  }
  const fill = (part, gradients) => { const {from, to} = gradients[part.gradient]; return `linear-gradient(160deg, ${from}, ${to})`; };
  /** Set styles on what a selector finds; missing parts are skipped. */
  function style(root, selector, values) { const part = root.querySelector(selector); if (part) Object.assign(part.style, values); }

  /** The chat background: the picture near its own size on top, melting into a blur of itself, under a dimming layer.
   * A cover is a small landscape picture: stretched over a whole phone screen it would only look soft. */
  function paint(root, back, {cover, avatar, gradients, media}) {
    const shown = picture(back, {cover, avatar}), url = shown && esc(media(shown.id));
    root.innerHTML = `${shown ? `<img class="ac-far" src="${url}" alt="">${shown.soft ? '' : `<img class="ac-near" src="${url}" alt="">`}` : ''}<i class="ac-dim"></i>`;
    root.style.background = fill(back, gradients);
    style(root, '.ac-far', {objectPosition: `${100 - back.x}% 50%`});
    style(root, '.ac-near', {objectPosition: `${back.x}% ${back.y}%`, filter: back.blur ? `blur(${back.blur}px)` : ''});
    const dim = back.dim / 100;
    style(root, '.ac-dim', {background: `linear-gradient(rgba(20,22,32,${dim}) 45%, rgba(20,22,32,${Math.min(dim + .2, .9)}) 75%)`});
  }

  const words = (text, free) => esc(text.replaceAll('{免费条数}', free));
  const face = (name, avatar, media) => `<span class="ac-face">${avatar ? `<img src="${esc(media(avatar))}" alt="">` : `<b>${esc([...name][0])}</b>`}<i>AI</i></span>`;
  /** The inside of the small box. */
  function box(look, {name, avatar, cover = null, free, media}) {
    const shown = picture(look, {cover, avatar});
    return `<span class="ac-box-back">${shown ? `<img class="${shown.soft ? 'is-soft' : ''}" src="${esc(media(shown.id))}" alt="">` : ''}</span>
      <span class="ac-box-words">${face(name, avatar, media)}<span><b>${words(look.title, free)}</b>${look.w >= WIDE_ENOUGH ? `<small>${words(look.text, free)}</small>` : ''}</span></span>
      ${look.is_new ? '<span class="ac-new">新</span>' : ''}`;
  }
  /** Put the box where the admin dragged it. Across, it scales with the page; down, it does not. */
  function place(element, look, gradients) {
    Object.assign(element.style, {left: `${look.x / PAGE * 100}%`, width: `${look.w / PAGE * 100}%`, height: look.h + 'px',
      top: look.follow ? `min(${look.y}px, calc(100vh - ${look.h + 14}px))` : look.y + 'px'});
    style(element, '.ac-box-back', {background: fill(look, gradients)});
    style(element, '.ac-box-words small', {webkitLineClamp: String(Math.max(1, Math.floor((look.h - 32) / 17)))});
  }

  /** The 18+ notice in front of the chat, and what someone under 18 sees instead of it. */
  const mark = '<p class="ac-18" aria-hidden="true">18<i>+</i></p>';
  const question = t => `<div class="ac-card">${mark}<h2>${esc(t.title)}</h2><p>${esc(t.text)}</p>
    <button class="ac-main" type="button" data-do="adult">${esc(t.enter)}</button><button class="ac-line" type="button" data-do="minor">${esc(t.leave)}</button></div>`;
  const farewell = t => `<div class="ac-card">${mark}<h2>${esc(t.farewell)}</h2><button class="ac-line" type="button" data-do="minor">返回主页</button></div>`;

  return {question, farewell, icon, picture, paint, box, place, face, words, style};
})();
