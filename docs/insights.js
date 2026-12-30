/* Сводка только в браузере. В открытку попадают числа, без дат, мест и заметок. */
window.passportInsights = function (panel, data, d, likes) {
  const section = document.createElement('section');
  section.className = 'passport-insights ym-hide-content';
  section.innerHTML = '<h2 class="passport-section-title">Моё собрание</h2><p></p><progress></progress>'+
    '<h3>Итоги посещений</h3><select aria-label="Год итогов"><option value="">За всё время</option></select>'+
    '<p aria-live="polite"></p><button type="button">Скачать открытку</button> <button type="button">Поделиться</button><output></output>';
  panel.append(section);
  const known = new Set(d.originals.concat(d.sightings.map(s=>s.work)));
  const count = data.works.filter(w=>known.has(w.id)).length;
  const fraction = count/Math.max(1,data.works.length);
  const percent = fraction.toLocaleString('ru',{style:'percent',maximumFractionDigits:1});
  const p = section.querySelectorAll('p');
  p[0].textContent='Увидено в оригинале · '+count+' из '+data.works.length+' ('+percent+')';
  section.querySelector('progress').value=fraction;
  const years=section.querySelector('select');
  const output=section.querySelector('output');
  const [save,share]=section.querySelectorAll('button');
  const museums = new Map(data.museums.map(m=>[m.id,m]));
  const rows = [...d.visits,...d.sightings];
  for(const year of [...new Set(rows.map(v=>v.date?.slice(0,4)).filter(Boolean))].sort().reverse())
    years.add(new Option(year,year));
  let summary;
  function refresh() {
    const chosen = row=>!years.value || row.date?.startsWith(years.value);
    const visits=d.visits.filter(chosen);
    const places=new Set(visits.map(v=>v.museum));
    const cities=new Set([...places].map(id=>museums.get(id)?.city).filter(Boolean));
    const originals=new Set(d.sightings.filter(chosen).map(v=>v.work));
    summary=[['Посещений',visits.length],['Музеев',places.size],['Городов',cities.size],['Оригиналов в дневнике',originals.size]];
    p[1].textContent=summary.map(([k,n])=>k+' — '+n).join(' · ');
    output.textContent='';
  }
  refresh();
  years.onchange=refresh;
  function card() {
    const canvas=document.createElement('canvas');
    canvas.width=1080;canvas.height=1350;
    const c=canvas.getContext('2d');
    c.fillStyle='#192f4a'; c.fillRect(0,0,1080,1350);
    c.strokeStyle='#cfae73'; c.lineWidth=3;c.strokeRect(45,45,990,1260);
    function line(s,y,size,color='#fffbf0',family='Georgia,serif'){
      c.fillStyle=color;c.font=size+'px '+family;c.textAlign='center';c.fillText(s,540,y,900);
    }
    line('O L D   P I C T U R E   A R T',156,34,'#e5bf7d','sans-serif');
    line(years.value?'Мой '+years.value+' год':'Мой арт-паспорт',315,86);
    line('◆',410,38,'#e5bf7d');
    summary.forEach(([key,n],i)=>{line(key+'   ·   '+n,540+i*124,57);});
    line('Галерея за всё время',1040,39,'#e5bf7d');
    line('Увидено '+percent+'   ·   В избранном '+data.works.filter(w=>likes[w.id]).length,1112,44);
    line('oldpictureart.ru',1230,37,'#e5bf7d','sans-serif');
    return new Promise(resolve=>canvas.toBlob(resolve,'image/png'));
  }
  async function send(useShare) {
    output.textContent='';
    const blob=await card();
    if (!blob) {output.textContent='Не удалось создать открытку.';return;}
    const name='art-passport-'+(years.value||'all')+'.png';
    if (useShare && navigator.canShare && window.File) {
      const files=[new File([blob],name,{type:'image/png'})];
      if (navigator.canShare({files})) {
        try {await navigator.share({files,title:'Мой арт-паспорт'});return;}
        catch(e){if(e.name==='AbortError') return;}
      }
    }
    const a=document.createElement('a');
    a.download=name;a.href=URL.createObjectURL(blob);a.click();
    setTimeout(()=>URL.revokeObjectURL(a.href),60000);
    output.textContent='PNG можно отправить в Telegram как фотографию.';
  }
  save.onclick=()=>send(false);
  share.onclick=()=>send(true);
};
