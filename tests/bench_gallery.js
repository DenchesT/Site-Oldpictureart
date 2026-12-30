// node tests/bench_gallery.js [1000 3000 ...]
// Страницы создаются только в памяти. Повторные миниатюры берутся из кеша
// браузера, поэтому проверяем разметку и обработчики, а не скорость сети.
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {pathToFileURL} = require('node:url');
const {chromium} = require('playwright');

const file = path.resolve(__dirname, '../docs/index.html');
const home = pathToFileURL(file).href;
const html = fs.readFileSync(file, 'utf8');
const cards = html.match(/<article class="card" [^>]*>[\s\S]*?<\/article>/g);
assert.ok(cards?.length, 'Не удалось прочитать карточки галереи');
const start = html.indexOf(cards[0]);
const end = html.lastIndexOf(cards.at(-1)) + cards.at(-1).length;

function fixture(size) {
  const rows = Array.from({length: size}, (_, i) => {
    const row = cards[i % cards.length];
    if (i < cards.length) return row;
    return row.replace(/data-post-id="[^"]*"/, 'data-post-id="sample-' + i + '"')
      .replace(/ data-(?:pick|feature)="[^"]*"/g, '');
  });
  return html.slice(0, start) + rows.join('') + html.slice(end);
}

async function measure(browser, size) {
  const page = await browser.newPage({viewport: {width: 1280, height: 900}, reducedMotion: 'reduce'});
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  const body = fixture(size);
  try {
    await page.route('**/*', route => {
      const url = route.request().url();
      if (url === home) return route.fulfill({contentType: 'text/html; charset=utf-8', body});
      return url.startsWith('file:') ? route.continue() : route.abort();
    });
    await page.addInitScript(() => localStorage.setItem('consent-metrika', 'no'));
    await page.goto(home);
    await page.evaluate(() => document.fonts.ready);
    assert.equal(await page.locator('#cards .card').count(), size);
    assert.equal(await page.locator('#cards img').count(), Math.min(6, size));
    const times = await page.evaluate(async () => {
      const grid = document.getElementById('cards');
      const stats = {DOM: grid.querySelectorAll('*').length,
        'Старт': Math.round(performance.getEntriesByType('navigation')[0].domContentLoadedEventEnd)};
      async function time(name, action) {
        await new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)));
        const t = performance.now();
        action();
        void grid.offsetHeight; // Включаем пересчёт разметки, без ожидания отрисовки кадра.
        stats[name] = Math.round(performance.now() - t);
      }
      const sort = document.getElementById('sort');
      await time('Сортировка', () => {
        sort.value = 'artist';
        sort.dispatchEvent(new Event('change'));
      });
      await time('Поиск', () => {
        const input = document.getElementById('search');
        input.value = 'моне';
        input.dispatchEvent(new Event('input', {bubbles: true}));
      });
      await time('Сброс', () => resetAllFilters());
      await time('Все', () => document.querySelector('#gallery-pages .page-toggle').click());
      await time('Опись', () => document.getElementById('view-list').click());
      return stats;
    });
    const rows = page.locator('#cards .card:not([hidden]):not(.off-page)');
    assert.equal(await rows.count(), size);
    await rows.last().scrollIntoViewIfNeeded();
    await rows.last().locator('.card-img img').waitFor({state: 'attached', timeout: 5000});
    await page.setViewportSize({width: 390, height: 844});
    for (const view of ['grid', 'list']) {
      await page.locator('#view-' + view).evaluate(button => button.click());
      await rows.nth(Math.floor(size / 2)).scrollIntoViewIfNeeded();
      await rows.nth(Math.floor(size / 2)).locator('.card-img img').waitFor({state: 'attached', timeout: 5000});
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
        'Горизонтальная прокрутка после сужения окна, вид ' + view);
    }
    assert.deepEqual(errors, []);
    return {'Картин': size, 'HTML, КБ': Math.round(Buffer.byteLength(body) / 1000), ...times};
  } finally { await page.close(); }
}

(async () => {
  const audit = process.argv[2] === '--audit';
  const sizes = audit ? [cards.length] :
    process.argv.length > 2 ? process.argv.slice(2).map(Number) : [cards.length, 1000, 3000];
  assert.ok(sizes.every(n => Number.isSafeInteger(n) && n > 0), 'Укажите целое число картин больше нуля');
  const browser = await chromium.launch(process.env.CHROME_PATH ? {executablePath: process.env.CHROME_PATH} : {});
  try {
    const results = [];
    for (const n of sizes) results.push(await measure(browser, n));
    if (audit) {
      console.log(JSON.stringify(results[0]));
      return;
    }
    console.log('Локальный Chromium. DOM — число элементов в галерее на старте. Время в мс.');
    console.table(results);
  } finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
