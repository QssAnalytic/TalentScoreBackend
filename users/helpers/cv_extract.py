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


def _low(t):
    # 'İ'.lower() is two characters in Python; keep one so positions line up
    return t.replace('İ', 'i').lower()


def keyword_pass(text):
    low = _low(text)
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
        sl = _low(seg)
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


# ---------------------------------------------------------------- structured keyword pass
# Works without the language model: finds sections, date ranges, degrees,
# universities, jobs, certificates, sports and creative skills.
MONTHS = {
    'jan': 1, 'feb': 2, 'mar': 3, 'apr': 4, 'may': 5, 'jun': 6, 'jul': 7, 'aug': 8, 'sep': 9, 'oct': 10, 'nov': 11, 'dec': 12,
    'yan': 1, 'fev': 2, 'apr': 4, 'iyn': 6, 'iyun': 6, 'iyl': 7, 'iyul': 7, 'avq': 8, 'sen': 9, 'okt': 10, 'noy': 11, 'dek': 12,
    'янв': 1, 'фев': 2, 'мар': 3, 'апр': 4, 'май': 5, 'мая': 5, 'июн': 6, 'июл': 7, 'авг': 8, 'сен': 9, 'окт': 10, 'ноя': 11, 'дек': 12,
}
MON_RE = r'(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec|yan|fev|iyn|iyun|iyl|iyul|avq|sen|okt|noy|dek|mart|aprel|yanvar|fevral|avqust|sentyabr|oktyabr|noyabr|dekabr|янв|фев|мар|апр|май|мая|июн|июл|авг|сен|окт|ноя|дек)[a-zа-яəğıöşüç]*\.?'
ONE = rf'(?:({MON_RE})\s*|(\d{{1,2}})[./])?((?:19|20)\d{{2}})'
NOW = r'(present|current|now|ongoing|till now|to date|indiyədək|indiyə qədər|hal-hazırda|halhazırda|hazırda|bu günə qədər|davam edir|по настоящее время|наст\.? время|н\.в\.)'
RANGE_RE = re.compile(rf'{ONE}\s*(?:-|–|—|to|until|qədər|по)\s*(?:{ONE}|{NOW})', re.I)
SINGLE_YEAR_RE = re.compile(r'\b((?:19|20)\d{2})\b')

HEADINGS = {
    'education': r'^(education|academic background|təhsil|təhsil məlumatları|образование)\b',
    'work': r'^(work experience|professional experience|experience|employment( history)?|career history|iş təcrübəsi|təcrübə|peşəkar təcrübə|опыт работы|опыт)\b',
    'skills': r'^(skills|technical skills|bacarıqlar|навыки|competencies)\b',
    'languages': r'^(languages|dillər|dil bilikləri|языки)\b',
    'certs': r'^(certifications?|certificates|licenses|courses|trainings?|sertifikatlar|kurslar|təlimlər|сертификаты|курсы)\b',
    'other': r'^(projects|volunteer(ing)?|awards|achievements|interests|hobbies|references|summary|profile|about me|haqqımda|layihələr|mükafatlar|maraqlar)\b',
}


def _month_num(tok):
    if not tok:
        return None
    t = tok.lower().strip('.')
    for k, v in MONTHS.items():
        if t.startswith(k):
            return v
    full = {'mart': 3, 'aprel': 4, 'yanvar': 1, 'fevral': 2, 'avqust': 8, 'sentyabr': 9, 'oktyabr': 10, 'noyabr': 11, 'dekabr': 12}
    return full.get(t)


def _ym_from(mon, num, year, default_month):
    m = _month_num(mon) or (int(num) if num and 1 <= int(num) <= 12 else None) or default_month
    return f'{year}-{m:02d}'


def find_range(line):
    m = RANGE_RE.search(line)
    if not m:
        return None
    g = m.groups()
    start = _ym_from(g[0], g[1], g[2], 9)
    if g[6]:
        return {'start': start, 'current': True, 'span': m.span()}
    end = _ym_from(g[3], g[4], g[5], 6)
    return {'start': start, 'end': end, 'span': m.span()}


def split_sections(lines):
    sec, out = 'top', {}
    for i, raw in enumerate(lines):
        t = raw.strip().strip(':').strip()
        if 0 < len(t) <= 40:
            for name, pat in HEADINGS.items():
                if re.match(pat, t, re.I):
                    sec = name
                    break
            else:
                out.setdefault(sec, []).append(i)
                continue
            continue
        out.setdefault(sec, []).append(i)
    return out


UNI_ALIASES = [
    (r'\bADA\b|ada university|ada universiteti', 'ADA Universiteti'),
    (r'\bADNSU\b|\bASOIU\b|oil and industry|neft və sənaye|oil academy|neft akademiya', 'Azərbaycan Dövlət Neft və Sənaye Universiteti (ADNSU)'),
    (r'\bBHOS\b|baku higher oil|ali neft məktəbi', 'Bakı Ali Neft Məktəbi'),
    (r'\bAzTU\b|azerbaijan technical university|texniki universitet', 'Azərbaycan Texniki Universiteti (AzTU)'),
    (r'\bBDU\b|\bBSU\b(?!.*slav)|baku state university|bakı dövlət universitet', 'Bakı Dövlət Universiteti (BDU)'),
    (r'\bUNEC\b|university of economics|iqtisad universitet', 'Azərbaycan Dövlət İqtisad Universiteti (UNEC)'),
    (r'khazar|xəzər', 'Xəzər Universiteti'),
    (r'medical university|tibb universitet', 'Azərbaycan Tibb Universiteti'),
    (r'pedagogical|pedaqoji', 'Azərbaycan Dövlət Pedaqoji Universiteti'),
    (r'architecture and construction|memarlıq və inşaat', 'Azərbaycan Memarlıq və İnşaat Universiteti'),
    (r'\bBEU\b|baku engineering university|mühəndislik universitet|qafqaz universitet', 'Bakı Mühəndislik Universiteti'),
    (r'university of languages|dillər universitet', 'Azərbaycan Dillər Universiteti'),
    (r'slavic|slavyan', 'Bakı Slavyan Universiteti'),
    (r'western caspian|qərbi kaspi', 'Qərbi Kaspi Universiteti'),
    (r'odlar yurdu', 'Odlar Yurdu Universiteti'),
    (r'\bUFAZ\b|french.azerbaijani|fransa.azərbaycan', 'Fransa-Azərbaycan Universiteti (UFAZ)'),
    (r'lomonosov|moscow state university.*baku|mdu.*bakı', 'Moskva Dövlət Universitetinin Bakı filialı'),
    (r'public administration|idarəçilik akademiya', 'Dövlət İdarəçilik Akademiyası'),
    (r'national aviation|aviasiya akademiya', 'Milli Aviasiya Akademiyası'),
    (r'ganja state|gəncə dövlət', 'Gəncə Dövlət Universiteti'),
    (r'sumgait state|sumqayıt dövlət', 'Sumqayıt Dövlət Universiteti'),
    (r'azerbaijan university\b|azərbaycan universiteti', 'Azərbaycan Universiteti'),
]
DEGREE_PATTERNS = [
    ('PhD', r'\bph\.?\s?d\b|doctor of philosophy|doktorantura|fəlsəfə doktoru|доктор'),
    ('Magistratura', r'\bmaster|\bmagist|\bm\.?sc\b|\bm\.?a\.?\b(?= )|\bmba\b|\bllm\b|магистр'),
    ('Bakalavr', r'\bbachelor|\bbakalavr|\bb\.?sc\b|\bb\.?a\.?\b(?= )|\bbba\b|\bllb\b|бакалавр'),
]
TITLE_WORDS = r'(analyst|manager|engineer|developer|specialist|intern|trainee|director|lead|officer|consultant|teacher|lecturer|assistant|coordinator|head|designer|accountant|auditor|scientist|researcher|architect|administrator|representative|executive|associate|founder|ceo|cto|cfo|coo|owner|freelance|mütəxəssis|menecer|meneceri|mühəndis|analitik|müəllim|rəhbər|rəhbəri|direktor|təcrübəçi|koordinator|məsləhətçi|dizayner|mühasib|auditor|tədqiqatçı|təsisçi|köməkçi)'
SENIORITY_RULES = [
    (r'\b(ceo|cto|cfo|coo|chief|founder|co-founder|owner|təsisçi|baş direktor|president)\b', 'Top menecment'),
    (r'\b(head of|director|direktor|departament|department head|vp|vice president)\b', 'Departament rəhbəri'),
    (r'\b(team lead|lead|rəhbər|rəhbəri|supervisor)\b', 'Komanda rəhbəri'),
    (r'\b(senior|baş |principal|sr\.?)\b', 'Baş mütəxəssis'),
    (r'\b(junior|jr\.?|kiçik|assistant|köməkçi)\b', 'Kiçik mütəxəssis'),
    (r'\b(intern|internship|trainee|təcrübəçi|стажер)\b', 'Təcrübəçi'),
]
TYPE_RULES = [
    (r'\b(intern|internship|trainee|təcrübəçi|təcrübə proqramı)\b', 'Təcrübə proqramı'),
    (r'\b(freelance|freelancer|frilans|self-employed)\b', 'Frilans'),
    (r'\b(founder|co-founder|owner|təsisçi|sahibkar)\b', 'Sahibkar'),
    (r'\b(part-time|part time|yarım ştat)\b', 'Yarım ştat'),
    (r'\b(full-time|full time|tam ştat)\b', 'Tam ştat'),
]
INDUSTRY_RULES = [
    (r'bank|kapital|pasha|abb\b|unibank|leobank|finance|maliyyə|insurance|sığorta|investment', 'Bank və maliyyə'),
    (r'\bsoftware|\bit\b|tech|telecom|azercell|bakcell|nar\b|digital|data|ai\b', 'İT və telekommunikasiya'),
    (r'university|universitet|school|məktəb|academy|akademiya|education|təhsil|teacher|müəllim', 'Təhsil'),
    (r'hospital|clinic|xəstəxana|klinika|health|səhiyyə|pharma', 'Səhiyyə'),
    (r'socar|\bbp\b|oil|gas|neft|qaz|energy|enerji|azerenerji', 'Neft-qaz və enerji'),
    (r'ministry|nazirlik|agency|agentlik|state|dövlət|government|komitə', 'Dövlət sektoru'),
    (r'retail|sales|satış|trade|ticarət|market', 'Ticarət və satış'),
    (r'consult|deloitte|pwc|kpmg|\bey\b|ernst|audit', 'Konsaltinq və audit'),
    (r'marketing|marketinq|media|agency|reklam|advertising', 'Marketinq və media'),
    (r'logistic|logistika|transport|nəqliyyat|airline|azal|shipping', 'Logistika və nəqliyyat'),
    (r'undp|unicef|world bank|ngo|qht|united nations|usaid|giz|red cross', 'QHT və beynəlxalq təşkilatlar'),
    (r'hotel|otel|tourism|turizm|restaurant', 'Turizm və qonaqpərvərlik'),
    (r'law firm|hüquq|legal', 'Hüquq'),
    (r'construction|tikinti|real estate|daşınmaz', 'Tikinti və daşınmaz əmlak'),
]
CERT_PATTERNS = [
    (r'\bPMP\b', 'PMP', 'Layihə idarəetməsi'), (r'\bACCA\b', 'ACCA', 'Maliyyə və mühasibatlıq'), (r'\bCFA\b', 'CFA', 'Maliyyə və mühasibatlıq'),
    (r'\bCPA\b', 'CPA', 'Maliyyə və mühasibatlıq'), (r'\bCIMA\b', 'CIMA', 'Maliyyə və mühasibatlıq'), (r'\bFRM\b', 'FRM', 'Maliyyə və mühasibatlıq'),
    (r'PRINCE2', 'PRINCE2', 'Layihə idarəetməsi'), (r'\b(PSM|CSM|scrum master)\b', 'Scrum Master (PSM / CSM)', 'Layihə idarəetməsi'),
    (r'six sigma', 'Six Sigma', 'Layihə idarəetməsi'), (r'\bITIL\b', 'ITIL', 'İT və texnologiya'), (r'\bCCNA\b', 'CCNA', 'İT və texnologiya'),
    (r'\bCCNP\b', 'CCNP', 'İT və texnologiya'), (r'\bCISSP\b', 'CISSP', 'İT və texnologiya'), (r'security\+', 'CompTIA Security+', 'İT və texnologiya'),
    (r'aws certified[\w \-]*', None, 'İT və texnologiya'), (r'azure (fundamentals|administrator|developer)[\w \-]*', None, 'İT və texnologiya'),
    (r'google data analytics', 'Google Data Analytics', 'İT və texnologiya'), (r'google project management', 'Google Project Management', 'Layihə idarəetməsi'),
    (r'google ads', 'Google Ads', 'Marketinq'), (r'hubspot', 'HubSpot Inbound Marketing', 'Marketinq'), (r'\bSHRM', 'SHRM-CP', 'İnsan resursları'),
    (r'\bCIPD\b', 'CIPD', 'İnsan resursları'), (r'tensorflow developer', 'TensorFlow Developer', 'İT və texnologiya'),
]
SPORT_WORDS = {
    'Futbol': r'football|soccer|futbol', 'Basketbol': r'basketball|basketbol', 'Voleybol': r'volleyball|voleybol', 'Handbol': r'handball|handbol',
    'Güləş': r'wrestling|güləş', 'Boks': r'boxing|\bboks', 'Döyüş növləri': r'karate|taekwondo|judo|\bcüdo|martial arts|kikboks', 'Atletika': r'athletics|track and field|atletika|running|marathon|qaçış',
    'Üzgüçülük': r'swimming|üzgüçülük', 'Tennis': r'(?<!table )tennis(?! table)', 'Stolüstü tennis': r'table tennis|ping.?pong|stolüstü', 'Badminton': r'badminton',
    'Gimnastika': r'gymnastics|gimnastika', 'Şahmat': r'\bchess\b|şahmat',
}
CREATIVE_WORDS = {
    'Rəsm': r'\bdrawing|painting|\brəsm', 'Musiqi': r'\bmusic|piano|guitar|violin|singing|musiqi|gitara|skripka', 'Rəqs': r'\bdanc|rəqs',
    'Yazıçılıq': r'creative writing|blogging|poetry|yazıçılıq|şeir', 'Fotoqrafiya': r'photograph|fotoqraf', 'Video və montaj': r'video editing|videography|montaj',
    'Aktyorluq': r'acting|theatre|theater|aktyor|teatr', 'Dizayn və illüstrasiya': r'illustrat|illüstrasiya', 'İctimai çıxış və debat': r'debate|public speaking|debat|ictimai çıxış|toastmasters|\bmun\b|model united nations',
    'Könüllülük': r'volunteer|könüllü',
}
IELTS_BUCKETS = [(8.0, '8.0–9.0'), (7.0, '7.0–7.5'), (6.5, '6.5'), (6.0, '6.0'), (5.5, '5.5'), (4.5, '4.5–5.0'), (0, '4.0')]


def _nearby(lines, i, k=1):
    return ' '.join(lines[max(0, i - k): i + k + 1])


def _clean_piece(t):
    t = re.sub(r'\s{2,}', ' ', t).strip(' ,|–—-:•·*\t')
    return t[:90]


def parse_education(lines, idx):
    degrees = []
    for i in idx:
        line = lines[i]
        low = _low(line)
        level = next((lvl for lvl, pat in DEGREE_PATTERNS if re.search(pat, low)), None)
        if not level or any(d['level'] == level for d in degrees):
            continue
        pos = idx.index(i)
        after = []
        for j in idx[pos + 1: pos + 3]:
            if any(re.search(pat, _low(lines[j])) for _, pat in DEGREE_PATTERNS):
                break
            after.append(lines[j])
        before = lines[idx[pos - 1]] if pos > 0 and not any(re.search(pat, _low(lines[idx[pos - 1]])) for _, pat in DEGREE_PATTERNS) and not find_range(lines[idx[pos - 1]]) else ''
        ctx = ' '.join([line] + after)
        deg = {'level': level}
        for pat, name in UNI_ALIASES:
            if re.search(pat, ctx, re.I) or (before and re.search(pat, before, re.I)):
                deg['university'], deg['country'] = name, 'Azərbaycan'
                break
        else:
            m = re.search(r"([A-ZƏÖÜĞİŞÇ][\w'’.\- ]{2,60}(?:University|Universiteti|Universitet|Institute|İnstitutu|Academy|Akademiyası|College|School of [\w ]+))", ctx)
            if m:
                deg['university'] = _clean_piece(m.group(1))
        m = re.search(r'\bin\s+([A-Z][\w &/\-]{2,60})', line) or re.search(r'\bof\s+(?!science\b|arts\b)([A-Z][\w &/\-]{2,60})', line, re.I)
        if m and not re.search(r'universit|institut|academ|college', m.group(1), re.I):
            deg['major'] = _clean_piece(re.split(r',|\(|\d', m.group(1))[0])
        m = re.search(r'([^,.;\n]{3,60})\s+ixtisas', line, re.I)
        if m and 'major' not in deg:
            deg['major'] = _clean_piece(m.group(1))
        rng = find_range(ctx) or (find_range(before) if before else None)
        if rng:
            deg['start'] = rng['start']
            if rng.get('current'):
                deg['current'] = True
            else:
                deg['end'] = rng['end']
        g = re.search(r'gpa[:\s]*([0-4][.,]\d{1,2})\s*(?:/\s*(4|5)(?:[.,]0+)?)?', ctx, re.I)
        if g:
            deg['gpa'], deg['gpaScale'] = g.group(1).replace(',', '.'), g.group(2) or '4'
        degrees.append(deg)
    order = ['Bakalavr', 'Magistratura', 'PhD']
    degrees.sort(key=lambda d: order.index(d['level']))
    return degrees


def _guess(rules, text):
    for pat, val in rules:
        if re.search(pat, text, re.I):
            return val
    return ''


def parse_jobs(lines, idx):
    jobs = []
    for n, i in enumerate(idx):
        line = lines[i]
        rng = find_range(line)
        if not rng:
            continue
        rest = _clean_piece(line[:rng['span'][0]] + ' ' + line[rng['span'][1]:])
        prev = _clean_piece(lines[i - 1]) if i > 0 and i - 1 in idx and not find_range(lines[i - 1]) else ''
        nxt = _clean_piece(lines[i + 1]) if i + 1 < len(lines) and i + 1 in idx and not find_range(lines[i + 1]) else ''
        text = rest or prev
        position = company = ''
        m = re.match(r'(.+?)\s+(?:at|@|в)\s+(.+)', text, re.I)
        if m:
            position, company = m.group(1), m.group(2)
        else:
            parts = [p for p in re.split(r'\s*[|,–—]\s*|\s+-\s+', text) if p.strip()]
            if len(parts) >= 2:
                a, b = parts[0], parts[1]
                position, company = (a, b) if re.search(TITLE_WORDS, a, re.I) or not re.search(TITLE_WORDS, b, re.I) else (b, a)
            elif parts:
                if re.search(TITLE_WORDS, parts[0], re.I):
                    position = parts[0]
                    company = prev if prev and prev != parts[0] else (nxt if nxt and not re.search(TITLE_WORDS, nxt, re.I) else '')
                else:
                    company = parts[0]
                    position = prev if prev and re.search(TITLE_WORDS, prev, re.I) else (nxt if nxt and re.search(TITLE_WORDS, nxt, re.I) else '')
        position, company = _clean_piece(position), _clean_piece(company)
        if not (position or company):
            continue
        both = f'{position} {company}'
        job = {'position': position, 'company': company, 'start': rng['start']}
        if rng.get('current'):
            job['current'] = True
        else:
            job['end'] = rng['end']
        sen = _guess(SENIORITY_RULES, position) or ('Mütəxəssis' if position else '')
        if sen:
            job['seniority'] = sen
        t = _guess(TYPE_RULES, f'{both} {nxt}')
        if t:
            job['type'] = t
        ind = _guess(INDUSTRY_RULES, both)
        if ind:
            job['industry'] = ind
        jobs.append(job)
    # newest first, as most CVs list them
    jobs.sort(key=lambda j: (1 if j.get('current') else 0, j.get('end') or '9999', j.get('start') or ''), reverse=True)
    return jobs[:8]


def structured_pass(text):
    lines = [l for l in (x.strip() for x in text.splitlines()) if l]
    secs = split_sections(lines)
    out = {}
    edu_idx = secs.get('education') or list(range(len(lines)))
    degrees = parse_education(lines, edu_idx)
    if degrees:
        out['education'] = {'level': degrees[-1]['level'], 'degrees': degrees}
    work_idx = secs.get('work')
    if not work_idx:
        skip = set(secs.get('education', []))
        work_idx = [i for i in range(len(lines)) if i not in skip]
    jobs = parse_jobs(lines, work_idx)
    if jobs:
        out['work'] = {'has': 'Bəli', 'jobs': jobs}
    certs, seen = [], set()
    cert_lines = [lines[i] for i in secs.get('certs', [])] or [l for l in lines if re.search(r'certif|sertifikat|сертифик|license|lisenziya', l, re.I)]
    acronyms = [l for l in lines if re.search(r'\b(PMP|ACCA|CFA|CPA|CIMA|FRM|CISSP|CCNA|CCNP)\b', l)]
    cert_text = '\n'.join(dict.fromkeys(cert_lines + acronyms))
    for pat, name, cat in CERT_PATTERNS:
        for m in re.finditer(pat, cert_text, re.I):
            nm = name or _clean_piece(m.group(0)).title()
            if nm.lower() in seen:
                continue
            seen.add(nm.lower())
            line = next((l for l in cert_text.splitlines() if m.group(0) in l), '')
            yr = SINGLE_YEAR_RE.findall(line)
            certs.append({'name': nm, 'category': cat, 'year': yr[-1] if yr else ''})
            break
    if certs:
        out['certs'] = {'items': certs}
    low = _low(text)
    sports = [{'sport': k} for k, pat in SPORT_WORDS.items() if re.search(pat, low)]
    if sports:
        out['sport'] = {'items': sports}
    creative = [{'skill': k} for k, pat in CREATIVE_WORDS.items() if re.search(pat, low)]
    if creative:
        out['creative'] = {'items': creative}
    m = re.search(r'ielts[^0-9\n]{0,20}([4-9](?:[.,][05])?)', text, re.I)
    if m:
        v = float(m.group(1).replace(',', '.'))
        out['_ielts'] = next(b for lim, b in IELTS_BUCKETS if v >= lim)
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
            if _s(it.get('certScore'), ['4.0', '4.5–5.0', '5.5', '6.0', '6.5', '7.0–7.5', '8.0–9.0']):
                item['certScore'] = it['certScore']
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
    """Keep everything from the first source; add what only the second found."""
    out = json.loads(json.dumps(primary))
    e = extra or {}
    if 'education' in e:
        if 'education' not in out:
            out['education'] = e['education']
        else:
            have = {d['level']: d for d in out['education'].get('degrees', [])}
            for d in e['education'].get('degrees', []):
                if d['level'] in have:
                    for k, v in d.items():
                        have[d['level']].setdefault(k, v)
                else:
                    have[d['level']] = d
            out['education']['degrees'] = list(have.values())
            out['education'].setdefault('level', e['education'].get('level'))
    if 'languages' in e:
        have = {i['lang']: i for i in out.get('languages', {}).get('items', [])}
        for i in e['languages']['items']:
            if i['lang'] not in have:
                have[i['lang']] = i
            else:
                for k, v in i.items():
                    have[i['lang']].setdefault(k, v)
        out['languages'] = {'items': list(have.values())}
    if 'work' in e and not out.get('work', {}).get('jobs'):
        out['work'] = e['work']
    for g, tools in (e.get('digital') or {}).items():
        cur = out.setdefault('digital', {}).setdefault(g, {})
        for n, lvl in tools.items():
            cur.setdefault(n, lvl)
    for key, field in (('certs', 'name'), ('creative', 'skill'), ('sport', 'sport')):
        if key in e:
            items = out.setdefault(key, {}).setdefault('items', [])
            names = {str(i.get(field, '')).lower() for i in items}
            items.extend(i for i in e[key]['items'] if str(i.get(field, '')).lower() not in names)
    return out


def read_cv(name, data, api_key=None):
    text = extract_text(name, data)
    if len(text) < 40:
        return {'answers': {}, 'source': 'empty', 'text': text}
    llm = clean(llm_pass(text, api_key))
    structured = structured_pass(text)
    ielts = structured.pop('_ielts', None)
    kw = merge(clean(structured), clean(keyword_pass(text)))
    if ielts:
        for it in kw.get('languages', {}).get('items', []):
            if it['lang'] == 'İngilis dili':
                it.setdefault('cert', 'IELTS')
                if it['cert'] == 'IELTS':
                    it.setdefault('certScore', ielts)
    answers = merge(llm, kw) if llm else kw
    return {'answers': answers, 'source': 'ai' if llm else 'keywords', 'text': text}
