// The select holds the artwork ID used by every form. Filtering never creates a new catalog entry.
function normalizeQuery(value) {
  return String(value || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLocaleLowerCase('ru')
    .replace(/ё/g, 'е').trim();
}

function picker(preferred, items = selectOrder) {
  const node = el('div', null, 'work-picker'),
    search = input('search');
  search.placeholder = 'Введите название, художника или музей';
  search.setAttribute('aria-label', 'Поиск картины');
  const select = el('select');
  select.setAttribute('aria-label', 'Найденные картины');
  const count = el('small', null, 'picker-count');
  count.setAttribute('aria-live', 'polite');
  const rows = items.map(w => ({
    id: w.id,
    label: w.title + ' · ' + w.artist,
    terms: normalizeQuery([w.title, w.artist, w.museum, w.id].join(' '))
  }));

  function filter(keep) {
    const words = normalizeQuery(search.value).split(/\s+/).filter(Boolean);
    const hits = rows.filter(row => words.every(word => row.terms.includes(word)));
    select.replaceChildren(...hits.map(row => new Option(row.label, row.id)));
    select.disabled = hits.length === 0;
    count.textContent = hits.length ? 'Найдено: ' + hits.length : 'Совпадений нет. Измени запрос.';
    if (hits.some(row => row.id === keep)) select.value = keep;
  }
  Object.defineProperty(node, 'value', {
    get: () => select.value,
    set: value => {
      search.value = '';
      filter(String(value));
      node.dispatchEvent(new Event('change'));
    }
  });
  search.oninput = () => {
    filter(select.value);
    node.dispatchEvent(new Event('input'));
  };
  search.onchange = event => event.stopPropagation();
  search.onkeydown = e => {
    if (e.key === 'ArrowDown' && select.value) {
      e.preventDefault();
      select.focus();
    }
    if (e.key === 'Enter' && select.value) {
      e.preventDefault();
      node.dispatchEvent(new Event('change'));
    }
  };
  // A single-item result can be confirmed even when the native select already points to it.
  const confirm = btn('Выбрать', () => {
    if (select.value) node.dispatchEvent(new Event('change'));
  });
  node.append(search, select, count, confirm);
  filter(String(preferred));
  return node;
}
