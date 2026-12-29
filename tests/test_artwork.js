// Проверяем реальные страницы, в том числе локальное открытие через file://.
const { chromium } = require('playwright');
const path = require('node:path');
const assert = require('node:assert/strict');
const { pathToFileURL } = require('node:url');
const posts = require('../posts_meta.json');
const artwork = id => pathToFileURL(path.resolve(__dirname, '../docs',
  posts.find(p => String(p.id) === String(id)).filename)).href;

(async () => {
  const browser = await chromium.launch(process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : {});
  try {
    const page = await browser.newPage({ viewport: {width: 1360, height: 900}, reducedMotion: 'reduce' });
    page.setDefaultTimeout(5000);
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    await page.route('**/*', route => route.request().url().startsWith('file:') ? route.continue() : route.abort());
    await page.addInitScript(() => localStorage.setItem('consent-metrika', 'no'));
    await page.goto(artwork(661));
    assert.equal(await page.textContent('h1'), 'Акведук в Марли');
    assert.match(await page.textContent('.work-original'), /Aqueduc de Marly/);
    assert.ok(await page.locator('.work-artist a').isVisible());
    assert.match(await page.getAttribute('.painting', 'srcset'), /images\/thumbs\/.+\d+w, /);
    assert.equal(await page.locator('.palette-swatch').count(), 5);
    const color = await page.locator('.palette-swatch').first().getAttribute('data-color');
    assert.match(color, /^#[0-9a-f]{6}$/);
    await page.locator('.palette-swatch').first().click();
    assert.ok((await page.textContent('#color-palette output')).includes(color));

    assert.equal(await page.locator('.visual-near .near-card:visible').count(), 6);
    await page.click('[aria-controls="related-collection"]');
    assert.ok(await page.locator('.near .near-card').first().isVisible());
    await page.click('[aria-controls="work-scale"]');
    assert.equal(await page.getAttribute('.work-scale rect', 'width'), '81.3');
    assert.equal(await page.getAttribute('.work-scale rect', 'height'), '54.3');
    await page.focus('#work-height');
    await page.keyboard.press('ArrowRight');
    assert.equal(await page.textContent('.scale-controls output'), '171 см');
    await page.reload();
    await page.click('[aria-controls="work-scale"]');
    assert.equal(await page.inputValue('#work-height'), '171');
    assert.equal(await page.textContent('.scale-controls output'), '171 см');
    assert.match(await page.getAttribute('.work-scale svg', 'aria-label'), /171 см$/);
    await page.focus('[aria-controls="work-scale"]');
    await page.keyboard.press('End');
    assert.equal(page.url(), artwork(661));
    assert.ok(await page.isVisible('#work-post'));
    assert.ok(await page.isVisible('.tg-post'));
    await page.click('[aria-controls="work-sources"]');
    assert.ok(await page.locator('.source-list a').first().isVisible());
    await page.click('.work-topics a[href$="topic-bridges"]');
    await page.waitForSelector('[data-topic="bridges"][aria-pressed=true]');
    assert.equal(Number(await page.textContent('#gallery-total')),
      await page.locator('#cards [data-topics~="bridges"]').count());
    await page.click('[data-topic=""]');
    assert.ok(!page.url().includes('topic-bridges'));

    for (const id of [217, 421, 660, 661, 269]) {
      await page.goto(artwork(id));
      for (const width of [320, 390, 768, 1024, 1440]) {
        await page.setViewportSize({width, height: 820});
        assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), id + ' / ' + width);
      }
      if (id === 217) assert.equal(await page.locator('.painting-link').count(), 2);
      if (id === 269) assert.equal(await page.locator('.work-scale').count(), 0);
    }
    assert.deepEqual(errors, []);
    console.log('OK: карточки, масштаб, палитра, рекомендации, темы и мобильная вёрстка');
  } finally {
    await browser.close();
  }
})().catch(err => { console.error(err); process.exitCode = 1; });
