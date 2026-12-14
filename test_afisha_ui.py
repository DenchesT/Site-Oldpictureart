# -*- coding: utf-8 -*-
"""Проверка генератора и страниц после офлайн-сборки."""
import ast
import shutil
import subprocess
from pathlib import Path

from sitebuild.afisha import AFISHA_JS

ROOT = Path(__file__).resolve().parent
checks = []


def check(name, success):
    checks.append((name, bool(success)))
    print(('OK  ' if success else 'FAIL ') + name)


for name in ('sitebuild/afisha.py', 'sitebuild/posts.py'):
    file = ROOT / name
    check(name + ': синтаксис Python', file.exists() and bool(ast.parse(file.read_text(encoding='utf-8'))))

af = (ROOT / 'sitebuild/afisha.py').read_text(encoding='utf-8')
posts = (ROOT / 'sitebuild/posts.py').read_text(encoding='utf-8')
css = (ROOT / 'docs/style.css').read_text(encoding='utf-8')
js = (ROOT / 'docs/opa-ui.js').read_text(encoding='utf-8')
check('переключатели статусов и избранного', 'data-status="favorites"' in af and 'data-status="archive"' in af)
check('один видимый поиск', 'opa-afisha-unified-search' in af and '<input id="afisha-artist" type="hidden"' in af)
check('контекстные даты и архив', 'afisha-closing-box' in af and 'afisha-opening-box' in af and 'afisha-archive-year-box' in af)
check('группировка дополнительных фильтров', '<details class="opa-afisha-more"' in af)
check('избранное сохраняется в существующем механизме', 'setAfishaFavorite(' in af and "s.status === 'favorites'" in af)
check('короткий блок завершения', 'id="afisha-week-more"' in af and "rows.slice(0, expanded ? rows.length : 3)" in af and "updateWeek(true)" in af)
check('количество результатов и сброс', 'afisha-results-count' in af and 'afisha-active-filters' in af and 'afisha-reset-inline' in af)
check('сортировка вынесена к результатам', 'opa-afisha-results-bar' in af and 'id="afisha-sort"' in af)
check('на главной вместо анонсов пункт «Выставки»', 'href="afisha.html">Выставки</a>' in posts and '{afisha_html}\n{map_link_html}' in posts and "{('<details class=\"opa-now-collapsible\"" not in posts)
check('на телефоне сортировка снова над картинами', 'position: static; top: auto; z-index: auto; display: flex' in css and 'mobileControls.appendChild(toolbar)' not in js)
check('исходные цвета и типографика не переопределены', 'var(--ff-data)' in css and 'var(--border)' in css)
if (ROOT / 'docs/afisha.html').exists():
    page = (ROOT / 'docs/afisha.html').read_text(encoding='utf-8')
    check('собранная афиша содержит новые элементы', all(f'id="{ident}"' in page for ident in ('afisha-fav-total', 'afisha-results-count', 'afisha-query', 'afisha-sort', 'afisha-week-more')))
if (ROOT / 'docs/index.html').exists():
    page = (ROOT / 'docs/index.html').read_text(encoding='utf-8')
    check('на собранной главной только ссылка на выставки', 'href="afisha.html">Выставки</a>' in page and 'id="afisha-block"' not in page)
if shutil.which('node'):
    code = AFISHA_JS.strip().removeprefix('<script>').removesuffix('</script>')
    for label, script in (('Афиша', code), ('opa-ui.js', js)):
        proc = subprocess.run(['node', '--check'], input=script, capture_output=True, encoding='utf-8')
        check(label + ': синтаксис JavaScript', proc.returncode == 0)
        if proc.returncode:
            print(proc.stderr)
print(f'\nПроверок: {len(checks)}; ошибок: {sum(not ok for _, ok in checks)}')
raise SystemExit(1 if any(not ok for _, ok in checks) else 0)
