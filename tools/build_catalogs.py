#!/usr/bin/env python3
"""Generate _wrongbook/catalogs/*.json from the explorer's embedded #qbank-data.

Single source of truth: each explorer HTML owns its question rows (and BM owns
Qbankbm/data/qbank-data.json). Catalogs are a build-time projection of that data
so the wrongbook cannot drift from the browsable bank.

Usage:
  python tools/build_catalogs.py [--check] [--root REPO_ROOT]
"""
from __future__ import annotations
import argparse, json, re, sys
from pathlib import Path
from urllib.parse import quote

SUBJECTS = {
    'chem': ('qbank', 'IB_CHEM_EXPLORER_V2.html', '化学', 'Chemistry', '#3fb59a'),
    'bio': ('Qbankbio', 'IB_BIO_EXPLORER_V2.html', '生物', 'Biology', '#e0a46b'),
    'math': ('Qbankmathaa', 'IB_MATHAA_EXPLORER_V2.html', '数学 AA', 'Math AA', '#b5a5ee'),
    'phys': ('Qbankphysics', 'IB_PHYSICS_EXPLORER_V2.html', '物理', 'Physics', '#82c7eb'),
    'bm': ('Qbankbm', 'IB_BM_EXPLORER_V2.html', '商管 SL', 'Business Management SL', '#f3a1b9'),
}
UNITS = {
    'chem': [('structure-1','Structure 1'),('structure-2','Structure 2'),('structure-3','Structure 3'),
             ('reactivity-1','Reactivity 1'),('reactivity-2','Reactivity 2'),('reactivity-3','Reactivity 3')],
    'bio': [('a','A · Unity and diversity'),('b','B · Form and function'),
            ('c','C · Interaction and interdependence'),('d','D · Continuity and change')],
    'math': [('topic-1','Topic 1 · Number and algebra'),('topic-2','Topic 2 · Functions'),
             ('topic-3','Topic 3 · Geometry and trigonometry'),
             ('topic-4','Topic 4 · Statistics and probability'),('topic-5','Topic 5 · Calculus')],
    'phys': [('a','A · Space, time and motion'),('b','B · The particulate nature of matter'),
             ('c','C · Wave behaviour'),('d','D · Fields'),('e','E · Nuclear and quantum physics')],
    'bm': [(str(i), None) for i in range(1,6)],  # labels come from BM qbank-data.json units
}
MATH_TITLES = dict(UNITS['math'])

def clean_data_path(p: str) -> str:
    """Drop stray dots before separators (e.g. 'foo_a4d50471./q001.png')."""
    return re.sub(r'(?<=[A-Za-z0-9_])\./', '/', p or '')

def rel_url(subj_dir: str, p: str, clean: bool = True) -> str:
    if not p: return ''
    p = clean_data_path(p) if clean else p
    return '/' + subj_dir + '/' + quote(p.lstrip('/'), safe='/')

def paper_fmt(v: str) -> str:
    m = re.match(r'^paper_(\d+[a-z]?)$', v or '')
    return 'Paper ' + m.group(1).upper() if m else (v or '')

def clean_stem(s: str) -> str:
    s = re.sub(r'^\s*\d+\s*[.)]\s*', '', s or '')
    return re.sub(r'\s+', ' ', s).strip()[:180]

def unit_keys(k: str, codes: list[str]) -> list[str]:
    out = []
    for c in codes:
        u = ''
        if k == 'chem':
            m = re.match(r'^(Structure|Reactivity)\s+(\d+)', c or '')
            if m: u = m.group(1).lower() + '-' + m.group(2)
        elif k == 'math':
            m = re.search(r'(\d+)', c or '')
            if m: u = 'topic-' + m.group(1)
        elif k in ('bio', 'phys'):
            m = re.match(r'^([A-Ea-e])', c or '')
            if m: u = m.group(1).lower()
        elif k == 'bm':
            m = re.match(r'^(\d+)', c or '')
            if m: u = m.group(1)
        if u and u not in out: out.append(u)
    return out

def embed_data(html: Path) -> dict:
    m = re.search(r'<script[^>]*id="qbank-data"[^>]*>(.*?)</script>', html.read_text(encoding='utf-8'), re.S)
    if not m: raise ValueError(f'no #qbank-data in {html}')
    return json.loads(m.group(1))

def row_dicts(data: dict) -> list[dict]:
    cols = data['cols']
    return [dict(zip(cols, r)) for r in data['rows']]

def build_one(k: str, root: Path, clean: bool = True) -> dict:
    subj_dir, html_name, zh, en, color = SUBJECTS[k]
    if k == 'bm':
        data = json.loads((root / subj_dir / 'data' / 'qbank-data.json').read_text(encoding='utf-8'))
        raw_units = data.get('units') or []
        units = [{'id': u['id'], 'label': f'Unit {u["id"]} · ' + u.get('name', '') + ' / ' + u.get('zh', '')}
                 for u in raw_units if u.get('id') in dict(UNITS['bm'])]
        units.sort(key=lambda u: int(u['id']))
        tax = {}
        topic_meta = {t['code']: t for t in data.get('topics', [])}
    else:
        data = embed_data(root / subj_dir / html_name)
        rows = row_dicts(data)
        units = [{'id': uid, 'label': label} for uid, label in UNITS[k]]
        tax = data.get('tax') or {}

    items = []
    rows = data.get('questions', []) if k == 'bm' else row_dicts(data)
    for r in rows:
        if k == 'bm':
            codes = r.get('topics') or []
            ukeys = []
            for c in codes:
                uid = str(c).split('.')[0]
                if uid not in ukeys: ukeys.append(uid)
            primary = ukeys[0] if ukeys else ''
            pimgs = [('/' + subj_dir + '/' + clean_data_path(x) if clean else '/' + subj_dir + '/' + x)
                     for x in (r.get('paperImages') or [])]
            mimgs = [('/' + subj_dir + '/' + clean_data_path(x) if clean else '/' + subj_dir + '/' + x)
                     for x in (r.get('msImages') or [])]
            has_ms = bool(mimgs)
            labels = [topic_meta.get(c, {}).get('title', '') for c in codes]
            zhs = [topic_meta.get(c, {}).get('zh', '') for c in codes]
            parts = [str(r.get('year', '')), r.get('session', ''), r.get('paperLabel', ''),
                     'Q' + str(r.get('number', '')), str(r.get('marks', '')) + ' marks']
            items.append({
                'id': r['id'], 'title': r.get('displayTitle', ''),
                'subtitle': ' · '.join(p for p in parts if p),
                'year': r.get('year'), 'session': r.get('session', ''),
                'paper': r.get('paperLabel', ''), 'level': 'SL',
                'questionNumber': str(r.get('number', '')),
                'unitKeys': ukeys[:1], 'primaryUnit': primary,
                'qImage': pimgs[0] if pimgs else '', 'questionImagesAll': pimgs,
                'answerMode': 'pages' if has_ms else 'none',
                'answerLetter': '', 'answerText': '', 'answerImages': mimgs,
                'answerNote': '评分标准原始页面，可能包含相邻题目的评分要点。',
                'answerPdf': ('/' + subj_dir + '/' + r['msPdf']) if r.get('msPdf') else '',
                'sourcePdf': ('/' + subj_dir + '/' + r['paperPdf']) if r.get('paperPdf') else '',
                'topicCodes': codes, 'topicTitles': labels,
                'form': '', 'cognitive': '', 'hasAnswer': has_ms,
                'topicLabels': labels, 'topicZh': zhs,
            })
            continue
        codes = [r.get(x) for x in ('t1', 't2', 't3') if r.get(x)]
        ukeys = unit_keys(k, codes)
        if not ukeys and r.get('unitKeys'):
            ukeys = [u for u in r['unitKeys'] if u]
        primary = r.get('primaryUnit') or (ukeys[0] if ukeys else '')
        if k == 'bm':
            # BM rows are already catalog-shaped dicts
            it = dict(r)
            it['qImage'] = clean_data_path(it.get('qImage', '')) if clean else it.get('qImage', '')
            if it.get('questionImagesAll'):
                it['questionImagesAll'] = [clean_data_path(x) if clean else x for x in it['questionImagesAll']]
            for fld in ('answerImages',):
                if it.get(fld):
                    it[fld] = [clean_data_path(x) if clean else x for x in it[fld]]
            for fld in ('sourcePdf', 'answerPdf'):
                if it.get(fld): it[fld] = clean_data_path(it[fld]) if clean else it[fld]
            items.append(it)
            continue
        ukeys = ukeys[:1]
        primary = r.get('primaryUnit') or (ukeys[0] if ukeys else '')
        dstem = r.get('dstem') or ''
        fallback = r.get('top1t') or (tax.get(codes[0], {}).get('title', '') if codes else '')
        title = clean_stem(dstem) if dstem.strip() else re.sub(r'\s+', ' ', fallback).strip()[:180]
        if k == 'math' and not dstem.strip():
            title = MATH_TITLES.get(primary, '') + ' · Q' + str(r.get('qnum', ''))
        parts = [r.get('sess', ''), paper_fmt(r.get('paper', '')), r.get('level', ''), 'Q' + str(r.get('qnum', ''))]
        subtitle = ' · '.join(p for p in parts if p)
        year_m = re.match(r'^(\d{4})', r.get('sess') or '')
        qimg = rel_url(subj_dir, r.get('crop', ''), clean)
        ansletter = r.get('ansL') or ''
        anscrop = r.get('anscrop') or ''
        anscropnote = r.get('anscropnote') or ''
        anspdf = rel_url(subj_dir, r.get('anspdf') or '', clean)
        if k == 'chem' and anscrop and ('structured_answer_blocks' in anscrop or 'glued_answers' in anscrop):
            amode, aimgs, has, ansletter = 'image', [rel_url(subj_dir, anscrop, clean)], True, ''
        elif ansletter:
            amode, aimgs, has = 'letter', [], True
        elif anscrop:
            amode, aimgs, has = 'image', [rel_url(subj_dir, anscrop, clean)], True
        else:
            amode, aimgs, has = 'pdf_only', [], False
        items.append({
            'id': r['id'], 'title': title, 'subtitle': subtitle,
            'year': int(year_m.group(1)) if year_m else None,
            'session': r.get('sess', ''), 'paper': paper_fmt(r.get('paper', '')),
            'level': r.get('level', ''), 'questionNumber': r.get('qnum', ''),
            'unitKeys': ukeys, 'primaryUnit': primary,
            'qImage': qimg,
            'answerMode': amode, 'answerLetter': ansletter, 'answerText': '',
            'answerImages': aimgs, 'answerNote': anscropnote, 'answerPdf': anspdf,
            'sourcePdf': rel_url(subj_dir, r.get('pdf') or '', clean),
            'topicCodes': codes,
            'topicTitles': [re.sub(r'\s+', ' ', tax.get(c, {}).get('title', '')).strip()[:80] for c in codes],
            'form': r.get('form', ''), 'cognitive': r.get('cog', ''), 'hasAnswer': has,
        })
    return {
        'schema': 'ib-qbank-catalog/v1',
        'meta': {'id': k, 'name': zh, 'nameEn': en, 'color': color,
                 'explorer': f'/{subj_dir}/{html_name}', 'total': len(items),
                 'units': units, 'missingAssets': 0},
        'items': items,
    }

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--check', action='store_true', help='verify committed catalogs match source; no write')
    ap.add_argument('--no-clean', action='store_true', help='disable stray-dot path cleanup (parity debug)')
    ap.add_argument('--root', default=str(Path(__file__).resolve().parent.parent))
    args = ap.parse_args()
    root = Path(args.root)
    out_dir = root / '_wrongbook' / 'catalogs'
    clean = not args.no_clean
    bad = 0
    for k in SUBJECTS:
        cat = build_one(k, root, clean)
        target = out_dir / f'catalog-{k}.json'
        if args.check:
            if not target.exists():
                print(f'MISSING {target.name}'); bad += 1; continue
            old = json.loads(target.read_text(encoding='utf-8'))
            diffs = []
            if old.get('meta') != cat['meta']: diffs.append('meta')
            oi, ci = old['items'], cat['items']
            if len(oi) != len(ci): diffs.append(f'items {len(oi)} != {len(ci)}')
            else:
                for a, b in zip(oi, ci):
                    for f in set(a) | set(b):
                        if a.get(f) != b.get(f):
                            diffs.append(f'{a.get("id")}.{f}: {str(a.get(f))[:90]!r} != {str(b.get(f))[:90]!r}')
                            if len(diffs) >= 6: break
                    if len(diffs) >= 6: break
            print(f'{k}: {"OK" if not diffs else "DRIFT"} ({len(ci)} items)' + ('' if not diffs else '\n  ' + '\n  '.join(diffs)))
            bad += bool(diffs)
        else:
            target.write_text(json.dumps(cat, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
            print(f'WROTE {target.name}: {len(cat["items"])} items')
    manifest = {'schema': 'ib-qbank-catalog/v1',
                'subjects': [build_one(k, root, clean)['meta'] for k in SUBJECTS]}
    mp = out_dir / 'manifest.json'
    if args.check:
        old = json.loads(mp.read_text(encoding='utf-8'))
        if old != manifest: print('manifest.json: DRIFT'); bad += 1
        else: print('manifest.json: OK')
    else:
        mp.write_text(json.dumps(manifest, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
        print('WROTE manifest.json')
    return 1 if bad else 0

if __name__ == '__main__':
    sys.exit(main())
