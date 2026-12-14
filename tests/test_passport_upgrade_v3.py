# -*- coding: utf-8 -*-
"""Validate passport v3 records using the deployed backend's schema."""
import ast
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cloud.auth.index import Fail, validate_passport_changes


class BackendValidators(unittest.TestCase):
    def test_collection_memberships_and_order(self):
        valid = [('collection_work|c-aa|p001','1'),('collection_work|c-aa|p002','2'),
                 ('collection_work|c-aa|p003',None)]
        rows = [{'key':k,'value':v} for k,v in valid]
        self.assertEqual(validate_passport_changes(rows),valid)
        for bad in ['0','-1','3001','hello','1;DROP TABLE','999999']:
            with self.assertRaises(Fail):
                validate_passport_changes([{'key':'collection_work|c-aa|p001','value':bad}])

    def test_visits_and_sightings(self):
        valid=[
          {'key':'visits|v-test','value':json.dumps({'museum':'m_1','date':'2026-11-08','exhibition':'Осень','note':'Музей'})},
          {'key':'sightings|s-test','value':json.dumps({'work':'p001','date':'2026-11-08','museum':'m_1','note':''})},
          {'key':'exhibitions|exh_abc','value':json.dumps({'status':'want','date':'','note':'Хочу'})}
        ]
        self.assertEqual(len(validate_passport_changes(valid)),3)
        invalid=[
          {'key':'visits|x','value':json.dumps({'museum':'m_1','date':'not a date'})},
          {'key':'sightings|x','value':json.dumps({'work':'invalid|id','date':''})},
          {'key':'exhibitions|x','value':json.dumps({'status':'injected','date':''})},
          {'key':'wat|x','value':'1'},
          {'key':'collections|c','value':json.dumps({'name':'','works':[]})},
        ]
        for row in invalid:
            with self.subTest(row=row),self.assertRaises(Fail):
                validate_passport_changes([row])

    def test_existing_legacy_collections_still_valid(self):
        val=json.dumps({'name':'Старая коллекция','works':['p001','p002']})
        self.assertEqual(len(validate_passport_changes([{'key':'collections|c-old','value':val}])),1)
        modern=json.dumps({'name':'Новая','description':'Тест','cover':'p001'})
        self.assertEqual(len(validate_passport_changes([{'key':'collections|c-new','value':modern}])),1)

    def test_python_sources_syntax(self):
        for f in (ROOT/'sitebuild/passport.py',ROOT/'sitebuild/passport_ids.py'):
            ast.parse(f.read_text('utf-8'),filename=str(f))


if __name__=='__main__':
    unittest.main()
