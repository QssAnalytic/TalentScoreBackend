"""Read a CV (PDF, DOCX or TXT) and pre-fill the v2 talent questionnaire.

Two passes: an LLM reads the text into the questionnaire's JSON (when an OpenAI
key is configured), and a keyword pass that always runs fills in what it can
recognise on its own (languages, tools, degrees). Every value is checked against
the questionnaire's own option lists, so nothing unknown reaches the form.
"""
import io
import json
import logging
import re

logger = logging.getLogger('talent_score.cv')

MAX_CHARS = 15000

LEVELS = ['Orta təhsil', 'Peşə təhsili', 'Bakalavr', 'Magistratura', 'PhD']
DEGREE_LEVELS = ['Bakalavr', 'Magistratura', 'PhD']
LANGS = ['İngilis dili', 'Rus dili', 'Türk dili', 'Alman dili', 'Fransız dili', 'İspan dili', 'İtalyan dili',
         'Ərəb dili', 'Çin dili', 'Yapon dili', 'Koreya dili', 'Fars dili', 'Gürcü dili']
CEFR = ['A1', 'A2', 'B1', 'B2', 'C1', 'C2']
SENIORITY = ['Təcrübəçi', 'Kiçik mütəxəssis', 'Mütəxəssis', 'Baş mütəxəssis', 'Komanda rəhbəri', 'Departament rəhbəri', 'Top menecment']
JOB_TYPES = ['Tam ştat', 'Yarım ştat', 'Təcrübə proqramı', 'Frilans', 'Sahibkar']
TOOLS = {
    'office': ['Excel', 'Word', 'PowerPoint', 'Outlook', 'Google Workspace'],
    'data': ['SQL', 'Power BI', 'Tableau', 'SPSS'],
    'programming': ['Python', 'Java', 'C/C++', 'C#', 'JavaScript', 'TypeScript', 'HTML/CSS', 'Kotlin', 'Swift', 'R', 'PHP', 'Go'],
    'design': ['Figma', 'Canva', 'Photoshop', 'Illustrator', 'After Effects'],
    'ai': ['ChatGPT', 'Copilot', 'Midjourney', 'Gemini', 'Claude'],
}
SPORTS = ['Futbol', 'Basketbol', 'Voleybol', 'Handbol', 'Güləş', 'Boks', 'Döyüş növləri', 'Atletika', 'Üzgüçülük',
          'Tennis', 'Stolüstü tennis', 'Badminton', 'Gimnastika', 'Şahmat']
CREATIVE = ['Rəsm', 'Musiqi', 'Rəqs', 'Yazıçılıq', 'Fotoqrafiya', 'Video və montaj', 'Aktyorluq',
            'Dizayn və illüstrasiya', 'İctimai çıxış və debat', 'Könüllülük']
CERT_CATEGORIES = ['Maliyyə və mühasibatlıq', 'Layihə idarəetməsi', 'İT və texnologiya', 'Marketinq', 'İnsan resursları', 'Digər']


# ---------------------------------------------------------------- text
def extract_text(name, data):
    name = (name or '').lower()
    if name.endswith('.pdf'):
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(data))
        text = '\n'.join((p.extract_text() or '') for p in reader.pages[:10])
    elif name.endswith('.docx'):
        import docx
        d = docx.Document(io.BytesIO(data))
        parts = [p.text for p in d.paragraphs]
        for t in d.tables:
            for row in t.rows:
                parts.append(' | '.join(c.text for c in row.cells))
        text = '\n'.join(parts)
    elif name.endswith('.txt'):
        text = data.decode('utf-8', errors='ignore')
    else:
        raise ValueError('unsupported')
    text = re.sub(r'[ \t]+', ' ', text)
    return re.sub(r'\n{3,}', '\n\n', text).strip()[:MAX_CHARS]


# ---------------------------------------------------------------- keyword pass
LANG_WORDS = {
    'İngilis dili': ['english', 'ingilis', 'английский'], 'Rus dili': ['russian', 'rus dili', 'русский'],
    'Türk dili': ['turkish', 'türk dili', 'türkçe'], 'Alman dili': ['german', 'alman', 'deutsch'],
    'Fransız dili': ['french', 'fransız', 'français'], 'İspan dili': ['spanish', 'ispan', 'español'],
    'İtalyan dili': ['italian', 'italyan'], 'Ərəb dili': ['arabic', 'ərəb'], 'Çin dili': ['chinese', 'mandarin', 'çin dili'],
    'Yapon dili': ['japanese', 'yapon'], 'Koreya dili': ['korean', 'koreya'], 'Fars dili': ['persian', 'farsi', 'fars dili'],
    'Gürcü dili': ['georgian', 'gürcü'],
}
TOOL_WORDS = {
    'Excel': [r'\bexcel\b'], 'Word': [r'\bms word\b', r'\bmicrosoft word\b', r'\bword\b(?=.*(excel|powerpoint))'],
    'PowerPoint': [r'powerpoint'], 'Outlook': [r'\boutlook\b'], 'Google Workspace': [r'google workspace', r'g suite', r'google sheets'],
    'SQL': [r'\bsql\b', r'postgres', r'mysql'], 'Power BI': [r'power ?bi'], 'Tableau': [r'tableau'], 'SPSS': [r'\bspss\b'],
    'Python': [r'\bpython\b'], 'Java': [r'\bjava\b(?!script)'], 'C/C++': [r'\bc\+\+', r'\bc/c\+\+'], 'C#': [r'\bc#', r'\.net\b'],
    'JavaScript': [r'javascript', r'\bnode\.?js\b', r'\breact\b'], 'TypeScript': [r'typescript'], 'HTML/CSS': [r'\bhtml', r'\bcss\b'],
    'Kotlin': [r'kotlin'], 'Swift': [r'\bswift\b'], 'R': [r'\br\b(?= ?(programming|studio|,|/))', r'rstudio'], 'PHP': [r'\bphp\b'], 'Go': [r'\bgolang\b'],
    'Figma': [r'figma'], 'Canva': [r'canva'], 'Photoshop': [r'photoshop'], 'Illustrator': [r'illustrator'], 'After Effects': [r'after ?effects'],
    'ChatGPT': [r'chatgpt', r'openai'], 'Copilot': [r'copilot'], 'Midjourney': [r'midjourney'], 'Gemini': [r'\bgemini\b'], 'Claude': [r'\bclaude\b'],
}
CEFR_RE = re.compile(r'\b(A1|A2|B1|B2|C1|C2)\b')


def keyword_pass(text):
    low = text.lower()
    out = {}
    # degrees
    levels = []
    if re.search(r'\bph\.?d\b|doktorantura|doctor of philosophy', low):
        levels.append('PhD')
    if re.search(r'master|magistr|\bmsc\b|\bm\.sc\b|\bmba\b|\bma\b(?= in)', low):
        levels.append('Magistratura')
    if re.search(r'bachelor|bakalavr|\bbsc\b|\bb\.sc\b|\bba\b(?= in)', low):
        levels.append('Bakalavr')
    if levels:
        top = next(l for l in ['PhD', 'Magistratura', 'Bakalavr'] if l in levels)
        out['education'] = {'level': top, 'degrees': [{'level': l} for l in DEGREE_LEVELS if l in levels]}
    # languages: the level/certificate written right after each language name
    items = []
    for lang, words in LANG_WORDS.items():
        pos = min((low.find(w) for w in words if w in low), default=-1)
        if pos < 0:
            continue
        seg = re.split(r'[,;|\n•·]', text[pos:pos + 80])[0]
        item = {'lang': lang}
        m = CEFR_RE.search(seg)
        if m:
            item['level'] = m.group(1)
        sl = seg.lower()
        if 'ielts' in sl:
            item['cert'] = 'IELTS'
        elif 'toefl' in sl:
            item['cert'] = 'TOEFL iBT'
        items.append(item)
    if items:
        out['languages'] = {'items': items}
    # tools
    digital = {}
    for group, names in TOOLS.items():
        found = {n: '' for n in names if any(re.search(p, low) for p in TOOL_WORDS.get(n, []))}
        if found:
            digital[group] = found
    if digital:
        out['digital'] = digital
    return out


# ---------------------------------------------------------------- LLM pass
SCHEMA_HINT = {
    'education': {
        'level': LEVELS,
        'degrees': [{'level': DEGREE_LEVELS, 'country': 'country name in Azerbaijani, e.g. Azərbaycan, Türkiyə, Almaniya',
                     'university': 'string', 'major': 'string', 'start': 'YYYY-MM', 'end': 'YYYY-MM or empty',
                     'current': 'boolean', 'gpa': 'number as string or empty', 'gpaScale': '4, 5 or 100'}],
        'olympiad': ['Bəli', 'Xeyr', ''],
    },
    'languages': {'items': [{'lang': LANGS, 'level': CEFR, 'cert': ['IELTS', 'TOEFL iBT', 'Duolingo', 'Cambridge', 'Digər', 'Yoxdur']}]},
    'work': {'has': ['Bəli', 'Xeyr'], 'jobs': [{'company': 'string', 'position': 'string', 'industry': 'string',
                                               'type': JOB_TYPES, 'seniority': SENIORITY, 'start': 'YYYY-MM',
                                               'end': 'YYYY-MM or empty', 'current': 'boolean', 'achievement': 'one short line or empty'}]},
    'digital': {g: {n: ['İlkin', 'Orta', 'İrəli', ''] for n in names} for g, names in TOOLS.items()},
    'certs': {'items': [{'name': 'string', 'issuer': 'string', 'year': 'YYYY', 'category': CERT_CATEGORIES}]},
    'creative': {'items': [{'skill': CREATIVE}]},
    'sport': {'items': [{'sport': SPORTS}]},
}

PROMPT = (
    'You read a CV and fill in a questionnaire. Return ONLY JSON matching this schema. '
    'Lists of strings in the schema are the ONLY allowed values for that field. '
    'Leave out anything the CV does not state; never guess. Dates as YYYY-MM. '
    'Write company, position, university and major in the CV\'s own words. Schema:\n'
)


def llm_pass(text, api_key):
    if not api_key:
        return {}
    try:
        import openai
        openai.api_key = api_key
        resp = openai.ChatCompletion.create(
            model='gpt-4o-mini',
            temperature=0,
            response_format={'type': 'json_object'},
            messages=[
                {'role': 'system', 'content': PROMPT + json.dumps(SCHEMA_HINT, ensure_ascii=False)},
                {'role': 'user', 'content': text},
            ],
            request_timeout=40,
        )
        return json.loads(resp['choices'][0]['message']['content'])
    except Exception:
        logger.exception('CV import: the language model step failed; using the keyword pass only')
        return {}


# ---------------------------------------------------------------- clean + merge
def _s(v, allowed=None, max_len=120):
    if not isinstance(v, str):
        return ''
    v = v.strip()[:max_len]
    if allowed is not None and v not in allowed:
        return ''
    return v


def _ym(v):
    v = _s(v, max_len=10)
    m = re.match(r'^(\d{4})-(\d{1,2})', v)
    if m and 1 <= int(m.group(2)) <= 12:
        return f'{m.group(1)}-{int(m.group(2)):02d}'
    m = re.match(r'^(\d{4})$', v)
    return f'{m.group(1)}-09' if m else ''


def clean(raw):
    raw = raw if isinstance(raw, dict) else {}
    out = {}
    e = raw.get('education') or {}
    if isinstance(e, dict):
        edu = {}
        if _s(e.get('level'), LEVELS):
            edu['level'] = e['level']
        degrees = []
        for d in (e.get('degrees') or [])[:3]:
            if not isinstance(d, dict) or not _s(d.get('level'), DEGREE_LEVELS):
                continue
            deg = {'level': d['level']}
            for k in ('country', 'university', 'major'):
                if _s(d.get(k)):
                    deg[k] = _s(d.get(k))
            for k in ('start', 'end'):
                if _ym(d.get(k)):
                    deg[k] = _ym(d.get(k))
            if d.get('current') is True:
                deg['current'] = True
            if _s(str(d.get('gpa') or '')) and _s(str(d.get('gpaScale') or ''), ['4', '5', '100']):
                deg['gpa'], deg['gpaScale'] = str(d['gpa'])[:6], str(d['gpaScale'])
            degrees.append(deg)
        if degrees:
            edu['degrees'] = degrees
        if edu:
            out['education'] = edu
    langs = []
    for it in ((raw.get('languages') or {}).get('items') or [])[:8]:
        if isinstance(it, dict) and _s(it.get('lang'), LANGS):
            item = {'lang': it['lang']}
            if _s(it.get('level'), CEFR):
                item['level'] = it['level']
            if _s(it.get('cert'), ['IELTS', 'TOEFL iBT', 'Duolingo', 'Cambridge', 'Digər']):
                item['cert'] = it['cert']
            langs.append(item)
    if langs:
        out['languages'] = {'items': langs}
    jobs = []
    for j in ((raw.get('work') or {}).get('jobs') or [])[:8]:
        if not isinstance(j, dict) or not (_s(j.get('company')) or _s(j.get('position'))):
            continue
        job = {k: _s(j.get(k)) for k in ('company', 'position', 'industry', 'achievement') if _s(j.get(k))}
        if _s(j.get('type'), JOB_TYPES):
            job['type'] = j['type']
        if _s(j.get('seniority'), SENIORITY):
            job['seniority'] = j['seniority']
        for k in ('start', 'end'):
            if _ym(j.get(k)):
                job[k] = _ym(j.get(k))
        if j.get('current') is True:
            job['current'] = True
        jobs.append(job)
    if jobs:
        out['work'] = {'has': 'Bəli', 'jobs': jobs}
    dig = {}
    for g, names in TOOLS.items():
        src = (raw.get('digital') or {}).get(g) or {}
        if isinstance(src, dict):
            found = {n: _s(src.get(n), ['İlkin', 'Orta', 'İrəli', '']) for n in names if n in src}
            if found:
                dig[g] = found
    if dig:
        out['digital'] = dig
    certs = []
    for c in ((raw.get('certs') or {}).get('items') or [])[:10]:
        if isinstance(c, dict) and _s(c.get('name')):
            certs.append({'name': _s(c['name']), 'issuer': _s(c.get('issuer')), 'year': _s(str(c.get('year') or ''), max_len=4),
                          'category': _s(c.get('category'), CERT_CATEGORIES) or 'Digər'})
    if certs:
        out['certs'] = {'items': certs}
    cr = [{'skill': i['skill']} for i in ((raw.get('creative') or {}).get('items') or []) if isinstance(i, dict) and _s(i.get('skill'), CREATIVE)]
    if cr:
        out['creative'] = {'items': cr[:6]}
    sp = [{'sport': i['sport']} for i in ((raw.get('sport') or {}).get('items') or []) if isinstance(i, dict) and _s(i.get('sport'), SPORTS)]
    if sp:
        out['sport'] = {'items': sp[:6]}
    return out


def merge(primary, extra):
    """Keep everything from the LLM pass; add what only the keyword pass found."""
    out = json.loads(json.dumps(primary))
    if 'education' not in out and 'education' in extra:
        out['education'] = extra['education']
    if 'languages' in extra:
        have = {i['lang']: i for i in out.get('languages', {}).get('items', [])}
        for i in extra['languages']['items']:
            if i['lang'] not in have:
                have[i['lang']] = i
            else:
                for k, v in i.items():
                    have[i['lang']].setdefault(k, v)
        out['languages'] = {'items': list(have.values())}
    for g, tools in (extra.get('digital') or {}).items():
        cur = out.setdefault('digital', {}).setdefault(g, {})
        for n, lvl in tools.items():
            cur.setdefault(n, lvl)
    return out


def read_cv(name, data, api_key=None):
    text = extract_text(name, data)
    if len(text) < 40:
        return {'answers': {}, 'source': 'empty'}
    llm = clean(llm_pass(text, api_key))
    kw = clean(keyword_pass(text))
    return {'answers': merge(llm, kw), 'source': 'ai' if llm else 'keywords'}
