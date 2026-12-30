/* Сценарий загружается с главной, индекс — только при обращении к подбору. */
(() => {
  const box = document.querySelector('#discovery');
  if (!box) return;
  const form = box.querySelector('form'), status = box.querySelector('output');
  const words = [
    'утр рассвет восход', 'день днев полден', 'вечер закат сумерк', 'ноч лун',
    'солн ясн', 'облач пасмур туч', 'дожд мокр', 'снег снеж', 'туман дымк',
    'спокой умиротвор тих', 'радост весел счастлив', 'груст меланх тоска одинок', 'драмат тревож гроз',
    'деревн сел изб домик', 'зим мороз', 'весн весен', 'лето летн', 'осен',
    'лес деревь рощ', 'морск море волн', 'рек озер вод', 'горн горы горах', 'город улиц',
    'портрет человек люд', 'цвет', 'лошад конь коня', 'лодк корабл парус', 'мост', 'церк храм собор',
    'интерьер комнат', 'дет ребен', 'сад парк', 'поле поля луг', 'натюрморт'
  ];
  const labels = ['Утро','День','Вечер','Ночь','Солнце','Облачность','Дождь','Снег','Туман',
    'Покой','Радость','Грусть','Драматизм'];
  for (const [select, start, end] of [[form.time,0,4],[form.weather,4,9],[form.mood,9,13]]) {
    for(let i=start;i<end;i++) select.add(new Option(labels[i],i));
  }
  let loading, selected = null, serial = 0;
  function load() {
    if (window.OPA_DISCOVERY) return Promise.resolve(window.OPA_DISCOVERY);
    if (!loading) loading = new Promise((resolve,reject) => {
      const script = document.createElement('script');
      script.onload = () => window.OPA_DISCOVERY ? resolve(window.OPA_DISCOVERY) : reject();
      script.onerror = reject;
      script.src = box.dataset.index;
      document.head.append(script);
    }).catch(() => { loading = null; throw Error('Индекс пока недоступен. Попробуйте позже.'); });
    return loading;
  }
  function vector(row) {
    if (!row.vector) row.vector = Int8Array.from(atob(row.v), c=>c.charCodeAt(0));
    return row.vector;
  }
  const dot = (a,b) => a.reduce((s,x,i)=>s+x*b[i],0);
  function affinity(examples) {
    const center = new Float64Array(512);
    for(const [row,weight] of examples) vector(row).forEach((x,i)=>center[i]+=weight*x);
    return row => dot(vector(row),center)/Math.max(1,Math.sqrt(dot(vector(row),vector(row))));
  }
  async function photoScores(file,rows) {
    if (!file || file.size > 20000000) throw Error('Выберите изображение до 20 МБ.');
    const canvas = document.createElement('canvas');
    canvas.width = canvas.height = 8;
    const ctx = canvas.getContext('2d');
    const bitmap = await createImageBitmap(file,{resizeWidth:8,resizeHeight:8,resizeQuality:'high'})
      .catch(()=>{throw Error('Не удалось прочитать изображение. Попробуйте JPEG или PNG.');});
    ctx.drawImage(bitmap,0,0,8,8);
    bitmap.close();
    const pixels = ctx.getImageData(0,0,8,8).data.filter((_,i)=>i%4!==3);
    const distance = row => Math.sqrt([...atob(row.rgb)].reduce((s,c,i)=>s+(c.charCodeAt(0)-pixels[i])**2,0)/192);
    const distances = new Map(rows.map(row=>[row,distance(row)]));
    const anchors = rows.slice().sort((a,b)=>distances.get(a)-distances.get(b)).slice(0,5);
    // Аппроксимация в пространстве CLIP через пять ближайших палитр и композиций.
    const semantic = affinity(anchors.map(row=>[row,1/(5+distances.get(row))**2]));
    const scale = Math.max(.001,semantic(anchors[0]));
    return row => 1/(12+distances.get(row)) + .014*semantic(row)/scale;
  }
  async function run(mode) {
    const ticket = ++serial;
    status.textContent = 'Подбираем картины…';
    try {
      const data = await load();
      const entries = ORDER.map(c=>[c.dataset.postId,data[c.dataset.postId]]).filter(([,row])=>row);
      const tags = [form.time,form.weather,form.mood].map(s=>s.value).filter(Boolean).map(Number);
      let score, limit = 24;
      if (mode === 'photo') score = await photoScores(form.photo.files[0],entries.map(e=>e[1]));
      else if (mode === 'likes') {
        const liked = readLocalLikes();
        const seeds = entries.filter(([id])=>liked[id]).map(([,row])=>[row,1]);
        if (!seeds.length) throw Error('Сначала отметьте сердечком хотя бы одну картину.');
        const taste = affinity(seeds);
        score = (row,id) => liked[id] ? null : taste(row);
      } else {
        const tokens = form.scene.value.toLowerCase().replaceAll('ё','е').split(/[^а-я]+/);
        const keys = words.map((w,i)=>w.split(' ').some(k=>tokens.some(t=>t.startsWith(k))) ? i : -1).filter(i=>i>=0);
        if (!keys.length && !tags.length) throw Error('Опишите сюжет, например «зимний вечер в деревне», или выберите параметры.');
        if (!keys.length) limit = entries.length;
        score = row => keys.reduce((s,k)=>s+row.z[k],0);
      }
      if (ticket !== serial) return;
      const best = entries.filter(([,row])=>tags.every(k=>row.tags.includes(k)))
        .map(([id,row])=>[id,score(row,id)]).filter(e=>e[1]!=null).sort((a,b)=>b[1]-a[1]).slice(0,limit);
      selected = new Map(best);
      status.textContent = best.length ? 'Подборка по сходству · ' + best.length + '. Учитываются фильтры галереи.' : 'Нет совпадений. Смягчите условия.';
      sortCards('discovery');
      applyFilters();
    } catch (e) { if (ticket===serial) status.textContent=e.message; }
  }
  window.artSelection = {
    has:id=>!selected || selected.has(id),
    active:()=>selected!==null,
    rank:id=>selected?.get(id) ?? -Infinity,
    clear() {
      serial++;
      selected=null;
      form.reset();
      status.textContent='';
      sortCards(document.querySelector('#sort').value);
    }
  };
  form.onsubmit = e=>{e.preventDefault();run('scene');};
  form.photo.onchange = ()=>{if(form.photo.files.length)run('photo');};
  form.querySelector('[data-taste]').onclick = ()=>run('likes');
  form.querySelector('[data-clear]').onclick = ()=>{window.artSelection.clear();applyFilters();};
})();
