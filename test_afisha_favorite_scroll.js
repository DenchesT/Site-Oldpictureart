// Проверка на настоящем docs/afisha.html в Playwright.
// После python rebuild_pages.py --offline: node test_afisha_favorite_scroll.js
'use strict';
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const { pathToFileURL } = require('node:url');
const path = require('path');
const fs = require('fs');

const target = path.resolve(__dirname, 'docs', 'afisha.html');
if (!fs.existsSync(target)) {
  console.error('Не найден docs/afisha.html. Сначала запустите python rebuild_pages.py --offline');
  process.exit(2);
}
const url = pathToFileURL(target).href;

async function checkMobileFilters(page) {
  const toggle = page.locator('#afisha-mobile-filter-toggle');
  const summary = page.locator('#afisha-more-filters > summary');
  const closing = page.locator('#afisha-closing');
  const venue = page.locator('#afisha-venue');
  await page.waitForSelector('#afisha-more-filters[open]', {state: 'attached'});
  assert.equal(await summary.isVisible(), false);
  assert.equal(await closing.isVisible(), false);
  await toggle.click();
  assert.equal(await toggle.getAttribute('aria-expanded'), 'true');
  assert.equal(await venue.isVisible(), true);
  assert.equal(await closing.isVisible(), true);
  assert.equal(await summary.isVisible(), false);
  assert.equal(await page.locator('#afisha-sort').isVisible(), true);
  assert.equal(await page.locator('.afisha-status-switch').isVisible(), true);
  await toggle.click();
  assert.equal(await closing.isVisible(), false);
  assert.equal(await venue.isVisible(), false);

  // Changing the breakpoint should restore the desktop accordion state.
  const desktop = {width:1050, height:860};
  await page.setViewportSize(desktop);
  await page.waitForSelector('#afisha-more-filters:not([open])');
  await summary.click();
  assert.equal(await closing.isVisible(), true);
  await page.setViewportSize({width:390, height:844});
  await page.waitForSelector('#afisha-more-filters[data-opa-mobile-detail]', {state: 'attached'});
  assert.equal(await summary.isVisible(), false);
  await page.setViewportSize(desktop);
  await page.waitForSelector('#afisha-more-filters:not([data-opa-mobile-detail])[open]');
  assert.equal(await closing.isVisible(), true);
  console.log('OK: единый фильтр на телефоне и восстановление состояния на компьютере');
}

(async function () {
  const opt = process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : {};
  const browser = await chromium.launch(opt);
  try {
    for (const width of [390, 1366]) {
      const ctx = await browser.newContext({viewport:{width,height:844}});
      await ctx.route(/^https?:/, route => route.abort());
      const page = await ctx.newPage();
      try {
        await page.goto(url, {waitUntil:'domcontentloaded'});
        await page.waitForFunction(() => document.querySelectorAll('.afisha-item[data-phase]').length > 20);
        if (width === 390) {
          await checkMobileFilters(page);
          await page.setViewportSize({width,height:844});
        }
        await page.locator('.afisha-status-switch [data-status="all"]').click();
        const rows = page.locator('.afisha-item:not([hidden])');
        const count = await rows.count();
        if (count < 20) throw new Error(`Недостаточно выставок для теста: ${count}`);
        const star = rows.nth(Math.min(30, count - 2)).locator('.afisha-favorite');
        await star.scrollIntoViewIfNeeded();
        // После большого прыжка content-visibility уточняет высоту строк.
        // Замеряем действие звёздочки, когда прокрутка до неё уже закончилась.
        await star.evaluate(async el => {
          let previous, stable = 0;
          for (let frame = 0; frame < 30; frame++) {
            await new Promise(resolve => requestAnimationFrame(resolve));
            const rect = el.getBoundingClientRect();
            const position = [window.scrollY, rect.top].join('/');
            stable = position === previous ? stable + 1 : 0;
            if (stable >= 2 && rect.top >= 0 && rect.bottom <= innerHeight) return;
            previous = position;
          }
          throw new Error('Прокрутка не остановилась на выбранной выставке');
        });
        const before = await star.evaluate(el => ({scroll:window.scrollY, top:el.getBoundingClientRect().top,
          pressed:el.getAttribute('aria-pressed')}));
        if (before.scroll < 100) throw new Error('Тест не удалось прокрутить до удалённой выставки');
        await star.click();
        await page.waitForTimeout(150);
        const after = await star.evaluate(el => ({scroll:window.scrollY, top:el.getBoundingClientRect().top,
          pressed:el.getAttribute('aria-pressed')}));
        if (before.pressed === after.pressed) throw new Error('Звёздочка не изменила состояние');
        const shift = Math.abs(after.top - before.top);
        const scrollShift = Math.abs(after.scroll - before.scroll);
        if (shift > 8 || scrollShift > 32 || after.scroll < 100) throw new Error(`Позиция изменилась: y=${scrollShift}, top=${shift}`);
        console.log(`OK ${width}px: отметка сохранена, позиция выставки на экране не изменилась`);
      } finally {
        await ctx.close();
      }
    }
  } finally { await browser.close(); }
})().catch(e => { console.error('FAIL:', e.message); process.exitCode = 1; });
