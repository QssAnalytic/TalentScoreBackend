"""Talent test v2: scoring for the redesigned, grouped questionnaire.

Every answer maps to a "rarity weight" in (0, 1]: 1 means the most common answer
(or "none"), lower means rarer and therefore better. This is the same convention
as the original scoring (score shown in the report = 1 - weight), and the weights
of options that existed before are taken over unchanged from answer_data.json.

The weights live only on the server, so the browser never sees them.
"""
from datetime import date

MIN_WEIGHT = 0.0001


def _clamp(w):
    try:
        w = float(w)
    except (TypeError, ValueError):
        return 1.0
    return max(MIN_WEIGHT, min(1.0, w))


def _pick(table, key, default=1.0):
    return table.get(key, default) if key else default


def _ratio_weight(ratio):
    """Original find_divide(): share of the maximum score -> weight."""
    if ratio is None:
        return 1.0
    if ratio < 0.43:
        return 1.0
    if ratio < 0.56:
        return 0.8
    if ratio < 0.72:
        return 0.5
    if ratio < 0.85:
        return 0.2
    return 0.05


def _years_weight(years):
    """Original get_date_weight(): years of experience -> weight."""
    if years < 1:
        return 0.9
    if years < 3:
        return 0.7
    if years < 5:
        return 0.5
    if years < 10:
        return 0.3
    if years < 20:
        return 0.1
    return 0.01


def _month(value):
    """'2023-09' (or '2023-09-01') -> date, else None."""
    if not value or not isinstance(value, str):
        return None
    try:
        parts = value.split('-')
        return date(int(parts[0]), int(parts[1]) if len(parts) > 1 else 1, 1)
    except (ValueError, IndexError):
        return None


def _num(value):
    try:
        return float(str(value).replace(',', '.'))
    except (TypeError, ValueError):
        return None


def _geo_mean(values):
    values = [v for v in values if v is not None]
    if not values:
        return 1.0
    prod = 1.0
    for v in values:
        prod *= v
    return prod ** (1 / len(values))


# ---------------------------------------------------------------- education
OCCUPATION = {'Təhsil alıram': 1, 'Çalışıram': 0.8, 'Hər ikisi': 0.5, 'İş axtarıram': 1, 'Digər': 1}
LEVEL = {'Orta təhsil': 1, 'Peşə təhsili': 0.6, 'Bakalavr': 0.35, 'Magistratura': 0.07, 'PhD': 0.0007}
SCHOOL = {'Əlaçı': 0.1, 'Zərbəçi': 0.3, 'Heç biri': 1}
OLYMP_ROUND = {'Rayon': 0.5, 'Region': 0.3, 'Respublika': 0.1, 'Beynəlxalq': 0.01}
PLACE = {'1': 0.1, '2': 0.2, '3': 0.3, '4': 1}


def _degree_weight(deg):
    parts = []
    gpa, scale = _num(deg.get('gpa')), _num(deg.get('gpaScale'))
    if gpa is not None and scale:
        parts.append(_ratio_weight(gpa / scale))
    if deg.get('admission') in ('Lokal imtahan', 'Hər ikisi'):
        score, mx = _num(deg.get('examScore')), _num(deg.get('examMax'))
        if score is not None and mx:
            parts.append(_ratio_weight(score / mx))
    return _geo_mean(parts)


def education_weight(edu):
    edu = edu or {}
    occupation = _pick(OCCUPATION, edu.get('occupation'))
    level = _pick(LEVEL, edu.get('level'))
    school = _pick(SCHOOL, edu.get('schoolGrade'))
    degree = 1.0
    for d in edu.get('degrees') or []:
        degree *= _degree_weight(d)
    olymp = 1.0
    if edu.get('olympiad') == 'Bəli':
        best = [_pick(OLYMP_ROUND, o.get('round')) * _pick(PLACE, str(o.get('place') or ''), 1) for o in edu.get('olympiads') or []]
        olymp = min(best) if best else 1.0
    return _clamp(occupation * level * (school * degree * olymp) ** (1 / 3))


# ---------------------------------------------------------------- languages
LANG_LEVEL = {'A1': 0.95, 'A2': 0.85, 'B1': 0.65, 'B2': 0.4, 'C1': 0.15, 'C2': 0.05}
IELTS = {'4.0': 0.65, '4.5–5.0': 0.5, '5.5': 0.4, '6.0': 0.15, '6.5': 0.08, '7.0–7.5': 0.03, '8.0–9.0': 0.0001}
TOEFL = {'≤31': 0.65, '32–45': 0.5, '46–59': 0.4, '60–78': 0.15, '79–93': 0.08, '94–109': 0.03, '110–120': 0.0001}
DUOLINGO = {'≤85': 0.5, '90–105': 0.4, '110–125': 0.1, '130–145': 0.03, '150–160': 0.001}
CAMBRIDGE = {'B2 First': 0.4, 'C1 Advanced': 0.08, 'C2 Proficiency': 0.001}


def _lang_item_weight(item):
    level = _pick(LANG_LEVEL, item.get('level'))
    cert, score = item.get('cert'), item.get('certScore')
    table = {'IELTS': IELTS, 'TOEFL iBT': TOEFL, 'Duolingo': DUOLINGO, 'Cambridge': CAMBRIDGE}.get(cert)
    if table and score in table:
        return min(level, table[score])
    if cert and cert not in ('Yoxdur', '') and level < 1:
        return level * 0.8  # a certificate confirms the stated level
    return level


def language_weight(lang):
    lang = lang or {}
    if lang.get('none') or not lang.get('items'):
        return 1.0
    w = 1.0
    for item in lang['items']:
        w *= _lang_item_weight(item)
    return _clamp(w)


# ---------------------------------------------------------------- work
SENIORITY = {'Təcrübəçi': 0.9, 'Kiçik mütəxəssis': 0.7, 'Mütəxəssis': 0.5, 'Baş mütəxəssis': 0.3,
             'Komanda rəhbəri': 0.25, 'Departament rəhbəri': 0.05, 'Top menecment': 0.005}
JOB_TYPE = {'Tam ştat': 1, 'Yarım ştat': 1, 'Təcrübə proqramı': 1, 'Frilans': 1, 'Sahibkar': 0.8}
TEAM = {'0': 1, '1–5': 0.8, '6–20': 0.6, '20+': 0.4}
# The removed "Əmək fəaliyyəti forması" question used to multiply in a factor
# (Ali ixtisas 0.1 ... Fiziki əmək 0.8). This keeps scores on the same scale.
WORK_CALIBRATION = 0.3
TOP_CERTS = ('CFA', 'ACCA', 'CPA', 'PMP', 'CISSP', 'CIMA', 'FRM', 'AWS Certified Solutions Architect', 'CCNP', 'CCIE')


def _cert_factor(certs, it_only=None):
    factor = 1.0
    for c in (certs or {}).get('items') or []:
        is_it = c.get('category') == 'İT və texnologiya'
        if it_only is not None and is_it != it_only:
            continue
        name = (c.get('name') or '').upper()
        factor *= 0.6 if any(t.upper() in name for t in TOP_CERTS) else 0.85
    return max(factor, 0.3)


def work_weight(work, certs=None, today=None):
    work = work or {}
    jobs = work.get('jobs') or []
    if work.get('has') != 'Bəli' or not jobs:
        # No jobs, but professional certificates still count a little.
        cf = _cert_factor(certs, it_only=False)
        return _clamp(cf) if cf < 1 else 1.0
    today = today or date.today()
    days = 0
    best = 1.0
    for j in jobs:
        start = _month(j.get('start'))
        end = today if j.get('current') else _month(j.get('end'))
        if start and end and end > start:
            days += (end - start).days
        w = _pick(SENIORITY, j.get('seniority'), 0.7) * _pick(JOB_TYPE, j.get('type')) * _pick(TEAM, j.get('team'))
        best = min(best, w)
    years = days / 365.25
    w = best * _years_weight(years) * WORK_CALIBRATION * _cert_factor(certs, it_only=False)
    return _clamp(w)


# ---------------------------------------------------------------- digital skills
LEVEL3 = {'İlkin': 0.7, 'Orta': 0.5, 'İrəli': 0.3}
CODE_LEVEL = {'İlkin': 0.7, 'Orta': 0.4, 'İrəli': 0.15}
TOOLS = {
    'office': {'Excel': 0.2, 'Word': 1, 'PowerPoint': 0.4, 'Outlook': 1, 'Google Workspace': 0.6},
    'data': {'SQL': 0.2, 'Power BI': 0.25, 'Tableau': 0.3, 'SPSS': 0.4},
    'programming': {'Python': 0.3, 'Java': 0.4, 'C/C++': 0.5, 'C#': 0.5, 'JavaScript': 0.4, 'HTML/CSS': 0.6,
                    'Kotlin': 0.5, 'Swift': 0.5, 'R': 0.5, 'PHP': 0.5, 'Go': 0.4, 'TypeScript': 0.4},
    'design': {'Figma': 0.4, 'Canva': 0.9, 'Photoshop': 0.5, 'Illustrator': 0.5, 'After Effects': 0.4},
    'ai': {'ChatGPT': 0.9, 'Copilot': 0.8, 'Midjourney': 0.8, 'Gemini': 0.9, 'Claude': 0.9},
}


def digital_weight(dig, certs=None):
    dig = dig or {}
    if dig.get('none'):
        return 1.0
    groups = []
    for key, table in TOOLS.items():
        items = dig.get(key) or {}
        levels = CODE_LEVEL if key == 'programming' else LEVEL3
        ws = [_pick(table, name, 0.6) * _pick(levels, lvl, 0.7) for name, lvl in items.items() if lvl]
        if ws:
            groups.append(min(ws))
    for other in dig.get('other') or []:
        if other.get('name') and other.get('level'):
            groups.append(0.6 * _pick(LEVEL3, other['level'], 0.7))
    if not groups:
        return 1.0
    groups.sort()
    w = groups[0]
    for g in groups[1:]:
        w *= g ** 0.25  # breadth helps, but the strongest area counts most
    return _clamp(w * _cert_factor(certs, it_only=True))


# ---------------------------------------------------------------- creative
CREATIVE_LEVEL = {'Həvəskar': 0.3, 'Peşəkar': 0.05}
ACH_ROUND = {'Rayon': 0.6, 'Region': 0.4, 'Respublika': 0.2, 'Beynəlxalq': 0.05}
ACH_PLACE = {'1': 0.3, '2': 0.5, '3': 0.7, 'İştirak': 1}


def creative_weight(cr):
    cr = cr or {}
    if cr.get('none') or not cr.get('items'):
        return 1.0
    w = 1.0
    for it in cr['items']:
        a = _pick(ACH_ROUND, it.get('achRound')) * _pick(ACH_PLACE, str(it.get('achPlace') or ''), 1) if it.get('achRound') else 1
        w *= _pick(CREATIVE_LEVEL, it.get('level'), 0.3) * a
    return _clamp(w)


# ---------------------------------------------------------------- sport
SPORT_YEARS = {'<1': 1, '1–3': 0.9, '3–5': 0.8, '5+': 0.7}
COMP = {'Rayon': 1, 'Region': 0.1, 'Respublika': 0.03, 'Avropa': 0.02, 'Dünya': 0.01, 'Olimpiya oyunları': 0.002}
SPORT_PLACE = {'1': 0.3, '2': 0.5, '3': 0.7, '4': 1, '5': 1}


def sport_weight(sp):
    sp = sp or {}
    if sp.get('none') or not sp.get('items'):
        return 1.0
    w = 1.0
    for it in sp['items']:
        years = _pick(SPORT_YEARS, it.get('years'))
        if it.get('level') == 'Peşəkar':
            comp = _pick(COMP, it.get('comp')) * _pick(SPORT_PLACE, str(it.get('place') or ''), 1) if it.get('comp') else 1
            w *= 0.03 * comp * years
        else:
            w *= 0.3 * years
    return _clamp(w)


# ---------------------------------------------------------------- report
def _score(weight):
    return 0 if weight >= 1 else round(1 - weight, 9)


def _label(weight):
    v = round(1 - weight, 2)
    if v <= 0.2:
        return 'limited'
    if v <= 0.4:
        return 'decent'
    if v <= 0.6:
        return 'moderate'
    if v <= 0.8:
        return 'solid'
    return 'extensive'


AREAS = [
    ('education', 'Education'),
    ('language', 'Language skills'),
    ('special', 'Special talent'),
    ('sport', 'Sport skills'),
    ('work', 'Work experience'),
    ('program', 'Program skills'),
]


def score_v2(answers, today=None):
    """answers: the v2 questionnaire JSON. Returns the report data dict
    in the same shape the original scoring returned."""
    a = answers or {}
    certs = a.get('certs')
    weights = {
        'education': education_weight(a.get('education')),
        'language': language_weight(a.get('languages')),
        'special': creative_weight(a.get('creative')),
        'sport': sport_weight(a.get('sport')),
        'work': work_weight(a.get('work'), certs, today=today),
        'program': digital_weight(a.get('digital'), certs),
    }
    return {k: {'text': text, 'score': _score(weights[k]), 'result': _label(weights[k])} for k, text in AREAS}
