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
  if (page === 'index.html') {
    const quiz = document.querySelector('a.sidebar-title[href="quiz.html"]');
    if (quiz) {
      const section = document.createElement('div'),
        entry = link('Игры и прогулки', 'home');
      section.className = quiz.parentElement.className;
      entry.className = quiz.className;
      section.append(entry);
      quiz.parentElement.after(section);
    }
  } else if (page === 'quiz.html' || page === 'afisha.html' || page === 'passport.html') {
    const bar = document.querySelector('.quiz-topbar,.tag-topbar');
    if (!bar) return;
    const items = page === 'afisha.html' ? [
      ['Афиша поездки', 'weekend']
    ] : page === 'passport.html' ? [
      ['Хочу увидеть', 'wish'],
      ['Альбом посещения', 'album'],
      ['Выставка для друга', 'curate']
    ] : [
      ['Все игры', 'home']
    ];
    const nav = document.createElement('nav');
    nav.setAttribute('aria-label', 'Игры и музейные инструменты');
    Object.assign(nav.style, {
      display: 'flex',
      flexWrap: 'wrap',
      gap: '.6rem 1rem',
      padding: '.5rem 1rem'
    });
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
// OPA games fac3c94290017540bca5d24f782f805ebfbc283a02e6e10f5fb602ef9f391cc6
