(function () {
  var links = [].slice.call(document.querySelectorAll('a.painting-link'));
  if (!links.length) return;

  var box = null, stage = null, img = null, capTitle = null, capMeta = null,
      scaleOut = null, btnPrev = null, btnNext = null, btnIn = null, btnOut = null,
      countOut = null;
  var idx = 0, scale = 1, fit = 1, tx = 0, ty = 0, natW = 0, natH = 0;
  var revision = 0, largeTimer, pendingImage, lastTouch = -1000;
  var opener = null, pointers = {}, pinch = null, dragged = false;
  // Жест листания: вписанная картина никуда не двигается, поэтому её
  // перетаскивание свободно — вбок листает, вниз закрывает.
  var swipe = null, swipeX = 0;

  var reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  function build() {
    box = document.createElement('div');
    box.className = 'lupa';
    box.setAttribute('role', 'dialog');
    box.setAttribute('aria-modal', 'true');
    box.setAttribute('aria-label', 'Просмотр картины');
    box.hidden = true;
    box.innerHTML =
      '<div class="lupa-bar">' +
        '<div class="lupa-caption"><b></b><span></span></div>' +
        '<div class="lupa-tools">' +
          '<button type="button" class="lupa-btn" data-act="prev" aria-label="Предыдущая картина" title="Предыдущая">‹</button>' +
          '<span class="lupa-count" aria-live="polite"></span>' +
          '<button type="button" class="lupa-btn" data-act="next" aria-label="Следующая картина" title="Следующая">›</button>' +
          '<span class="lupa-scale"></span>' +
          '<button type="button" class="lupa-btn" data-act="out" aria-label="Уменьшить" title="Уменьшить">−</button>' +
          '<button type="button" class="lupa-btn" data-act="in" aria-label="Увеличить" title="Увеличить">+</button>' +
          '<button type="button" class="lupa-btn" data-act="fit" aria-label="Вписать целиком" title="Вписать целиком">⤢</button>' +
          '<a class="lupa-btn" data-act="save" download aria-label="Скачать картину" title="Скачать картину"><span class="icon-download" aria-hidden="true"></span></a>' +
          '<button type="button" class="lupa-btn" data-act="close" aria-label="Закрыть" title="Закрыть (Esc)">✕</button>' +
        '</div>' +
      '</div>' +
      '<div class="lupa-stage"><img class="lupa-img" alt=""></div>' +
      '<p class="lupa-hint">Колесо — увеличение, перетаскивание — сдвиг, двойной щелчок — во всю величину, Esc — закрыть</p>' +
      '<p class="lupa-hint lupa-hint-touch">Листайте вбок · вниз — закрыть</p>';
    document.body.appendChild(box);

    stage = box.querySelector('.lupa-stage');
    img = box.querySelector('.lupa-img');
    capTitle = box.querySelector('.lupa-caption b');
    capMeta = box.querySelector('.lupa-caption span');
    scaleOut = box.querySelector('.lupa-scale');
    btnPrev = box.querySelector('[data-act="prev"]');
    btnNext = box.querySelector('[data-act="next"]');
    btnIn = box.querySelector('[data-act="in"]');
    btnOut = box.querySelector('[data-act="out"]');
    countOut = box.querySelector('.lupa-count');

    // После свайпа браузер может пропустить click или прислать его с задержкой.
    // Обрабатываем отпускание пальца один раз, отдельно от мыши и клавиатуры.
    var zoomTouch = null;
    [btnIn, btnOut].forEach(function (button) {
      button.addEventListener('touchend', function (e) {
        if (e.cancelable) e.preventDefault();
        if (button.disabled || e.touches.length || e.changedTouches.length !== 1) return;
        var finger = e.changedTouches[0];
        if (!button.contains(document.elementFromPoint(finger.clientX, finger.clientY))) return;
        zoomTouch = {button: button, time: performance.now()};
        img.classList.remove('eased');
        zoomAt(center(), button === btnIn ? 1.22 : 1 / 1.22);
      }, {passive: false});
    });
    box.addEventListener('click', function (e) {
      var hit = e.target.closest ? e.target.closest('[data-act]') : null;
      var act = hit && hit.getAttribute('data-act');
      if (act === 'save') return;              // ссылка отработает сама
      if (act === 'close') return close();
      if (act === 'in' || act === 'out') {
        var touch = e.pointerType === 'touch' || (e.sourceCapabilities && e.sourceCapabilities.firesTouchEvents);
        if (touch && zoomTouch && zoomTouch.button === hit && performance.now() - zoomTouch.time < 600) return;
        var step = touch ? 1.22 : 1.4;
        zoomAt(center(), act === 'in' ? step : 1 / step);
        return;
      }
      if (act === 'fit') return apply(fitScale(), true);
      if (act === 'prev') return show(idx - 1);
      if (act === 'next') return show(idx + 1);
      // щелчок мимо картины закрывает — привычное поведение просмотрщиков
      if (e.target === stage && !dragged) close();
    });

    stage.addEventListener('wheel', function (e) {
      e.preventDefault();
      var delta = e.deltaY * (e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? 600 : 1);
      zoomAt({x: e.clientX, y: e.clientY}, Math.exp(-Math.max(-100, Math.min(100, delta)) * 0.00165));
    }, {passive: false});

    stage.addEventListener('dblclick', function (e) {
      if (!natW || dragged) return;
      var touch = performance.now() - lastTouch < 600;
      if (Math.abs(scale - fit) < 0.01) zoomAt({x: e.clientX, y: e.clientY}, touch ? 1.6 : 1 / fit);
      else apply(fitScale(), true);
    });

    stage.addEventListener('pointerdown', onDown);
    stage.addEventListener('pointermove', onMove);
    stage.addEventListener('pointerup', onUp);
    // Отмена жеста (звонок, системный жест) не должна листать: сначала
    // забываем начатое движение, потом закрываем указатель как обычно.
    stage.addEventListener('pointercancel', function (e) { endSwipe(true); onUp(e); });

    document.addEventListener('keydown', onKey);
    window.addEventListener('resize', function () { if (!box.hidden && natW) apply(fitScale(), false); });
  }

  function center() {
    var r = stage.getBoundingClientRect();
    return {x: r.left + r.width / 2, y: r.top + r.height / 2};
  }

  function fitScale() {
    var r = stage.getBoundingClientRect();
    if (!natW || !natH) return 1;
    fit = Math.min((r.width - 32) / natW, (r.height - 32) / natH);
    if (!isFinite(fit) || fit <= 0) fit = 1;
    return fit;
  }

  // Картину нельзя утащить за край: если она меньше окна — держим по центру,
  // если больше — не даём образоваться пустому полю.
  function clamp(s) {
    var r = stage.getBoundingClientRect();
    var w = natW * s, hgt = natH * s;
    tx = w <= r.width ? (r.width - w) / 2 : Math.min(0, Math.max(r.width - w, tx));
    ty = hgt <= r.height ? (r.height - hgt) / 2 : Math.min(0, Math.max(r.height - hgt, ty));
  }

  function paint() {
    img.style.transform = 'translate(' + (tx + swipeX).toFixed(1) + 'px,' + ty.toFixed(1) + 'px) scale(' + scale + ')';
    scaleOut.textContent = Math.round(scale * 100) + '%';
    var max = maxScale();
    btnIn.disabled = scale >= max - 0.001;
    btnOut.disabled = scale <= fit + 0.001;
    stage.classList.toggle('zoomable', Math.abs(scale - fit) < 0.01);
  }

  function maxScale() { return Math.max(1, fit * 8); }

  function apply(s, eased) {
    // fitScale() пересчитывает fit, а maxScale() на него опирается,
    // поэтому порядок обязателен: иначе предел берётся от прошлой картинки.
    var lo = fitScale(), hi = maxScale();
    scale = Math.min(hi, Math.max(lo, s));
    clamp(scale);
    if (eased && !reduce) {
      img.classList.add('eased');
      setTimeout(function () { img.classList.remove('eased'); }, 240);
    }
    paint();
  }

  function zoomAt(pt, factor) {
    // Пока картинка не загрузилась, размеров у неё нет: масштаб считался
    // от нуля, подпись показывала выдуманные проценты, а после загрузки
    // всё сбрасывалось. Со стороны это выглядело так, будто колесо не
    // работает — на странице похода со снимками это случалось чаще всего.
    if (!natW || !natH) return;
    var r = stage.getBoundingClientRect();
    var px = pt.x - r.left, py = pt.y - r.top;
    var ix = (px - tx) / scale, iy = (py - ty) / scale;
    var lo = fitScale(), hi = maxScale();
    var s = Math.min(hi, Math.max(lo, scale * factor));
    tx = px - ix * s;
    ty = py - iy * s;
    scale = s;
    clamp(scale);
    paint();
  }

  function onDown(e) {
    if (e.pointerType === 'touch') lastTouch = performance.now();
    if (Object.keys(pointers).length >= 2) return;
    img.classList.remove('eased');
    pointers[e.pointerId] = {x: e.clientX, y: e.clientY};
    stage.setPointerCapture(e.pointerId);
    dragged = false;
    var ids = Object.keys(pointers);
    if (ids.length === 2) {
      // Доля от вписанного размера не зависит от разрешения загруженной копии.
      pinch = {d: dist(pointers[ids[0]], pointers[ids[1]]), ratio: scale / fit};
      dragged = true;
      endSwipe(false);
    } else {
      stage.classList.add('dragging');
      // Пока картина вписана целиком, тащить её некуда — clamp держит её
      // по центру. Значит, это движение можно отдать под жест.
      swipe = Math.abs(scale - fitScale()) < 0.01
        ? {x0: e.clientX, y0: e.clientY, dx: 0, dy: 0} : null;
    }
  }

  function hideHint() {
    // Подсказка нужна ровно до первого жеста, дальше она только занимает
    // место внизу экрана.
    var hint = box && box.querySelector('.lupa-hint-touch');
    if (hint) hint.hidden = true;
  }

  function endSwipe(eased) {
    swipe = null;
    if (!swipeX) return;
    swipeX = 0;
    if (eased && !reduce) {
      img.classList.add('eased');
      setTimeout(function () { img.classList.remove('eased'); }, 240);
    }
    paint();
  }

  function onMove(e) {
    var p = pointers[e.pointerId];
    if (!p) return;
    var ids = Object.keys(pointers);
    if (ids.length === 2 && pinch) {
      pointers[e.pointerId] = {x: e.clientX, y: e.clientY};
      var a = pointers[ids[0]], b = pointers[ids[1]];
      var d = dist(a, b);
      if (pinch.d < 16 || d < 16) {
        pinch.d = d;
        pinch.ratio = scale / fit;
      } else {
        var mid = {x: (a.x + b.x) / 2, y: (a.y + b.y) / 2};
        var want = fit * pinch.ratio * Math.pow(d / pinch.d, 0.78);
        zoomAt(mid, want / scale);
      }
      return;
    }
    // Листание: картина едет за пальцем, чтобы жест был виден, а не
    // угадывался. Соседняя запись появится, когда палец отпустят.
    if (swipe) {
      swipe.dx = e.clientX - swipe.x0;
      swipe.dy = e.clientY - swipe.y0;
      if (Math.abs(swipe.dx) + Math.abs(swipe.dy) > 3) dragged = true;
      swipeX = links.length > 1 ? swipe.dx : 0;
      pointers[e.pointerId] = {x: e.clientX, y: e.clientY};
      paint();
      return;
    }
    var dx = e.clientX - p.x, dy = e.clientY - p.y;
    if (Math.abs(dx) + Math.abs(dy) > 3) dragged = true;
    tx += dx; ty += dy;
    pointers[e.pointerId] = {x: e.clientX, y: e.clientY};
    clamp(scale);
    paint();
  }

  function onUp(e) {
    if (!pointers[e.pointerId]) return;
    delete pointers[e.pointerId];
    if (Object.keys(pointers).length < 2) pinch = null;
    stage.classList.remove('dragging');
    if (!swipe) return;
    var dx = swipe.dx, dy = swipe.dy;
    swipe = null;
    // Порог — доля ширины экрана, но не меньше пальца и не больше,
    // чем удобно смахнуть одной рукой на телефоне.
    var w = stage.getBoundingClientRect().width;
    var need = Math.max(48, Math.min(120, w * 0.18));
    if (links.length > 1 && Math.abs(dx) > need && Math.abs(dx) > Math.abs(dy)) {
      swipeX = 0;
      hideHint();
      return show(dx < 0 ? idx + 1 : idx - 1);
    }
    if (Math.abs(dy) > 120 && Math.abs(dy) > Math.abs(dx) * 1.5) {
      swipeX = 0;
      hideHint();
      return close();
    }
    endSwipe(true);
  }

  function dist(a, b) { return Math.hypot(a.x - b.x, a.y - b.y); }

  function onKey(e) {
    if (!box || box.hidden) return;
    var k = e.key;
    if (k === 'Escape') { e.preventDefault(); return close(); }
    if (k === '+' || k === '=') { e.preventDefault(); return zoomAt(center(), 1.4); }
    if (k === '-' || k === '_') { e.preventDefault(); return zoomAt(center(), 1 / 1.4); }
    if (k === '0') { e.preventDefault(); return apply(fitScale(), true); }
    if (k === 'ArrowLeft') { e.preventDefault(); return links.length > 1 ? show(idx - 1) : pan(60, 0); }
    if (k === 'ArrowRight') { e.preventDefault(); return links.length > 1 ? show(idx + 1) : pan(-60, 0); }
    if (k === 'ArrowUp') { e.preventDefault(); return pan(0, 60); }
    if (k === 'ArrowDown') { e.preventDefault(); return pan(0, -60); }
    if (k === 'Tab') {                       // фокус не должен уходить на страницу под лупой
      var f = box.querySelectorAll('button:not([disabled])');
      if (!f.length) return;
      var first = f[0], last = f[f.length - 1];
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    }
  }

  function pan(dx, dy) { tx += dx; ty += dy; clamp(scale); paint(); }

  function show(i) {
    if (i < 0) i = links.length - 1;
    if (i >= links.length) i = 0;
    idx = i;
    var a = links[idx];
    var thumb = a.querySelector('img');
    var hires = a.getAttribute('href');
    // Лупа показывает копию до 2000 пикселей, если она есть: оригинал бывает
    // по нескольку мегабайт, а разглядеть на экране больше всё равно нельзя.
    // Кнопка «скачать» ниже по-прежнему указывает на оригинал.
    var viewSrc = a.getAttribute('data-view') || hires;

    var save = box.querySelector('[data-act="save"]');
    if (save) {
      // Ту же ссылку, что у кнопки на странице: оригинал и человеческое имя файла
      save.setAttribute('href', hires);
      save.setAttribute('download', a.getAttribute('data-download') || '');
    }
    capTitle.textContent = a.getAttribute('data-title') || (thumb ? thumb.alt : '');
    capMeta.textContent = a.getAttribute('data-meta') || '';
    btnPrev.hidden = btnNext.hidden = links.length < 2;
    if (countOut) {
      countOut.hidden = links.length < 2;
      countOut.textContent = links.length > 1 ? (idx + 1) + '/' + links.length : '';
    }
    // Подсказка по делу: листать нечего, когда картина одна.
    var touchHint = box.querySelector('.lupa-hint-touch');
    if (touchHint) {
      touchHint.textContent = links.length > 1
        ? 'Листайте вбок · вниз — закрыть'
        : 'Щипок увеличивает · вниз — закрыть';
    }

    // У каждой смены кадра свой номер, даже если вернулись на тот же снимок.
    cancelLoad();
    var frame = revision;
    var small = (thumb && (thumb.currentSrc || thumb.src)) || viewSrc;
    var full = new URL(viewSrc, location.href).href;
    swipe = null; swipeX = 0;
    pointers = {}; pinch = null;
    scale = fit = 1;
    natW = natH = 0;
    stage.classList.remove('dragging', 'load-error');
    stage.classList.add('loading');
    btnIn.disabled = btnOut.disabled = true;
    scaleOut.textContent = '';
    function load(src) {
      if (frame !== revision) return;
      var next = pendingImage = new Image();
      next.alt = thumb ? thumb.alt : '';
      next.className = 'lupa-img';
      next.draggable = false;
      function ready() {
        if (frame !== revision || pendingImage !== next) return;
        pendingImage = null;
        var ratio = scale / fit;
        var wasPreview = !!natW;
        natW = next.naturalWidth; natH = next.naturalHeight;
        img.replaceWith(next);
        img = next;
        stage.classList.remove('loading');
        apply(fitScale() * (wasPreview ? ratio : 1), false);
        if (next.src !== full) {
          // При быстром листании не ставим в очередь все большие файлы.
          largeTimer = setTimeout(function () { load(full); }, links.length > 1 ? 100 : 0);
        }
      }
      next.onload = function () {
        if (next.decode) next.decode().then(ready, ready);
        else ready();
      };
      next.onerror = function () {
        if (frame !== revision || pendingImage !== next) return;
        pendingImage = null;
        if (natW) return;  // Большая копия недоступна, оставляем миниатюру.
        if (next.src !== full) return load(full);
        stage.classList.remove('loading');
        stage.classList.add('load-error');
      };
      next.src = src;
    }
    load(small);
    if (links.length > 1 && !(navigator.connection && navigator.connection.saveData)) {
      [-1, 1].forEach(function (offset) {
        var link = links[(idx + offset + links.length) % links.length];
        var preview = link.querySelector('img');
        if (preview && preview.src !== link.href && !preview.complete) preview.loading = 'eager';
      });
    }
  }

  function cancelLoad() {
    revision++;
    clearTimeout(largeTimer);
    if (pendingImage) {
      pendingImage.onload = pendingImage.onerror = null;
      pendingImage.removeAttribute('src');
      pendingImage = null;
    }
  }

  function open(i, from) {
    if (!box) build();
    opener = from || document.activeElement;
    box.hidden = false;
    document.body.style.overflow = 'hidden';
    show(i);
    var close_ = box.querySelector('[data-act="close"]');
    if (close_) close_.focus();
  }

  function close() {
    if (!box || box.hidden) return;
    box.hidden = true;
    document.body.style.overflow = '';
    cancelLoad();
    img.removeAttribute('src');
    if (opener && opener.focus) opener.focus();
  }

  links.forEach(function (a, i) {
    a.addEventListener('click', function (e) {
      // Ctrl/Cmd/средняя кнопка — пусть браузер откроет оригинал, как обычно
      if (e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return;
      e.preventDefault();
      open(i, a);
    });
  });
})();
