window.createAgenda = function (items, state, show, fits) {
  const panel = document.querySelector('#agenda');
  const box = panel.querySelector('details');
  const grid = panel.querySelector('.agenda-days');
  const date = document.querySelector('#afisha-date');
  const monthly = panel.querySelector('strong');
  const flags = new Set();
  const iso = d => [d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-');
  const now = new Date();
  const month = new Date(now.getFullYear(), now.getMonth(), 1);
  const sunday = new Date(now);
  sunday.setDate(now.getDate()+(7-now.getDay())%7);
  const last = iso(sunday), today = iso(now);
  let favorites = new Set(), likes = {};
  function refresh() {
    favorites = new Set(window.OPAArtPassport?.read().artists || []);
    try {likes=JSON.parse(localStorage.getItem('likes')||'{}')||{};} catch (_) {likes={};}
    if (flags.has('taste')) show();
  }
  refresh();
  window.addEventListener('opa:passport-change',refresh);
  window.addEventListener('storage',refresh);
  window.addEventListener('pageshow',refresh);
  function matches(li) {
    const d = li.dataset;
    if (flags.has('free') && !d.free) return false;
    if (flags.has('end') && (d.end<today || d.end>last)) return false;
    if (flags.has('taste') && !(d.follow||'').split(' ').some(k=>favorites.has(k) || likes[k])) return false;
    return true;
  }
  function draw() {
    if (!box.open) return;
    monthly.textContent=month.toLocaleDateString('ru',{month:'long',year:'numeric'});
    const nodes = document.createDocumentFragment();
    for(const text of ['Пн','Вт','Ср','Чт','Пт','Сб','Вс']) {
      const span=document.createElement('span');
      span.textContent=text;
      nodes.append(span);
    }
    const test={...state,status:'all',closing:'all',opening:'all',archiveYear:'all',favoritesOnly:state.status==='favorites'||state.favoritesOnly};
    const pool=items.filter(li=>fits(li,test));
    for (let d=new Date(month);d.getMonth()===month.getMonth();d.setDate(d.getDate()+1)) {
      const key=iso(d);
      const n=pool.filter(li=>li.dataset.start<=key && li.dataset.end>=key).length;
      const button=document.createElement('button');
      button.type='button';
      if(d.getDate()===1) button.style.gridColumnStart=(d.getDay()||7);
      button.textContent=d.getDate();
      const count=document.createElement('small');
      count.textContent=n;
      button.append(count);
      button.disabled=!n;
      button.setAttribute('aria-label',key+' · выставок '+n);
      button.setAttribute('aria-pressed',String(state.date===key));
      if(key===today) button.setAttribute('aria-current','date');
      button.onclick=()=>{
        const liked=state.status==='favorites'||state.favoritesOnly;
        date.value=key;
        date.dispatchEvent(new Event('change',{bubbles:true}));
        if (liked) {state.favoritesOnly=true;show();}
      };
      nodes.append(button);
    }
    grid.replaceChildren(nodes);
  }
  box.ontoggle=draw;
  panel.querySelectorAll('[data-month]').forEach(b=>b.onclick=()=>{
    month.setMonth(month.getMonth()+Number(b.dataset.month));draw();
  });
  // Не показываем устаревшие автоматические отметки, если сайт долго не пересобирали.
  for (const li of items) {
    if (!li.dataset.checked) continue;
    const days=(Date.parse(today)-Date.parse(li.dataset.checked))/86400000;
    if (!(days>=0 && days<7)) {
      delete li.dataset.free;
      li.querySelector('.admission')?.remove();
    }
  }
  const filters=panel.querySelectorAll('[data-extra]');
  for(const b of filters) {
    const k=b.dataset.extra;
    if(k==='free' && !items.some(li=>li.dataset.free)) {
      b.disabled=true;
      b.title='Пока нет подтверждённых данных о бесплатном входе';
      b.textContent='Бесплатно · нет данных';
    }
    b.onclick=()=>{
      if (!flags.delete(k)) {
        flags.add(k);
        if(k==='end') {state.status='all';state.closing=state.opening='all';}
      }
      b.setAttribute('aria-pressed',String(flags.has(k)));
      show();
    };
  }
  function clear(){flags.clear();filters.forEach(b=>b.setAttribute('aria-pressed','false'));}
  function save(li) {
    const text = s=>s.replace(/\\/g,'\\\\').replace(/\r\n?|\n/g,'\\n').replace(/[,;]/g,'\\$&');
    const end=new Date(li.dataset.end+'T00:00:00Z');
    end.setUTCDate(end.getUTCDate()+1);
    const anchor=li.querySelector('.afisha-title a');
    const encoder=new TextEncoder();
    function fold(line) {
      let out='',length=0;
      for(const char of line) {
        const bytes=encoder.encode(char).length;
        if(length+bytes>75){out+='\r\n ';length=1;}
        out+=char;length+=bytes;
      }
      return out;
    }
    const lines=['BEGIN:VCALENDAR','VERSION:2.0','PRODID:-//Old Picture Art//Exhibitions//RU',
      'BEGIN:VEVENT','UID:'+encodeURIComponent(li.id)+'@oldpictureart.ru',
      'DTSTAMP:'+new Date().toISOString().replace(/[-:]/g,'').slice(0,15)+'Z',
      'DTSTART;VALUE=DATE:'+li.dataset.start.replaceAll('-',''),
      'DTEND;VALUE=DATE:'+end.toISOString().slice(0,10).replaceAll('-',''),
      'SUMMARY:'+text(anchor.textContent),'LOCATION:'+text(li.querySelector('.afisha-place').textContent),
      'URL:'+anchor.href,'TRANSP:TRANSPARENT','END:VEVENT','END:VCALENDAR',''];
    const a=document.createElement('a');
    a.href=URL.createObjectURL(new Blob([lines.map(fold).join('\r\n')],{type:'text/calendar;charset=utf-8'}));
    a.download='exhibition-'+li.dataset.start+'.ics';
    a.click();
    setTimeout(()=>URL.revokeObjectURL(a.href),60000);
  }
  let loading=false;
  function update(){
    draw();
    const tips=[];
    if (flags.has('taste')) tips.push('По художникам из арт-паспорта и любимых картин.');
    if (flags.has('free')) {
      const other = state.reg==='russia'?'world':'russia';
      const count = document.querySelector('.afisha-switch [data-region="'+other+'"] .visit-count');
      if (!items.some(li=>!li.hidden) && Number(count?.textContent)>0) {
        tips.push('Бесплатные выставки есть в разделе «'+(other==='world'?'Мир':'Россия')+'».');
      } else tips.push('Только подтверждённый свободный вход. Перед поездкой проверьте условия на сайте выставки.');
    }
    panel.querySelector('output').textContent=tips.join(' ');
    for(const li of items) {
      if(li.hidden) continue;
      if (!li.querySelector('.save-date')) {
        const btn=document.createElement('button');
        btn.className='save-date';btn.type='button';btn.textContent='В календарь · .ics';
        btn.onclick=()=>save(li);
        li.querySelector('.afisha-dates').append(btn);
      }
      const holder=li.querySelector('[data-archive-details]');
      if (!holder) continue;
      if (window.OPA_ARCHIVE) {
        holder.innerHTML=window.OPA_ARCHIVE[li.id]||'';
        holder.removeAttribute('data-archive-details');
      } else if(!loading) {
        loading=true;
        const script=document.createElement('script');
        script.src=panel.dataset.archive;
        script.onload=update;
        script.onerror=()=>{loading=false;panel.querySelector('output').textContent='Подробности архива не загрузились. Повторите выбор.';};
        document.head.append(script);
      }
    }
  }
  return {matches,clear,update};
};
