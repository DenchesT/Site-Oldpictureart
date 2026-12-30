/* Главная. ORDER, activeFilters и функции сайдбара определены в render_index. */
window.homeGallery = (() => {
  'use strict';
  const $ = selector => document.querySelector(selector);
  const grid = $('#cards');
  const pages = $('#gallery-pages');
  const daily = $('.daily');
  const preview = $('#art-preview');
  const pad = n => String(n).padStart(2, '0');
  const pageSize = 6;
  let page = 0;
  let showAll = false;
  let matches = ORDER;
  let displayed = new Set(ORDER);

  // В каталоге остаются ссылки, имена и данные фильтров. Сложное содержимое
  // держим только рядом с видимой частью списка.
  const skeletons = new WeakMap();
  function release(card, height) {
    const skeleton = skeletons.get(card);
    if (!skeleton || card.contains(document.activeElement)) return;
    if (height) card.style.blockSize = height + 'px';
    card.dataset.pending = '';
    card.replaceChildren(...skeleton);
    skeletons.delete(card);
  }
  const template = $('#card-template');
  function renderCard(card, likes) {
    if (!card.hasAttribute('data-pending')) return;
    skeletons.set(card, Array.from(card.childNodes, node=>node.cloneNode(true)));
    card.style.blockSize = '';
    const d = card.dataset;
    const link = card.querySelector('.card-link');
    const artist = link.firstElementChild.textContent;
    const title = link.lastElementChild.textContent;
    const file = link.getAttribute('href');
    const body = template.content.cloneNode(true);
    const find = selector => body.querySelector(selector);
    const img = find('img');
    img.alt = artist + ' — ' + title;
    if (d.w && d.h) { img.width = +d.w; img.height = +d.h; }
    if (d.avif || d.webp) {
      const picture = document.createElement('picture');
      img.replaceWith(picture);
      for (const fmt of ['avif','webp']) if (d[fmt]) {
        const source = document.createElement('source');
        source.type = 'image/'+fmt;
        source.srcset = d[fmt];
        picture.append(source);
      }
      picture.append(img);
      img.addEventListener('error',()=>picture.replaceWith(img),{once:true});
    }
    if (d.thumb) img.src = d.thumb;
    for (const a of body.querySelectorAll('.card-img, .card-link, .opa-card-title-link, .tile-link')) {
      a.setAttribute('href', file);
    }
    for (const a of body.querySelectorAll('.card-img, .opa-card-title-link')) {
      a.setAttribute('aria-label', 'Открыть картину: ' + img.alt);
    }
    find('.card-link').textContent = artist;
    find('.opa-card-title-link').textContent = title;
    find('.tile-title').textContent = d.tileTitle || title;
    find('.tile-credit span').textContent = d.tileArtist || artist;
    if (d.workDate) find('.tile-credit').append(' · ' + d.workDate);
    const museum = card.querySelector('.museum-link');
    if (museum) {
      museum.title = 'Все картины этого собрания';
      find('.card-museum').append(museum);
    } else find('.card-museum').remove();
    find('.card-date').textContent = d.published || '';
    const facts = find('.card-facts');
    for (const [label, value] of [['Год', d.cyear], ['Материал', d.materialName],
      ['Техника', d.techniqueName], ['Размер', d.size]]) {
      if (!value) continue;
      const row = document.createElement('div');
      row.appendChild(document.createElement('span')).textContent = label;
      row.appendChild(document.createElement('b')).textContent = value;
      facts.append(row);
    }
    const button = find('.gallery-like');
    if (d.postId) {
      button.dataset.like = d.postId;
      paintButton(button, likes);
    } else button.remove();
    const focused = document.activeElement === link;
    card.removeAttribute('data-pending');
    link.replaceWith(body);
    if (focused) card.querySelector('.card-link').focus({preventScroll: true});
  }

  const observer = window.IntersectionObserver && new IntersectionObserver(entries => {
    const likes = readLocalLikes();
    for (const entry of entries) {
      if (!displayed.has(entry.target)) continue;
      if (entry.isIntersecting) renderCard(entry.target, likes);
      else release(entry.target, entry.boundingClientRect.height);
    }
  }, {rootMargin: '1000px 0px'});
  grid.addEventListener('focusin', event => {
    const card = event.target.closest('[data-pending]');
    if (card) renderCard(card, readLocalLikes());
  });
  window.addEventListener('beforeprint', () => {
    const likes = readLocalLikes();
    for (const card of matches) renderCard(card, likes);
  });

  window.addEventListener('afterprint', () => paginate());
  // hidden принадлежит фильтрам. Перелистывание не меняет ни их результат,
  // ни счётчик, ни исходный порядок картин в подробном списке.
  let lastList = grid.classList.contains('list');
  function forgetSizes() {
    for (const card of grid.querySelectorAll('[data-pending][style]')) card.style.blockSize = '';
  }
  let width = innerWidth;
  window.addEventListener('resize', () => {
    if (width !== innerWidth) { width = innerWidth; forgetSizes(); }
  });
  function paginate(reset = false, filtered) {
    if (reset) page = 0;
    if (filtered) matches = filtered;
    const count = Math.ceil(matches.length / pageSize);
    const list = grid.classList.contains('list');
    if (list !== lastList) { lastList = list; forgetSizes(); }
    const paged = !list && !showAll;
    if (page >= count) page = 0;
    const start = paged ? page * pageSize : 0;
    const end = paged ? Math.min(start + pageSize, matches.length) : matches.length;
    const next = new Set(matches.slice(start, end));
    observer?.disconnect();
    const likes = readLocalLikes();
    for (let i = start; i < end; i++) {
      const card = matches[i];
      if (observer && !paged) observer.observe(card);
      if (!observer || i < start + pageSize) renderCard(card, likes);
    }
    for (const card of displayed) if (!next.has(card)) { card.classList.add('off-page'); release(card); }
    for (const card of next) if (!displayed.has(card)) card.classList.remove('off-page');
    displayed = next;
    grid.classList.toggle('editorial', !list && page === 0 && $('#sort').value === 'curated'
      && matches.length >= pageSize && matches.slice(0, pageSize).every((card, i) => +card.dataset.pick === i + 1));
    pages.hidden = list || count <= 1;
    pages.querySelector('.page-arrows').hidden = !paged;
    pages.querySelector('.page-range').textContent = pad(start + 1) + ' — ' + pad(end);
    pages.querySelector('.page-position').textContent = pad(page + 1) + ' / ' + pad(count);
    pages.querySelector('.page-toggle').textContent = showAll ? 'По страницам' : 'Показать все';
    pages.querySelectorAll('[data-step]').forEach(btn => {
      btn.disabled = +btn.dataset.step < 0 ? !page : page + 1 >= count;
    });
  }

  pages.addEventListener('click', event => {
    const button = event.target.closest('button');
    if (!button) return;
    if (button.classList.contains('page-toggle')) {
      showAll = !showAll;
      if (showAll) {
        // На второй и следующих страницах новые строки появятся и выше текущей.
        const anchor = grid.querySelector('.card:not([hidden]):not(.off-page)');
        const top = anchor?.getBoundingClientRect().top;
        page = 0;
        paginate();
        if (anchor) window.scrollBy({top: anchor.getBoundingClientRect().top - top, behavior: 'instant'});
        return;
      }
      page = 0;
    } else {
      page += +button.dataset.step;
    }
    paginate();
    showGallery();
    $('#gallery-title').focus({preventScroll: true});
  });
  document.querySelectorAll('[data-topic]').forEach(button => {
    button.addEventListener('click', () => {
      activeFilters.topic = button.dataset.topic;
      applyFilters();
    });
  });
  $('#liked-only').addEventListener('click', () => {
    if (activeFilters.liked) {
      activeFilters.liked = false;
      applyFilters();
    } else resetAllFilters(true);
    showGallery();
  });

  // Одна работа на календарный день. Фильтры и сортировка на неё не влияют.
  // По возможности выбираем горизонтальные работы, как в макете.
  const paintings = ORDER.filter(card => card.dataset.image);
  const pool = paintings.filter(({dataset: d}) => d.feature ||
    (+d.h > 0 && +d.w >= 1.3 * +d.h && (d.tileTitle || '').length <= 45));
  if (!pool.length) pool.push(...paintings);
  pool.sort((a, b) => (+a.dataset.feature || 99) - (+b.dataset.feature || 99)
    || (+a.dataset.postId || 0) - (+b.dataset.postId || 0));
  let day;

  function drawDaily() {
    if (!pool.length) return;
    const card = pool[((day % pool.length) + pool.length) % pool.length];
    const title = card.dataset.tileTitle || '';
    const artist = card.dataset.tileArtist || '';
    const href = card.querySelector('.card-link').getAttribute('href');
    const museum = card.querySelector('.museum-link');
    const picture = daily.querySelector('img');
    daily.querySelector('.daily-title').textContent = title;
    daily.classList.toggle('long-title', title.length > 16 || title.split(' ').some(word => word.length > 9));
    daily.querySelector('.daily-artist').textContent = [artist, card.dataset.workDate].filter(Boolean).join(', ');
    daily.querySelector('.daily-details span').textContent = card.dataset.medium || '';
    const place = daily.querySelector('.daily-details a');
    place.hidden = !museum;
    if (museum) {
      place.textContent = museum.textContent;
      place.href = museum.getAttribute('href');
    }
    daily.querySelector('.daily-link').href = href;
    daily.querySelector('.daily-image').href = href;
    picture.alt = artist + ' — ' + title;
    const thumb = card.dataset.thumb;
    picture.sizes = '(max-width: 700px) 92vw, (max-width: 900px) 60vw, (max-width: 1440px) 46vw, 680px';
    picture.srcset = thumb && thumb !== card.dataset.image ? thumb + ' 600w, ' + card.dataset.image + ' 1400w' : '';
    picture.src = card.dataset.image;
    const button = daily.querySelector('.gallery-like');
    button.dataset.like = card.dataset.postId;
    button.hidden = !card.dataset.postId;
    paintButton(button, readLocalLikes());
    daily.hidden = false;
  }

  function checkDate() {
    const now = new Date();
    const today = (Date.UTC(now.getFullYear(), now.getMonth(), now.getDate()) - Date.UTC(2026, 11, 28)) / 86400000;
    if (day !== today) {
      day = today;
      drawDaily();
    }
  }

  daily.querySelector('.daily-image').addEventListener('click', event => {
    if (!preview.showModal || event.ctrlKey || event.metaKey || event.shiftKey) return;
    event.preventDefault();
    const full = preview.querySelector('img');
    full.src = daily.querySelector('img').src;
    full.alt = daily.querySelector('img').alt;
    $('#preview-title').textContent = full.alt;
    preview.querySelector('a').href = event.currentTarget.getAttribute('href');
    preview.showModal();
  });
  preview.addEventListener('click', event => {
    if (event.target === preview) preview.close();
  });

  function paintButton(button, likes) {
    const liked = Boolean(likes[button.dataset.like]);
    const label = liked ? 'Убрать из избранного' : 'В избранное';
    if (button.getAttribute('aria-pressed') !== String(liked)) button.setAttribute('aria-pressed', String(liked));
    if (button.title !== label) button.title = label;
    if (button.getAttribute('aria-label') !== label) button.setAttribute('aria-label', label);
  }

  function refreshLikes(likes) {
    document.querySelectorAll('[data-like]').forEach(button => paintButton(button, likes));
    if (activeFilters.liked) applyFilters();
  }

  // Один ключ likes на карточках, в описи, на странице работы и в сайдбаре.
  // Сохраняем изменения до подтверждения сервера, включая снятые отметки.
  const sending = new Set();
  document.addEventListener('click', async event => {
    const button = event.target.closest('button[data-like]');
    if (!button) return;
    const id = button.dataset.like;
    if (!id || sending.has(id)) return;
    const likes = readLocalLikes();
    const liked = !likes[id];
    if (liked) likes[id] = true;
    else delete likes[id];
    writeLocalLikes(likes);
    updateFavList();
    if (!CLOUD.on || !getSession()) return;
    sending.add(id);
    const pending = readPending();
    pending[id] = liked;
    writePending(pending);
    try {
      await cloudCall(liked ? 'like' : 'unlike', {post_id: id});
      const rest = readPending();
      if (rest[id] === liked) {
        delete rest[id];
        writePending(rest);
      }
    } catch (error) {
      toast(error.status === 401 ? 'Срок входа истёк — войдите снова' : 'Нет связи с облаком. Отметка сохранена в браузере');
    } finally {
      sending.delete(id);
    }
  });

  window.addEventListener('pageshow', event => {
    if (event.persisted) {
      updateFavList();
      updateAfishaFavList();
      checkDate();
    }
  });
  document.addEventListener('visibilitychange', () => { if (!document.hidden) checkDate(); });
  checkDate();
  if (pool.length > 1) setInterval(checkDate, 60000);

  return {paginate, refreshLikes};
})();
