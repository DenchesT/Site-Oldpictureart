/* Одно намеренное наведение или фокус — одна подсказка браузеру. */
(() => {
  'use strict';
  let timer, last;
  function anticipate(e) {
    const link = e.target.closest('#cards a[href],.daily a[href],.post-nav a[href]');
    if (!link || link.origin !== location.origin || !/^https?:$/.test(location.protocol)
      || !link.pathname.endsWith('.html') || navigator.connection?.saveData
      || /2g/.test(navigator.connection?.effectiveType || '')) return;
    clearTimeout(timer);
    timer = setTimeout(() => {
      if (last?.href === link.href) return;
      last?.remove();
      last = document.createElement('link');
      last.rel = 'prefetch';
      last.href = link.href;
      document.head.append(last);
    }, 180);
  }
  for (const event of ['pointerover','focusin']) document.addEventListener(event,anticipate);
  for (const event of ['pointerout','focusout']) document.addEventListener(event,()=>clearTimeout(timer));
})();
