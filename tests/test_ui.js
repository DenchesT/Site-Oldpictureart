const { chromium } = require('playwright');
const D=require('path').join(__dirname, '..', 'docs');
const f=n=>'file://'+D+'/'+encodeURIComponent(n).replace(/%2F/g,'/');
const R=[]; const ok=(n,c,e)=>R.push({n,p:!!c,e:e||''});

// Свой браузер можно указать переменной CHROME_PATH — пригодится,
// если Playwright не скачивал Chromium, а системный уже есть.
const LAUNCH = process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : {};
(async()=>{
  const b=await chromium.launch(LAUNCH);
  for (const theme of ['light','dark']) {
    const ctx=await b.newContext({viewport:{width:1440,height:900}});
    const p=await ctx.newPage();
    await p.addInitScript(t=>{try{localStorage.setItem('theme',t)}catch(e){}}, theme);
    await p.goto(f('index.html')); await p.waitForTimeout(800);

    // У скрытых полей нет размеров. Измеряем их в открытом разделе.
    const years = p.locator('#sidebar button.icon-decades');
    await years.click();
    await p.locator('#year-from').waitFor({state:'visible'});
    // селекты нарисованы нами, а не системой
    for (const id of ['sort','year-from','year-to']) {
      const st = await p.evaluate(i=>{const e=document.getElementById(i);const c=getComputedStyle(e);
        return {ap:c.appearance, ff:c.fontFamily.split(',')[0], br:c.borderRadius, bi:c.backgroundImage.slice(0,20)};}, id);
      ok(`${theme}: #${id} не системный`, st.ap==='none', st.ap);
      ok(`${theme}: #${id} набран PT Sans`, /PT Sans/.test(st.ff), st.ff);
      ok(`${theme}: #${id} с прямыми углами`, st.br==='2px', st.br);
      ok(`${theme}: #${id} со своим шевроном`, st.bi.startsWith('url('), st.bi);
    }
    // выпадающий список следует теме
    const cs = await p.evaluate(()=>getComputedStyle(document.documentElement).colorScheme);
    ok(`${theme}: color-scheme выставлен`, cs.includes(theme), cs);

    // единая высота элементов управления
    const hs = await p.evaluate(()=>['sort','year-from','year-to'].map(i=>Math.round(document.getElementById(i).getBoundingClientRect().height))
      .concat([Math.round(document.querySelector('.view-switch').getBoundingClientRect().height)]));
    ok(`${theme}: элементы управления одной высоты`, hs[0]>0 && new Set(hs).size===1, hs.join('/'));
    await years.click();

    // подписи разделов сайдбара выровнены по левому краю
    // Скрытые разделы (например «Популярное», пока отметок нет) не в счёт:
    // у невидимого элемента координаты нулевые.
    const rows = await p.evaluate(()=>[...document.querySelectorAll('.sidebar-title')]
      .filter(t=>t.offsetParent !== null).map(t=>{
        const label=document.createRange();
        label.selectNodeContents(t.firstChild);
        return {left:Math.round(label.getBoundingClientRect().left), align:getComputedStyle(t).alignItems};
      }));
    ok(`${theme}: подписи разделов начинаются на одной линии`, new Set(rows.map(r=>r.left)).size===1);
    ok(`${theme}: значки и подписи выровнены по центру`, rows.every(r=>r.align==='center'));
    const instant = await p.evaluate(()=>{
      const button=document.querySelector('#sidebar button.icon-artists');
      const panel=button.nextElementSibling;
      button.click();
      const fits=panel.clientHeight>0 && panel.scrollHeight<=panel.clientHeight+1;
      button.click();
      return fits && !panel.getClientRects().length;
    });
    ok(`${theme}: длинный список раскрывается и закрывается сразу`, instant);

    // кольцо прогресса не пропадает при наведении
    await p.click('#view-list');
    await p.evaluate(()=>window.scrollTo(0, document.documentElement.scrollHeight*0.5));
    await p.waitForTimeout(600);
    const before = await p.evaluate(()=>getComputedStyle(document.querySelector('.scroll-top')).backgroundImage);
    await p.locator('.scroll-top').hover(); await p.waitForTimeout(300);
    const after = await p.evaluate(()=>getComputedStyle(document.querySelector('.scroll-top')).backgroundImage);
    // процент мог измениться, пока догружались картинки, — сравниваем тип фона
    ok(`${theme}: кольцо остаётся при наведении`,
       before.includes('conic-gradient') && after.includes('conic-gradient'),
       after.slice(0, 28));
    ok(`${theme}: одно правило .scroll-top`, (await p.evaluate(()=>getComputedStyle(document.querySelector('.scroll-top')).display))==='grid');
    await ctx.close();
  }

  // версия у стилей — чтобы браузер не держал старый файл
  {
    const ctx=await b.newContext(); const p=await ctx.newPage();
    await p.goto(f('index.html')); await p.waitForTimeout(300);
    const href = await p.evaluate(()=>document.querySelector('link[href*="style.css"]').getAttribute('href'));
    ok('у стилей есть версия в адресе', /^style\.css\?v=[a-f0-9]{8}$/.test(href), href);
    await ctx.close();
  }
  await b.close();
  const bad=R.filter(r=>!r.p);
  console.log('\n===== ВНЕШНИЙ ВИД УПРАВЛЕНИЯ =====');
  R.forEach(r=>console.log(`${r.p?'OK  ':'FAIL'}  ${r.n}${r.e?'  — '+r.e:''}`));
  console.log(`\nВсего: ${R.length}, провалено: ${bad.length}`);
  process.exit(bad.length?1:0);
})();
