/* The window of the chat with a person, for the fan (/chat/<uploader>) and for the uploader (/inbox/<conversation>): reading, writing, and what happens when the connection is bad.
 * What it looks like is in social_view.js; social.js gives it the page and the requests. A message is named here before
 * the first try (client_id) and keeps that name for every try, so the server saves it once. ``path``: where the messages of
 * the open conversation are read and written; everything else is the same for both sides. */
'use strict';
window.PDTalk = ({api, draw, find, view}) => {
  const unsent = {};          // by path, as long as the page is open: never kept on the phone, which may be shared
  let now = null, queue = Promise.resolve();
  const name = () => [...crypto.getRandomValues(new Uint8Array(16))].map(n => n.toString(16).padStart(2, '0')).join('');
  const box = () => find('sSaid');
  const waiting = () => unsent[now.path] ||= [];

  /** One of each id, in the order of the ids: an answer may bring what is there already. */
  function add(talk, messages) {
    const known = new Map([...talk.messages, ...messages].map(m => [m.id, m]));
    talk.messages = [...known.values()].sort((a, b) => a.id - b.id);
  }
  const said = () => draw('sSaid', view.said({...now, unsent: waiting()}));
  const down = () => { box().scrollTop = box().scrollHeight; };

  async function open(path) {
    const talk = {...await api(path), path};
    now = talk;
    draw('talk', view.talk(talk));
    said(); down();
  }
  async function older() {
    const talk = now, {messages, more} = await api(`${talk.path}?before=${talk.messages[0].id}`);
    if (talk !== now) return;
    const before = box().scrollHeight - box().scrollTop;
    add(talk, messages);
    talk.more = more;
    said();
    box().scrollTop = box().scrollHeight - before;   // what was being read stays where it is
  }
  /** What is sent later arrives later: one at a time. */
  function send(one, path) {
    Object.assign(one, {state: 'waiting', why: ''});
    queue = queue.then(async () => {
      try {
        const saved = await api(path, 'POST', {client_id: one.client_id, text: one.text});
        unsent[path] = unsent[path].filter(other => other !== one);
        if (now.path === path) add(now, [saved]);
      } catch (error) {
        // Refused for what it says: trying again cannot help. Anything else may be the connection, or too many at once.
        Object.assign(one, {state: [403, 422].includes(error.status) ? 'refused' : 'failed', why: error.status < 500 ? error.message : ''});
      }
      if (now.path === path && box()) said();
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
    return send(one, now.path);
  }
  const again = id => send(waiting().find(one => one.client_id === id), now.path);
  return {open, older, write, again};
};
