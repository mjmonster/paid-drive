/* The new app: 动态, 聊天, 我的, an uploader's page and looking at a post. What it looks like is in social_view.js, the chat with a person in social_talk.js.
 * One file for every address; a page already seen stays as it was, so going back costs nothing. */
(() => {
  'use strict';
  const V = window.PDSocialView, PLANS = window.PDSubscribe, VISITS = window.PDVisits, arrival = VISITS.arrival();
  if (new URLSearchParams(location.search).has('preview')) history.replaceState(history.state, '', location.pathname);   // at once: nobody else needs to see the key
  const $ = id => document.getElementById(id);
  const s = {csrf: '', next: null, loading: false, posts: new Map(), columns: null, place: null, page: '', her: null, me: null, post: null, index: 0, fold: undefined, offer: null, scroll: {}, picked: null, inside: history.state?.inside || 0};

  async function api(path, method = 'GET', body, type) {
    const answer = await fetch('/api' + path, {method, headers: {...(method === 'GET' ? {} : {'X-CSRF-Token': s.csrf}), ...(body === undefined ? {} : {'Content-Type': type || 'application/json'})},
      body: body === undefined ? undefined : type ? body : JSON.stringify(body)});
    const data = await answer.json().catch(() => ({}));
    if (!answer.ok) throw Object.assign(new Error(typeof data.detail === 'string' ? data.detail : V.w('failed')), {status: answer.status, help: data.help});
    return data;
  }
  function toast(text) {
    const box = $('toast');
    box.textContent = text; box.hidden = false;
    clearTimeout(toast.timer); toast.timer = setTimeout(() => { box.hidden = true; }, 3200);
  }
  /** Sizes and colours go on here, because the site allows no inline styles. */
  function paint(root) {
    for (const el of root.querySelectorAll('[data-ratio]')) el.style.aspectRatio = el.dataset.ratio;
    for (const el of root.querySelectorAll('[data-tone]')) el.style.backgroundColor = el.dataset.tone;
    return root;
  }
  const draw = (id, html) => { $(id).innerHTML = html; return paint($(id)); };
  const nap = ms => new Promise(done => setTimeout(done, ms));

  // ---- 动态 -----------------------------------------------------------------------------
  const fitting = () => Math.max(2, Math.min(6, Math.floor(Math.min(innerWidth, 1400) / 230)));
  const key = post => `${post.creator ? post.creator.slug : '-'}/${post.id}`;
  function lay(posts) {
    const columns = $('feed').children;
    for (const post of posts) {
      const holder = document.createElement('div');
      holder.innerHTML = V.card(post, s.posts.size < 4);
      s.posts.set(key(post), post);
      columns[s.place.place(post)].append(paint(holder).firstElementChild);
    }
  }
  function relay() {
    const posts = [...s.posts.values()];
    s.columns = fitting(); s.place = V.columns(s.columns); s.posts.clear();
    $('feed').innerHTML = '<div></div>'.repeat(s.columns);
    lay(posts);
  }
  async function more() {
    if (s.loading || (s.posts.size && !s.next)) return;
    s.loading = true;
    try {
      const {posts, next} = await api('/social/posts' + (s.next ? '?after=' + encodeURIComponent(s.next) : ''));
      s.next = next;
      lay(posts.filter(post => !s.posts.has(key(post))));
      $('feedEnd').innerHTML = s.posts.size ? '' : V.empty();
    } catch { $('feedEnd').innerHTML = V.failed(); } finally { s.loading = false; }
  }

  // ---- pages ----------------------------------------------------------------------------
  const INBOX = 30000;
  const poll = () => s.poll ||= window.PDPoll.start();
  /** While a window is open someone may be logged out, or the chat closed: opening it again then leads to the right place. */
  async function inWindow(path, method = 'GET', body) {
    try { return await api(path, method, body); } catch (error) {
      if (method === 'GET' && !s.opening && s.page === 'talk' && [401, 403, 404, 428].includes(error.status)) { poll().stop(); route(); }
      throw error;
    }
  }
  const talk = () => s.talk ||= window.PDTalk({api: inWindow, draw, find: $, view: V, poll: poll(), told: got => { if (got.help) show(V.help()); if ('unread' in got) counted(got); }});

  // ---- the red number: brought up to date every half minute while one of the main pages is open -------------
  const OFTEN = 30000;
  function counted(got) { Object.assign(s, {counted: Date.now(), asks: true}); unread(got.unread); }
  async function recount() {
    const got = await api('/direct/unread');
    counted(got);
    if (s.page !== 'chat' || !s.list) return undefined;
    if (s.list.more.some(her => got.by[her.slug]?.unread)) return PAGES.chat();     // someone wrote who is not on top yet
    for (const her of s.list.subscribed) Object.assign(her, got.by[her.slug]);
    draw('chat', V.uploaders(s.list, s.fold));
    return undefined;
  }
  function keepCounting() {
    if (!s.asks) return;
    poll().watch(recount, () => OFTEN);
    if (Date.now() - s.counted >= OFTEN) poll().now();       // going from page to page does not put it off
  }
  const APART = ['uploader', 'talk', 'inbox'];   // pages with a way back instead of the three buttons
  const enc = encodeURIComponent;
  const inbox = () => draw('inbox', V.inbox(s.inbox, s.inbox.now));
  const others = (list, than) => { const known = new Set(than.map(c => c.id)); return list.filter(c => !known.has(c.id)); };
  /** The first part again; what was added below it with a tap stays. */
  async function freshInbox() {
    const first = await api('/direct/inbox'), old = s.inbox.conversations;
    if (s.page !== 'inbox') return;
    const longer = old.length > first.conversations.length && first.more;
    s.inbox = {...first, more: longer ? s.inbox.more : first.more, conversations: longer ? [...first.conversations, ...others(old, first.conversations)] : first.conversations};
    inbox();
  }
  /** Where to go instead when this page is not for them. */
  function instead(name, status, [id, desk]) {
    if (status === 404 && name === 'uploader') return () => go('/', true);
    if (!['talk', 'inbox'].includes(name)) return null;
    if (status === 401) return logIn;
    return [403, 404].includes(status) ? () => go(name === 'inbox' ? '/me' : desk ? '/inbox' : '/u/' + enc(id), true) : null;
  }
  const PAGES = {posts: () => { if (!s.posts.size) return more(); }, talk: (id, desk) => s.young && !desk ? (toast(V.w('talk_farewell')), go('/u/' + enc(id), true)) : talk().open(desk ? `/direct/${enc(id)}/messages` : '/direct/to/' + enc(id)),
    async inbox() { s.inbox = await api('/direct/inbox'); if (s.page !== 'inbox') return; inbox(); poll().watch(freshInbox, () => INBOX); },
    async chat() {
      s.list = await api('/social/uploaders');
      draw('chat', V.uploaders(s.list, s.fold));
      if (s.asks) counted({unread: [...s.list.subscribed, ...s.list.more].reduce((sum, her) => sum + (her.unread || 0), 0)});
    },
    async me() {
      s.me = await api('/social/me');
      if (!s.me.user && !s.posts.size) await more();
      draw('me', s.me.user ? V.me(s.me) : V.guest([...s.posts.values()].map(post => post.pictures[0]).slice(0, 9)));
    },
    async uploader(slug) { if (s.her?.slug !== slug) $('uploader').innerHTML = ''; const her = await api('/social/uploaders/' + encodeURIComponent(slug)); if (s.page === 'uploader' && s.given[0] !== slug) return; s.her = her; s.picked = null; draw('uploader', V.uploader(s.her)); }};

  async function open(name, ...given) {
    if (s.page && s.page !== name) s.scroll[s.page] = scrollY;
    const again = s.page === name, visit = s.visit = (s.visit || 0) + 1, left = () => s.visit !== visit;   // left: another page was opened before this one's answer came
    Object.assign(s, {page: name, given, opening: true});
    s.talk?.leave();
    s.poll?.stop();                                    // the page before asks no more
    for (const id of Object.keys(PAGES)) $(id).hidden = id !== name;
    $('tabs').hidden = APART.includes(name);
    if (!APART.includes(name)) light(name);
    if (!again) scrollTo(0, name === 'posts' ? s.scroll.posts || 0 : 0);
    try { await PAGES[name](...given); if (left()) return false; s.opening = false; if (!APART.includes(name)) keepCounting(); if (name === 'talk' && !given[1]) s.asks = true; return true; } catch (error) {
      if (left()) return false;
      s.opening = false;
      const away = instead(name, error.status, given);
      if (away) return away();
      draw(name, V.failed());
    }
    return false;
  }
  /** The button of the page shown opens into a pill, the others close. Widths are measured, so any label fits. */
  function light(name) {
    for (const tab of $('tabs').children) {
      const on = tab.dataset.tab === name, label = tab.lastElementChild;
      tab.classList.toggle('is-on', on);
      label.style.width = on ? label.scrollWidth + 'px' : '0px';
      if (on) tab.setAttribute('aria-current', 'page'); else tab.removeAttribute('aria-current');
    }
  }

  /** The red number on the chat button. */
  function unread(count) {
    const shown = V.unread(count);
    $('sUnread').textContent = shown; $('sUnread').hidden = !shown;
    $('sChatTab').setAttribute('aria-label', V.w('tab_chat') + (shown ? '，' + V.w('unread', {数量: count}) : ''));
  }

  // ---- statistics (app/social_stats.py): sent and forgotten, never in the way of the page ------
  const report = (path, body) => { fetch('/api/social' + path, {method: 'POST', keepalive: true, headers: {'X-CSRF-Token': s.csrf, 'Content-Type': 'application/json'}, body: JSON.stringify(body)}).catch(() => {}); };
  const note = (step, where) => report('/seen', {step, ...where, ...arrival});
  let here = {step: '', slug: null}, tellStay = () => {};
  /** A page is on screen. Closing a post shows the feed that was there all along, which is no new visit. */
  function arrived(step, where = {}) {
    tellStay();                                        // the time so far belongs to the page before
    const again = step === 'posts' && here.step === 'post' && s.fed;
    here = {step, slug: where.slug || null};
    s.fed ||= step === 'posts';
    if (!again) note(step, where);
  }
  /** The inbox is work, not a visit: neither it nor the time spent there is told. */
  function atWork() { tellStay(); here = {step: '', slug: null, work: true}; }
  const from = slug => ({slug: slug || null, post: $('post').open && s.post ? s.post.id : null});   // which post led to the plans
  const plain = text => { try { return decodeURIComponent(text); } catch { return ''; } };
  async function route() {
    const [, kind, first, second] = location.pathname.split('/').map(plain);
    if (kind === 'p') { if (!s.page) await open('posts'); return look(first, second); }
    shut();
    if (kind === 'inbox') { if (await (first ? open('talk', first, true) : open('inbox'))) atWork(); return undefined; }
    const name = kind === 'u' ? 'uploader' : kind === 'chat' && first ? 'talk' : ['chat', 'me'].includes(kind) ? kind : 'posts';
    if (await open(name, first)) arrived(name === 'talk' && talk().offers() ? 'talk_offer' : name === 'talk' && talk().asksPhone() ? 'talk_phone' : name, APART.includes(name) ? {slug: first} : {});
    if (name === 'talk' && talk().asksPhone()) seenPhone();
    return undefined;
  }
  function go(path, instead = false) {
    if (path === location.pathname) { if (path === '/') scrollTo({top: 0, behavior: 'smooth'}); return undefined; }
    if (!instead) s.inside += 1;
    history[instead ? 'replaceState' : 'pushState']({inside: s.inside}, '', path);
    return route();
  }
  /** ``inside``: how many pages of the app lie behind this one. Kept with the page in the browser's history, so it is right
   *  after the phone's own back button and after loading anew, too.
   *  Back to where they came from, or to ``home`` for who came straight here by a link. */
  function back(home) { if (s.inside > 0) { s.inside -= 1; history.back(); } else go(home, true); }

  // ---- looking at a post ------------------------------------------------------------------
  async function look(slug, id) {
    try { s.post = s.posts.get(`${slug}/${id}`) || await api(`/social/posts/${encodeURIComponent(slug)}/${encodeURIComponent(id)}`); } catch (error) { toast(error.message); return go('/', true); }
    s.index = 0;
    draw('post', V.viewer(s.post));
    if (!$('post').open) $('post').showModal();
    rest();
    arrived('post', {slug: s.post.creator?.slug || '-', post: id});     // an old link may name no uploader, or her former address
    const words = $('sWords');
    if (words) $('sMore').hidden = words.scrollHeight <= words.clientHeight + 1;
    return undefined;
  }
  function shut() { const box = $('post'); if (box.open) box.close(); box.innerHTML = ''; }   // emptied, or a video would go on loading
  const count = () => s.post.pictures.length + s.post.locked;
  const width = () => $('sTrack').parentElement.clientWidth + 12;
  function rest(moved = 0) {
    $('sTrack').style.transform = `translateX(${moved - s.index * width()}px)`;
    $('sTrack').classList.toggle('is-held', moved !== 0);
    if ($('sDots')) [...$('sDots').children].forEach((dot, n) => dot.classList.toggle('is-on', n === s.index));
    if ($('sCount')) $('sCount').textContent = `${s.index + 1} / ${count()}`;
  }
  function turn(by) {
    const to = Math.min(count() - 1, Math.max(0, s.index + by));
    if (to !== s.index) $('sTrack').querySelectorAll('video').forEach(video => video.pause());
    s.index = to; rest();
  }
  const held = {x: null, y: 0, at: 0, moved: 0};
  $('post').addEventListener('pointerdown', event => {
    if (!event.target.closest('.s-stage') || event.target.closest('video')) return;
    Object.assign(held, {x: event.clientX, at: Date.now(), moved: 0});
  });
  $('post').addEventListener('pointermove', event => {
    if (held.x === null) return;
    const moved = event.clientX - held.x;
    if (!held.moved && Math.abs(moved) < 8) return;
    if (!held.moved) event.target.closest('.s-stage')?.setPointerCapture(event.pointerId);
    const end = (s.index === 0 && moved > 0) || (s.index === count() - 1 && moved < 0);
    held.moved = moved; rest(end ? moved / 3 : moved);
  });
  for (const type of ['pointerup', 'pointercancel']) $('post').addEventListener(type, () => {
    if (held.x === null) return;
    const to = type === 'pointerup' ? V.settle(s.index, count(), held.moved, width(), Date.now() - held.at) : s.index;
    held.x = null;
    if (held.moved) { held.just = Date.now(); turn(to - s.index); }
  });
  $('post').addEventListener('wheel', event => {
    if (Math.abs(event.deltaX) < 20 || Math.abs(event.deltaX) < Math.abs(event.deltaY) || Date.now() - (held.wheel || 0) < 500) return;
    held.wheel = Date.now(); turn(event.deltaX > 0 ? 1 : -1);
  }, {passive: true});
  $('post').addEventListener('cancel', event => { event.preventDefault(); back('/'); });
  addEventListener('keydown', event => { if ($('post').open && !$('window').open && event.target.tagName !== 'VIDEO') { if (event.key === 'ArrowLeft') turn(-1); if (event.key === 'ArrowRight') turn(1); } });
  function unfold() {
    const open = !$('sInfo').classList.contains('is-open'), box = $('sInfo').parentElement;
    box.style.height = open ? box.offsetHeight + 'px' : '';   // the picture stays where it is while the words grow over it
    $('sInfo').classList.toggle('is-open', open);
    $('sMore').textContent = V.moreLabel(open);
    $('sMore').setAttribute('aria-expanded', open);
  }

  // ---- windows ----------------------------------------------------------------------------
  function show(html) { draw('window', html); if (!$('window').open) $('window').showModal(); }
  const close = () => { if ($('window').open) $('window').close(); };
  function wrong(error) { const box = $('window').querySelector('.s-wrong'); if (box && $('window').open) { box.textContent = error.message; box.hidden = false; } else toast(error.message); }
  const logIn = () => location.assign('/account?next=' + encodeURIComponent(location.pathname));

  const ask = (path, body) => api(path.replace(/^\/api/, ''), 'POST', body);
  /** ``only``: a feature the plans have to include, when someone came for that. */
  async function offer(slug, only) {
    note('plans', from(slug));
    const [shown, me] = await Promise.all([api('/subscriptions' + (slug ? '?slug=' + encodeURIComponent(slug) : '')), api('/social/me')]);
    if (only) shown.plans = shown.plans.filter(plan => plan.features.includes(only));
    const her = slug ? [s.talk?.other(), s.post?.creator, s.her, ...(s.list?.subscribed || []), ...(s.list?.more || []), ...(s.me?.subscriptions || []).map(sub => sub.creator)].find(one => one?.slug === slug) : null;
    s.offer = {...shown, slug, her, guest: !me.user, all: !slug || !shown.plans.some(plan => plan.creator_id), plan: null};
    plansAgain();
  }
  const plansAgain = () => show(V.plans(s.offer, s.offer.her, s.offer.all, s.offer.plan, s.offer.guest));
  async function pay(button) {
    note('pay', from(s.offer.slug));
    if (s.offer.guest) return logIn();
    const demo = s.demo, tab = demo ? null : window.open('', '_blank');   // claim the tab inside the tap
    button.disabled = true;
    try {
      const order = await PLANS.buy(button.dataset.id, s.offer.slug || undefined, ask, tab);
      if (order.status === 'paid') return show(V.paid(order));
      return await watch(order.id);
    } catch (error) { button.disabled = false; return error.status === 401 ? logIn() : wrong(error); }
  }
  async function watch(id) {
    show(V.waiting());
    const order = await PLANS.wait(id, ask, () => $('window').open);
    if (order) show(V.paid(order));
  }

  // ---- her background -----------------------------------------------------------------------
  $('file').addEventListener('change', () => {
    const [file] = $('file').files;
    $('file').value = '';
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      s.picked = file;
      const picture = document.createElement('img');
      picture.className = 's-top-scene'; picture.alt = ''; picture.src = reader.result;
      $('sScene').querySelector('.s-top-scene').replaceWith(picture);
      $('sCorner').innerHTML = V.trying();
    };
    reader.readAsDataURL(file);
  });

  // ---- the phone number, which the chat with a person may ask for ----------------------------
  const seenPhone = () => api('/account/step', 'POST', {step: 'phone_seen'}).catch(() => {});
  window.PDPhone?.start({api: (path, method, body) => api('/account' + path, method, body), words: () => talk().phone()});
  /** And on with the conversation, in the same place. */
  async function bind(phone, code) {
    const done = talk().phone().phone_done;
    await talk().bind(phone, code);
    toast(done);
    return route();
  }

  // ---- taps ---------------------------------------------------------------------------------
  const DO = {
    again: () => { s.next = s.posts.size ? s.next : null; $('feedEnd').innerHTML = ''; return s.page === 'posts' ? more() : PAGES[s.page](...s.given).catch(error => toast(error.message)); },
    back: () => back(location.pathname === '/inbox' ? '/me' : location.pathname.startsWith('/inbox/') ? '/inbox' : '/chat'), 'close-post': () => back('/'), close, more: unfold, reload: () => location.reload(),
    async 'inbox-more'() {
      const next = await api('/direct/inbox?offset=' + s.inbox.conversations.length);
      s.inbox = {...next, conversations: [...s.inbox.conversations, ...others(next.conversations, s.inbox.conversations)]};
      inbox();
    },
    'talk-agreement': () => show(V.terms(talk().notice())), 'talk-agree': async () => { await talk().agree(); if (talk().asksPhone()) { arrived('talk_phone', {slug: s.given[0]}); seenPhone(); } },
    'talk-leave': () => { s.young = true; return PAGES.talk(s.given[0]); },   // for this visit; nothing is kept about them
    report: button => show(V.report(button.dataset.id)),
    'talk-plans': () => offer(talk().other().slug, 'person'),
    'talk-phone': () => { talk().askPhone(); seenPhone(); }, 'talk-later': async () => { if (!await talk().stay()) back('/u/' + enc(s.given[0])); },
    'talk-down': () => talk().down(), 'talk-older': () => talk().older(), 'talk-again': button => talk().again(button.dataset.id),
    fold(button) { s.fold = $('sOthers').hidden; $('sOthers').hidden = !s.fold; button.setAttribute('aria-expanded', s.fold); },
    nickname: () => show(V.nickname(s.me.user.nickname)), support: () => show(V.support()),
    async logout() { await api('/account/logout', 'POST'); location.reload(); },
    plans: button => offer(button.dataset.slug),
    'plans-one': () => { s.offer.all = false; s.offer.plan = null; plansAgain(); }, 'plans-all': () => { s.offer.all = true; s.offer.plan = null; plansAgain(); },
    pay, background: () => $('file').click(), 'background-cancel': () => { s.picked = null; draw('uploader', V.uploader(s.her)); },
    async 'background-save'(button) { button.disabled = true; try { await api(`/social/uploaders/${encodeURIComponent(s.her.slug)}/background`, 'POST', s.picked, s.picked.type); await PAGES.uploader(s.her.slug); } catch (error) { button.disabled = false; throw error; } },
  };
  document.addEventListener('click', event => {
    if (held.just && Date.now() - held.just < 350) { event.preventDefault(); return; }   // the end of a swipe is not a tap
    const button = event.target.closest('[data-do]');
    if (button) { Promise.resolve().then(() => DO[button.dataset.do](button)).catch(wrong); return; }
    const link = event.target.closest('a[data-go]');
    if (link && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.button) { event.preventDefault(); close(); go(new URL(link.href).pathname); return; }
    if (event.target.id === 'sWords' && !$('sMore').hidden) unfold();
    else if (event.target.id === 'window') close();
    else if (event.target.id === 'post' || event.target.classList?.contains('s-post')) back('/');
  });
  document.addEventListener('change', event => { if (event.target.name === 'plan') { s.offer.plan = event.target.value; plansAgain(); } });
  document.addEventListener('submit', event => {
    event.preventDefault();
    if (event.target.dataset.form === 'talk') return talk().write(event.target.elements.text);
    if (event.target.dataset.form === 'report') return talk().report(event.target.dataset.id, event.target.elements.reason.value.trim()).then(() => { close(); toast(V.w('report_done')); }).catch(wrong);
    if (event.target.dataset.form === 'phone') { const {phone, code} = event.target.elements; return bind(phone.value.trim(), code.value.trim()).catch(wrong); }
    return api('/social/nickname', 'PUT', {nickname: event.target.elements.nickname.value}).then(async () => { close(); await PAGES.me(); }).catch(wrong);
  });
  // With a keyboard Enter sends; on a phone it begins a new line. Not while a word is still being chosen.
  document.addEventListener('keydown', event => { if (event.target.id === 'sWrite' && event.key === 'Enter' && !event.shiftKey && !event.isComposing && matchMedia('(pointer:fine)').matches) { event.preventDefault(); event.target.form.requestSubmit(); } });
  document.addEventListener('input', event => { if (event.target.id === 'sWrite') talk().typing(); });
  addEventListener('popstate', event => { s.inside = event?.state?.inside || 0; close(); route(); });
  addEventListener('resize', () => { if (s.posts.size && fitting() !== s.columns) relay(); if ($('post').open) rest(); });

  async function start() {
    let state;
    try {
      state = await api('/social');
      Object.assign(s, {csrf: state.csrf_token, demo: state.demo, asks: state.asks, counted: Date.now()});
      V.words(state.words);
    } catch { await nap(1500); location.reload(); return; }
    document.title = V.w('product');
    $('brand').innerHTML = V.brand();
    if (!$('tabs').children.length) $('tabs').innerHTML = V.nav();
    unread(state.unread);
    tellStay = VISITS.stay(seconds => { if (!here.work) report('/stay', {slug: here.slug, seconds}); });
    relay();
    new IntersectionObserver(seen => { if (seen[0].isIntersecting && s.page === 'posts' && s.posts.size) more(); }, {rootMargin: '900px'}).observe($('feedEnd'));
    await route();
    const order = PLANS.parked();                       // a phone may have closed this page while the cashier was open
    if (order && s.demo === false) { try { const paid = await PLANS.check(order, ask); if (paid.status === 'paid') show(V.paid(paid)); } catch { PLANS.unpark(); } }
  }
  start();
})();
