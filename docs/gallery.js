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

  // hidden принадлежит фильтрам. Перелистывание не меняет ни их результат,
  // ни счётчик, ни исходный порядок картин в подробном списке.
  function paginate(reset = false) {
    if (reset) page = 0;
    const matches = Array.from(grid.children).filter(card => !card.hidden);
    const count = Math.ceil(matches.length / pageSize);
    const list = grid.classList.contains('list');
    const paged = !list && !showAll;
    if (page >= count) page = 0;
    const start = paged ? page * pageSize : 0;
    const end = paged ? Math.min(start + pageSize, matches.length) : matches.length;
    matches.forEach((card, i) => {
      card.classList.toggle('off-page', i < start || i >= end);
    });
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
    const liked = !activeFilters.liked;
    if (liked) resetAllFilters();
    activeFilters.liked = liked;
    applyFilters();
    showGallery();
  });

  // Пять изображений в ленте, начало сдвигается на одно в местную полночь.
  // По возможности выбираем горизонтальные работы, как в макете.
  const paintings = ORDER.filter(card => card.dataset.image);
  const pool = paintings.filter(card => {
    const img = card.querySelector('.card-img img');
    return card.dataset.feature || (+img.getAttribute('width') >= 1.3 * +img.getAttribute('height')
      && +img.getAttribute('height') > 0 && card.querySelector('.tile-title').textContent.length <= 45);
  });
  if (!pool.length) pool.push(...paintings);
  pool.sort((a, b) => (+a.dataset.feature || 99) - (+b.dataset.feature || 99)
    || (+a.dataset.postId || 0) - (+b.dataset.postId || 0));
  const size = Math.min(5, pool.length);
  let slide = 0;
  let day;

  function drawDaily() {
    if (!size) return;
    const card = pool[((day + slide) % pool.length + pool.length) % pool.length];
    const title = card.querySelector('.tile-title').textContent;
    const artist = card.querySelector('.tile-credit span').textContent;
    const href = card.querySelector('.card-link').getAttribute('href');
    const museum = card.querySelector('.card-museum a');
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
    const thumb = card.querySelector('.card-img img').getAttribute('src');
    picture.sizes = '(max-width: 700px) 92vw, (max-width: 900px) 60vw, (max-width: 1440px) 46vw, 680px';
    picture.srcset = thumb && thumb !== card.dataset.image ? thumb + ' 600w, ' + card.dataset.image + ' 1400w' : '';
    picture.src = card.dataset.image;
    const caption = daily.querySelector('.daily-caption');
    const captionTitle = document.createElement('span');
    captionTitle.textContent = ' · ' + title;
    caption.replaceChildren(artist, captionTitle);
    daily.querySelector('.page-position').textContent = pad(slide + 1) + ' / ' + pad(size);
    daily.querySelector('.page-arrows').hidden = size < 2;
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
      slide = 0;
      drawDaily();
    }
  }

  daily.querySelectorAll('[data-step]').forEach(button => {
    button.addEventListener('click', () => {
      slide = (slide + +button.dataset.step + size) % size;
      drawDaily();
    });
  });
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
    button.setAttribute('aria-pressed', String(liked));
    button.title = liked ? 'Убрать из избранного' : 'В избранное';
    button.setAttribute('aria-label', button.title);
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
  if (size > 1) setInterval(checkDate, 60000);

  return {paginate, refreshLikes};
})();
