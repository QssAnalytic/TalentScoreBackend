import io
from datetime import date
from unittest import mock
import docx
from django.test import TestCase
from rest_framework.test import APIClient
from users.models import UserAccount, ReportModel
from users.helpers.talent_v2 import score_v2
from users.helpers.cv_extract import read_cv

STRONG = {
 'education': {'occupation': 'Çalışıram', 'level': 'Magistratura', 'degrees': [
    {'level': 'Bakalavr', 'gpa': '3.8', 'gpaScale': '4', 'admission': 'Lokal imtahan', 'examScore': '650', 'examMax': '700'},
    {'level': 'Magistratura', 'gpa': '3.9', 'gpaScale': '4'}], 'olympiad': 'Bəli', 'olympiads': [{'round': 'Respublika', 'place': '1'}]},
 'languages': {'items': [{'lang': 'İngilis dili', 'level': 'C1', 'cert': 'IELTS', 'certScore': '7.0–7.5'}, {'lang': 'Rus dili', 'level': 'B2'}]},
 'work': {'has': 'Bəli', 'jobs': [{'company': 'X', 'position': 'Y', 'seniority': 'Baş mütəxəssis', 'type': 'Tam ştat', 'team': '1–5', 'start': '2018-01', 'current': True}]},
 'digital': {'office': {'Excel': 'İrəli', 'Word': 'İrəli'}, 'programming': {'Python': 'İrəli'}, 'data': {'SQL': 'Orta'}},
 'certs': {'items': [{'name': 'PMP', 'category': 'Layihə idarəetməsi'}]},
 'creative': {'items': [{'skill': 'Musiqi', 'level': 'Peşəkar', 'achRound': 'Respublika', 'achPlace': '2'}]},
 'sport': {'items': [{'sport': 'Şahmat', 'level': 'Peşəkar', 'years': '5+', 'comp': 'Respublika', 'place': '1'}]},
}
WEAK = {'education': {'occupation': 'Təhsil alıram', 'level': 'Orta təhsil', 'schoolGrade': 'Heç biri'},
        'languages': {'none': True}, 'work': {'has': 'Xeyr'}, 'digital': {'none': True}, 'certs': {'none': True},
        'creative': {'none': True}, 'sport': {'none': True}}
MID = {'education': {'occupation': 'Təhsil alıram', 'level': 'Bakalavr', 'degrees': [{'level': 'Bakalavr', 'gpa': '80', 'gpaScale': '100'}]},
       'languages': {'items': [{'lang': 'İngilis dili', 'level': 'B1'}]}, 'work': {'has': 'Bəli', 'jobs': [{'seniority': 'Təcrübəçi', 'type': 'Təcrübə proqramı', 'start': '2025-06', 'end': '2025-09'}]},
       'digital': {'office': {'Excel': 'Orta'}}, 'creative': {'items': [{'skill': 'Rəsm', 'level': 'Həvəskar'}]}, 'sport': {'items': [{'sport': 'Futbol', 'level': 'Həvəskar', 'years': '1–3'}]}}

class V2(TestCase):
    def test_scores(self):
        s, m, w = score_v2(STRONG, today=date(2026, 12, 1)), score_v2(MID, today=date(2026, 12, 1)), score_v2(WEAK)
        for k in s:
            print(k, round(float(w[k]['score']), 3), round(float(m[k]['score']), 3), round(float(s[k]['score']), 3), s[k]['result'])
            assert 0 <= float(w[k]['score']) <= float(m[k]['score']) <= float(s[k]['score']) <= 1, k
        assert score_v2({})['education']['score'] == 0
        score_v2({'education': {'degrees': [{'gpa': 'abc', 'gpaScale': '0'}]}, 'work': {'has': 'Bəli', 'jobs': [{'start': 'bad'}]}})

    def test_endpoint(self):
        u = UserAccount.objects.create_user(email='a@b.c', password='password123')
        c = APIClient(); c.force_authenticate(u)
        r = c.post('/user/talent-score-v2/', {'answers': STRONG}, format='json')
        assert r.status_code == 200, r.content
        assert set(r.json()['data']) == {'education', 'language', 'special', 'sport', 'work', 'program'}
        assert ReportModel.objects.get(user=u).general_questions['version'] == 2
        r = c.get('/user/get-cv-info/'); assert r.status_code == 200 and r.json()['general_questions']['answers']['work']['jobs'][0]['company'] == 'X', r.content
        c.force_authenticate(UserAccount.objects.get(id=u.id))
        assert c.post('/user/talent-score-v2/', {'answers': STRONG}, format='json').status_code == 403  # once only
        assert c.post('/user/talent-score-v2/', {}, format='json').status_code in (400, 403)

    def test_cv(self):
        d = docx.Document()
        for t in ['Aysel Məmmədova', 'Education', 'Master of Science in Computer Science, ADA University, 2021-2023',
                  'Bachelor in Economics, UNEC, 2017-2021', 'Experience', 'Data Analyst, Kapital Bank, 2022 - present',
                  'Skills: Python, SQL, Power BI, Excel, Figma, ChatGPT', 'Languages: English C1 (IELTS 7.0), Russian B2, Turkish']:
            d.add_paragraph(t)
        b = io.BytesIO(); d.save(b)
        res = read_cv('cv.docx', b.getvalue(), api_key='')
        print(res)
        a = res['answers']
        assert a['education']['level'] == 'Magistratura'
        L={i['lang']: i for i in a['languages']['items']}; assert set(L) >= {'İngilis dili', 'Rus dili', 'Türk dili'}; assert L['Rus dili'].get('level')=='B2' and 'level' not in L['Türk dili'] and 'cert' not in L['Rus dili']
        assert 'Python' in a['digital']['programming'] and 'SQL' in a['digital']['data'] and 'Excel' in a['digital']['office']
        eng = [i for i in a['languages']['items'] if i['lang'] == 'İngilis dili'][0]
        assert eng.get('level') == 'C1' and eng.get('cert') == 'IELTS'
        u = UserAccount.objects.create_user(email='c@b.c', password='password123')
        c = APIClient(); c.force_authenticate(u)
        b.seek(0); b.name = 'cv.docx'
        r = c.post('/user/cv-extract/', {'file': b}, format='multipart')
        assert r.status_code == 200 and r.json()['source'] == 'keywords', r.content
        bad = io.BytesIO(b'xx'); bad.name = 'cv.exe'
        assert c.post('/user/cv-extract/', {'file': bad}, format='multipart').status_code == 400
        # LLM path: mocked response is cleaned against the option lists
        fake = {'choices': [{'message': {'content': '{"work":{"jobs":[{"company":"Kapital Bank","position":"Data Analyst","seniority":"Mütəxəssis","type":"Weird","start":"2022-03","current":true}]},"education":{"level":"Magistratura","degrees":[{"level":"Magistratura","university":"ADA University","start":"2021","end":"2023-06"}]}}'}}]}
        with mock.patch('openai.ChatCompletion.create', return_value=fake):
            res = read_cv('cv.docx', b.getvalue(), api_key='k')
        j = res['answers']['work']['jobs'][0]
        assert res['source'] == 'ai' and j['seniority'] == 'Mütəxəssis' and 'type' not in j and j['current'] is True
        assert res['answers']['education']['degrees'][0]['start'] == '2021-09'


class CvStructured(TestCase):
    """The reader must work without the language model (no or invalid API key)."""

    def _read(self, name):
        import os
        path = os.path.join(os.path.dirname(__file__), 'test_data', name)
        return read_cv('cv.txt', open(path, 'rb').read(), api_key='')

    def test_english_cv(self):
        r = self._read('cv_en.txt')
        a = r['answers']
        assert r['source'] == 'keywords' and 'Kapital Bank' in r['text']
        deg = {d['level']: d for d in a['education']['degrees']}
        assert deg['Magistratura']['university'] == 'ADA Universiteti' and deg['Magistratura']['major'] == 'Data Science'
        assert deg['Bakalavr']['university'].startswith('Azərbaycan Dövlət İqtisad') and deg['Bakalavr']['start'] == '2012-09'
        jobs = a['work']['jobs']
        assert [j['company'] for j in jobs] == ['Kapital Bank', 'Azercell Telecom', 'PASHA Bank']
        assert jobs[0]['current'] and jobs[0]['seniority'] == 'Departament rəhbəri' and jobs[2]['type'] == 'Təcrübə proqramı'
        assert {c['name'] for c in a['certs']['items']} == {'PMP', 'Google Data Analytics'}
        eng = [i for i in a['languages']['items'] if i['lang'] == 'İngilis dili'][0]
        assert eng == {'lang': 'İngilis dili', 'level': 'C1', 'cert': 'IELTS', 'certScore': '7.0–7.5'}
        assert {s['sport'] for s in a['sport']['items']} == {'Futbol', 'Şahmat'}

    def test_azerbaijani_cv(self):
        a = self._read('cv_az.txt')['answers']
        assert a['education']['degrees'][0]['university'] == 'Bakı Dövlət Universiteti (BDU)'
        assert a['work']['jobs'][0]['company'] == 'Bakcell' and a['work']['jobs'][0]['current']
        assert {i['lang'] for i in a['languages']['items']} == {'İngilis dili', 'Rus dili'}
        assert [c['name'] for c in a['certs']['items']] == ['HubSpot Inbound Marketing']  # 'Google Ads' as a skill is not a certificate
