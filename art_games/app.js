'use strict';

function core() {
  function dimensions(work) {
    const m = /^\s*(\d+(?:[.,]\d+)?)\s*[xх×]\s*(\d+(?:[.,]\d+)?)\s*см\.?\s*$/i.exec(work.size);
    return m ? m.slice(1).map(x => Number(x.replace(',', '.'))) : null
  }

  function overlap(events, city, a, b) {
    return events.filter(e => (!city || e.city === city) && e.start && e.end && e.start <= b && e.end >=
      a).sort((x, y) => x.end.localeCompare(y.end) || x.title.localeCompare(y.title, 'ru'))
  }

  function shuffled(list) {
    const v = list.slice();
    for (let i = v.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1));
      [v[i], v[j]] = [v[j], v[i]]
    }
    return v
  }

  function bounded(v, a, b) {
    return Math.max(a, Math.min(b, v))
  }

  function dateString(d) {
    return [d.getFullYear(), String(d.getMonth() + 1).padStart(2, '0'), String(d.getDate()).padStart(2,
      '0')].join('-')
  }

  function weekend(d) {
    const a = new Date(d);
    a.setDate(a.getDate() + (a.getDay() === 0 ? -1 : (6 - a.getDay() + 7) % 7));
    const b = new Date(a);
    b.setDate(b.getDate() + 1);
    return [dateString(a), dateString(b)]
  }

  function safePhoto(url) {
    return typeof url === 'string' && url.length < 85000 && /^data:image\/jpeg;base64,[a-zA-Z0-9+/=]+$/
      .test(url)
  }
  return {
    dimensions,
    overlap,
    shuffled,
    bounded,
    dateString,
    weekend,
    safePhoto
  }
}

;
(() => {
  const {
    dimensions,
    overlap,
    shuffled,
    bounded,
    dateString,
    weekend,
    safePhoto
  } = core();

  const db = JSON.parse(document.querySelector('#catalog').textContent);
  const byId = new Map(db.works.map(w => [w.id, w])),
    sized = db.works.filter(w => dimensions(w)?.every(n => n > 0));
  const root = document.querySelector('main'),
    notice = document.querySelector('#notice');
  const integrated = document.documentElement.dataset.integrated === 'yes';
  const website = integrated ? './' : 'https://oldpictureart.ru/';
  const works = db.works,
    selectOrder = works.slice().sort((a, b) => a.title.localeCompare(b.title, 'ru'));
  const initial = [39, 138, 199, 191, 553, 530, 225, 277, 265].map(id => byId.get(String(id))).filter(
    Boolean);
  const games = [
    ['wall', 'Поместится ли картина на стену?', 'Угадай размер оригинала.', 39],
    ['daily', 'Деталь дня', 'Найди деталь на картине.', 199],
    ['edge', 'Что за рамой?', 'Предскажи, что скрыто за краем.', 138],
    ['labels', 'Музейный регистратор', 'Подбери названия трём картинам на один сюжет.', 553],
    ['trail', 'Куда уехала картина?', 'Восстанови историю владельцев.', 191],
    ['curate', 'Выставка для друга', 'Загадай третью картину.', 530]
  ];
  const features = [
    ['compare', 'Сравнить картины', 'Две работы в одном масштабе.', 553],
    ['wish', 'Хочу увидеть вживую', 'Список по городам и музеям.', 138],
    ['fragment', 'Поделиться деталью', 'Выбери фрагмент репродукции.', 39],
    ['weekend', 'Афиша поездки', 'Выставки на выбранные даты.', 199],
    ['album', 'Альбом посещения', 'Собери фотографии и заметки.', 277]
  ];

  function el(t, txt, cls) {
    const n = document.createElement(t);
    if (txt != null) n.textContent = txt;
    if (cls) n.className = cls;
    return n
  }

  function box(cls, ...children) {
    const n = el('div', null, cls);
    n.append(...children);
    return n
  }

  function btn(t, fn, cls) {
    const n = el('button', t, cls);
    n.type = 'button';
    n.onclick = fn;
    return n
  }

  function field(t, control) {
    if (control.classList.contains('work-picker')) {
      const group = el('fieldset');
      group.append(el('legend', t), control);
      return group;
    }
    const n = el('label', t);
    n.append(control);
    return n;
  }

  function input(type, value = '') {
    const n = el('input');
    n.type = type;
    n.value = value;
    return n
  }

  function sel(entries, value) {
    const n = el('select');
    entries.forEach(([v, t]) => n.add(new Option(t, v)));
    if (value != null) n.value = value;
    return n
  }
  /*__SEARCH__*/
  function a(t, url) {
    const n = el('a', t);
    n.href = url;
    n.target = '_blank';
    n.rel = 'noopener noreferrer';
    return n
  }

  function imageOf(w, cls = 'art', useFull = false) {
    const image = el('img', null, cls);
    image.alt = w.title;
    image.src = website + ((useFull || !w.thumb) ? w.image : w.thumb);
    if (!useFull && w.thumb) image.onerror = () => {
      image.onerror = null;
      image.src = website + w.image;
    };
    return image;
  }

  function artInfo(w) {
    return box('row', el('b', w.title), el('span', w.artist), a('Карточка картины', website + w.href))
  }

  function say(t) {
    notice.textContent = t
  }

  function finish(t) {
    const n = el('p', t, 'result');
    n.setAttribute('role', 'status');
    return n
  }

  function route(view, data = {}) {
    const p = new URLSearchParams({
      v: view,
      ...data
    });
    if (location.hash.slice(1) === p.toString()) render();
    else location.hash = p.toString()
  }

  function clear(t, desc) {
    root.replaceChildren(el('h1', t));
    if (desc) root.append(el('p', desc));
    say('')
  }

  function selectWork(p, def) {
    return byId.get(p.get('id')) || byId.get(String(def)) || works[0]
  }
  let memory = {};

  function model() {
    const key = 'opa.gallery.lists.v1.' + (integrated && window.OPAArtPassport ? window.OPAArtPassport
      .owner() : 'preview');
    try {
      const raw = localStorage.getItem(key);
      if (raw) memory[key] = JSON.parse(raw)
    } catch {}
    return Object.assign({
      wish: [],
      seen: [],
      visits: [],
      collections: []
    }, memory[key] || {})
  }

  function persist(d) {
    const key = 'opa.gallery.lists.v1.' + (integrated && window.OPAArtPassport ? window.OPAArtPassport
      .owner() : 'preview');
    try {
      localStorage.setItem(key, JSON.stringify(d));
      memory[key] = d;
      return true
    } catch {
      memory[key] = d;
      say('Хранилище браузера недоступно. Запись сохранена до закрытия страницы.');
      return false
    }
  }

  function pass() {
    return integrated && window.OPAArtPassport ? window.OPAArtPassport.read() : model()
  }

  function homepage() {
    clear('Игры');
    const quiz = ['quiz', 'Квиз', 'Угадай художника или десятилетие по картине.', 225];
    for (const [title, items] of [[null, [quiz, ...games]], ['Галерея и арт-паспорт', features]]) {
      if (title) root.append(el('h2', title));
      const grid = box('grid');
      items.forEach(([view, title, description, id]) => {
        const card = el('a', null, 'card');
        card.href = view === 'quiz' ? website + 'quiz.html' : '#v=' + view;
        const work = byId.get(String(id)) || works[0];
        if (work) {
          const image = imageOf(work, 'hero');
          image.alt = '';
          image.loading = 'lazy';
          card.append(box('card-img', image));
        }
        card.append(box('card-body', el('strong', title, 'card-artist'),
          el('small', description, 'card-title')));
        grid.append(card);
      });
      root.append(grid);
    }
  }


  function crop(w, x, y, z, cls = 'clip') {
    const c = el('canvas', null, cls);
    c.width = 720;
    c.height = 480;
    c.setAttribute('role', 'img');
    c.setAttribute('aria-label', 'Увеличенный фрагмент картины');
    const im = imageOf(w, '', true);
    const draw = () => {
      if (!im.naturalWidth) return;
      const sw = Math.min(im.naturalWidth, im.naturalHeight * 1.5) / z,
        sh = sw / 1.5;
      const left = bounded(im.naturalWidth * x - sw / 2, 0, im.naturalWidth - sw),
        top = bounded(im.naturalHeight * y - sh / 2, 0, im.naturalHeight - sh);
      c.getContext('2d').drawImage(im, left, top, sw, sh, 0, 0, c.width, c.height)
    };
    im.onload = draw;
    if (im.complete) draw();
    return c
  }

  function series(view, renderRound, total = 5) {
    let round = 1,
      score = 0;
    const next = () => {
      clear(games.find(g => g[0] === view)[1]);
      root.append(el('p', 'Раунд ' + round + ' из ' + total + ' · Верных ответов ' + score, 'note'));
      let locked = false;
      const result = finish('');
      const done = (ok, msg) => {
        if (locked) return;
        locked = true;
        if (ok) score++;
        result.textContent = (ok ? 'Верно. ' : '') + msg;
        root.append(result, btn(round === total ? 'Итоги' : 'Следующий раунд', () => {
          if (round < total) {
            round++;
            next()
          } else {
            clear('Итоги игры');
            root.append(el('p', 'Верных ответов: ' + score + ' из ' + total + '.'), btn(
              'Сыграть снова', () => route(view)), btn('К играм', () => route('home')))
          }
        }))
      };
      renderRound(round, done, () => locked)
    };
    next()
  }

  function wall() {
    const pool = shuffled(sized);
    series('wall', (r, done, locked) => {
      const w = pool[(r - 1) % pool.length],
        [h, width] = dimensions(w),
        factors = shuffled([.55, 1, 1.65]);
      root.append(el('p', 'Какой размер у этой картины рядом с человеком ростом 170 см?'), imageOf(
        w));
      const row = box('choices');
      const scale = Math.max(210, h * 1.65 + 25, width * 1.65 / 1.25 + 30);

      function diagram(f, reveal) {
        const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
        svg.setAttribute('viewBox', '0 0 ' + (scale * 1.7) + ' ' + scale);
        svg.setAttribute('class', 'wall');
        const floor = scale - 6,
          cx = scale * .15,
          cy = floor - 152;
        svg.innerHTML =
          '<path fill="none" stroke="currentColor" stroke-width="8" stroke-linecap="round" d="M' +
          cx + ' ' + (cy + 17) +
          'v66m0 -53l-17 42m17 -42l17 42m-17 11l-13 65m13 -65l13 65"/><circle fill="currentColor" cx="' +
          cx + '" cy="' + (floor - 158) + '" r="12"/>';
        const rect = document.createElementNS(svg.namespaceURI, reveal ? 'image' : 'rect');
        rect.setAttribute('x', scale * .38);
        rect.setAttribute('y', (scale - h * f) / 2);
        rect.setAttribute('width', width * f);
        rect.setAttribute('height', h * f);
        if (reveal) rect.setAttribute('href', imageOf(w).src);
        else rect.setAttribute('fill', 'var(--active)');
        svg.append(rect);
        return svg
      }
      factors.forEach((f, i) => {
        const b = btn('', () => {
          if (locked()) return;
          [...row.children].forEach((v, j) => {
            v.disabled = true;
            if (factors[j] === 1) v.replaceChildren(diagram(1, true), el('span',
              'Настоящий размер'))
          });
          done(f === 1, w.title + ' · ' + w.size)
        });
        b.append(diagram(f, false), el('span', 'Вариант ' + (i + 1)));
        row.append(b)
      });
      root.append(row)
    })
  }
  /*__DAILY__*/
  const edges = [
    ['199', .5, .5, 2.4, 'Что находится в нижней части картины?', ['Узорчатый пол и скамьи',
      'Лестница в нижний зал', 'Полосатый ковёр'
    ]],
    ['39', .48, .24, 2.5, 'Что откроется у нижнего края?', ['Красно-золотые полосы юбки',
      'Плетёная корзина с цветами', 'Каменная балюстрада'
    ]],
    ['138', .5, .72, 2.7, 'Что продолжается над этим фрагментом?', ['Стволы берёз и просвет неба',
      'Белая колокольня', 'Дальний заснеженный склон'
    ]],
    ['199', .17, .77, 3.8, 'Что находится справа, в центре задней стены?', ['Проём в следующий зал',
      'Большое окно в сад', 'Лестница с перилами'
    ]],
    ['39', .56, .71, 3.5, 'Что находится выше этого фрагмента?', ['Руки пары рядом',
      'Раскрытый зонт в руке', 'Всадник на белой лошади'
    ]]
  ];

  function edge() {
    const tasks = shuffled(edges);
    series('edge', (r, done, locked) => {
      const [id, x, y, z, q, opts] = tasks[r - 1], w = byId.get(id), c = crop(w, x, y, z);
      root.append(c, el('p', q));
      const row = box('choices');
      shuffled(opts).forEach(s => row.append(btn(s, () => {
        if (locked()) return;
        c.replaceWith(imageOf(w));
        [...row.children].forEach(b => b.disabled = true);
        done(s === opts[0], opts[0] + '. ' + w.title)
      })));
      root.append(row)
    })
  }
  /*__REGISTRAR__*/
  function trail() {
    clear('Куда уехала картина?', 'Нажимайте на события от самого раннего к самому позднему.');
    const h = shuffled(db.history)[0],
      w = byId.get(h.id),
      buttons = box('grid'),
      line = el('ol'),
      actions = box('row'),
      order = [];
    root.append(imageOf(w), artInfo(w), buttons, line, actions);

    function draw() {
      buttons.replaceChildren();
      opts.forEach(i => {
        const b = btn(h.steps[i][1], () => {
          order.push(i);
          draw()
        });
        b.disabled = order.includes(i);
        buttons.append(b)
      });
      line.replaceChildren(...order.map(i => el('li', h.steps[i][1])));
      actions.replaceChildren(btn('Отменить ход', () => {
        order.pop();
        draw()
      }));
      if (order.length === 3) actions.append(btn('Проверить', () => {
        actions.replaceChildren();
        buttons.replaceChildren();
        line.replaceChildren(...h.steps.map(([date, event]) => el('li', date + ' — ' + event)));
        root.append(finish(order.every((x, i) => x === i) ? 'Верная последовательность.' :
            'Выше показан путь в хронологическом порядке.'), a('Музейный источник', h.url),
          btn('Новая история', () => trail()))
      }))
    }
    const opts = shuffled([0, 1, 2]);
    draw()
  }


  function curate(p) {
    clear('Выставка для друга');
    const shared = p.get('show');
    if (shared) {
      const d = JSON.parse(shared);
      if (!Array.isArray(d.ids) || d.ids.length !== 3 || !d.ids.every(id => byId.has(id)) || new Set(d
          .ids).size !== 3) throw Error('Неверные картины');
      const [one, two, three] = d.ids.map(id => byId.get(id));
      root.append(el('h2', String(d.title || 'Мини-выставка').slice(0, 100)), box('grid', box('tile',
        imageOf(one, 'thumb'), el('b', one.title)), box('tile', imageOf(two, 'thumb'), el('b',
        two.title))), el('p', 'Какую третью работу выбрал автор?'));
      const g = box('grid');
      root.append(g);
      const others = shuffled(initial.filter(w => !d.ids.includes(w.id))).slice(0, 3);
      shuffled([three, ...others]).forEach(w => {
        const b = btn('', () => {
          g.replaceChildren();
          root.append(finish((w === three ? 'Верно! ' : 'Автор выбрал другую работу. ') + three
            .title), imageOf(three), el('p', String(d.note || '').slice(0, 650)), btn(
            'Создать свою выставку', () => route('curate')))
        });
        b.append(imageOf(w, 'thumb'), el('span', w.title));
        g.append(b)
      });
      return
    }
    const name = input('text');
    name.maxLength = 100;
    const note = el('textarea');
    note.maxLength = 650;
    const picks = [picker('553'), picker('530'), picker('191')];
    const choices = pass().collections || [];
    if (choices.length) {
      const s = sel([
        ['', 'Выбрать коллекцию'], ...choices.filter(c => c.works?.filter(id => byId.has(id))
          .length >= 3).map((c, i) => [c.id, c.name])
      ]);
      s.onchange = () => {
        const c = choices.find(c => c.id === s.value);
        if (c) {
          name.value = c.name;
          const ids = c.works.filter(id => byId.has(id));
          picks.forEach((v, i) => v.value = ids[i])
        }
      };
      root.append(field('Из коллекции арт-паспорта', s))
    }
    const g = box('grid');
    picks.forEach((s, i) => {
      const tile = box('tile', field('Картина ' + (i + 1), s));
      const show = () => {
        tile.querySelector('img')?.remove();
        if (s.value) tile.append(imageOf(byId.get(s.value), 'thumb'))
      };
      s.oninput = s.onchange = show;
      show();
      g.append(tile)
    });
    root.append(field('Название выставки', name), g, field('Почему ты выбрал эти картины?', note));
    const build = () => {
      const ids = picks.map(s => s.value);
      if (ids.some(id => !byId.has(id)) || new Set(ids).size !== 3 || !name.value.trim())
      throw Error('Дайте выставке название и выберите три разные работы.');
      return {
        show: JSON.stringify({
          title: name.value.trim(),
          ids,
          note: note.value.trim()
        })
      }
    };
    root.append(box('row', btn('Посмотреть игру', () => {
      try {
        route('curate', build())
      } catch (e) {
        say(e.message)
      }
    }), btn('Передать другу', () => {
      try {
        share('curate', build())
      } catch (e) {
        say(e.message)
      }
    })))
  }

  function compare(p) {
    clear('Сравнить картины',
      'Один сантиметр оригинала занимает одинаковую длину на экране у обеих работ.');
    const left = picker(sized.some(w => w.id === p.get('id')) ? p.get('id') : '553', sized),
      right = picker('530', sized),
      zoom = input('range', '1');
    zoom.min = 1;
    zoom.max = 4;
    zoom.step = .1;
    const stage = box('pair'),
      meta = box('grid');
    const detail = box('grid');

    function draw() {
      const pair = [left, right].map(n => byId.get(n.value));
      if (pair.some(w => !w)) {
        stage.replaceChildren();
        meta.replaceChildren();
        detail.replaceChildren();
        return;
      }
      const widths = pair.map(w => dimensions(w)[1]),
        sum = widths[0] + widths[1];
      stage.replaceChildren();
      meta.replaceChildren();
      detail.replaceChildren();
      pair.forEach((w, i) => {
        const im = imageOf(w, '', true);
        im.style.width = (94 * widths[i] / sum * Number(zoom.value)) + '%';
        stage.append(im);
        meta.append(box('tile', el('b', w.title), el('span', w.medium + ' · ' + w.size), btn(
          'Выбрать фрагмент', () => route('fragment', {
            id: w.id
          }))));
        const f = crop(w, .5, .5, 2);
        const area = box('tile', f, el('small',
          'Нажми на картину выше, чтобы приблизить эту точку.'));
        detail.append(area);
        im.style.cursor = 'zoom-in';
        im.onclick = e => {
          const r = im.getBoundingClientRect();
          area.firstChild.replaceWith(crop(w, (e.clientX - r.left) / r.width, (e.clientY - r
            .top) / r.height, 2))
        }
      })
    }
    left.oninput = right.oninput = left.onchange = right.onchange = zoom.oninput = draw;
    root.append(box('row', field('Первая картина', left), field('Вторая картина', right)), stage,
      field('Общее увеличение', zoom), meta, el('h2', 'Рассмотреть рядом'), detail);
    draw()
  }

  function fragment(p) {
    clear('Поделиться деталью',
      'Нажми на картину или передвинь ползунки, чтобы выбрать центр фрагмента.');
    const w = selectWork(p, 39),
      s = picker(w.id);
    s.onchange = () => route('fragment', {
      id: s.value
    });

    function coord(k, f, min, max) {
      const raw = p.get(k);
      return raw !== null && raw.trim() && Number.isFinite(+raw) ? bounded(+raw, min, max) : f
    }
    const X = input('range'),
      Y = input('range'),
      Z = input('range');
    for (const [n, key, f, mi, ma] of [
        [X, 'x', .5, 0, 1],
        [Y, 'y', .5, 0, 1],
        [Z, 'z', 2, 1, 7]
      ]) {
      n.min = mi;
      n.max = ma;
      n.step = .01;
      n.value = String(coord(key, f, mi, ma))
    }
    const stage = box('stage'),
      im = imageOf(w, 'hero', integrated),
      mark = el('span', null, 'target'),
      view = box('row');
    stage.append(im, mark);

    function draw() {
      view.replaceChildren(crop(w, +X.value, +Y.value, +Z.value));
      mark.style.left = 100 * X.value + '%';
      mark.style.top = 100 * Y.value + '%'
    }
    im.onclick = e => {
      const r = im.getBoundingClientRect();
      X.value = (e.clientX - r.left) / r.width;
      Y.value = (e.clientY - r.top) / r.height;
      draw()
    };
    X.oninput = Y.oninput = Z.oninput = draw;
    root.append(field('Картина', s), view, btn('Показать целиком', () => stage.scrollIntoView({
      block: 'center'
    })), stage, box('row', field('По горизонтали', X), field('По вертикали', Y), field(
      'Увеличение', Z)), btn('Поделиться выбранной деталью', () => share('fragment', {
      id: w.id,
      x: X.value,
      y: Y.value,
      z: Z.value
    })));
    draw()
  }

  function wish(p) {
    clear('Хочу увидеть вживую');
    const d = model(),
      s = picker(selectWork(p, 138).id),
      groups = box('fields'),
      city = sel([
        ['', 'Все города'], ...Array.from(new Set(d.wish.map(id => byId.get(id)?.city).filter(
          Boolean))).sort().map(v => [v, v])
      ]);
    const seen = new Set([...(pass().originals || []), ...(d.seen || [])]);
    root.append(box('row', field('Картина', s), btn('Добавить в планы', () => {
      if (!byId.has(s.value)) {
        say('Выберите картину в результатах поиска.');
        return
      }
      if (!d.wish.includes(s.value)) d.wish.push(s.value);
      persist(d);
      wish(p)
    })), field('Город', city), groups);

    function draw() {
      groups.replaceChildren();
      const museums = new Map();
      for (const id of d.wish) {
        const w = byId.get(id);
        if (w && (!city.value || city.value === w.city)) {
          const k = [w.city, w.museum].filter(Boolean).join(' · ');
          if (!museums.has(k)) museums.set(k, []);
          museums.get(k).push(w)
        }
      }
      for (const [k, list] of museums) {
        const art = el('article');
        art.append(el('h2', k || 'Собрание не указано'), el('small',
          'Место хранения. Показ в экспозиции требует подтверждения музея.'));
        list.forEach(w => art.append(box('row', a(w.title, website + w.href), btn('Видел оригинал',
        () => {
            if (integrated && window.OPAArtPassport) {
              const state = window.OPAArtPassport.read();
              if (!state.originals.includes(w.id)) state.originals.push(w.id);
              if (!window.OPAArtPassport.write(state)) {
                say('Не удалось сохранить отметку в паспорте.');
                return
              }
            } else if (!d.seen.includes(w.id)) d.seen.push(w.id);
            d.wish = d.wish.filter(v => v !== w.id);
            persist(d);
            wish(p)
          }), btn('Убрать из планов', () => {
          d.wish = d.wish.filter(v => v !== w.id);
          persist(d);
          wish(p)
        }))));
        groups.append(art)
      }
      if (!museums.size) groups.append(el('p', 'Пока нет запланированных работ по этому выбору.'));
      if (seen.size) {
        const block = el('details');
        block.append(el('summary', 'Увиденные оригиналы · ' + seen.size));
        [...seen].forEach(id => {
          const w = byId.get(id);
          if (w) block.append(el('p', w.title))
        });
        groups.append(block)
      }
    }
    city.onchange = draw;
    draw()
  }

  function trips() {
    clear('Афиша поездки');
    const dates = weekend(new Date()),
      city = sel([
        ['', 'Все города'], ...Array.from(new Set(db.events.map(e => e.city).filter(Boolean))).sort((
          a, b) => a.localeCompare(b, 'ru')).map(v => [v, v])
      ], 'Москва'),
      aDate = input('date', dates[0]),
      bDate = input('date', dates[1]),
      out = box('fields');
    const fmt = v => new Date(v + 'T12:00:00').toLocaleDateString('ru-RU', {
      weekday: 'short',
      day: 'numeric',
      month: 'short'
    });

    function draw() {
      out.replaceChildren();
      if (!aDate.value || !bDate.value || aDate.value > bDate.value) {
        out.append(el('p', 'Проверьте начало и конец поездки.'));
        return
      }
      const result = overlap(db.events, city.value, aDate.value, bDate.value);
      out.append(el('p', 'Найдено выставок: ' + result.length));
      for (const e of result) {
        const lo = e.start > aDate.value ? e.start : aDate.value,
          hi = e.end < bDate.value ? e.end : bDate.value;
        const art = el('article');
        art.append(el('h3', e.title), el('p', e.city + ' · ' + e.venue), el('b', lo === hi ?
          'Из выбранных дат — только ' + fmt(lo) : 'В период поездки: ' + fmt(lo) + ' — ' + fmt(hi)
          ), el('p', 'Выставка: ' + e.start + ' — ' + e.end));
        if (/^https?:\/\//i.test(e.url || '')) art.append(a('Расписание и билеты', e.url));
        out.append(art)
      }
    }
    city.onchange = aDate.onchange = bDate.onchange = draw;
    root.append(box('row', field('Город', city), field('С', aDate), field('По', bDate), btn(
      'Ближайшие выходные', () => {
        [aDate.value, bDate.value] = weekend(new Date());
        draw()
      })), el('small',
      'Сопоставляются даты выставки. Часы работы и выходные дни проверяйте у музея.'), out);
    draw()
  }


  const short = (v, n) => typeof v === 'string' ? v.slice(0, n) : '';

  function photoData(file) {
    return new Promise((resolve, reject) => {
      if (!/^image\/(jpeg|png|webp|gif)$/i.test(file.type) || file.size > 20e6) {
        reject(Error('Выберите JPG, PNG или WebP до 20 МБ.'));
        return
      }
      const im = new Image(),
        url = URL.createObjectURL(file);
      im.onload = () => {
        try {
          const scale = Math.min(1, 640 / Math.max(im.width, im.height)),
            c = el('canvas');
          c.width = Math.max(1, Math.round(im.width * scale));
          c.height = Math.max(1, Math.round(im.height * scale));
          const ctx = c.getContext('2d');
          ctx.fillStyle = '#fff';
          ctx.fillRect(0, 0, c.width, c.height);
          ctx.drawImage(im, 0, 0, c.width, c.height);
          let v = c.toDataURL('image/jpeg', .65);
          if (!safePhoto(v)) v = c.toDataURL('image/jpeg', .35);
          if (!safePhoto(v)) throw Error('Фото слишком большое. Попробуйте уменьшить его.');
          resolve(v)
        } catch (e) {
          reject(e)
        } finally {
          URL.revokeObjectURL(url)
        }
      };
      im.onerror = () => {
        URL.revokeObjectURL(url);
        reject(Error('Не удалось прочитать изображение.'))
      };
      im.src = url
    })
  }

  function album(p) {
    const shared = p.get('show');
    if (shared) {
      const d = JSON.parse(shared);
      clear(short(d.title, 160) || 'Альбом посещения');
      root.append(el('p', [short(d.museum, 250), short(d.date, 10)].filter(Boolean).join(' · ')));
      if (d.note) root.append(el('p', short(d.note, 2000)));
      const g = box('grid');
      for (const item of (Array.isArray(d.works) ? d.works : []).slice(0, 30)) {
        const w = byId.get(item.id);
        if (w) g.append(box('tile', imageOf(w, 'thumb'), el('strong', w.title), el('p', short(item
          .note, 600))))
      }
      for (const src of (Array.isArray(d.photos) ? d.photos : []).slice(0, 6)) {
        if (safePhoto(src)) {
          const im = el('img', null, 'art');
          im.src = src;
          im.alt = 'Фотография с посещения';
          g.append(im)
        }
      }
      root.append(g);
      return
    }
    clear('Альбом посещения');
    const d = model(),
      passport = pass(),
      visits = passport.visits || [],
      museumName = v => db.museums[v] || v || '';
    const existing = p.get('visit') || '',
      list = sel([
        ['', 'Новое посещение'], ...visits.map(v => [v.id, [v.date, museumName(v.museum), v
          .exhibition
        ].filter(Boolean).join(' · ')])
      ], existing);
    root.append(field('Запись в дневнике', list));
    list.onchange = () => route('album', list.value ? {
      visit: list.value
    } : {});
    const v = visits.find(v => v.id === existing) || {},
      saved = (d.albums || {})[existing || 'draft'] || {},
      title = input('text', saved.title ?? v.exhibition ?? ''),
      museum = input('text', saved.museum ?? museumName(v.museum)),
      date = input('date', saved.date ?? v.date ?? dateString(new Date())),
      note = el('textarea');
    note.value = saved.note ?? v.note ?? '';
    title.maxLength = 160;
    museum.maxLength = 250;
    note.maxLength = 2000;
    const shareNote = input('checkbox');
    shareNote.checked = saved.includeNote ?? false;
    const worksBox = box('fields'),
      photosBox = box('grid'),
      pic = input('file');
    pic.accept = 'image/jpeg,image/png,image/webp';
    pic.multiple = true;
    const entries = (saved.works || ((passport.sightings || []).filter(s => v.museum && s.museum === v
        .museum && s.date === v.date).map(s => ({
        id: s.work,
        note: s.note || '',
        include: true
      })))).filter(item => byId.has(item.id)).map(x => ({
        ...x
      })),
      photos = (saved.photos || []).filter(x => safePhoto(x.src)).map(x => ({
        ...x
      }));
    const pick = picker(entries[0]?.id || '553');

    function displayRows() {
      worksBox.replaceChildren();
      entries.forEach((item, i) => {
        const box1 = el('article'),
          check = input('checkbox');
        check.checked = item.include !== false;
        const memo = input('text', item.note);
        memo.maxLength = 600;
        check.onchange = () => item.include = check.checked;
        memo.oninput = () => item.note = memo.value;
        box1.append(field(byId.get(item.id).title, check), field('Подпись к картине', memo), btn(
          'Убрать картину', () => {
            entries.splice(i, 1);
            displayRows()
          }));
        worksBox.append(box1)
      });
      photosBox.replaceChildren();
      photos.forEach((f, i) => {
        const im = el('img', null, 'thumb');
        im.src = f.src;
        im.alt = 'Фото посещения';
        const check = input('checkbox');
        check.checked = f.include !== false;
        check.onchange = () => f.include = check.checked;
        photosBox.append(box('tile', im, field('Включить в альбом', check), btn('Убрать фото',
        () => {
            photos.splice(i, 1);
            displayRows()
          })))
      })
    }
    const add = btn('Добавить картину', () => {
      if (!byId.has(pick.value)) {
        say('Выберите картину в результатах поиска.');
        return
      }
      if (entries.some(x => x.id === pick.value)) {
        say('Эта картина уже добавлена.');
        return
      }
      if (entries.length === 30) {
        say('В одном альбоме до 30 работ.');
        return
      }
      entries.push({
        id: pick.value,
        note: '',
        include: true
      });
      displayRows()
    });
    pic.onchange = async () => {
      try {
        if (photos.length + pic.files.length > 6) throw Error(
          'В одном альбоме до шести фотографий.');
        const result = await Promise.all([...pic.files].map(photoData));
        photos.push(...result.map(src => ({
          src,
          include: true
        })));
        displayRows();
        say('Фотографии готовы к выбору.')
      } catch (e) {
        say(e.message)
      } finally {
        pic.value = ''
      }
    };

    function contents() {
      return {
        title: title.value.trim() || 'Музейный альбом',
        museum: museum.value.trim(),
        date: date.value,
        note: shareNote.checked ? note.value : '',
        works: entries.filter(w => w.include !== false).map(({
          id,
          note
        }) => ({
          id,
          note
        })),
        photos: photos.filter(f => f.include !== false).map(f => f.src)
      }
    }

    function saveDraft() {
      d.albums = d.albums || {};
      d.albums[existing || 'draft'] = {
        ...contents(),
        title: title.value,
        note: note.value,
        includeNote: shareNote.checked,
        works: entries,
        photos
      };
      return persist(d)
    }
    root.append(box('fields', field('Название альбома', title), field('Музей', museum), field('Дата',
        date), field('Впечатления', note), field('Включить впечатления в общий альбом', shareNote)),
      el('h2', 'Увиденные картины'), box('row', pick, add), worksBox, el('h2', 'Фотографии'), field(
        'Выбрать фотографии', pic), photosBox, box('row', btn('Сохранить черновик', () => {
        if (saveDraft()) say('Черновик сохранён в этом браузере.')
      }), btn('Посмотреть альбом', () => {
        saveDraft();
        route('album', {
          show: JSON.stringify(contents())
        })
      }), btn('Поделиться выбранным', () => {
        saveDraft();
        share('album', {
          show: JSON.stringify(contents())
        })
      })));
    displayRows();
    if (!integrated) {
      const imp = input('file');
      imp.accept = '.json';
      imp.onchange = async () => {
        try {
          const file = imp.files[0];
          if (!file || file.size > 3e6) throw Error();
          const v = JSON.parse(await file.text());
          if (v.format !== 'OldPictureArtPassport' || !v.passport || !Array.isArray(v.passport
              .visits)) throw Error();
          const state = model();
          state.visits = v.passport.visits;
          state.collections = v.passport.collections || [];
          state.sightings = v.passport.sightings || [];
          state.seen = [...new Set([...state.seen, ...(v.passport.originals || [])])];
          persist(state);
          album(p);
          say('Копия дневника открыта в предпросмотре.')
        } catch {
          say('Не удалось прочитать экспорт арт-паспорта.')
        }
      };
      const det = el('details');
      det.append(el('summary', 'Открыть копию своего дневника'), field('JSON из арт-паспорта', imp));
      root.append(det)
    }
  }


  const scriptTag = (type, id, value) => '<scr' + 'ipt ' + (type ? 'type="' + type + '" ' : '') +
    'id="' + id + '">' + value + '</scr' + 'ipt>';
  const cleanJSON = v => JSON.stringify(v).replace(/</g, '\\u003c');

  function portable(open) {
    const app = document.querySelector('#app').textContent;
    return '<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Old Picture Art</title>' +
      '<link rel="stylesheet" href="https://oldpictureart.ru/fonts/fonts.css"><link rel="stylesheet" href="https://oldpictureart.ru/style.css"></head>' +
      '<body class="index-page games-shell"><header><strong>Old Picture Art</strong></header><a id="home" class="back games-back" href="#v=home">Все игры</a><main class="games-view"></main><p id="notice" role="status"></p>' +
      scriptTag('application/json', 'catalog', cleanJSON(db)) + scriptTag('application/json',
        'initial', cleanJSON(open)) + scriptTag('', 'app', app) + '</body></html>';
  }

  function download(name, blob) {
    const url = URL.createObjectURL(blob),
      n = el('a');
    n.href = url;
    n.download = name;
    document.body.append(n);
    n.click();
    n.remove();
    setTimeout(() => URL.revokeObjectURL(url), 20000)
  }

  function share(view, params) {
    const hash = new URLSearchParams({
      v: view,
      ...params
    }).toString();
    const panel = el('article');
    root.querySelector('[data-share]')?.remove();
    panel.dataset.share = 'yes';
    panel.append(el('h3', 'Передать другу'));
    const local = location.protocol === 'file:' || !integrated || ['localhost', '127.0.0.1'].includes(
      location.hostname);
    const recipient = btn('Скачать HTML для друга', () => download('OldPictureArt_' + view + '.html',
      new Blob([portable(hash, false)], {
        type: 'text/html;charset=utf-8'
      })));
    panel.append(recipient);
    if (hash.length < 8000) {
      if (integrated && /^https?:$/.test(location.protocol)) {
        const url = new URL(location.href);
        url.hash = hash;
        const value = input('text', url.href);
        value.readOnly = true;
        if (local) panel.append(el('small',
          'Эта ссылка открывается на компьютере с запущенным предпросмотром. Для друга скачайте HTML.'
          ));
        panel.append(field('Ссылка', value), btn('Копировать', async () => {
          try {
            await navigator.clipboard.writeText(value.value);
            say('Ссылка скопирована.')
          } catch {
            value.select();
            say('Скопируйте выделенную ссылку.')
          }
        }))
      } else {
        const value = input('text', '#' + hash);
        value.readOnly = true;
        panel.append(field('Адрес фрагмента внутри этой версии', value), el('small',
          'Для другого устройства передай HTML-файл. Он откроется сразу на выбранном содержимом.'))
      }
    } else panel.append(el('small', 'Фотографии включены в HTML-файл альбома.'));
    root.append(panel);
    panel.scrollIntoView({
      block: 'nearest'
    })
  }
  const initialRoute = JSON.parse(document.querySelector('#initial').textContent || '""');

  function render() {
    const p = new URLSearchParams(location.hash.slice(1) || initialRoute),
      v = p.get('v') || 'home';
    try {
      ({
        home: homepage,
        wall,
        daily: () => day(p),
        edge,
        labels,
        trail,
        curate: () => curate(p),
        compare: () => compare(p),
        wish: () => wish(p),
        fragment: () => fragment(p),
        weekend: trips,
        album: () => album(p)
      })[v]?.() || null;
      if (!['home', ...games.map(x => x[0]), ...features.map(x => x[0])].includes(v)) homepage()
    } catch (e) {
      clear('Не удалось открыть этот раздел');
      root.append(el('p', 'Проверьте ссылку или вернитесь к списку игр.'), btn('К играм', () => route(
        'home')))
    }
    document.querySelector('#home').hidden = v === 'home';
    window.scrollTo(0, 0)
  }

  window.addEventListener('hashchange', render);
  render()

})();
