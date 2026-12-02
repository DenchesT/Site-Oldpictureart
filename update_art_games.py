"""Install or undo the Old Picture Art games update in a local checkout."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile

from art_games.layout import OLD_MENU, NEW_MENU, integrate_quiz, shell, stylesheet

ROOT = Path(__file__).resolve().parent
DOCS = ROOT / 'docs'
ASSETS = ROOT / 'art_games'
TAG = '<script src="art-games-nav.js?v=1" defer></script>'
LEGACY_TAG = TAG
TAG = TAG.replace('?v=1', '?v=2')
LEGACY_HEAD = """{'<script src="art-games-nav.js?v=1" defer></script>' if canonical and canonical.rstrip('/') in (BASE_URL.rstrip('/'), *(BASE_URL.rstrip('/') + '/' + n for n in ('afisha.html', 'quiz.html', 'passport.html'))) else ''}"""
HEAD_NAV = """{'<script src="art-games-nav.js?v=2" defer></script>' if canonical and canonical.rstrip('/') in (BASE_URL.rstrip('/') + '/afisha.html', BASE_URL.rstrip('/') + '/passport.html') else ''}"""
POST_NAV = """  if(root.document.body && root.document.body.classList.contains('post-page')){
    var gameNav=root.document.createElement('script');gameNav.src='art-games-nav.js?v=1';
    root.document.head.appendChild(gameNav);
  }
"""
LEGACY_POST = POST_NAV
POST_NAV = POST_NAV.replace('?v=1', '?v=2')
MANIFEST = '<link rel="manifest" href="manifest.json">'
HOOK = '    from update_art_games import render_assets\n    render_assets()\n'
COLLECTION_SEARCH = """    var filter=root.document.createElement('input');
    filter.type='search';filter.placeholder='Поиск по названию коллекции';
    filter.setAttribute('aria-label',filter.placeholder);
    filter.addEventListener('input',draw);body.insertBefore(filter,list);
"""
FILTER_ROWS = """      var query=filter.value.toLocaleLowerCase('ru').replace(/ё/g,'е').trim();
      var any=cols.length>0;
      cols=cols.filter(function(c){return c.name.toLocaleLowerCase('ru').replace(/ё/g,'е').includes(query);});
      if(any&&!cols.length){list.textContent='Коллекции не найдены';return;}
"""
CHANGES = {
    'site_common.py': [(MANIFEST, MANIFEST+'\n'+HEAD_NAV)],
    'build_site.py': [('    save_image_sizes()\n', HOOK+'    save_image_sizes()\n')],
    'rebuild_pages.py': [('    bs.save_image_sizes()\n', HOOK+'    bs.save_image_sizes()\n')],
    'docs/passport-actions.js': [
        ("  function collectionPicker(work,title){",POST_NAV+"  function collectionPicker(work,title){"),
        ("    var modal=openDialog('Мои коллекции',body);", COLLECTION_SEARCH+"    var modal=openDialog('Мои коллекции',body);"),
        ('      list.replaceChildren();var cols=read().collections;\n', '      list.replaceChildren();var cols=read().collections;\n'+FILTER_ROWS)
    ]
}

CHANGES.update({
    'sitebuild/posts.py': [(OLD_MENU, NEW_MENU)],
    'docs/index.html': [(OLD_MENU, NEW_MENU)],
    'generate_quiz.py': [('        f.write(html)', '        from art_games.layout import integrate_quiz\n        f.write(integrate_quiz(html))')],
})


def read(filename):
    return json.loads(filename.read_text(encoding='utf-8-sig'))

def catalog():
    posts = read(ROOT / 'posts_meta.json')
    events = read(ROOT / 'afisha.json')['exhibitions']
    passport = (DOCS / 'passport.html').read_text(encoding='utf-8')
    match = re.search(r'window\.OPA_PASSPORT_DATA\s*=\s*(\{.*?\})\s*;\s*</script>', passport, re.S)
    meta = json.loads(match[1]) if match else {}
    museums = meta.get('museums', [])
    cities = {m['name']:m.get('city','') for m in museums}
    works = []
    for w in posts:
        if not (w.get('images') and w.get('title') and w.get('artist') and w.get('filename')):
            continue
        museum = w.get('museum') or ''
        works.append(dict(id=str(w['id']), title=w['title'], artist=w['artist'],
            city=cities.get(museum,''), museum=museum, size=w.get('size') or '',
            image=w['images'][0], thumb=(w.get('thumbs') or w['images'])[0],
            href=w['filename'], medium=', '.join(filter(None,[w.get('material'),*(w.get('techniques') or [])]))))
    ids = {w['id'] for w in works}
    return dict(works=works, museums={m['id']:m['name'] for m in museums},
        events=[{key:e.get(key) or '' for key in ('title','city','venue','start','end','url')} for e in events],
        history=[h for h in read(ASSETS/'history.json') if h['id'] in ids])

def built_files():
    from site_common import BASE_URL, CLOUD_JS, COMMON_JS, head_common, script_json, site_footer
    js = (ASSETS/'app.js').read_text(encoding='utf-8')
    for key in ('daily','registrar','search'):
        js = js.replace('/*__'+key.upper()+'__*/', (ASSETS/(key+'.js')).read_text(encoding='utf-8'))
    head = head_common('Игры — Old Picture Art',
        'Квиз и шесть игр по картинам из собрания Old Picture Art.',
        canonical=BASE_URL.rstrip('/')+'/art-games.html')
    stamp = hashlib.sha1(stylesheet()[2]).hexdigest()[:8]
    head = re.sub(r'href="style\.css\?v=[^"]+"', f'href="style.css?v={stamp}"', head)
    head = re.sub(re.escape(MANIFEST) + r'\n+', MANIFEST + '\n', head)
    html = f'''<!doctype html>
<html lang="ru" data-theme="light" data-integrated="yes"><head>{head}</head>
<body class="index-page games-shell">{shell()}
<a class="back games-back" id="home" href="#v=home" hidden><span class="icon-back" aria-hidden="true"></span> Все игры</a>
<main class="games-view"></main><p id="notice" role="status"></p><noscript>Для игр включите JavaScript в браузере.</noscript>
</div></div>{COMMON_JS}
{site_footer()}
<script type="application/json" id="catalog">{script_json(catalog(),ensure_ascii=False)}</script>
<script type="application/json" id="initial">""</script>
{CLOUD_JS}<script src="passport-actions.js"></script><script id="app">{js}</script>
</body></html>
'''
    result = {}
    for filename, body in [('art-games.html',html),('art-games-nav.js',(ASSETS/'nav.js').read_text(encoding='utf-8'))]:
        digest = hashlib.sha256(body.encode()).hexdigest()
        mark = f'<!-- OPA games {digest} -->' if filename.endswith('.html') else f'// OPA games {digest}'
        result[DOCS / filename] = (body+mark+'\n').encode()
    return result

def generated_unchanged(data):
    data = data.replace(b'\r\n',b'\n')
    body, _, mark = data.rstrip(b'\n').rpartition(b'\n')
    digest = hashlib.sha256(body+b'\n').hexdigest().encode()
    return mark in (b'<!-- OPA games '+digest+b' -->',b'// OPA games '+digest)

def atomic(path, data):
    if data is None:
        path.unlink()
        return
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as handle:
        temp=Path(handle.name)
        try:
            handle.write(data)
        except BaseException:
            handle.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        if path.exists():
            os.chmod(temp,path.stat().st_mode)
        else:
            os.chmod(temp,0o644)
        os.replace(temp,path)
    finally:
        temp.unlink(missing_ok=True)

def apply(entries):
    changed=[]
    try:
        for path,(old,new) in entries.items():
            current=path.read_bytes() if path.exists() else None
            if current!=old:
                raise ValueError(f'Файл изменился во время обновления: {path.name}. Повторите запуск.')
            if old!=new:
                atomic(path,new)
                changed.append((path,old))
    except BaseException:
        for path,old in reversed(changed):
            atomic(path,old)
        raise
    return len(changed)

def generated_plan(remove=False):
    outputs = {DOCS/key:None for key in ('art-games.html','art-games-nav.js')} if remove else built_files()
    result={}
    for path,new in outputs.items():
        old=path.read_bytes() if path.exists() else None
        if old is not None and old!=new and not generated_unchanged(old):
            raise ValueError(f'Есть посторонние правки в {path.name}. Сохраните файл отдельно перед заменой.')
        result[path]=(old,new)
    path, old, new = stylesheet(remove)
    result[path] = (old, new)
    quiz = DOCS / 'quiz.html'
    old = quiz.read_bytes()
    nl = '\r\n' if b'\r\n' in old else '\n'
    html = old.decode().replace('\r\n', '\n')
    result[quiz] = (old, integrate_quiz(html, remove).replace('\n', nl).encode())
    return result

def render_assets():
    apply(generated_plan())

def install(remove=False):
    edits=generated_plan(remove)
    for name,pairs in CHANGES.items():
        path=ROOT/name
        raw=path.read_bytes()
        newline=b'\r\n' if b'\r\n' in raw else b'\n'
        new=raw
        legacy = {'site_common.py': (LEGACY_HEAD, HEAD_NAV),
                  'docs/passport-actions.js': (LEGACY_POST, POST_NAV)}.get(name)
        if legacy:
            old_version, new_version = (s.encode().replace(b'\n',newline) for s in legacy)
            new = new.replace(old_version, new_version, 1)
        for before,after in pairs:
            a,b=(s.encode().replace(b'\n',newline) for s in (before,after))
            if remove:
                new=new.replace(b,a,1)
            elif b not in new:
                if new.count(a)!=1:
                    raise ValueError(f'Не удалось найти место обновления в {name}. Файлы проекта пока не изменены.')
                new=new.replace(a,b,1)
        edits[path]=(raw,new)
    tag=TAG.encode()
    for name in ('index.html','afisha.html','quiz.html','passport.html'):
        path=DOCS/name
        if not path.exists():
            continue
        original,raw=edits.get(path, (None, None))
        if original is None:
            original=raw=path.read_bytes()
        anchor=MANIFEST.encode()
        if anchor not in raw:
            continue
        nl=b'\r\n' if b'\r\n' in raw else b'\n'
        new=raw.replace(anchor+nl+LEGACY_TAG.encode(),anchor,1)
        replacement=anchor+nl+tag
        if remove or name in ('index.html','quiz.html'):
            new=new.replace(replacement,anchor,1)
        elif tag not in new:
            new=new.replace(anchor,replacement,1)
        edits[path]=(original,new)
    return apply(edits)

if __name__=='__main__':
    args=argparse.ArgumentParser(description=__doc__)
    args.add_argument('--undo',action='store_true')
    ns=args.parse_args()
    try:
        updated=install(ns.undo)
        print(('Откат выполнен.' if ns.undo else 'Обновление установлено. Откройте docs/art-games.html.')+f' Изменено файлов: {updated}')
    except (OSError,ValueError,KeyError,ImportError) as err:
        sys.exit(f'Ошибка: {err}')
