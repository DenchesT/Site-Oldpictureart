const themes = [
  ['Зелёные пейзажи', ['138', '293', '424']],
  ['Зима у жилья', ['205', '553', '620']],
  ['Мосты над рекой', ['277', '497', '501']],
  ['Интерьеры', ['201', '307', '418']],
  ['Берега рек', ['380', '498', '642']],
  ['Скачки', ['276', '296', '367']],
  ['Улицы и площади', ['269', '502', '554']]
];

function labels() {
  const decks = shuffled(themes.filter(([, ids]) => ids.every(id => byId.has(id)))).slice(0, 5);
  if (!decks.length) {
    clear('Музейный регистратор', 'В каталоге пока нет полной тематической тройки.');
    return;
  }
  series('labels', (round, done, locked) => {
    const [theme, ids] = decks[round - 1];
    const paintings = shuffled(ids.map(id => byId.get(id))),
      options = shuffled(paintings),
      controls = [];
    root.append(el('h2', theme), el('p',
      'У этих трёх картин близкие сюжеты. Подбери каждой её название. Каждую этикетку можно использовать один раз.'
      ));
    const grid = box('grid');
    root.append(grid);
    paintings.forEach((w, i) => {
      const card = el('article'),
        im = imageOf(w, 'register-art'),
        name = 'Картина ' + (i + 1);
      im.alt = name;
      card.append(im);
      const select = sel([
        ['', 'Выберите название'], ...options.map(w => [w.id, w.title])
      ]);
      controls.push(select);
      card.append(field(name, select));
      grid.append(card);
    });

    function update() {
      for (const select of controls)
        for (const option of select.options)
          option.disabled = !!option.value && controls.some(other => other !== select && other
            .value === option.value);
      check.disabled = controls.some(select => !select.value);
    }
    const check = btn('Проверить этикетки', () => {
      if (locked()) return;
      let hits = 0;
      paintings.forEach((w, i) => {
        const correct = controls[i].value === w.id;
        if (correct) hits++;
        controls[i].disabled = true;
        grid.children[i].append(el('p', (correct ? 'Верно. ' : 'Правильная этикетка — ') + w
          .title), el('small', w.artist));
      });
      check.disabled = true;
      done(hits === 3, 'Названий на своём месте: ' + hits + ' из 3.');
    });
    for (const select of controls) select.onchange = update;
    update();
    root.append(check);
  }, decks.length);
}
