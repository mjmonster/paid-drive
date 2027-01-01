/* Asking the server again and again whether there is something new (polling): one question at a time, none while the page is
 * hidden, at once when it is back, and less often while the connection is bad. What is asked, and how often, is for the page to say. */
window.PDPoll = (() => {
  'use strict';
  const PATIENCE = 15000, SLOWEST = 30000;
  /** An answer, or an error after PATIENCE: a request on a bad connection may never end. */
  function inTime(answer) {
    let timer;
    return Promise.race([answer, new Promise((_, no) => { timer = setTimeout(() => no(new Error('late')), PATIENCE); })]).finally(() => clearTimeout(timer));
  }
  function start() {
    let job = null, timer = null, busy = false;
    const hidden = () => document.visibilityState === 'hidden';
    function plan() {
      clearTimeout(timer);
      if (job && !hidden()) timer = setTimeout(now, job.failed ? Math.min(SLOWEST, job.pace() * 2 ** job.failed) : job.pace());
    }
    async function now() {
      if (!job || busy || hidden()) return;
      const mine = job;
      clearTimeout(timer);
      busy = true;
      try { await inTime(mine.ask()); mine.failed = 0; } catch { mine.failed += 1; } finally { busy = false; }
      plan();
    }
    document.addEventListener('visibilitychange', () => { if (hidden()) clearTimeout(timer); else now(); });
    window.addEventListener('online', now);
    /** Something else got through, so the connection is back: no reason to wait any longer. */
    const mended = () => { if (job?.failed) now(); };
    /** ``pace()``: milliseconds until the next question, asked anew each time. */
    return {now, mended, watch(ask, pace) { job = {ask, pace, failed: 0}; plan(); }, stop() { job = null; clearTimeout(timer); }};
  }
  return {start, inTime};
})();
