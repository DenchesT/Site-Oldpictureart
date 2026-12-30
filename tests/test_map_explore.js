'use strict';
const assert = require('node:assert/strict');
const path = require('node:path');
const {pathToFileURL} = require('node:url');
const {chromium} = require('playwright');

async function run() {
  const browser = await chromium.launch(process.env.CHROME_PATH ? {executablePath:process.env.CHROME_PATH} : {});
  try {
    const page = await browser.newPage({viewport:{width:1280,height:840},reducedMotion:'reduce',hasTouch:true});
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    page.setDefaultTimeout(5000);
    await page.route('**/*',r => r.request().url().startsWith('file:') ? r.continue() : r.abort());
    await page.addInitScript(() => {
      localStorage.setItem('consent-metrika','no');
      Object.defineProperty(navigator,'geolocation',{value:{
        getCurrentPosition(ok,fail) { window.geoRequest = {ok,fail}; }
      }});
    });
    const url = file => pathToFileURL(path.resolve(__dirname,'../docs',file)).href;
    await page.goto(url('museums.html'));
    const visible = page.locator('.museum-card:not([hidden])');
    const total = await visible.count();
    assert.ok(total > 2);
    assert.equal(await page.evaluate(()=>!!window.geoRequest),false);
    const first = await page.evaluate(() => {
      const m = MUSEUMS.find(m=>m.count && !m.approx);
      const card = document.getElementById('museum-'+m.id);
      map.setView([m.lat,m.lon],14,{animate:false});
      return {...m,key:card.dataset.passport,work:card.dataset.works.split(' ')[0]};
    });
    const filter = name => page.locator('[data-filter="'+name+'"]').click();
    const card = page.locator('#museum-'+first.id);
    await page.click('#map-here');
    const regional = await visible.count();
    assert.ok(regional > 0 && regional < total);
    assert.ok(await page.evaluate(()=>MUSEUMS.every(m=>
      map.getBounds().contains([m.lat,m.lon]) === clusterGroup.hasLayer(markers[m.id]))));
    await page.evaluate(()=>map.setView([0,0],14,{animate:false}));
    assert.equal(await visible.count(),regional,'a pan alone does not redraw the list');
    await page.click('#map-here');
    assert.equal(await visible.count(),0);
    await page.click('#map-anywhere');
    assert.equal(await visible.count(),total);
    console.log('OK search in area, marker sync, refresh and reset');

    // Fixed local date lets us exercise both endpoints even after the shows close.
    const fixture = await page.evaluate(() => Object.entries(MAP_EVENTS).find(([id])=>!!markers[id]));
    assert.ok(fixture);
    const [museum,[event]] = fixture;
    for (const date of [event.start,event.end]) {
      await page.clock.setFixedTime(new Date(date+'T12:00:00'));
      await page.evaluate(()=>window.dispatchEvent(new Event('pageshow')));
      await filter('shows');
      assert.ok(await page.locator('#museum-'+museum+' .map-events').isVisible());
      assert.ok(await page.evaluate(()=>[...document.querySelectorAll('.museum-card:not([hidden])')]
        .every(c=>c.querySelector('.map-events a[href^="afisha.html#"]'))));
      assert.ok(await page.evaluate(id=>markers[id].options.icon.options.className.includes('has-shows'),museum));
      await filter('shows');
    }
    await page.clock.setFixedTime(new Date('2099-12-31T12:00:00'));
    await page.evaluate(()=>window.dispatchEvent(new Event('pageshow')));
    await filter('shows');
    assert.equal(await visible.count(),0);
    await filter('shows');
    console.log('OK exhibitions, first/last day, expiry and links');

    await filter('been');
    assert.equal(await visible.count(),0,'author visits do not count as my visits');
    await filter('been');
    await card.locator('[data-mark="museumPlans"]').click();
    await filter('want');
    assert.equal(await visible.count(),1);
    await page.goto(url('passport.html')+'#museums');
    assert.ok(await page.getByText('Убрать из планов',{exact:true}).isVisible());
    assert.equal(await page.evaluate(()=>OPAArtPassport.read().museums.length),0);
    await page.goto(url('museums.html'));
    await filter('want');
    assert.equal(await visible.count(),1);
    await page.evaluate(({key,work})=>{
      const state=OPAArtPassport.read();
      state.visits.push({id:'day1',museum:key});
      localStorage.setItem('likes',JSON.stringify({[work]:true}));
      OPAArtPassport.write(state);
    },first);
    await filter('been');await filter('liked');
    assert.equal(await visible.count(),1);
    await page.click('#map-reset');
    await filter('liked');
    assert.equal(await visible.count(),1);
    await filter('liked');
    assert.equal(await visible.count(),total);
    console.log('OK plans in passport, personal visits, likes, combined filters');

    await page.click('#map-near');
    await page.evaluate(()=>geoRequest.fail({code:1}));
    assert.match(await page.locator('#map-notice').innerText(),/Нет доступа/);
    await page.click('#map-near');
    await page.click('#map-reset');
    await page.evaluate(()=>geoRequest.ok({coords:{latitude:0,longitude:0}}));
    assert.equal(await page.locator('.map-distance').count(),0);
    await page.click('#map-near');
    await page.evaluate(m=>geoRequest.ok({coords:{latitude:m.lat,longitude:m.lon}}),first);
    assert.equal(await visible.first().getAttribute('data-distance'),'0');
    assert.equal(await page.locator('#museum-sort').inputValue(),'distance');
    assert.equal(await page.locator('.museum-card[data-mapped="0"]:not([hidden])').count(),0);
    const dest = await card.locator('.map-route').getAttribute('href');
    assert.equal(new URL(dest).searchParams.get('rtext'),'~'+first.lat+','+first.lon);
    await page.click('#map-near');
    assert.equal(await visible.count(),total);
    assert.equal(await page.locator('.map-distance').count(),0);
    console.log('OK location denied, cancelled, nearest first, destination-only route');

    // The map closes any open sheet on a breakpoint change. Let that event
    // finish before simulating a marker click in the mobile layout.
    await page.evaluate(() => {
      const mq = matchMedia('(max-width: 1000px)');
      window.mobileLayoutReady = new Promise(resolve => {
        mq.addEventListener('change', () => resolve(mq.matches), {once:true});
      });
    });
    await page.setViewportSize({width:360,height:720});
    await page.waitForFunction(async () => await window.mobileLayoutReady);
    await page.evaluate(id=>markers[id].fire('click'),first.id);
    const sheet=page.locator('#museum-sheet[open]');
    assert.ok(await sheet.isVisible());
    assert.equal(await sheet.locator('h2').textContent(),first.name);
    assert.ok(await sheet.locator('.museum-thumb img').count()>0);
    assert.equal(await sheet.locator('.map-route').getAttribute('href'),dest);
    await sheet.locator('[data-mark="museumPlans"]').click();
    assert.equal(await card.locator('[data-mark="museumPlans"]').getAttribute('aria-pressed'),'false');
    const bar=await sheet.locator('.sheet-bar').boundingBox();
    const cdp=await page.context().newCDPSession(page);
    for(const dy of [0,45,95,null]) await cdp.send('Input.dispatchTouchEvent',{
      type:dy===null?'touchEnd':dy?'touchMove':'touchStart',
      touchPoints:dy===null?[]:[{x:160,y:bar.y+18+dy}]
    });
    await sheet.waitFor({state:'hidden'});
    assert.deepEqual(errors,[]);
    console.log('OK mobile sheet, photos, actions, close with swipe');
  } finally { await browser.close(); }
}
run().catch(e=>{console.error(e);process.exitCode=1;});
