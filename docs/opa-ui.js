/* Progressive enhancement for Old Picture Art. Existing UI works without JS. */
(function () {
  'use strict';
  function setup() {
    var chips = document.getElementById('opa-active-filters');
    var sidebar = document.getElementById('sidebar');
    if (chips && sidebar) {
      function addChip(label, remove) {
        var button = document.createElement('button');
        button.type = 'button';
        button.className = 'opa-chip';
        button.setAttribute('aria-label', 'Снять фильтр ' + label);
        button.textContent = label;
        var close = document.createElement('span');
        close.setAttribute('aria-hidden', 'true');
        close.textContent = '×';
        button.appendChild(close);
        button.addEventListener('click', remove);
        chips.appendChild(button);
      }

      function update() {
        chips.replaceChildren();
        sidebar.querySelectorAll('.filter-link.active').forEach(function (link) {
          var label = link.textContent.trim().replace(/\s*\(\d+\)$/, '');
          if (link.dataset.year) label += ' ' + link.dataset.year;
          addChip(label, function () { link.click(); });
        });

        // Один диапазон для всей гистограммы. Числа рядом со столбцами — счётчики.
        var from = document.getElementById('year-from');
        var to = document.getElementById('year-to');
        var start = from && from.value;
        var end = to && to.value;
        if (start || end) {
          var period = start ? 'с ' + start : 'по ' + end;
          if (start && end) {
            period = +end === +start + 9 ? start + '-е' : start + '–' + end;
          }
          addChip(period, function () { setYearRange(null, null); });
        }

        var search = document.getElementById('search');
        if (search && search.value.trim()) {
          addChip('Поиск: ' + search.value.trim(), function () {
            search.value = '';
            search.dispatchEvent(new Event('input', {bubbles: true}));
          });
        }
        var liked = document.getElementById('liked-only');
        if (liked && liked.getAttribute('aria-pressed') === 'true') {
          addChip('Избранное', function () { liked.click(); });
        }
        chips.hidden = chips.childElementCount === 0;
        var menu = document.getElementById('menu-toggle');
        var topic = document.querySelector('[data-topic][aria-pressed="true"]');
        var count = chips.childElementCount + (topic && topic.dataset.topic ? 1 : 0);
        if (menu) menu.setAttribute('aria-label', count ? 'Фильтры, выбрано ' + count : 'Фильтры и разделы');
      }
      document.addEventListener('opa:filters-changed', update);
      update();
    }
    // The full visits list remains in the DOM for dates/accessibility; avoid an empty teaser.
    var nowBox = document.getElementById('now-on');
    var nowWrap = document.querySelector('.opa-now-collapsible');
    if (nowWrap && nowBox) nowWrap.hidden = nowBox.hidden;
    // OPA AFISHA UI 2026-10-31: sorting stays above artwork on phones.
    // Clearer action names for assistive technology, without changing toolbar structure.
    var actions = {'[data-share-btn]':'Поделиться ссылкой на картину',
      '[aria-label="Случайная картина"]':'Открыть случайную картину',
      '[aria-label="Скачать картину"]':'Скачать картину в полном размере'};
    Object.keys(actions).forEach(function (selector) {
      document.querySelectorAll(selector).forEach(function(el){el.title=actions[selector];el.setAttribute('aria-label',actions[selector]);});
    });
    // Visit gallery: selected cover is already rendered first by the generator.
    document.querySelectorAll('.visit-page .shots a.shot').forEach(function(a,i){
      if(i===0)a.setAttribute('aria-label','Открыть главную фотографию посещения');
    });
  }
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',setup);
  else setup();
})();
