/* What every public page tells our own statistics (admin 「数据」): what brought the visitor, and how long a page is in use.
 * Where it is sent, and about what, is for the page to say. */
window.PDVisits = (() => {
  'use strict';
  /** The link's ?src= tag and the site (host only) that linked to us. Read it early: pages tidy their address. */
  function arrival() {
    let referrer = null;
    try { referrer = new URL(document.referrer).hostname; } catch { /* opened directly, or the app does not say */ }
    if (location.pathname === '/payment/return' || (referrer && document.referrer.split('/')[2] === location.host)) referrer = null;
    return {src: new URLSearchParams(location.search).get('src')?.slice(0, 100) ?? null, referrer};
  }

  const REPORT = 30, IDLE_MS = 120000;
  /** Counts the seconds the page is on screen and in use. Reported every 30 s and on leaving, because apps such as WeChat
   *  may close a page without telling it. Returns the function that reports what was counted so far. */
  function stay(report) {
    let stayed = 0, lastTouch = 0;
    const touched = () => { lastTouch = Date.now(); };
    const tell = () => { if (!stayed) return; const seconds = stayed; stayed = 0; report(seconds); };
    touched();
    for (const type of ['pointerdown', 'touchmove', 'scroll', 'keydown']) document.addEventListener(type, touched, {passive: true, capture: true});
    setInterval(() => {
      if (document.visibilityState !== 'visible' || Date.now() - lastTouch > IDLE_MS) return;
      stayed += 1;
      if (stayed >= REPORT) tell();
    }, 1000);
    document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'hidden') tell(); else touched(); });
    window.addEventListener('pagehide', tell);
    return tell;
  }
  return {arrival, stay};
})();
