/* What the new app shows, as HTML text from data: no requests and no state, so it runs under Node too (tests/test_social_scripts.py).
 * Every word comes from the admin portal (app/social_words.py) through w(). The site's security rules forbid inline styles:
 * sizes and colours travel as data-… and social.js puts them on. */
window.PDSocialView = (() => {
  'use strict';
  const {esc, sized, yuan} = window.PDPage;
  const DOTS = 12;                       // more pictures than this are counted instead
  let texts = {};
  const w = (name, blanks) => String(texts[name] ?? '').replace(/\{([^{}]+)\}/g, (all, key) => blanks?.[key] ?? all);
  const t = (name, blanks) => esc(w(name, blanks));
  const svg = (paths, cls = '') => `<svg class="s-ic ${cls}" viewBox="0 0 24 24" aria-hidden="true">${paths}</svg>`;
  const icon = {
    posts: '<path d="M4 11.5 12 5l8 6.5V19a1.5 1.5 0 0 1-1.5 1.5H15v-5H9v5H5.5A1.5 1.5 0 0 1 4 19z"/>',
    chat: '<path d="M20.5 11.5a8 8 0 0 1-8.5 7.5 9.5 9.5 0 0 1-3-.5L4.5 20l1.2-3.6a7.1 7.1 0 0 1-2.2-4.9A8 8 0 0 1 12 4a8 8 0 0 1 8.5 7.5z"/>',
    me: '<circle cx="12" cy="8.2" r="3.9"/><path d="M4.5 20a7.5 7.5 0 0 1 15 0"/>',
    back: '<path d="m14.5 5-7 7 7 7"/>', next: '<path d="m9.5 5 7 7-7 7"/>', down: '<path d="m5 9 7 7 7-7"/>', close: '<path d="m6 6 12 12M18 6 6 18"/>',
    lock: '<rect x="5" y="10.5" width="14" height="9.5" rx="2.5"/><path d="M8.5 10.5V7.5a3.5 3.5 0 0 1 7 0v3"/>',
    stack: '<rect x="4" y="8" width="12" height="12" rx="2.5"/><path d="M8.5 4.5H17A2.5 2.5 0 0 1 19.5 7v8.5"/>',
    play: '<path d="M9 6.5v11l9-5.5z"/>', pen: '<path d="M5 19l1-4L16.5 4.5l3 3L9 18z"/>',
    image: '<rect x="3.5" y="4.5" width="17" height="15" rx="3.5"/><circle cx="9" cy="10" r="1.6"/><path d="m5 18 5-4.5 3 2.5 3-3 4 3.5"/>',
    bag: '<path d="M5.5 8.5h13l1 11.5h-15z"/><path d="M9 11V7a3 3 0 0 1 6 0v4"/>', mail: '<rect x="3.5" y="5.5" width="17" height="13" rx="3"/><path d="m4.5 8 7.5 5.5L19.5 8"/>',
    send: '<path d="M12 19.5V5M5.5 11.5 12 5l6.5 6.5"/>',
    help: '<path d="M4.5 14v-2a7.5 7.5 0 0 1 15 0v2"/><rect x="3" y="13" width="4" height="6.5" rx="1.8"/><rect x="17" y="13" width="4" height="6.5" rx="1.8"/>',
  };
  const ic = (name, cls) => svg(icon[name], cls);

  // ---- small parts ----------------------------------------------------------------------
  const to = (path, cls, body, more = '') => `<a class="${cls}" href="${esc(path)}" data-go ${more}>${body}</a>`;
  const uploaderPath = slug => '/u/' + encodeURIComponent(slug);
  const postPath = post => `/p/${post.creator ? encodeURIComponent(post.creator.slug) : '-'}/${encodeURIComponent(post.id)}`;
  const first = name => [...String(name || '·').trim()][0] || '·';
  const LATER = ' loading="lazy"', soon = n => n < 2 ? '' : LATER;   // what is on the first screen must not wait
  const face = (who, cls, lazy = LATER) => who.avatar ? `<img class="s-face ${cls}" src="${esc(sized('/page-media/' + who.avatar, 'avatar'))}" alt=""${lazy} decoding="async">`
    : `<span class="s-face s-initial ${cls}" aria-hidden="true">${esc(first(who.name))}</span>`;
  const scene = (who, size, cls, lazy = LATER) => who.background ? `<img class="${cls}" src="${esc(sized(who.background, size))}" alt=""${lazy} decoding="async">` : `<span class="${cls} s-plain"></span>`;
  // Long or wide pictures are cut, so that one never fills the whole page; unknown sizes get the usual 4:5.
  const ratio = (p, low, high) => p?.width && p?.height ? Math.min(high, Math.max(low, p.width / p.height)) : 0.8;
  const round = value => String(Math.round(value * 1000) / 1000);
  const tile = p => `data-ratio="${round(ratio(p, 0.56, 1.8))}"${p?.tone ? ` data-tone="${esc(p.tone)}"` : ''}`;
  const day = seconds => new Date(seconds * 1000).toLocaleDateString('zh-CN', {timeZone: 'Asia/Shanghai', month: 'long', day: 'numeric'});
  const when = post => esc(post.at ? window.PDPage.beijing(post.at).slice(5) : post.time);

  /** All three closed; social.js opens one. They are drawn once, so that they can move from one state to the other. */
  const nav = () => [['posts', '/', t('tab_posts')], ['chat', '/chat', t('tab_chat')], ['me', '/me', t('tab_me')]]
    .map(([name, path, label]) => to(path, 's-tab', `${ic(name)}${name === 'chat' ? '<b class="s-unread" id="sUnread" aria-hidden="true" hidden></b>' : ''}<span>${label}</span>`, `data-tab="${name}" aria-label="${label}"${name === 'chat' ? ' id="sChatTab"' : ''}`)).join('');
  /** What the red number says; nothing when everything is read. */
  const unread = count => count > 99 ? '99+' : count > 0 ? String(count) : '';
  /** The same number on a face or a button of one conversation. */
  const mark = count => unread(count) ? `<b class="s-unread" aria-hidden="true">${unread(count)}</b>` : '';
  const brand = () => `<span class="s-logo" aria-hidden="true"></span><strong>${t('product')}</strong>`;

  // ---- 动态 -----------------------------------------------------------------------------
  /** Where the next post goes: the column that is shorter so far. Heights come from the sizes the server sent, before any picture loads. */
  function columns(count) {
    const heights = Array(count).fill(0);
    return {place(post) {
      const column = heights.indexOf(Math.min(...heights));
      heights[column] += 1 / ratio(post.pictures[0], 0.56, 1.8) + 0.3;
      return column;
    }};
  }
  function card(post, eager = false) {
    const [cover] = post.pictures, total = post.pictures.length + post.locked;
    const badge = cover.seconds !== undefined ? `<span class="s-badge">${ic('play')}</span>` : total > 1 ? `<span class="s-badge">${ic(post.locked ? 'lock' : 'stack')}${total}</span>` : '';
    return to(postPath(post), 's-card', `<span class="s-tile" ${tile(cover)}><img src="${esc(sized(cover.src, 'feed'))}" alt="" ${eager ? 'fetchpriority="high"' : 'loading="lazy"'} decoding="async">${badge}</span>
      ${post.text ? `<span class="s-caption">${esc(post.text)}</span>` : ''}${post.creator ? `<span class="s-by">${face(post.creator, 's-face-xs')}<span>${esc(post.creator.name)}</span></span>` : ''}`, post.text ? '' : `aria-label="${esc(post.creator?.name || w('tab_posts'))}"`);
  }

  // ---- looking at one post ----------------------------------------------------------------
  /** The button that leads to what is locked: the plans, her own page when she sells once, or nothing. */
  const unlock = (creator, label, cls) => creator?.sells === 'plans' ? `<button class="${cls}" type="button" data-do="plans" data-slug="${esc(creator.slug)}">${label}</button>`
    : creator?.sells === 'once' ? `<a class="${cls}" href="/c/${encodeURIComponent(creator.slug)}#buy">${label}</a>` : '';
  function viewer(post) {
    const {creator, pictures, locked} = post, total = pictures.length + locked;
    const slides = pictures.map((p, n) => `<div class="s-slide">${p.video ? `<video src="${esc(p.video)}" poster="${esc(sized(p.src, 'display'))}" controls playsinline preload="none"></video>`
      : `<img src="${esc(sized(p.src, 'display'))}" alt="${n + 1} / ${total}" ${n > 1 ? 'loading="lazy"' : ''} decoding="async" draggable="false">`}</div>`).join('')
      + `<div class="s-slide s-locked">${ic('lock')}<p>${t('locked')}</p>${unlock(creator, t('locked_button'), 's-btn s-orange')}</div>`.repeat(locked);
    const marks = total < 2 ? '' : total > DOTS ? `<p class="s-count" id="sCount">1 / ${total}</p>` : `<div class="s-dots" id="sDots" aria-hidden="true">${Array.from({length: total}, (_, n) => `<span class="s-dot${n ? '' : ' is-on'}"></span>`).join('')}</div>`;
    return `<button class="s-round s-back" type="button" data-do="close-post" aria-label="${t('back')}">${ic('back')}</button><div class="s-post">${marks}
      <div class="s-stage" data-ratio="${round(ratio(pictures[0], 0.62, 1.5))}"><div class="s-track" id="sTrack">${slides}</div><button class="s-close" type="button" data-do="close-post" aria-label="${t('close')}">${ic('close')}</button></div>
      <div class="s-below"><div class="s-info" id="sInfo">
        ${creator ? `<div class="s-who">${to(uploaderPath(creator.slug), 's-person', `${face(creator, 's-face-m')}<span><b>${esc(creator.name)}</b><small>${when(post)}</small></span>`)}${creator.has ? '' : unlock(creator, t('subscribe'), 's-btn s-orange s-small')}</div>` : ''}
        ${post.text ? `<p class="s-words" id="sWords">${esc(post.text)}</p><button class="s-more" id="sMore" type="button" data-do="more" aria-expanded="false" hidden>${t('more')}</button>` : ''}
        ${creator ? '' : `<p class="s-when">${when(post)}</p>`}</div></div></div>`;
  }
  const moreLabel = open => open ? w('less') : w('more');
  /** Which picture to rest on: past a quarter of the width, or a quick flick, it moves one on. */
  function settle(index, count, moved, width, ms) {
    const on = Math.abs(moved) > width / 4 || (ms < 300 && Math.abs(moved) > 24);
    return on ? Math.min(count - 1, Math.max(0, index + (moved < 0 ? 1 : -1))) : index;
  }

  // ---- 聊天 -----------------------------------------------------------------------------
  /** The person when they may chat with her, else her AI. */
  const bubble = her => her.talk ? to(her.talk, 's-round s-dark', ic('chat') + mark(her.unread), `aria-label="${t('her_chat')} ${esc(her.name)}${her.unread ? '，' + t('unread', {数量: her.unread}) : ''}"`)
    : her.chat ? `<a class="s-round s-dark" href="${esc(her.chat)}" aria-label="${t('her_chat')} ${esc(her.name)}">${ic('chat')}</a>` : '';
  const row = (her, n, chats) => `<li class="s-row">${to(uploaderPath(her.slug), 's-person', `${face(her, 's-face-m', soon(n))}<span><b>${esc(her.name)}</b>${chats && (her.last || her.signature) ? `<small>${esc(her.last || her.signature)}</small>` : ''}</span>`)}${chats ? bubble(her) : ''}</li>`;
  function uploaders({subscribed, more}, open = !subscribed.length) {
    const paying = subscribed.filter(her => her.has !== false).length;   // who only wrote something unread is on top too
    return `<header class="s-head"><h1>${t('chat_title')}</h1>${paying ? `<span>${t('subscribed_count', {人数: paying})}</span>` : ''}</header>
      ${subscribed.length ? `<ul class="s-rows">${subscribed.map((her, n) => row(her, n, true)).join('')}</ul>` : `<p class="s-empty">${t('no_subscribed')}</p>`}
      ${more.length ? `<h2 class="s-fold"><button type="button" data-do="fold" aria-expanded="${open}"><span class="s-faces">${more.slice(0, 3).map(her => face(her, 's-face-s', '')).join('')}</span><span>${t('more_uploaders')}</span>${ic('down')}</button></h2>
      <ul class="s-rows" id="sOthers"${open ? '' : ' hidden'}>${more.map(her => row(her, 9)).join('')}</ul>` : ''}`;
  }

  // ---- the chat with a person --------------------------------------------------------------
  const GAP = 300;                       // seconds without a word, after which the time is said again
  /** One side: an uploader with her picture, or a fan with the first letter of the nickname. */
  const side = who => who.slug ? face(who, 's-face-s') : `<span class="s-face s-initial s-face-s s-mine s-tint-${colour(who.username || who.nickname)}" aria-hidden="true">${esc(first(who.nickname))}</span>`;
  const person = who => who.slug ? to(uploaderPath(who.slug), 's-person', `${side(who)}<b>${esc(who.name)}</b>`)
    : `<span class="s-person">${side(who)}<span><b>${esc(who.nickname)}</b><small>${who.days_left ? t('fan_plan', {天数: who.days_left}) : t('fan_no_plan')}</small></span></span>`;
  const head = other => `<header class="s-talk-head"><button class="s-round" type="button" data-do="back" aria-label="${t('back')}">${ic('back')}</button>${person(other)}</header>`;
  /** In place of the field: why nobody writes here. */
  const shut = ({closed: young, muted, ended, off, renew, phone: words}) => young ? t('refused_minor') : off ? t('refused_off') : muted ? t('talk_muted', {原因: muted})
    : ended ? t('refused_ended') + (renew ? `<button class="s-btn s-orange s-small" type="button" data-do="talk-plans">${t('talk_renew')}</button>` : '')
    : words ? `${esc(words.phone_chat_write)}<button class="s-btn s-dark s-small" type="button" data-do="talk-phone">${esc(words.phone_button)}</button>` : '';
  function talk({other, longest, ...state}) {
    const why = shut(state);
    return `${head(other)}<p class="s-rules">${other.slug ? t('talk_rules') : t('desk_rules')}</p>
      <div class="s-said" id="sSaid" role="log"></div><button class="s-new" id="sNew" type="button" data-do="talk-down" hidden>${t('talk_new')}</button>
      ${why ? `<div class="s-shut" role="status">${why}</div>` : `<form class="s-write" data-form="talk"><textarea id="sWrite" name="text" rows="1" maxlength="${longest}" placeholder="${t('talk_write')}" aria-label="${t('talk_write')}"></textarea><button class="s-round s-dark" type="submit" aria-label="${t('talk_send')}">${ic('send')}</button></form>`}`;
  }
  /** Before the first message, and again when a word of it changed. */
  const notice = ({other, notice: n}) => `${head(other)}<div class="s-notice"><h1>${esc(n.title)}</h1><p>${esc(n.text)}</p><button class="s-quiet" type="button" data-do="talk-agreement">${esc(n.link)}</button>
      <button class="s-btn s-dark" type="button" data-do="talk-agree">${esc(n.enter)}</button><button class="s-btn s-plainly" type="button" data-do="talk-leave">${esc(n.leave)}</button></div>`;
  const offer = ({other}) => `${head(other)}<div class="s-notice s-offer">${face(other, 's-face-l', '')}<h1>${t('talk_offer_title')}</h1><p>${t('talk_offer_text')}</p><button class="s-btn s-orange" type="button" data-do="talk-plans">${t('talk_offer_button')}</button></div>`;
  /** ``words``: the texts of the phone number, which the account page uses too. */
  const phone = ({other, phone: words}) => `${head(other)}<div class="s-notice"><h1>${esc(words.phone_chat_title)}</h1><p>${esc(words.phone_chat_text)}</p>
      <form class="s-phone" data-form="phone">${window.PDPhone.fields(words, 'register', {label: 's-field', input: '', button: 's-btn s-plainly', said: 's-fine'})}<button class="s-btn s-dark" type="submit">${esc(words.phone_button)}</button></form>
      <p class="s-fine">${esc(words.phone_chat_fine)}</p><button class="s-btn s-plainly" type="button" data-do="talk-later">${esc(words.phone_chat_later)}</button></div>`;
  const closed = ({other}) => `${head(other)}<div class="s-notice"><p>${t('talk_minor')}</p></div>`;
  /** ``unsent``: what is on its way, or did not arrive, after everything that is saved. */
  function said({me: self, other, messages, more, unsent: rest}) {
    const faces = [side(other), side(self)];
    const dots = m => `<button class="s-dots-3" type="button" data-do="report" data-id="${esc(m.id)}" aria-label="${t('report')}">…</button>`;
    const say = (own, text, cls = '', below = '', beside = '') => `<div class="s-say${own ? ' is-mine' : ''}${cls}">${faces[Number(own)]}<div><p>${esc(text)}</p>${below}</div>${beside}</div>`;
    const time = (m, n) => !n || m.at - messages[n - 1].at > GAP ? `<p class="s-at">${esc(window.PDPage.beijing(m.at).slice(5))}</p>` : '';
    return (more ? `<button class="s-quiet" type="button" data-do="talk-older">${t('talk_older')}</button>` : '')
      + (messages.length || rest.length ? '' : `<p class="s-empty">${t('talk_empty')}</p>`)
      + messages.map((m, n) => time(m, n) + say(m.mine, m.text, '', '', m.mine ? '' : dots(m))).join('')
      + rest.map(one => one.state === 'waiting' ? say(true, one.text, ' is-waiting', `<small role="status">${t('talk_sending')}</small>`)
        : say(true, one.text, ' is-lost', `${one.why ? `<small role="alert">${esc(one.why)}</small>` : ''}${one.state === 'failed' ? `<button type="button" data-do="talk-again" data-id="${esc(one.client_id)}">${t('talk_failed')}</button>` : ''}`)).join('');
  }

  // ---- the inbox of an uploader account -------------------------------------------------------
  function waited(seconds) {
    const of = size => ({数量: Math.max(1, Math.floor(seconds / size))});
    return seconds < 3600 ? t('waited_minutes', of(60)) : seconds < 86400 ? t('waited_hours', of(3600)) : t('waited_days', of(86400));
  }
  const mail = (c, now) => `<li class="s-row${c.waiting_since ? ' is-waiting' : ''}">${to('/inbox/' + encodeURIComponent(c.id), 's-person', `<span class="s-marked">${side(c.fan)}${mark(c.unread)}</span><span><b>${esc(c.fan.nickname)}</b><small>${esc(c.last)}</small><small>${esc(c.her.name)}</small></span><em${c.urgent ? ' class="s-urgent"' : ''}>${c.urgent ? t('inbox_urgent') : c.waiting_since ? waited(now - c.waiting_since) : t('answered')}</em>`)}</li>`;
  function inbox({conversations, waiting: count, more}, now) {
    return `<header class="s-head s-inbox-head"><button class="s-round" type="button" data-do="back" aria-label="${t('back')}">${ic('back')}</button><h1>${t('inbox_title')}</h1>${count ? `<span>${t('inbox_waiting', {数量: count})}</span>` : ''}</header>
      ${conversations.length ? `<ul class="s-rows s-mails">${conversations.map(c => mail(c, now)).join('')}</ul>` : `<p class="s-empty">${t('inbox_empty')}</p>`}${more ? `<button class="s-failed" type="button" data-do="inbox-more">${t('inbox_more')}</button>` : ''}`;
  }

  // ---- an uploader's page ------------------------------------------------------------------
  function uploader(her) {
    const page = '/c/' + encodeURIComponent(her.slug);
    const corner = her.mine ? `<button class="s-pill" type="button" data-do="background">${ic('image')}${t('background')}</button>`
      : her.wechat ? `<a class="s-pill" href="${esc(page)}#wechat">${ic('chat', 's-green')}${her.wechat === 'open' ? t('wechat_open') : t('wechat')}</a>` : '';
    const has = her.plan ? t('her_plan_left', {套餐: her.plan.name, 天数: her.plan.days_left}) : her.bought ? t('her_plan_bought') : t('her_plan_none');
    const buttons = [her.talk ? to(her.talk, 's-btn s-dark', ic('chat') + t('her_chat')) : '', her.chat ? `<a class="s-btn ${her.talk ? 's-plainly' : 's-dark'}" href="${esc(her.chat)}">${her.talk ? t('her_ai_chat') : ic('chat') + t('her_chat')}</a>` : '', her.plan || her.bought ? '' : unlock(her, t('her_subscribe'), 's-btn s-orange')].join('');
    return `<div class="s-top" id="sScene">${scene(her, 'display', 's-top-scene', '')}<button class="s-round" type="button" data-do="back" aria-label="${t('back')}">${ic('back')}</button><div class="s-corner" id="sCorner">${corner}</div></div>
      <div class="s-about">${face(her, 's-face-l', '')}<h1>${esc(her.name)}</h1>${her.signature ? `<p>${esc(her.signature)}</p>` : ''}${her.tags.length ? `<ul class="s-tags">${her.tags.map(tag => `<li>${esc(tag)}</li>`).join('')}</ul>` : ''}
        ${her.waiting ? `<p class="s-note" role="status">${t('background_waiting')}</p>` : ''}
        <a class="s-posts" href="${esc(page)}"><span>${t('her_posts')}${ic('next')}</span><span class="s-four">${her.pictures.map(p => `<img src="${esc(sized(p.src, 'feed'))}" alt="" decoding="async">`).join('')}${`<span class="s-four-locked">${ic('lock')}</span>`.repeat(her.locked)}</span></a>
        ${her.mine || !(her.sells === 'plans' || her.plan || her.bought) ? '' : `<${her.sells === 'plans' ? `button type="button" data-do="plans" data-slug="${esc(her.slug)}"` : 'div'} class="s-fact"><small>${t('her_plan')}</small><b>${has}</b></${her.sells === 'plans' ? 'button' : 'div'}>`}</div>
      ${buttons ? `<div class="s-actions">${buttons}</div>` : ''}`;
  }
  const trying = () => `<button class="s-pill" type="button" data-do="background-cancel">${t('background_cancel')}</button><button class="s-pill s-dark" type="button" data-do="background-save">${t('background_save')}</button>`;

  // ---- 我的 -----------------------------------------------------------------------------
  const plan = (s, n) => `<article class="s-pass">${s.creator ? scene(s.creator, 'thumb', 's-scene', soon(n)) : '<span class="s-scene s-plain"></span>'}<span class="s-pass-who">${s.creator ? face(s.creator, 's-face-xs', soon(n)) : ''}${s.creator ? esc(s.creator.name) : t('plans_all')}</span>
    <div class="s-pass-bar"><div><b>${t('days_left', {天数: s.days_left})}</b><small>${t('until', {套餐: s.name, 日期: day(s.expires_at)})}</small></div><button class="s-btn ${s.days_left < 7 ? 's-orange' : 's-dark'} s-small" type="button" data-do="plans" data-slug="${esc(s.creator?.slug || '')}">${t('renew')}</button></div></article>`;
  const tool = (name, label, more = '') => `${ic(name)}<span><b>${label}</b>${more ? `<small>${more}</small>` : ''}</span>`;
  const colour = name => [...String(name)].reduce((sum, letter) => (sum * 31 + letter.codePointAt(0)) % 8, 0);
  function me({user, subscriptions, pages, inbox: count}) {
    return `<header class="s-me s-tint-${colour(user.username)}"><span class="s-initial s-me-face" aria-hidden="true">${esc(first(user.nickname))}</span><div><h1><span>${esc(user.nickname)}</span><button type="button" data-do="nickname" aria-label="${t('nickname_title')}">${ic('pen')}</button></h1><p>${t('username', {用户名: user.username})}</p></div></header>
      <div class="s-sheet"><h2>${t('my_plans')}</h2>${subscriptions.length ? `<div class="s-passes">${subscriptions.map(plan).join('')}</div>` : `<p class="s-empty">${t('no_plans')}</p>`}
        <div class="s-tools">${Number.isInteger(count) ? to('/inbox', 's-tool', tool('chat', t('inbox_title'), t('inbox_waiting', {数量: count}))) : ''}${pages.map(page => to(uploaderPath(page.slug), 's-tool', tool('image', esc(page.name)))).join('')}<a class="s-tool" href="/account?next=/me">${tool('bag', t('bought'))}</a><a class="s-tool" href="/account?next=/me">${tool('mail', t('email'), user.email ? esc(user.email) : t('email_none'))}</a>
          <a class="s-tool" href="/account?next=/me">${tool('lock', t('password'))}</a><button class="s-tool" type="button" data-do="support">${tool('help', t('support'))}</button></div>
        <button class="s-quiet" type="button" data-do="logout">${t('logout')}</button></div>`;
  }
  function guest(pictures) {
    return `<div class="s-wall" aria-hidden="true">${[0, 1, 2].map(n => `<div>${pictures.filter((_, at) => at % 3 === n).map(p => `<span class="s-tile" ${tile(p)}><img src="${esc(sized(p.src, 'feed'))}" alt="" loading="lazy" decoding="async"></span>`).join('')}</div>`).join('')}</div>
      <div class="s-sheet s-guest"><h1>${t('guest_title')}</h1><p>${t('guest_text')}</p><a class="s-btn s-dark" href="/account?next=/me">${t('guest_button')}</a><div class="s-tools"><button class="s-tool" type="button" data-do="support">${tool('help', t('support'))}</button></div></div>`;
  }

  // ---- windows from below ------------------------------------------------------------------
  const sheet = (title, text, body) => `<div class="s-window"><header><div><h2>${title}</h2>${text ? `<p>${text}</p>` : ''}</div><button class="s-round s-soft" type="button" data-do="close" aria-label="${t('close')}">${ic('close')}</button></header>${body}</div>`;
  const nickname = name => sheet(t('nickname_title'), t('nickname_text'), `<form data-form="nickname"><input name="nickname" value="${esc(name)}" maxlength="20" autocomplete="off" aria-label="${t('nickname_title')}" required><p class="s-wrong" role="alert" hidden></p><button class="s-btn s-dark" type="submit">${t('nickname_save')}</button></form>`);
  const terms = n => sheet(esc(n.link), '', `<p class="s-terms">${esc(n.agreement)}</p>`);
  const report = id => sheet(t('report_title'), t('report_text'), `<form data-form="report" data-id="${esc(id)}"><textarea name="reason" rows="3" maxlength="200" placeholder="${t('report_reason')}" aria-label="${t('report_reason')}"></textarea><p class="s-wrong" role="alert" hidden></p><button class="s-btn s-dark" type="submit">${t('report_send')}</button></form>`);
  /** The numbers are fixed: nobody may change them by mistake. */
  const help = () => sheet(t('help_title'), t('help_text'), `${[['12356', t('help_line')], ['120', t('help_ambulance')], ['110', t('help_police')]].map(([number, label]) => `<a class="s-btn s-call" href="tel:${number}"><b>${number}</b>${label}</a>`).join('')}<p class="s-empty">${t('help_fine')}</p>`);
  const support = () => sheet(t('support'), t('support_text'), '<img class="s-qr" src="/support-qr" alt="">');
  /** ``all``: plans for every uploader instead of this one. ``chosen``: the plan to pay for. */
  function plans(offer, her, all, chosen, guestHere) {
    const groups = {one: offer.plans.filter(p => p.creator_id), all: offer.plans.filter(p => !p.creator_id)}, shown = all ? groups.all : groups.one;
    const picked = shown.find(p => p.id === chosen) || shown[0];
    return sheet(t('plans_title'), t('plans_text'), `${groups.one.length && groups.all.length ? `<div class="s-seg"><button type="button" data-do="plans-one" aria-pressed="${!all}">${t('plans_one')}</button><button type="button" data-do="plans-all" aria-pressed="${all}">${t('plans_all')}</button></div>` : ''}
      <p class="s-for">${all ? t('plans_all_text') : her ? `${face(her, 's-face-s')}${esc(her.name)}` : ''}</p>
      ${shown.map(p => `<label class="s-plan"><input type="radio" name="plan" value="${esc(p.id)}"${p === picked ? ' checked' : ''}><span><b>${esc(p.name)}${p.badge ? `<em>${esc(p.badge)}</em>` : ''}</b><small>${p.includes.map(esc).join(' · ')}${p.note ? `<br>${esc(p.note)}` : ''}${p.needs ? `<br>${esc(p.needs)}` : ''}</small></span><span class="s-price"><b>¥${esc(yuan(p.price_cents))}</b>${p.original_cents ? `<s>¥${esc(yuan(p.original_cents))}</s>` : ''}<small>${t('plan_days', {天数: p.days})}</small></span></label>`).join('')}
      <p class="s-wrong" role="alert" hidden></p>${picked ? `<button class="s-btn s-orange" type="button" data-do="pay" data-id="${esc(picked.id)}">${guestHere ? t('plans_login') : t('pay', {价格: yuan(picked.price_cents)})}</button>` : ''}`);
  }
  const waiting = () => sheet(t('plans_title'), '', `<p class="s-empty" role="status">${t('pay_waiting')}</p>`);
  const paid = order => sheet(t('pay_done'), esc(order.name), `<button class="s-btn s-dark" type="button" data-do="reload">${t('close')}</button>`);
  const failed = () => `<button class="s-failed" type="button" data-do="again">${t('failed')}</button>`;
  const empty = () => `<p class="s-empty">${t('no_posts')}</p>`;

  return {words: given => { texts = given; }, w, nav, unread, brand, columns, card, viewer, moreLabel, settle, uploaders, talk, notice, offer, phone, closed, terms, report, help, said, inbox, uploader, trying, me, guest, nickname, support, plans, waiting, paid, failed, empty, DOTS};
})();
