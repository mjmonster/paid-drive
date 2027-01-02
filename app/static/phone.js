/* Proving a phone number, for the account page and the chat with a person: the two fields, the work before a code is sent
 * (see app/phone_codes.py), and the wait until the next one. Every word comes from the portal's 「用户」 tab. */
window.PDPhone = (() => {
  'use strict';
  const {esc} = window.PDPage;
  // SHA-256, FIPS 180-4. The browser's own one answers only later, which is far too slow a hundred thousand times.
  const primes = []; for (let n = 2; primes.length < 64; n += 1) if (primes.every(p => n % p)) primes.push(n);
  const part = x => ((x - Math.floor(x)) * 2 ** 32) | 0, K = primes.map(p => part(Math.cbrt(p))), START = primes.slice(0, 8).map(p => part(Math.sqrt(p)));
  const turn = (x, n) => (x >>> n) | (x << (32 - n)), W = new Int32Array(64);
  /** ``text``: plain ASCII. Eight numbers of 32 bits. */
  function sum(text) {
    const size = ((text.length + 72) >> 6) << 4, words = new Int32Array(size), H = START.slice();
    for (let i = 0; i < text.length; i += 1) words[i >> 2] |= text.charCodeAt(i) << (24 - (i % 4) * 8);
    words[text.length >> 2] |= 0x80 << (24 - (text.length % 4) * 8);
    words[size - 1] = text.length * 8;
    for (let at = 0; at < size; at += 16) {
      let [a, b, c, d, e, f, g, h] = H;
      for (let i = 0; i < 64; i += 1) {
        if (i < 16) W[i] = words[at + i];
        else { const x = W[i - 15], y = W[i - 2]; W[i] = W[i - 16] + (turn(x, 7) ^ turn(x, 18) ^ (x >>> 3)) + W[i - 7] + (turn(y, 17) ^ turn(y, 19) ^ (y >>> 10)); }
        const one = (h + (turn(e, 6) ^ turn(e, 11) ^ turn(e, 25)) + ((e & f) ^ (~e & g)) + K[i] + W[i]) | 0;
        const two = ((turn(a, 2) ^ turn(a, 13) ^ turn(a, 22)) + ((a & b) ^ (a & c) ^ (b & c))) | 0;
        h = g; g = f; f = e; e = (d + one) | 0; d = c; c = b; b = a; a = (one + two) | 0;
      }
      [a, b, c, d, e, f, g, h].forEach((x, i) => { H[i] = (H[i] + x) | 0; });
    }
    return H;
  }
  const sha256 = text => sum(text).map(x => (x >>> 0).toString(16).padStart(8, '0')).join('');
  /** The first number that gives enough leading zero bits. In short pieces, so the page stays usable. Never more than 32 bits. */
  async function work(challenge) {
    const bits = Number(challenge.split('.')[1]);
    for (let n = 0; ; ) {
      const until = performance.now() + 25;
      do { if (Math.clz32(sum(`${challenge}.${n}`)[0]) >= bits) return `${challenge}.${n}`; n += 1; } while (performance.now() < until);
      await new Promise(next => setTimeout(next, 0));
    }
  }

  /** ``words``: all texts by name. ``look``: the page's own classes. ``must``: both have to be filled in. */
  const fields = (words, purpose, look, must = true) => `<label class="${look.label}">${esc(words.phone_number)}<input class="${look.input}" name="phone" type="tel" inputmode="tel" autocomplete="tel-national" maxlength="20"${must ? ' required' : ''}></label>
    <button class="${look.button}" type="button" data-phone="${purpose}">${esc(words.phone_send)}</button><p class="${look.said}" data-phone-said role="status"></p>
    <label class="${look.label}">${esc(words.phone_code)}<input class="${look.input}" name="code" type="text" inputmode="numeric" autocomplete="one-time-code" maxlength="6"${must ? ' required' : ''}></label>`;

  /** ``api(path, method, body)`` asks /api/account + path. ``words()``: the texts as they are now. */
  function start({api, words}) {
    async function send(button) {
      const form = button.closest('form'), said = form.querySelector('[data-phone-said]'), say = text => { said.textContent = text; }, w = words();   // kept: the page may have moved on before the wait is over
      if (button.disabled) return;
      button.disabled = true;
      button.textContent = w.phone_sending;
      let wait = 0;
      try {
        const {challenge} = await api('/phone/work');
        ({wait} = await api('/phone/code', 'POST', {phone: form.elements.phone.value.trim(), purpose: button.dataset.phone, work: await work(challenge)}));
        say(w.phone_sent);
      } catch (error) { say(error.message); }
      const end = Date.now() + wait * 1000;
      (function count() {
        const left = Math.ceil((end - Date.now()) / 1000);
        button.disabled = left > 0;
        button.textContent = left > 0 ? w.phone_again.replace('{秒}', left) : w.phone_send;
        if (left > 0) setTimeout(count, 1000);
      })();
    }
    document.addEventListener('click', event => { const button = event.target.closest('[data-phone]'); if (button) send(button); });
  }
  return {start, fields, work, sha256};
})();
