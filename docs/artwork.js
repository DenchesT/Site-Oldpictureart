// Без JavaScript разделы остаются доступны по обычным якорным ссылкам.
(() => {
  'use strict';
  for (const section of document.querySelectorAll('.work-tabs')) {
    const nav = section.querySelector('.work-tablist');
    const links = Array.from(nav.querySelectorAll('a'));
    const panels = links.map(a => document.getElementById(a.hash.slice(1)));
    if (!links.length || panels.some(p => !p)) continue;
    const select = index => {
      links.forEach((link, i) => {
        link.setAttribute('aria-selected', String(i === index));
        link.tabIndex = i === index ? 0 : -1;
        panels[i].hidden = i !== index;
      });
    };
    nav.setAttribute('role', 'tablist');
    links.forEach((link, i) => {
      const panel = panels[i];
      link.id = panel.id + '-tab';
      link.setAttribute('role', 'tab');
      link.setAttribute('aria-controls', panel.id);
      panel.setAttribute('role', 'tabpanel');
      panel.setAttribute('aria-labelledby', link.id);
      panel.tabIndex = 0;
      link.addEventListener('click', event => {
        if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        select(i);
      });
      link.addEventListener('keydown', event => {
        if (event.ctrlKey || event.metaKey || event.altKey) return;
        const keys = { ArrowRight: (i+1) % links.length, ArrowLeft: (i+links.length-1) % links.length,
          Home: 0, End: links.length-1, ' ': i };
        if (!Object.hasOwn(keys, event.key)) return;
        event.preventDefault();
        const target = keys[event.key];
        select(target);
        links[target].focus();
      });
    });
    const target = () => links.findIndex(a => a.hash === location.hash);
    select(Math.max(0, target()));
    window.addEventListener('hashchange', () => {
      const index = target();
      if (index >= 0) select(index);
    });
  }

  const scale = document.querySelector('.work-scale');
  if (scale) {
    const svg = scale.querySelector('svg');
    const human = svg.querySelector('.scale-human');
    const range = scale.querySelector('input');
    const output = scale.querySelector('output');
    const width = Number(scale.dataset.width);
    const height = Number(scale.dataset.height);
    const artTop = Math.max(height, 145 + height / 2);
    const label = svg.getAttribute('aria-label');
    const heightKey = 'opa.viewerHeightCm';
    function renderHeight() {
      const cm = range.valueAsNumber;
      const top = Math.max(cm, artTop) + 10;
      human.setAttribute('transform', 'translate(43 0) scale(' + cm / 170 + ')');
      human.parentNode.setAttribute('transform', 'translate(0 ' + top + ')');
      svg.setAttribute('viewBox', '0 0 ' + (width+110) + ' ' + (top+6));
      svg.setAttribute('aria-label', label.replace(/170 см$/, cm + ' см'));
      output.value = cm + ' см';
      range.setAttribute('aria-valuetext', output.value);
    }
    function restoreHeight() {
      try {
        const saved = Number(localStorage.getItem(heightKey));
        if (Number.isInteger(saved) && saved >= +range.min && saved <= +range.max) {
          range.valueAsNumber = saved;
        }
      } catch { /* Хранилище может быть отключено. */ }
      renderHeight();
    }
    range.addEventListener('input', () => {
      renderHeight();
      try { localStorage.setItem(heightKey, range.value); } catch { /* Только на этой странице. */ }
    });
    restoreHeight();
    window.addEventListener('pageshow', restoreHeight);
    window.addEventListener('storage', event => {
      if (event.key === heightKey) restoreHeight();
    });
  }

  const palette = document.getElementById('color-palette');
  if (!palette) return;
  const output = palette.querySelector('output');
  palette.addEventListener('click', async event => {
    const swatch = event.target.closest('[data-color]');
    if (!swatch) return;
    const color = swatch.dataset.color;
    output.textContent = color;
    try {
      await navigator.clipboard.writeText(color);
      if (output.textContent === color) output.textContent = color + ' скопирован';
    } catch {
      // В режиме file:// браузер может запретить автоматическое копирование.
      if (output.textContent === color) window.getSelection()?.selectAllChildren(output);
    }
  });
})();
