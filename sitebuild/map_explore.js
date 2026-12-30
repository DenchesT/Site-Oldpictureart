// Карта собраний. В HTML попадают только данные открытого каталога.
const explore = (function () {
  'use strict';
  const byId = id => document.getElementById(id);
  const cardOf = m => byId('museum-' + m.id);
  const places = new Map(MUSEUMS.map(m => [m.id, m]));
  const cards = [...document.querySelectorAll('.museum-card')];
  const filters = [...document.querySelectorAll('[data-filter]')];
  const mobile = matchMedia('(max-width: 1000px)');
  const sheet = byId('museum-sheet');
  const near = byId('map-near'), sort = byId('museum-sort');
  const here = byId('map-here'), anywhere = byId('map-anywhere');
  const api = window.OPAArtPassport;
  const notice = byId('map-notice');
  let today, bounds, locationPin, beforeNear, request = 0;
  let passport, seen, wanted, likes;
  const selected = new Set();

  function node(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text) e.textContent = text;
    return e;
  }
  function link(label, href, cls) {
    const a = node('a', cls, label);
    a.href = href;
    return a;
  }
  function press(el, on) { el.setAttribute('aria-pressed', String(on)); }
  function dateKey() {
    const d = new Date();
    return [d.getFullYear(), String(d.getMonth()+1).padStart(2,'0'), String(d.getDate()).padStart(2,'0')].join('-');
  }
  function refreshShows() {
    const day = dateKey();
    if (today === day) return;
    if (today && sheet.open) sheet.close();
    if (mapPopup) map.closePopup();
    today = day;
    for (const m of MUSEUMS) {
      const events = MAP_EVENTS[m.id] || [];
      const current = events.filter(e => e.start <= day && day <= e.end);
      m.currentCount = current.length;
      m.onShow = current.length > 0;
      const upcoming = events.filter(e => e.start > day);
      const rows = current.length || !m.venueOnly ? current : (upcoming.length ? upcoming : events);
      const caption = current.length ? 'Сейчас в афише' : upcoming.length ? 'Скоро' : 'Прошедшие выставки';
      const card = cardOf(m);
      card.querySelector('.map-events')?.remove();
      if (rows.length) {
        const box = node('details', 'map-events');
        box.append(node('summary', '', caption + ' · ' + rows.length));
        for (const e of rows) {
          const a = link(e.title, 'afisha.html#' + encodeURIComponent(e.id));
          const end = new Date((e.start > day ? e.start : e.end) + 'T12:00:00').toLocaleDateString('ru-RU', {day:'numeric', month:'long', year:'numeric'});
          a.append(node('small', '', (m.venueOnly ? '' : e.venue + ' · ') + (e.start > day ? 'Открытие ' : e.end < day ? 'Завершилась ' : 'До ') + end));
          box.append(a);
        }
        card.querySelector('.museum-tools').before(box);
      }
      if (markers[m.id]) markers[m.id].setIcon(pinIcon(m));
    }
    if (clusterGroup?.refreshClusters) clusterGroup.refreshClusters();
  }

  const tour = [];
  function itinerary() {
    const panel = byId('tour');
    panel.hidden = !tour.length;
    const steps = node('ol');
    panel.replaceChildren(node('strong','','Маршрут по музеям'),steps);
    function control(label, title, action) {
      const button = node('button','',label);
      button.type = 'button';
      button.setAttribute('aria-label', title);
      button.onclick = action;
      return button;
    }
    tour.forEach((m,i)=>{
      const li = node('li','',m.name);
      if (i) li.append(control('↑','Выше · '+m.name,()=>{
        [tour[i-1],tour[i]]=[tour[i],tour[i-1]];
        itinerary();
      }));
      li.append(control('×','Удалить · '+m.name,()=>{tour.splice(i,1);itinerary();}));
      steps.append(li);
    });
    if (tour.length>1) {
      const href='https://yandex.ru/maps/?rtext='+tour.map(m=>m.lat+','+m.lon).join('~')+'&rtt=pd';
      const go=link('Пешком в Яндекс Картах ↗',href,'map-route');
      go.target='_blank';
      go.rel='noopener noreferrer';
      panel.append(go);
    } else panel.append('Выберите ещё один музей. ');
    panel.append(control('Очистить','Очистить маршрут',()=>{tour.length=0;itinerary();}));
    document.querySelectorAll('[data-tour]').forEach(button=>{
      const added=tour.some(m=>String(m.id)===button.dataset.tour);
      press(button,added);
      button.textContent=added?'✓ В маршруте':'В маршрут';
    });
  }
  function tools(m) {
    const box = node('div', 'museum-tools ym-hide-content');
    const key = cardOf(m).dataset.passport;
    if (api && key) {
      for (const [kind,label] of [['museums','Был'],['museumPlans','Хочу посетить']]) {
        const button = node('button', '', label);
        button.type = 'button';
        button.dataset.mark = kind;
        button.dataset.key = key;
        button.setAttribute('aria-label', label + ' · ' + m.name);
        box.append(button);
      }
    }
    if (!m.approx) {
      // Только пункт назначения. Текущие координаты остаются в памяти вкладки.
      const route = link(m.venueOnly ? 'Маршрут к площадке ↗' : 'Маршрут к музею ↗', 'https://yandex.ru/maps/?rtext=~' + m.lat + ',' + m.lon, 'map-route');
      route.target = '_blank';
      route.rel = 'noopener noreferrer';
      route.title = 'Открыть маршрут в Яндекс Картах';
      const add = node('button','',tour.includes(m)?'✓ В маршруте':'В маршрут');
      add.type='button';
      add.dataset.tour=m.id;
      press(add,tour.includes(m));
      add.onclick=event=>{
        event.stopPropagation();
        const i=tour.indexOf(m);
        if (i>=0) tour.splice(i,1); else tour.push(m);
        itinerary();
        if (sheet?.open) sheet.close();
        if (tour.length) byId('tour').scrollIntoView({block:'nearest'});
      };
      box.append(route,add);
    }
    return box;
  }
  function paintMarks(scope) {
    scope.querySelectorAll('button[data-mark]').forEach(button => {
      const {mark, key} = button.dataset;
      const on = (passport[mark] || []).includes(key);
      press(button, on);
      button.textContent = (on ? '✓ ' : '') + (mark === 'museums' ? 'Был' : 'Хочу посетить');
    });
  }
  function readPersonal() {
    passport = api ? api.read() : {museums:[], visits:[], exhibitions:[], museumPlans:[]};
    seen = new Set(passport.museums.concat(passport.visits.map(v => v.museum)));
    wanted = new Set(passport.museumPlans || []);
    const status = new Map(passport.exhibitions.map(e => [e.id,e.status]));
    for (const m of MUSEUMS) {
      const card = cardOf(m);
      const key = card.dataset.passport;
      for (const e of MAP_EVENTS[m.id] || []) {
        if (status.get(e.key) === 'want' && e.end >= today) wanted.add(key);
        if (status.get(e.key) === 'visited') seen.add(key);
      }
      const note = card.querySelector('.map-personal');
      const labels = [];
      if (seen.has(key) && !passport.museums.includes(key)) labels.push('Посещение в арт-паспорте');
      if (wanted.has(key) && !(passport.museumPlans || []).includes(key)) labels.push('Выставка в планах');
      note.textContent = labels.join(' · ');
      note.hidden = !labels.length;
    }
    likes = readLocalLikes();
    paintMarks(document);
    applyMuseumFilter();
  }

  function matches(card) {
    const {id,passport:key,works} = card.dataset;
    const m = places.get(id);
    if (bounds && (!m || !bounds.contains([m.lat,m.lon]))) return false;
    if (locationPin && !m) return false;
    if (selected.has('shows') && !m?.onShow) return false;
    if (selected.has('been') && !seen.has(key)) return false;
    if (selected.has('want') && !wanted.has(key)) return false;
    return !selected.has('liked') || works.split(' ').some(id => !!likes[id]);
  }
  function count(n, counter, query) {
    const active = !!(query || bounds || selected.size || locationPin || notice.textContent);
    counter.textContent = active ? n + ' ' + plural(n,'место','места','мест') : '';
    byId('map-reset').hidden = !active;
    byId('area-count').textContent = bounds ? 'В области · ' + n : '';
    anywhere.hidden = !bounds;
    if (sheet.open && byId('museum-' + sheet.dataset.id).hidden) sheet.close();
    if (map && mapPopup && byId('museum-' + mapPopup.id).hidden) map.closePopup();
  }
  function searchArea(value) {
    bounds = value;
    here.textContent = bounds ? 'Обновить область' : 'Искать в этой области';
    applyMuseumFilter();
  }
  function stopNear() {
    request++;
    near.disabled = false;
    press(near,false);
    notice.textContent = '';
    if (!locationPin) return;
    map.removeLayer(locationPin);
    locationPin = null;
    cards.forEach(c => {
      delete c.dataset.distance;
      c.querySelector('.map-distance')?.remove();
    });
    if (sort.value === 'distance') sort.value = beforeNear;
    sort.querySelector('[value="distance"]')?.remove();
    sortMuseums(sort.value);
  }
  function nearby() {
    if (locationPin) { stopNear(); applyMuseumFilter(); return; }
    if (!map || !navigator.geolocation) {
      notice.textContent = 'Геолокация недоступна. Найдите город через поиск.';
      return;
    }
    const token = ++request;
    near.disabled = true;
    notice.textContent = 'Определяем ваше местоположение…';
    applyMuseumFilter();
    function fail(err) {
      if (token !== request) return;
      near.disabled = false;
      notice.textContent = err.code === 1 ? 'Нет доступа к геопозиции. Разрешите его в браузере или введите город.' :
        'Не удалось определить местоположение. Попробуйте ещё раз или введите город.';
      applyMuseumFilter();
    }
    function success(pos) {
      if (token !== request) return;
      near.disabled = false;
      const point = L.latLng(pos.coords.latitude, pos.coords.longitude);
      locationPin = L.circleMarker(point,{radius:7,weight:3,color:'#fff',fillColor:'#265ca2',fillOpacity:1})
        .addTo(map).bindTooltip('Вы здесь');
      for (const m of MUSEUMS) {
        const card = cardOf(m), distance = point.distanceTo([m.lat,m.lon]);
        card.dataset.distance = distance;
        const label = distance < 1000 ? Math.round(distance) + ' м' :
          (distance/1000).toLocaleString('ru-RU',{maximumFractionDigits:1}) + ' км';
        card.querySelector('.museum-location').append(node('span','map-distance ym-hide-content','≈ ' + label));
      }
      beforeNear = sort.value;
      sort.add(new Option('По расстоянию','distance'));
      sort.value = 'distance';
      sortMuseums('distance');
      press(near,true);
      notice.textContent = 'Расстояния по прямой от вас. Для отключения нажмите «Рядом со мной» ещё раз.';
      searchArea(null);
      const nearest = document.querySelector('.museum-card:not([hidden])');
      const m = nearest && places.get(nearest.dataset.id);
      if (m) map.fitBounds([point,[m.lat,m.lon]],{maxZoom:15,padding:[42,42]});
      else map.setView(point,12);
    }
    try { navigator.geolocation.getCurrentPosition(success, fail, {timeout:10000,maximumAge:60000}); }
    catch (e) { fail(e); }
  }

  let mapPopup = null;
  function resizePopup() {
    if (!mapPopup) return;
    Object.assign(mapPopup.options,popupOptions(),{maxHeight:Math.max(160,map.getSize().y-120)});
    mapPopup.update();
  }
  function open(m, marker, basic) {
    const card = cardOf(m);
    if (card.hidden) return;
    map.closePopup();
    const events = card.querySelector('.map-events')?.cloneNode(true);
    const actions = tools(m);
    const note = card.querySelector('.map-personal');
    if (!note.hidden) actions.prepend(note.cloneNode(true));
    paintMarks(actions);
    if (!mobile.matches || !sheet.showModal) {
      const content = node('div');
      content.append(basic);
      if (events) content.append(events);
      content.append(actions);
      mapPopup = L.popup({...popupOptions(),offset:[0,-30],maxHeight:Math.max(160,map.getSize().y-120)})
        .setLatLng(marker.getLatLng()).setContent(content).openOn(map);
      mapPopup.id = m.id;
      mapPopup.once('remove', () => { mapPopup = null; });
      if (events) events.addEventListener('toggle', () => mapPopup?.update());
      return;
    }
    const body = sheet.querySelector('.sheet-body');
    const title = node('h2','',m.name);
    title.id = 'sheet-name';
    body.replaceChildren(title,card.querySelector('.museum-location').cloneNode(true));
    const address = card.querySelector('.museum-address');
    if (address) body.append(address.cloneNode(true));
    const photos = node('div','museum-thumbs');
    for (const thumb of [...card.querySelectorAll('a.museum-thumb')].slice(0,3)) {
      photos.append(thumb.cloneNode(true));
    }
    for (const photo of m.photos) {
      const a = link('', photo.href, 'museum-thumb');
      const img = node('img');
      img.alt = photo.alt;
      img.src = photo.src;
      a.append(img);
      photos.append(a);
    }
    if (photos.childElementCount) body.append(photos);
    const summary = [...basic.children].filter(e => e.tagName === 'DIV' && !e.className).map(e => e.textContent);
    if (summary.length) body.append(node('p','museum-location',summary.join(' · ')));
    body.append(actions);
    if (events) {
      events.open = events.querySelectorAll('a').length <= 3;
      body.append(events);
    }
    const links = node('div','sheet-links');
    const list = node('button','sheet-list','Показать в списке');
    list.type = 'button';
    list.onclick = () => { sheet.close(); focusCard(m.id); };
    if (m.page) links.append(link('Страница музея →', m.page));
    else if (card.querySelector('.museum-site a')) links.append(card.querySelector('.museum-site a').cloneNode(true));
    links.append(list);
    body.append(links);
    sheet.dataset.id = m.id;
    if (!sheet.open) sheet.showModal();
    sheet.scrollTop = 0;
  }
  function setupSheet() {
    const bar = sheet.querySelector('.sheet-bar');
    bar.querySelector('button').onclick = () => sheet.close();
    sheet.addEventListener('click', e => {
      if (e.target === sheet && e.clientY < sheet.getBoundingClientRect().top) sheet.close();
    });
    let y = null;
    bar.addEventListener('pointerdown', e => {
      if (!e.isPrimary || e.target.closest('button')) return;
      bar.setPointerCapture(e.pointerId);
      y = e.clientY;
    });
    bar.addEventListener('pointermove', e => {
      if (y !== null && e.isPrimary) sheet.style.transform = 'translateY(' + Math.max(0,e.clientY-y) + 'px)';
    });
    function resetDrag() { y = null; sheet.style.transform = ''; }
    bar.addEventListener('pointerup', e => {
      if (!e.isPrimary || y === null) return;
      if (e.clientY-y > 65) sheet.close();
      resetDrag();
    });
    bar.addEventListener('pointercancel', resetDrag);
    sheet.addEventListener('close', resetDrag);
    mobile.addEventListener('change', () => {
      if (sheet.open) sheet.close();
      if (map) map.closePopup();
    });
  }
  function prepare() {
    if (api) api.setCatalog({aliases:{museums:MUSEUM_ALIASES}});
    for (const m of MUSEUMS) {
      const card = cardOf(m);
      const note = node('small','map-personal ym-hide-content');
      note.hidden = true;
      card.querySelector('.museum-location').after(note,tools(m));
    }
    refreshShows();
  }
  function setup() {
    setupSheet();
    if (map) {
      here.parentNode.hidden = false;
      here.onclick = () => searchArea(map.getBounds());
      anywhere.onclick = () => searchArea(null);
    }
    near.onclick = nearby;
    for (const button of filters) button.onclick = () => {
      const key = button.dataset.filter;
      if (!selected.delete(key)) selected.add(key);
      press(button,selected.has(key));
      applyMuseumFilter();
    };
    byId('map-reset').onclick = () => {
      byId('museum-search').value = '';
      selected.clear();
      filters.forEach(button => press(button,false));
      stopNear();
      searchArea(null);
      if (map && MUSEUMS.length) map.fitBounds(L.latLngBounds(MUSEUMS.map(m => [m.lat,m.lon])).pad(.1));
    };
    document.addEventListener('click',e => {
      const button = e.target.closest('button[data-mark]');
      if (button && api && !api.toggle(button.dataset.mark, button.dataset.key)) {
        notice.textContent = 'Не удалось сохранить отметку. Проверьте доступ к хранилищу браузера.';
      }
    });
    window.addEventListener('opa:passport-change',readPersonal);
    window.addEventListener('storage',e => {
      if (!e.key || e.key === 'session' || e.key === 'likes' || e.key.startsWith('opaPassport:v1:')) readPersonal();
    });
    window.addEventListener('pageshow', () => { refreshShows(); readPersonal(); });
    document.addEventListener('visibilitychange', () => {
      if (!document.hidden) { refreshShows(); readPersonal(); }
    });
    function nextDay() {
      const midnight = new Date();
      midnight.setHours(24,0,1,0);
      setTimeout(() => { refreshShows(); readPersonal(); nextDay(); }, midnight-Date.now());
    }
    nextDay();
    readPersonal();
    cloudSync().then(changed => { if (changed) readPersonal(); });
  }
  return {prepare,setup,open,matches,count,stopNear,resizePopup};
})();
