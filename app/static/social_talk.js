/* The window of the chat with a person, for the fan (/chat/<uploader>) and for the uploader (/inbox/<conversation>): reading, writing, and what happens when the connection is bad.
 * What it looks like is in social_view.js; social.js gives it the page and the requests. A message is named here before
 * the first try (client_id) and keeps that name for every try, so the server saves it once. ``path``: where the messages of
 * the open conversation are read and written; everything else is the same for both sides. */
'use strict';
window.PDTalk = ({api, draw, find, view, poll, told}) => {
  const BUSY = 3000, QUIET = 15000, CALM = 60000;    // how often to ask while something happens, and after a minute without
  const AGAIN = [1000, 3000];                        // the waits before the second and the third try
  const NEAR = 80;                                   // this close to the end counts as reading the newest
  const {inTime} = window.PDPoll, nap = ms => new Promise(done => setTimeout(done, ms));
  const unsent = {};          // by path, as long as the page is open: never kept on the phone, which may be shared
  let now = null, visit = 0, queue = Promise.resolve();
  const name = () => [...crypto.getRandomValues(new Uint8Array(16))].map(n => n.toString(16).padStart(2, '0')).join('');
  const box = () => find('sSaid');
  const waiting = () => unsent[now.path] ||= [];

  /** One of each id, in the order of the ids: an answer may bring what is there already. */
  function add(talk, messages) {
    const known = new Map([...talk.messages, ...messages].map(m => [m.id, m]));
    talk.messages = [...known.values()].sort((a, b) => a.id - b.id);
  }
  const said = () => draw('sSaid', view.said({...now, unsent: waiting()}));
  const down = () => { box().scrollTop = box().scrollHeight; find('sNew').hidden = true; };
  const atEnd = () => !(box().scrollHeight - box().scrollTop - box().clientHeight >= NEAR);
  const lively = () => { now.active = Date.now(); };
  const pace = () => Date.now() - now.active > CALM ? QUIET : BUSY;

  /** What the other side wrote counts as read when it was really on screen: this page open, not hidden, and scrolled to the
   *  end. ``told`` gets the answer, which has the red number. When it fails, the next look for news tries again. */
  async function seen() {
    const talk = now;
    if (!talk) return;
    const last = talk.messages.filter(m => !m.mine).at(-1)?.id || 0;
    if (!last || last <= talk.read_to || talk.telling || document.visibilityState === 'hidden' || find('talk').hidden || !atEnd()) return;
    talk.telling = true;
    try {
      told(await inTime(api(talk.path.replace(/\/messages$/, '') + '/read', 'POST', {to: last})));
      talk.read_to = last;
    } catch { /* later */ } finally { talk.telling = false; }
  }

  /** The page is left, or opened anew: nothing of this conversation stays to be written in, and an answer still on its way
   *  counts for nothing. Messages already sent go on to where they were meant for. */
  function leave() { visit += 1; now = null; draw('talk', ''); }
  async function open(path) {
    const mine = visit += 1, talk = {...await api(path), path};
    if (mine !== visit) return;                      // another one was opened meanwhile
    if (talk.phone && !talk.messages.length) {       // nothing to read yet, so the number is asked for at once
      now = talk;
      draw('talk', view.phone(talk));
      return;
    }
    if (!talk.messages) {                            // the notice comes first, or the chat is closed
      now = talk;
      draw('talk', talk.notice ? view.notice(talk) : talk.offer ? view.offer(talk) : view.closed(talk));
      return;
    }
    talk.after = talk.messages.at(-1)?.id || 0;
    now = talk;
    draw('talk', view.talk(talk));
    said(); down(); lively();
    box().onscroll = () => { if (atEnd()) { find('sNew').hidden = true; seen(); } };
    poll.watch(news, pace);
    seen();
  }
  /** Everything after the bookmark. Only these answers move it: a message of one's own may have a higher id than one from
   *  the other side that has not arrived yet, and jumping to it would skip that one. */
  async function news() {
    const talk = now, got = await api(`${talk.path}?after=${talk.after}`);
    if (talk !== now) return undefined;
    const end = atEnd(), top = box().scrollTop, had = talk.messages.length;
    const gone = got.revision !== talk.revision;   // one was removed: those on show are loaded again
    if (gone) Object.assign(talk, await api(talk.path));
    else add(talk, got.messages);
    talk.after = Math.max(talk.after, got.messages.at(-1)?.id || 0);
    if (gone || talk.messages.length !== had) {
      lively(); said();
      if (end) down(); else { box().scrollTop = top; if (!gone) find('sNew').hidden = false; }
    }
    seen();
    return got.more ? news() : undefined;
  }
  /** Someone types: who was quiet may get an answer soon. */
  function typing() { if (!now) return; const quiet = pace() === QUIET; lively(); if (quiet) poll.now(); }
  async function older() {
    const talk = now, {messages, more} = await api(`${talk.path}?before=${talk.messages[0].id}`);
    if (talk !== now) return;
    const before = box().scrollHeight - box().scrollTop;
    add(talk, messages);
    talk.more = more;
    said();
    box().scrollTop = box().scrollHeight - before;   // what was being read stays where it is
  }
  /** Three tries under one name. Only when the connection or the server failed: a refusal would be the same again. */
  async function deliver(one, path) {
    for (const wait of [...AGAIN, 0]) {
      try { return await inTime(api(path, 'POST', {client_id: one.client_id, text: one.text})); } catch (error) {
        if (!wait || error.status < 500) throw error;
        await nap(wait);
      }
    }
    return undefined;
  }
  /** What is sent later arrives later: one at a time. */
  function send(one, path) {
    Object.assign(one, {state: 'waiting', why: ''});
    queue = queue.then(async () => {
      try {
        const saved = await deliver(one, path);
        unsent[path] = unsent[path].filter(other => other !== one);
        if (saved.help) told(saved);
        if (saved.closed) { poll.stop(); if (now?.path === path) await open(path); return; }
        if (now?.path === path) add(now, [saved]);
        poll.mended();
      } catch (error) {
        if (error.help) told(error);
        // Refused for what it says: trying again cannot help. Anything else may be the connection, or too many at once.
        Object.assign(one, {state: [403, 422].includes(error.status) ? 'refused' : 'failed', why: error.status < 500 ? error.message : ''});
      }
      if (now?.path === path && box()) said();
    });
    said(); down(); lively();
    return queue;
  }
  function write(field) {
    const text = field.value.trim();
    if (!text || !now) return undefined;
    const one = {client_id: name(), text};
    waiting().push(one);
    field.value = '';
    return send(one, now.path);
  }
  /** To exactly the words that were shown. Changed ones are shown instead. */
  async function agree() {
    const {path, notice} = now;
    try { await api('/direct/agree', 'POST', {version: notice.id}); } catch (error) { if (error.status === 409 && now?.path === path) await open(path); throw error; }
    if (now?.path === path) await open(path);
  }
  /** The number first, in place of the conversation; ``stay``: back to what was said, if there is anything. */
  function askPhone() { poll.stop(); draw('talk', view.phone(now)); }
  const bind = (phone, code) => api('/account/phone', 'PUT', {phone, code});
  async function stay() { if (!now.messages.length) return false; await open(now.path); return true; }
  const report = (id, reason) => api(now.path.replace(/\/messages$/, '') + '/report', 'POST', {message_id: Number(id), reason});
  const again = id => send(waiting().find(one => one.client_id === id), now.path);
  return {open, leave, older, write, again, typing, down, agree, askPhone, bind, stay, phone: () => now?.phone, report, notice: () => now?.notice, other: () => now?.other, offers: () => Boolean(now?.offer), asksPhone: () => Boolean(now?.phone && !now.messages.length)};
};
