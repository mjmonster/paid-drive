/* The window of the chat with a person (/chat/<uploader>): reading, writing, and what happens when the connection is bad.
 * What it looks like is in social_view.js; social.js gives it the page and the requests. A message is named here before
 * the first try (client_id) and keeps that name for every try, so the server saves it once. */
'use strict';
window.PDTalk = ({api, draw, find, view}) => {
  const unsent = {};          // by uploader, as long as the page is open: never kept on the phone, which may be shared
  let now = null, queue = Promise.resolve();
  const path = slug => '/direct/to/' + encodeURIComponent(slug);
  const name = () => [...crypto.getRandomValues(new Uint8Array(16))].map(n => n.toString(16).padStart(2, '0')).join('');
  const box = () => find('sSaid');
  const waiting = () => unsent[now.her.slug] ||= [];

  /** One of each id, in the order of the ids: an answer may bring what is there already. */
  function add(talk, messages) {
    const known = new Map([...talk.messages, ...messages].map(m => [m.id, m]));
    talk.messages = [...known.values()].sort((a, b) => a.id - b.id);
  }
  const said = () => draw('sSaid', view.said({...now, unsent: waiting()}));
  const down = () => { box().scrollTop = box().scrollHeight; };

  async function open(slug) {
    const talk = await api(path(slug));
    now = talk;
    draw('talk', view.talk(talk));
    said(); down();
  }
  async function older() {
    const talk = now, {messages, more} = await api(`${path(talk.her.slug)}?before=${talk.messages[0].id}`);
    if (talk !== now) return;
    const before = box().scrollHeight - box().scrollTop;
    add(talk, messages);
    talk.more = more;
    said();
    box().scrollTop = box().scrollHeight - before;   // what was being read stays where it is
  }
  /** What is sent later arrives later: one at a time. */
  function send(one, slug) {
    Object.assign(one, {state: 'waiting', why: ''});
    queue = queue.then(async () => {
      try {
        const saved = await api(path(slug), 'POST', {client_id: one.client_id, text: one.text});
        unsent[slug] = unsent[slug].filter(other => other !== one);
        if (now.her.slug === slug) add(now, [saved]);
      } catch (error) {
        // Refused for what it says: trying again cannot help. Anything else may be the connection, or too many at once.
        Object.assign(one, {state: [403, 422].includes(error.status) ? 'refused' : 'failed', why: error.status < 500 ? error.message : ''});
      }
      if (now.her.slug === slug && box()) said();
    });
    said(); down();
    return queue;
  }
  function write(field) {
    const text = field.value.trim();
    if (!text) return undefined;
    const one = {client_id: name(), text};
    waiting().push(one);
    field.value = '';
    return send(one, now.her.slug);
  }
  const again = id => send(waiting().find(one => one.client_id === id), now.her.slug);
  return {open, older, write, again};
};
