/* How an uploader's AI chat looks: the chat background and the small box on her page. Shared by the phone page
 * (companion_preview.js) and the portal's editor (companion_look_editor.js), so the preview is the real thing.
 * The CSP forbids inline style attributes, so markup is returned plain and places and colours go through element.style. */
window.PDLook = (() => {
  'use strict';
  const {esc} = window.PDPage;
  const WIDE_ENOUGH = 150, PAGE = 390;   // pixels: the box's line of text needs this; the page width sizes are given for
  const PATHS = {
    close: 'M6 6l12 12M18 6L6 18', more: 'M5 12h.01M12 12h.01M19 12h.01', send: 'M12 19V5M6 11l6-6 6 6', right: 'M9 5l7 7-7 7', back: 'M15 5l-7 7 7 7', lock: 'M7 11V8a5 5 0 0 1 10 0v3M5 11h14v9H5z',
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

  // ---- choosing whom to talk to, and her introduction ----
  const yuan = cents => String(cents / 100);
  /** The price first, because the button is where it is agreed to. */
  const price = (unlock, word = '解锁') => unlock?.price_cents ? `¥${yuan(unlock.price_cents)} ${word}` : `免费${word}`;
  const portrait = (picture, y, media, name) => picture ? `<img src="${esc(media(picture))}" data-y="${Number(y)}" alt="">` : `<b aria-hidden="true">${esc([...name][0] || '')}</b>`;
  /** Pictures are cropped where the admin said. A style attribute is not allowed, so it is set after drawing. */
  function aim(root) { for (const img of root.querySelectorAll('[data-y]')) img.style.objectPosition = `50% ${img.dataset.y}%`; }
  const rest = left => left ? `还剩 ${left} 条` : '回复用完了';
  const card = (c, media, live = true) => `<button class="ac-person" type="button" ${live ? `data-do="meet" data-id="${esc(c.slug)}"` : 'tabindex="-1"'}>
    ${c.picture ? `<img class="ac-person-far" src="${esc(media(c.picture))}" alt="">` : ''}<span class="ac-person-face">${portrait(c.picture, c.y, media, c.name)}</span>
    <span class="ac-person-words"><strong>${esc(c.name)}</strong><small>${esc(c.line)}</small><span class="ac-tags">${c.tags.map(tag => `<i>${esc(tag)}</i>`).join('')}</span>
      <em class="${c.unlocked ? 'is-open' : ''}">${icon(c.unlocked ? 'chat' : 'lock', 14)}${c.unlocked ? '已解锁 · ' + rest(c.left) : c.subscribe ? esc(c.subscribe) : price(c.unlock)}</em></span></button>`;
  const chooser = ({title, text, label}, cards, media, live = true) => `<header class="ac-choose-head"><p>${esc(label || '都是 AI 分身，不是本人')}</p><button type="button" ${live ? 'data-do="quit"' : 'tabindex="-1"'} aria-label="关闭">${icon('close', 21)}</button></header>
    <div class="ac-choose-words"><h2>${esc(title)}</h2><p>${esc(text)}</p></div><div class="ac-people">${cards.map(c => card(c, media, live)).join('')}</div>`;
  /** Her introduction. `at`: where this fan stands with her: {unlocked, left, unlock, trial, talked}, and `subscribe`, the
   * words for it, when her chat comes with a subscription instead of a fee.
   * `mode`: true = for a fan; false = a picture of it; 'edit' = the portal's editor, where the texts are typed on the page. */
  function detail({name, avatar, intro}, at, media, mode = true) {
    const editing = mode === 'edit', act = what => mode === true ? `data-do="${what}"` : 'tabindex="-1"', shown = intro.media || avatar;
    const text = (tag, field, value, hint, extra = '') => editing ? `<${tag} ${extra.replace('class="', 'class="editable ') || 'class="editable"'} data-intro-field="${field}" data-placeholder="${hint}" aria-label="${hint}" role="textbox" contenteditable="plaintext-only" spellcheck="false">${esc(value)}</${tag}>` : `<${tag} ${extra}>${esc(value)}</${tag}>`;
    const {unlock} = at, fee = unlock?.price_cents == null ? '' : yuan(unlock.price_cents);
    // In the editor it is not a button: a space or Enter typed into it would press it.
    const main = editing ? `<div class="ac-main ac-priced">¥${text('span', 'price', fee, '填价格')} ${text('span', 'button', intro.button, '按钮文字')}</div>`
      : `<button class="ac-main" type="button" ${act('unlock')}>${esc(price(unlock, intro.button))}</button>`;
    const before = at.left ? `<button class="ac-quiet" type="button" ${act('talk')}>先免费聊 ${at.left} 条</button>` : at.talked ? `<button class="ac-quiet" type="button" ${act('talk')}>看之前的聊天</button>` : '';
    const foot = at.unlocked ? `<p>已解锁 · ${rest(at.left)}</p><button class="ac-main" type="button" ${act('talk')}>继续聊天</button>`
      : at.subscribe && !editing ? `<p>${esc(at.subscribe.chat_text)}</p><button class="ac-main" type="button" ${act('plans')}>${esc(at.subscribe.chat_button)}</button>${before}`
      : `<p>${editing || unlock?.price_cents ? '' : '解锁后就能聊天 · '}含 ${editing ? text('span', 'replies', unlock?.replies ?? '', '几条') : unlock?.replies ?? 0} 条回复</p>${main}
        ${before}`;
    const tool = (what, label, more = '') => `<button type="button" data-intro="${what}" ${more}>${label}</button>`;
    /** Under her summary: a sample chat, or what the admin put in its place. */
    function below() {
      const kinds = editing ? `<div class="ac-kinds" role="group" aria-label="这里展示什么">${[['chat', '聊天'], ['text', '文字'], ['picture', '图片'], ['none', '不展示']].map(([kind, label]) => tool('show', label, `data-show="${kind}" aria-pressed="${intro.show === kind}"`)).join('')}</div>` : '';
      if (intro.show === 'none') return kinds;
      const heading = kinds + text('h3', 'heading', intro.heading, '小标题');
      if (intro.show === 'text') return heading + text('p', 'note', intro.note, '写点什么', 'class="ac-detail-bio ac-detail-note"');
      if (intro.show === 'picture') return heading + (intro.picture ? `<img class="ac-detail-picture" src="${esc(media(intro.picture))}" alt="">` : '')
        + (editing ? `<label class="ac-pick">${intro.picture ? '换图' : '上传图片'}<input type="file" id="introExtra" accept="image/png,image/jpeg,image/webp,image/gif"></label>` : '');
      const lines = intro.chat.map(({me, text: said}, n) => {
        const bubble = text('p', 'chat.' + n, said, me ? '粉丝说' : '她说', `class="ac-msg ${me ? 'is-me' : ''}"`);
        return editing ? `<div class="ac-line-edit ${me ? 'is-me' : ''}">${bubble}<span>${tool('side', me ? '换成她说' : '换成粉丝说', `data-n="${n}"`)}${intro.chat.length > 1 ? tool('drop', '✕', `data-n="${n}" aria-label="删除这句"`) : ''}</span></div>` : bubble;
      }).join('');
      return `${heading}<div class="ac-detail-talk">${lines}</div>${editing && intro.chat.length < 6 ? `<div class="ac-kinds">${tool('say', '+ 粉丝说', 'data-me="1"')}${tool('say', '+ 她说', 'data-me=""')}</div>` : ''}`;
    }
    return `<div class="ac-detail"><div class="ac-detail-top">${portrait(shown, intro.y, media, name)}</div>
      <button class="ac-detail-back" type="button" ${act('back')} aria-label="返回">${icon('back', 21)}</button>
      <div class="ac-detail-body"><h2>${esc(name)}<i>AI</i></h2>${text('p', 'line', intro.line, '一句话介绍', 'class="ac-detail-line"')}
        <p class="ac-tags">${intro.tags.map((tag, n) => text('i', 'tags.' + n, tag, '标签')).join('')}${editing && intro.tags.length < 5 ? '<button type="button" class="ac-tag-add" data-intro="tag">+ 标签</button>' : ''}</p>
        ${text('p', 'bio', intro.bio, '简介', 'class="ac-detail-bio"')}${below()}</div>
      <footer>${foot}</footer></div>`;
  }

  // ---- where money is asked for: the same markup on the page and beside the portal's form ----
  /** The packs, offered when nothing is left. `extra` stands after the small print, e.g. customer service. */
  const offer = (head, packs, words, extra = '', more = '') => `<section class="ap-packs" aria-label="购买回复"><p>${esc(head)}</p><div>${packs.map((p, i) =>
      `<button type="button" data-pack="${i}"><b>${p.replies} 条</b>¥${yuan(p.price_cents)}</button>`).join('')}</div><footer><span>${esc(words.pack_fine)}${more}</span>${extra}</footer></section>`;
  /** What is bought and on which conditions, above the button that pays. */
  const conditions = ({kind, replies, price_cents}, name, words) => `<p>${kind === 'unlock' ? `含 ${replies} 条回复。` : ''}${esc(words.pay_scope.replaceAll('{名字}', name))}</p>
      <div class="ap-price"><b><small>¥</small>${yuan(price_cents)}</b><span>${esc(words.pay_once)}<br><strong>${esc(words.pay_help)}</strong></span></div>`;

  /** What the AI notice says, one point per line. A line about free messages is left out where there are none. */
  const points = ({lines}, free) => `<ul class="ap-lines">${lines.filter(line => free || !line.includes('{免费条数}')).map(line => `<li>${words(line, free)}</li>`).join('')}</ul>`;
  /** The one notice in front of the chat: 18+, with the AI notice and the agreements behind links above the
   * button that agrees to all of it. And what someone under 18 sees instead of it. */
  const mark = '<p class="ac-18" aria-hidden="true">18<i>+</i></p>';
  const question = t => `<div class="ac-card">${mark}<h2>${esc(t.title)}</h2><p>${esc(t.text)}</p>
    <div class="ac-read"><span>${esc(t.read_first)}</span><p>${[['notice', t.notice_link], ['agreement', '服务协议'], ['privacy', '隐私政策']].map(([what, name]) => `<button type="button" data-do="${what}">《${esc(name)}》</button>`).join('')}</p></div>
    <button class="ac-main" type="button" data-do="adult">${esc(t.enter)}</button><button class="ac-line" type="button" data-do="minor">${esc(t.leave)}</button></div>`;
  const farewell = t => `<div class="ac-card">${mark}<h2>${esc(t.farewell)}</h2><button class="ac-line" type="button" data-do="minor">返回主页</button></div>`;

  return {points, offer, conditions, aim, card, chooser, detail, price, question, farewell, icon, picture, paint, box, place, face, words, style};
})();
