"""Use the gallery navigation and common stylesheet on both game pages."""
import hashlib
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / 'docs'
OLD_MENU = 'href="quiz.html">Квиз</a></div>'
NEW_MENU = 'href="art-games.html">Игры</a></div>'
QUIZ_BODY = '<body class="quiz-page">'
SHELL_BODY = '<body class="index-page games-shell quiz-page">'
OPEN = '<!-- OPA games shell -->'
CLOSE = '<!-- /OPA games shell -->'
CSS_BEGIN = '/* OPA games components */'
CSS_END = '/* End OPA games components */'
QUIZ_STYLE = '<!-- Quiz styles in style.css -->'
LEGACY_BACK = '<a href="./" class="back"><span class="icon-back" aria-hidden="true"></span> На главную</a>'
GAMES_BACK = '<a href="art-games.html" class="back"><span class="icon-back" aria-hidden="true"></span> Все игры</a>'


def required(pattern, source, description):
    match = re.search(pattern, source, re.S)
    if not match:
        raise ValueError(f'В шаблоне сайта не найден элемент «{description}».')
    return match.group(0)


def quiz_style():
    template = (ROOT / 'generate_quiz.py').read_text(encoding='utf-8')
    return required(r'<style>\s*\*\s*\{\{.*?</style>', template, 'стили квиза').replace('{{', '{').replace('}}', '}')


def stylesheet(remove=False):
    path = DOCS / 'style.css'
    raw = path.read_bytes()
    nl = '\r\n' if b'\r\n' in raw else '\n'
    css = raw.decode('utf-8')
    block = re.search(r'\r?\n' + re.escape(CSS_BEGIN) + r'.*?' + re.escape(CSS_END) + r'\r?\n', css, re.S)
    if block:
        css = css[:block.start()] + css[block.end():]
    if not remove:
        quiz = quiz_style()[len('<style>'):-len('</style>')].strip()
        quiz = quiz.replace('* { box-sizing: border-box; }', '.quiz-wrapper * { box-sizing: border-box; }', 1)
        component = Path(__file__).with_name('style.css').read_text(encoding='utf-8')
        css += ('\n' + CSS_BEGIN + '\n' + quiz + '\n' + component + CSS_END + '\n').replace('\n', nl)
    return path, raw, css.encode('utf-8')


def shell():
    gallery = (DOCS / 'index.html').read_text(encoding='utf-8')
    heading = '<p class="opa-sidebar-heading">Разделы сайта</p>'
    sections = required(re.escape(heading) + r'.*?(?=</aside>)', gallery, 'разделы боковой панели')
    sections = sections.replace(OLD_MENU, NEW_MENU).replace('href="art-games.html">Игры', 'aria-current="location" href="art-games.html">Игры')
    gallery_link = '<div class="sidebar-section"><a class="sidebar-title sidebar-icon icon-artists no-arrow" href="index.html">Галерея</a></div>'
    sections = sections.replace(heading, heading + '\n' + gallery_link, 1)
    controls = required(r'<button [^>]*id="menu-toggle".*?</button>\s*<div [^>]*id="overlay"[^>]*></div>', gallery, 'мобильное меню')
    menu = required(r'function toggleMenu\(force\) \{.*?\n\}', gallery, 'переключатель меню')
    return f'''<a href="#game-content" class="skip-link">К содержанию</a>
{controls}
<header><div class="head-text"><a class="games-brand" href="index.html"><span class="icon-logo" aria-hidden="true"></span> Old Picture Art</a></div></header>
<div class="layout"><aside class="sidebar" id="sidebar" aria-label="Разделы сайта">{sections}</aside>
<script>{menu}
document.addEventListener('keydown', function(e) {{
  if (e.key === 'Escape' && document.getElementById('sidebar').classList.contains('open')) {{
    toggleMenu(false); document.getElementById('menu-toggle').focus();
  }}
}});
</script><div class="main-content" id="game-content" tabindex="-1">'''


def integrate_quiz(html, remove=False):
    """Retain the original quiz engine and its progress keys, including deep links."""
    style = quiz_style()
    if OPEN in html:
        html = re.sub(re.escape(OPEN) + r'.*?' + re.escape(CLOSE), '', html, flags=re.S)
        html = html.replace(SHELL_BODY, QUIZ_BODY, 1).replace(GAMES_BACK, LEGACY_BACK, 1)
        html = html.replace(QUIZ_STYLE, style, 1)
        html = re.sub(r'(href="style\.css\?v=[^"&]+)&amp;games=[a-f0-9]+', r'\1', html, count=1)
    if remove or not (DOCS / 'index.html').exists():
        return html
    footer = '<footer class="site-footer">'
    for anchor in (style, QUIZ_BODY, LEGACY_BACK, footer):
        if html.count(anchor) != 1:
            raise ValueError('Шаблон квиза изменился. Проверьте generate_quiz.py и docs/quiz.html.')
    html = html.replace(style, QUIZ_STYLE, 1).replace(LEGACY_BACK, GAMES_BACK, 1)
    html = html.replace(QUIZ_BODY, SHELL_BODY + OPEN + shell() + '<main>' + CLOSE, 1)
    html = html.replace(footer, OPEN + '</main></div></div>' + CLOSE + footer, 1)
    stamp = hashlib.sha1(stylesheet()[2]).hexdigest()[:8]
    return re.sub(r'(href="style\.css\?v=[^"]+)"', r'\1&amp;games=' + stamp + '"', html, count=1)
