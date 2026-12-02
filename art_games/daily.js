const dailyDetails = [{
    id: '199',
    question: 'Через какой проём в задней стене виден следующий зал Лувра?',
    hint: 'Ищи светлый проход среди развешанных картин.',
    area: [.375, .54, .49, .79],
    note: 'В проёме виден ещё один зал с маленькими фигурами. Светлый пол зрительно соединяет два помещения.'
  },
  {
    id: '39',
    question: 'Что красного цвета женщина приколола к волосам? Нажми на само украшение.',
    hint: 'Посмотри чуть выше лба женщины.',
    area: [.505, .109, .58, .138],
    note: 'Красное украшение в волосах перекликается с красными полосами платья.'
  },
  {
    id: '206',
    question: 'Найди женщину в светлом платье, которая остановилась на деревянном мостике.',
    hint: 'Ищи фигуру у перил, ближе к левому берегу картины.',
    area: [.303, .215, .408, .675],
    note: 'Фигура женщины помогает почувствовать ширину мостика и высоту деревьев за ним.'
  },
  {
    id: '553',
    question: 'Найди окно на ближайшей к зрителю стене дома.',
    hint: 'Посмотри под заснеженной крышей слева.',
    area: [.055, .548, .20, .79],
    note: 'Белый наличник выделяет окно на серой стене. За домом уже видны река и лодки.'
  },
  {
    id: '201',
    question: 'Как художник обогревал мастерскую? Найди печку.',
    hint: 'Ищи у дверного проёма слева, близко к полу.',
    area: [.008, .673, .15, .893],
    note: 'Низкая печка стоит у двери. В её тёмном корпусе заметно красное свечение.'
  },
  {
    id: '620',
    question: 'Найди зелёную калитку с перекрещенными планками.',
    hint: 'Посмотри вдоль левой стороны дорожки, по которой идёт человек.',
    area: [.374, .655, .502, .774],
    note: 'Две диагональные планки отличают калитку от вертикальных досок соседнего забора.'
  },
  {
    id: '296',
    question: 'Кого сбросила лошадь? Нажми на упавшего жокея.',
    hint: 'Посмотри на траву ниже и правее лошади.',
    polygon: [
      [.37, .67],
      [.50, .62],
      [.57, .58],
      [.72, .54],
      [.62, .49],
      [.68, .46],
      [.82, .48],
      [.90, .46],
      [.97, .49],
      [.98, .54],
      [.92, .56],
      [.90, .67],
      [.84, .71],
      [.82, .70],
      [.85, .61],
      [.80, .60],
      [.66, .68],
      [.58, .69],
      [.50, .67],
      [.40, .71]
    ],
    note: 'Лошадь продолжает движение, а фигура жокея лежит по диагонали к её корпусу.'
  }
].filter(task => byId.has(task.id));

function insidePolygon(x, y, points) {
  let inside = false;
  for (let i = 0, j = points.length - 1; i < points.length; j = i++) {
    const [ax, ay] = points[i], [bx, by] = points[j];
    if ((ay > y) !== (by > y) && x < (bx - ax) * (y - ay) / (by - ay) + ax) inside = !inside;
  }
  return inside;
}

function day(params) {
  clear('Деталь дня');
  if (!dailyDetails.length) {
    root.append(el('p', 'Задания появятся вместе с картинами из подборки.'));
    return;
  }
  const given = params.get('day'),
    valid = /^\d{4}-\d{2}-\d{2}$/.test(given || '') && Number.isFinite(Date.parse(given));
  const date = valid ? given : dateString(new Date()),
    number = Math.floor(Date.parse(date + 'T12:00Z') / 864e5);
  const task = dailyDetails[((number % dailyDetails.length) + dailyDetails.length) % dailyDetails
    .length],
    w = byId.get(task.id);
  const scene = box('detail-scene'),
    im = imageOf(w, 'detail-picture'),
    overlay = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  const [x0, y0, x1, y1] = task.area || [0, 0, 0, 0];
  const points = task.polygon || [
    [x0, y0],
    [x1, y0],
    [x1, y1],
    [x0, y1]
  ];
  overlay.setAttribute('viewBox', '0 0 1 1');
  overlay.setAttribute('preserveAspectRatio', 'none');
  overlay.setAttribute('aria-hidden', 'true');
  overlay.style.display = 'none';
  const region = document.createElementNS(overlay.namespaceURI, 'polygon');
  region.setAttribute('points', points.map(pair => pair.join(',')).join(' '));
  overlay.append(region);
  scene.append(im, overlay);
  const result = finish(''),
    hint = btn('Подсказка', () => {
      result.textContent = task.hint;
    });
  let finished = false;

  function reveal(found) {
    if (finished) return;
    finished = true;
    hint.disabled = true;
    answer.disabled = true;
    overlay.style.display = 'block';
    result.textContent = (found ? 'Верно! ' : 'Ответ отмечен на картине. ') + task.note;
    root.append(artInfo(w));
  }
  scene.addEventListener('click', event => {
    if (finished || !im.naturalWidth) return;
    const r = im.getBoundingClientRect(),
      x = (event.clientX - r.left) / r.width,
      y = (event.clientY - r.top) / r.height;
    const padX = Math.min(.025, 6 / r.width),
      padY = Math.min(.025, 6 / r.height);
    const hit = task.polygon ? insidePolygon(x, y, points) : (x >= x0 - padX && x <= x1 + padX &&
      y >= y0 - padY && y <= y1 + padY);
    if (hit) reveal(true);
    else result.textContent = 'Попробуй ещё раз. Можно открыть подсказку.';
  });
  const answer = btn('Показать ответ', () => reveal(false));
  const zoom = btn('Увеличить', () => {
    const on = scene.classList.toggle('enlarged');
    zoom.textContent = on ? 'Обычный размер' : 'Увеличить';
    zoom.setAttribute('aria-pressed', String(on));
  });
  const next = () => route('daily', {
    day: new Date((number + 1) * 864e5).toISOString().slice(0, 10)
  });
  root.append(el('p', task.question, 'question'), scene, box('row', hint, zoom, answer), result, box(
    'row', btn('Другая деталь', next), btn('Поделиться заданием', () => share('daily', {
      day: date
    }))));
}
