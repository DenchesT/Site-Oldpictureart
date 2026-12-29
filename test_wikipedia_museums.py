# -*- coding: utf-8 -*-
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

ROOT=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("opa_museums",ROOT/"import_wikipedia_museums.py")
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)


def test_data():
    seed=m.seeds()
    assert len(seed)==113, len(seed)
    assert len({m.identity(i['museum']) for i in seed})==113
    assert all(x['wikipedia_url'].startswith('https://ru.wikipedia.org/wiki/') for x in seed)
    reviewed=m.apply_reviewed(seed)
    assert len(reviewed)==115 # 113 direct + Tretyakov + Russian Museum
    addressed = [x for x in reviewed if x.get('address')]
    assert len(addressed) >= 18
    assert all(m.valid_url(x['url']) and m.valid_url(x['address_source']) for x in reviewed if x.get('address'))
    by_name = {x['museum']: x for x in reviewed}
    assert by_name['Спасское (музей)']['address'].startswith('Центральная улица, 4а')
    assert by_name['Музей Баксы']['address'].startswith('Bayraktar Köyü')
    assert by_name['The Zium Museum']['virtual'] and not by_name['The Zium Museum'].get('address')
    assert by_name['The Zium Museum']['review_status'] == 'виртуальный музей; физического адреса нет'
    assert by_name['Абхазская государственная картинная галерея']['address_status'] == 'unconfirmed'
    assert not by_name['Абхазская государственная картинная галерея'].get('address')
    sources,a,u=m.merge_sources([{'museum':'Музей Академии художеств','url':'https://museum.example/','priority':'high'}],reviewed)
    assert a==114 and u==1 and len(sources)==115
    assert next(x for x in sources if x['museum']=='Музей Академии художеств')['url']=='https://museum.example/'
    ev=json.loads((ROOT/'verified_exhibitions.json').read_text(encoding='utf-8'))
    assert len(ev)==5
    old=[{'title':ev[0]['title'],'venue':ev[0]['venue'],'city':ev[0]['city']}, {'title':'Старая выставка','venue':'А','city':'Москва'}]
    merged,added,skip=m.merge_exhibitions(old,ev)
    assert len(merged)==6 and len(added)==4 and len(skip)==1
    for item in ev:
        from datetime import date
        assert date.fromisoformat(item['start'])<=date.fromisoformat(item['end'])
        assert set(['title','venue','city','country','start','end','url']).issubset(item)
        assert m.valid_url(item['source'])
    print(f'OK: источник, 113 статей, {len(addressed)} адресов, исключения, 5 выставок, отсутствие дублей')


def test_website_protocols():
    http, https = 'http://museum.example/', 'https://museum.example/'
    for urls, expected in [([http], http), ([http, https], https)]:
        entry = {'museum': 'Музей'}
        pages = [{'title': 'Музей', 'pageprops': {'wikibase_item': 'Q1'}}]
        claims = [{'mainsnak': {'datavalue': {'value': url}}} for url in urls]
        replies = [{'query': {'pages': pages}}, {'entities': {'Q1': {'claims': {'P856': claims}}}}]
        with patch.object(m, 'request_json', side_effect=replies):
            m.wikidata_enrich([entry])
        assert entry['website'] == entry['url'] == expected


def test_installer():
    with tempfile.TemporaryDirectory() as folder:
        path=Path(folder)/'afisha.json'
        original={'_как':'test','updated':'2026-10-30','sources':[{'museum':'Музей Академии художеств','url':'https://museum.example/','priority':'high'}],
                  'exhibitions':[{'title':'Старая выставка','venue':'Музей','city':'Москва','country':'Россия','start':'2026-01-01','end':'2026-12-31','url':'https://museum.example/old'}]}
        path.write_text(json.dumps(original,ensure_ascii=False),encoding='utf-8')
        command=[sys.executable,str(ROOT/'import_wikipedia_museums.py'),'--file',str(path)]
        pre=path.read_bytes()
        conflict = subprocess.run(command + ['--check', '--apply'], capture_output=True)
        assert conflict.returncode == 2 and path.read_bytes() == pre
        check=subprocess.run(command+['--check'],capture_output=True,text=True)
        assert check.returncode==0,check.stderr
        assert path.read_bytes()==pre
        res=subprocess.run(command+['--apply'],capture_output=True,text=True)
        assert res.returncode==0,res.stderr
        data=json.loads(path.read_text(encoding='utf-8'))
        assert data['updated']=='2026-10-31'
        assert len(data['sources'])==115 # 113 + 2 verified extras, one alias duplicates existing
        assert len(data['exhibitions'])==6
        assert data['_как']==original['_как']
        assert path.with_name(path.name+'.pre_wikipedia_museums.bak').read_bytes()==pre
        after=path.read_bytes()
        res=subprocess.run(command+['--apply'],capture_output=True,text=True)
        assert res.returncode==0,res.stderr
        assert path.read_bytes()==after, 'Повторное применение изменило файл'
        print('OK: --check не пишет, --apply обновляет, бэкап, повторное применение безопасно')

def test_archived_exhibitions():
    reviewed = json.loads((ROOT / 'verified_exhibitions.json').read_text(encoding='utf-8'))
    first = reviewed[0]
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / 'afisha.json'
        path.write_text(json.dumps({'updated': '2026-12-01', 'sources': [], 'exhibitions': []}), encoding='utf-8')
        archive = path.with_name('afisha_archive.json')
        archive.write_text(json.dumps({'exhibitions': [dict(first, end='2027-02-01')]}), encoding='utf-8')
        original = archive.read_bytes()
        command = [sys.executable, str(ROOT / 'import_wikipedia_museums.py'), '--file', str(path)]
        check = subprocess.run(command + ['--check'], text=True, capture_output=True, check=True)
        assert first['title'] in json.loads(check.stdout)['skipped_duplicate_exhibitions']
        subprocess.run(command + ['--apply'], capture_output=True, check=True)
        data = json.loads(path.read_text(encoding='utf-8'))
        assert data['updated'] == '2026-12-01'
        assert data['exhibitions'] == reviewed[1:]
        assert archive.read_bytes() == original
        repeat = dict(first, start='2027-03-01', end='2027-04-01')
        assert m.merge_exhibitions([], [repeat], [first])[0] == [repeat]


if __name__=='__main__':
    test_data();test_website_protocols();test_installer();test_archived_exhibitions()
