// Главная без внешних запросов. Реальные картины и старые фильтры сайдбара.
const assert = require('node:assert/strict');
const path = require('node:path');
const { pathToFileURL } = require('node:url');
const { chromium } = require('playwright');

const home = pathToFileURL(path.resolve(__dirname, '../docs/index.html')).href;
const posts = require('../posts_meta.json');
const total = posts.length;

(async () => {
  const browser = await chromium.launch(process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : {});
  try {
    const page = await browser.newPage({ viewport: {width: 1280, height: 900}, reducedMotion: 'reduce' });
    page.setDefaultTimeout(6000);
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    await page.route('**/*', route => route.request().url().startsWith('file:') ? route.continue() : route.abort());
    await page.addInitScript(() => localStorage.setItem('consent-metrika', 'no'));
    await page.goto(home);
    const count = async () => Number(await page.textContent('#gallery-total'));
    const visible = page.locator('#cards .card:visible');
    assert.equal(await count(), total);
    assert.equal(await page.locator('#cards .card-link').count(), total);
    assert.equal(await page.locator('#cards img').count(), 6, 'На старте только первая страница миниатюр');
    assert.equal(await page.evaluate(() => {
      const observer = new MutationObserver(() => {});
      observer.observe(document.querySelector('#cards'), {childList: true, subtree: true, attributes: true});
      sortCards(document.querySelector('#sort').value);
      applyFilters();
      const mutations = observer.takeRecords();
      observer.disconnect();
      return mutations.length;
    }), 0, 'Повтор текущей сортировки и фильтров не меняет карточки');
    assert.equal(await visible.count(), 6);
    await page.click('#gallery-pages [data-step="1"]');
    assert.match(await page.textContent('#gallery-pages .page-position'), /^02/);
    await page.locator('.page-toggle').scrollIntoViewIfNeeded();
    const anchor = await visible.first().elementHandle();
    const before = (await anchor.boundingBox()).y;
    await page.click('.page-toggle');
    assert.equal(await visible.count(), total);
    assert.ok(Math.abs((await anchor.boundingBox()).y - before) < 2);
    const last = visible.last();
    await last.scrollIntoViewIfNeeded();
    await last.locator('.card-img img').waitFor();
    assert.equal(await last.locator('.card-link').getAttribute('href'), await last.locator('.tile-link').getAttribute('href'));
    assert.equal(await last.locator('.gallery-like').getAttribute('data-like'), await last.getAttribute('data-post-id'));
    await page.click('.page-toggle');
    assert.equal(await visible.count(), 6);

    const daily = page.locator('.daily .daily-link');
    const first = await daily.getAttribute('href');
    assert.equal(await page.locator('.daily [data-step]').count(), 0);
    const title = await page.textContent('.daily-title');
    assert.ok(title);
    assert.equal((await page.innerText('.daily')).split(title).length, 2);
    assert.ok((await page.getAttribute('.daily-image img', 'alt')).includes(title));
    await page.reload();
    assert.equal(await daily.getAttribute('href'), first);
    await page.click('.daily-image');
    assert.equal(await page.locator('#art-preview[open] a').getAttribute('href'), first);
    await page.keyboard.press('Escape');
    assert.equal(await page.isVisible('#art-preview'), false);

    await page.click('.daily .gallery-like');
    assert.equal(await page.locator('#fav-list a').getAttribute('href'), first);
    await page.click('#liked-only');
    assert.equal(await count(), 1);
    assert.equal(await page.textContent('#results-count'), 'Найдена 1 картина');
    assert.equal(await visible.locator('.gallery-like').getAttribute('aria-pressed'), 'true');
    await visible.locator('.gallery-like').click();
    assert.equal(await count(), 0);
    assert.equal(await page.textContent('#results-count'), 'Найдено 0 картин');
    assert.equal(await page.isVisible('#no-results'), true);
    await page.click('#opa-reset-inline');

    const chips = page.locator('#opa-active-filters .opa-chip');
    const decade = page.locator('.dec-row[data-decade="1910"]');
    await page.click('#sidebar .icon-decades');
    await decade.click();
    assert.equal(await chips.count(), 1);
    assert.equal(await chips.getAttribute('aria-label'), 'Снять фильтр 1910-е');
    assert.match(await chips.textContent(), /^1910-е\s*×$/);
    assert.equal(await count(), await page.locator('#cards [data-cyear^="191"]').count());
    await page.click('[data-topic="winter"]');
    assert.ok(await count() > 0);
    assert.equal(await count(), await page.locator('#cards [data-cyear^="191"][data-topics~="winter"]').count());
    await chips.click();
    assert.equal(await decade.getAttribute('aria-pressed'), 'false');
    assert.equal(await count(), await page.locator('#cards [data-topics~="winter"]').count());
    await page.click('[data-topic=""]');
    await page.selectOption('#year-from', '1910');
    assert.equal(await chips.getAttribute('aria-label'), 'Снять фильтр с 1910');
    await page.selectOption('#year-to', '1939');
    assert.equal(await chips.count(), 1);
    assert.equal(await chips.getAttribute('aria-label'), 'Снять фильтр 1910–1939');
    await chips.click();
    assert.equal(await count(), total);
    await page.click('#sidebar .icon-decades');

    const topics = ['water', 'winter', 'portrait', 'animals', 'mountains', 'interior',
      'bridges', 'paris', 'still-life', 'night', 'city', 'people', 'landscape'];
    for (const topic of topics) {
      await page.click('[data-topic="' + topic + '"]');
      assert.equal(await page.getAttribute('[data-topic="' + topic + '"]', 'aria-pressed'), 'true');
      const n = await count();
      assert.ok(n > 0 && n < total);
      assert.equal(n, await page.locator('#cards [data-topics~="' + topic + '"]').count());
    }
    const painter = await visible.first().getAttribute('data-artist');
    await page.click('#sidebar .icon-artists');
    await page.locator('.filter-link[data-type="artist"]').evaluateAll((links, name) =>
      links.find(l => l.dataset.val === name).click(), painter);
    assert.ok(await count() > 0);
    assert.ok(await visible.evaluateAll((cards, name) =>
      cards.every(c => c.dataset.artist === name && c.dataset.topics.includes('landscape')), painter));
    await page.click('#reset-filter');
    assert.equal(await count(), total);

    for (const [section, type] of [['icon-museums','museum'], ['icon-material','material'], ['icon-technique','technique']]) {
      await page.click('#sidebar .' + section);
      await page.locator('.filter-link[data-type="' + type + '"]').first().click();
      assert.ok(await count() > 0 && await count() < total, type);
      await page.click('#opa-reset-inline');
      await page.click('#sidebar .' + section);
    }
    await page.click('#view-list');
    await page.reload();
    assert.equal(await page.getAttribute('#view-list', 'aria-pressed'), 'true');
    assert.equal(await visible.count(), total);
    await page.click('#view-grid');
    await page.setViewportSize({width: 375, height: 800});
    await page.click('#menu-toggle');
    await page.click('#sidebar .icon-archive');
    await page.locator('#sidebar [data-type="month"]').first().click();
    assert.equal(await page.getAttribute('#menu-toggle', 'aria-expanded'), 'false');
    assert.ok(await count() > 0 && await count() < total);
    await page.click('#opa-reset-inline');
    await page.keyboard.press('/');
    assert.ok(await page.locator('#search').evaluate(el => document.activeElement === el));
    const query = posts.find(p => p.title.includes('ё'))?.title || posts[0].title;
    await page.fill('#search', query.replaceAll('ё', 'е'));
    await page.click('#sidebar-show');
    assert.ok(await count() > 0 && await count() < total);
    assert.ok(await visible.first().isVisible());
    await page.click('#opa-reset-inline');
    await page.click('#menu-toggle');
    await page.click('#sidebar [data-theme-toggle]');
    await page.keyboard.press('Escape');
    assert.equal(await page.getAttribute('html', 'data-theme'), 'dark');
    await page.reload();
    assert.equal(await page.getAttribute('html', 'data-theme'), 'dark');
    assert.equal(await page.getAttribute('#view-grid', 'aria-pressed'), 'true');
    assert.deepEqual(errors, []);
    console.log('OK: картина дня, избранное, страницы, фильтры, меню и тема');
  } finally {
    await browser.close();
  }
})().catch(err => { console.error(err); process.exitCode = 1; });
