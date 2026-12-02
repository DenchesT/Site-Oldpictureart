/* Old Picture Art · navigation for the games and museum tools */
(() => {
  const page = location.pathname.split('/').pop() || 'index.html';

  function link(label, mode, id) {
    const a = document.createElement('a'),
      query = new URLSearchParams({
        v: mode
      });
    if (id) query.set('id', id);
    a.href = 'art-games.html#' + query;
    a.textContent = label;
    return a;
  }
  if (page === 'afisha.html' || page === 'passport.html') {
    const bar = document.querySelector('.quiz-topbar,.tag-topbar');
    if (!bar) return;
    const items = page === 'afisha.html' ? [
      ['Афиша поездки', 'weekend']
    ] : [
      ['Хочу увидеть', 'wish'],
      ['Альбом посещения', 'album'],
      ['Выставка для друга', 'curate']
    ];
    const nav = document.createElement('nav');
    nav.setAttribute('aria-label', 'Игры и музейные инструменты');
    nav.className = 'games-tools-nav';
    for (const [label, mode] of items) {
      const a = link(label, mode);
      a.className = 'back';
      nav.append(a);
    }
    bar.after(nav);
  } else {
    const add = document.querySelector('[data-passport-add-work]'),
      bar = add?.closest('.opa-passport-actionbar');
    if (bar) {
      const id = add.dataset.passportAddWork;
      bar.append(link('Сравнить', 'compare', id), link('Хочу увидеть', 'wish', id), link(
        'Поделиться деталью', 'fragment', id));
    }
  }
})();
// OPA games 3cad62e2f6f9a5dd12b836d37c09d6c70c2dee13ac8a0eb4bea41dee96a122f4
