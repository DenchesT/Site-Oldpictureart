const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');

const DOCS = require('path').join(__dirname, '..', 'docs');
const TMP = DOCS;
// Leaflet и группировка меток лежат в docs/vendor — страницу можно
// открывать прямо из docs, сеть не нужна.

// Свой браузер можно указать переменной CHROME_PATH — пригодится,
// если Playwright не скачивал Chromium, а системный уже есть.
const LAUNCH = process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : {};
const f = () => 'file://' + TMP + '/museums.html';

const results = [];
const ok = (name, cond, extra) => results.push({ name, pass: !!cond, extra: extra || '' });

// Сколько адресов ждать, считаем по справочнику, а не числом в проверке:
// адреса дописываются вручную, и жёсткая цифра устаревала каждый раз.
// Записи с same_as своей карточки не имеют — это второе название того же
// места, и адрес у них показывать негде: карточка одна, у основного
// названия. Считать их значило бы ждать на странице лишний адрес.
const OVERRIDES = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'museum_overrides.json'), 'utf8'));
const WANT_NAMES = Object.entries(OVERRIDES)
  .filter(([k, v]) => !k.startsWith('_') && v && v.address && !v.same_as).map(([k]) => k);
const WANT_ADDR = WANT_NAMES.length;
// Места не из справочника адрес получают от поиска (Wikidata, OSM) — он
// лежит в кэше координат, в details.address. Такой адрес тоже законный:
// сравниваем имена, а не только число.
const CACHE_FILE = path.join(__dirname, '..', 'museum_coordinates.json');
const AUTO_NAMES = fs.existsSync(CACHE_FILE)
  ? Object.entries(JSON.parse(fs.readFileSync(CACHE_FILE, 'utf8')))
    .filter(([, v]) => v && v.details && (v.details.address || '').trim()).map(([k]) => k)
  : [];

// Площадки афиши могут получать адрес непосредственно из карточки события.
const EVENT_ADDRESSES = new Set();
for (const file of ['afisha.json','afisha_archive.json']) {
  const data = JSON.parse(fs.readFileSync(path.join(__dirname,'..',file),'utf8'));
  for (const row of [...(data.exhibitions || data), ...(data.sources || [])]) {
    if (row.address) EVENT_ADDRESSES.add(row.address.trim());
  }
}
const places = JSON.parse(fs.readFileSync(path.join(__dirname,'..','afisha_places.json'),'utf8'));
for (const v of Object.values(places)) {
  if (v?.details?.address) EVENT_ADDRESSES.add(v.details.address.trim());
}
(async () => {
  const browser = await chromium.launch(LAUNCH);
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 950 } });
  const page = await ctx.newPage();
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  await page.goto(f());
  await page.waitForTimeout(1200);

  const info = await page.evaluate(() => {
    const cards = [...document.querySelectorAll('.museum-card')];
    const withAddr = cards.filter(c => c.querySelector('.museum-address'));
    return {
      cards: cards.length,
      withAddr: withAddr.length,
      // data-name — имя как в справочнике (строчными); в заголовке оно
      // показано с типографикой («ёлочки», «музей-заповедник»).
      names: cards.map(c => [c.dataset.name || '', c.querySelector('.museum-address')?.textContent.trim(),
        c.dataset.id.startsWith('venue-')]),
      empty: withAddr.filter(c => !c.querySelector('.museum-address').textContent.trim()).length,
      sample: withAddr[0] && withAddr[0].querySelector('.museum-address').textContent.trim(),
      // адрес должен стоять после строки с городом и до ссылки на сайт
      orderOk: withAddr.every(c => {
        const kids = [...c.children].map(x => x.className);
        const loc = kids.findIndex(k => /museum-location/.test(k));
        const adr = kids.findIndex(k => /museum-address/.test(k));
        const site = kids.findIndex(k => /museum-site/.test(k));
        return adr > loc && (site === -1 || site > adr);
      }),
      visible: withAddr[0] && withAddr[0].querySelector('.museum-address').getBoundingClientRect().height > 0,
      // адрес не должен сливаться с названием города по цвету
      muted: withAddr[0] && getComputedStyle(withAddr[0].querySelector('.museum-address')).color,
    };
  });

  const low = s => s.trim().toLowerCase();
  const want = WANT_NAMES.map(low), auto = AUTO_NAMES.map(low);
  const onPage = new Set(info.names.map(([n]) => low(n)));
  const missing = want.filter(n => onPage.has(n) && !info.names.find(([m, a]) => low(m) === n && a));
  const stray = info.names.filter(([n, a, venue]) => a && (venue ? !EVENT_ADDRESSES.has(a) : !want.includes(low(n)) && !auto.includes(low(n)))).map(([n]) => n);
  ok('адреса отрисованы: у всех мест справочника с адресом он есть', info.withAddr >= WANT_ADDR - want.filter(n => !onPage.has(n)).length && !missing.length,
    `${info.withAddr} из ${info.cards} карточек, в справочнике ${WANT_ADDR}; без адреса: ${missing.join(', ')}`);
  ok('…и каждый показанный адрес — из справочника или найден поиском', !stray.length, stray.join(', '));
  ok('пустых абзацев с адресом нет', info.empty === 0, `${info.empty}`);
  ok('адрес идёт после города и до ссылки', info.orderOk);
  ok('адрес виден на странице', info.visible, info.sample);

  // поиск по улице
  await page.fill('#museum-search', 'getty center dr');
  await page.waitForTimeout(400);
  const found = await page.evaluate(() => {
    const vis = [...document.querySelectorAll('.museum-card')].filter(c => !c.hidden);
    return { n: vis.length, name: vis[0] && vis[0].querySelector('h3').textContent.trim() };
  });
  ok('поиск по улице находит музей', found.n === 1 && /Гетти/.test(found.name), `${found.n}: ${found.name}`);

  await page.fill('#museum-search', 'Волхонка');
  await page.waitForTimeout(400);
  const volh = await page.evaluate(() => [...document.querySelectorAll('.museum-card:not([data-id^="venue-"])')].filter(c => !c.hidden).length);
  ok('поиск по русской улице находит оба музея на Волхонке', volh === 2, String(volh));

  await page.fill('#museum-search', '');
  await page.waitForTimeout(300);

  // метки на карте не потерялись
  const mapped = await page.evaluate(() => document.querySelectorAll('.museum-card[data-mapped="1"]').length);
  const markers = await page.evaluate(() => document.querySelectorAll('.leaflet-marker-icon').length);
  ok('метки на карте на месте', markers > 0 && markers <= mapped, `${markers} значков при ${mapped} музеях с координатами`);
  ok('нет ошибок JS', errors.length === 0, errors.join(' | '));

  // мобильная ширина: адрес не ломает карточку
  const m = await browser.newContext({ viewport: { width: 375, height: 812 }, isMobile: true, hasTouch: true });
  const mp = await m.newPage();
  await mp.goto(f());
  await mp.waitForTimeout(900);
  const over = await mp.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  ok('375px без горизонтальной прокрутки', over <= 1, `перелив ${over}px`);
  await m.close();

  await ctx.close();
  await browser.close();
  const fails = results.filter(r => !r.pass);
  console.log('\n============ АДРЕСА МУЗЕЕВ ============');
  for (const r of results) console.log(`${r.pass ? 'OK  ' : 'FAIL'}  ${r.name}${r.extra ? '  — ' + r.extra : ''}`);
  console.log(`\nВсего: ${results.length}, провалено: ${fails.length}`);
  process.exit(fails.length ? 1 : 0);
})();
