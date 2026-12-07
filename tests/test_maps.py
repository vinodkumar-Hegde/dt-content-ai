"""End-to-end checks of the mind map, flowchart and table questions, through the public API only.

    .venv/bin/python3 tests/test_maps.py                      # against the running app
    APP=http://localhost:7701 DB=/path/to/copy/brain.db .venv/bin/python3 tests/test_maps.py

A pretend student (id starting ZZtest) answers one question of each kind and is forgotten again. No map is changed:
the admin checks only send requests that must be refused. The database is opened read-only.
"""
import json, os, sqlite3, sys, urllib.error, urllib.request, uuid

A = os.environ.get('APP', 'http://localhost:7700')
db = sqlite3.connect('file:' + os.environ.get('DB', '/Users/vinod/Desktop/VI/brain/memory/brain.db') + '?mode=ro', uri=True)
S1, S2 = 'ZZtestP' + uuid.uuid4().hex[:8], 'ZZtestR' + uuid.uuid4().hex[:8]
results = []


def call(method, path, body=None):
    req = urllib.request.Request(A + path, data=json.dumps(body).encode() if body is not None else None, method=method, headers={'content-type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.load(e)


post = lambda p, b=None: call('POST', p, b if b is not None else {})
get = lambda p: call('GET', p)


def check(name, ok, detail=''):
    results.append(ok)
    print(('PASS  ' if ok else 'FAIL  ') + name + (('   ' + str(detail)[:200]) if detail and not ok else ''))


def boxes(x, out):
    """Every box of a drawn map, whatever its shape."""
    if isinstance(x, dict):
        if 'slot' in x:
            out.append(x)
        for v in x.values():
            boxes(v, out)
    elif isinstance(x, list):
        for v in x:
            boxes(v, out)
    return out


try:
    c, subs = get('/api/mapq/subjects')
    check('subjects with verified, filed books are listed', c == 200 and isinstance(subs, list) and len(subs) > 0, subs)
    subject = max(subs, key=lambda s: s['maps'])['subject']
    c, bad = post('/api/mapq/next', {'owner': S1, 'kind': 'essay', 'subject': subject})
    check('an unknown kind is refused', c == 400, bad)
    c, bad = post('/api/mapq/next', {'owner': '', 'kind': 'mind', 'subject': subject})
    check('a missing student id is refused', c == 400, bad)

    for kind in ('mind', 'flow', 'table'):
        ready = db.execute("select count(*) from mq_map where kind=? and status in ('draft','approved')", (kind,)).fetchone()[0]
        if not ready:
            print(f'SKIP  {kind}: no map of this kind has been built yet')
            continue
        c, q = post('/api/mapq/next', {'owner': S1, 'kind': kind, 'subject': subject})
        if c == 404:
            print(f'SKIP  {kind}: none for {subject}')
            continue
        check(f'{kind}: a question is served', c == 200 and q.get('token') and len(q['bank']) >= 2, q)
        bx = boxes(q['map'], [])
        empty = [b for b in bx if b.get('blank')]
        check(f'{kind}: emptied boxes carry no text, and there is one word per emptied box', all('text' not in b for b in empty) and len(empty) == len(q['bank']), empty)
        shown = {b['text'] for b in bx if 'text' in b}
        row = db.execute('select blanks, map_id from mq_try where token=?', (q['token'],)).fetchone()
        key = {s: v['text'] for s, v in json.loads(row[0]).items()}
        m = db.execute('select lines, status, reviewer from mq_map where id=?', (row[1],)).fetchone()
        text = '\n'.join(json.loads(m[0]))
        check(f'{kind}: every word in the bank is a line of the stored map', all(w in text for w in q['bank']) and sorted(q['bank']) == sorted(key.values()))
        check(f'{kind}: the student is told whether a teacher has checked it', q['checked'] == (m[1] == 'approved') and (not q['checked'] or q['reviewer'] == m[2]))
        check(f'{kind}: the source book is named', bool(q['source']))
        c, other = post('/api/mapq/answer', {'owner': S2, 'token': q['token'], 'picks': key})
        check(f'{kind}: another student cannot answer or read this question', c == 404, other)
        slots = list(key)
        wrong = dict(key)
        if len({key[s] for s in slots}) > 1:               # put one word in a box of a different group, so it must be marked wrong
            groups = json.loads(row[0])
            pair = next(((a, b) for a in slots for b in slots if groups[a]['group'] != groups[b]['group'] and key[a] != key[b]), None)
            if pair:
                wrong[pair[0]], wrong[pair[1]] = key[pair[1]], key[pair[0]]
        c, a1 = post('/api/mapq/answer', {'owner': S1, 'token': q['token'], 'picks': wrong})
        expect = sum(1 for s in slots if a1['slots'][s]['ok'])
        check(f'{kind}: marked box by box, with the right word shown for each', c == 200 and a1['total'] == len(slots) and a1['right'] == expect and all(a1['slots'][s]['answer'] == key[s] for s in slots), a1)
        if wrong != key:
            check(f'{kind}: a word in the wrong box is marked wrong', a1['right'] < a1['total'], a1['right'])
        c, a2 = post('/api/mapq/answer', {'owner': S1, 'token': q['token'], 'picks': key})
        check(f'{kind}: the first answer stands when sent again', c == 200 and a2['right'] == a1['right'] and a2['stats'] == a1['stats'], (a1['right'], a2['right']))
        full = boxes(a2['map'], [])
        check(f'{kind}: the whole map is shown after answering', all('text' in b for b in full))
        c, q2 = post('/api/mapq/next', {'owner': S1, 'kind': kind, 'subject': subject})
        if c == 200 and ready > 1:
            r2 = db.execute('select map_id from mq_try where token=?', (q2['token'],)).fetchone()
            check(f'{kind}: the next question is a different map', r2[0] != row[1])

    c, adm = get('/api/admin/mapq')
    check('the admin sees the maps with their counts', c == 200 and 'counts' in adm and 'job' in adm, adm)
    if adm.get('maps'):
        mid = adm['maps'][0]['id']
        before = db.execute('select lines, status, reviewer from mq_map where id=?', (mid,)).fetchone()
        c, r = post(f'/api/admin/mapq/{mid}', {'status': 'approved', 'reviewer': ''})
        check('a map cannot be approved without a name', c == 400, r)
        c, r = post(f'/api/admin/mapq/{mid}', {'lines': ['Only one line']})
        check('an edit that leaves too little is refused', c == 400, r)
        c, r = post(f'/api/admin/mapq/{mid}', {'status': 'published'})
        check('an unknown status is refused', c == 400, r)
        check('refused requests changed nothing', db.execute('select lines, status, reviewer from mq_map where id=?', (mid,)).fetchone() == before)
    c, r = post('/api/admin/mapq/99999999', {'status': 'hidden'})
    check('a map that does not exist gives a clear answer', c == 404, r)
finally:
    for s in (S1, S2):
        post('/api/admin/path/forget?owner=' + s)
    left = db.execute('select count(*) from mq_try where owner in (?,?)', (S1, S2)).fetchone()[0]
    check('the pretend students were forgotten, with their map answers', left == 0, left)

print(f'\n{sum(results)} of {len(results)} checks passed')
sys.exit(0 if all(results) else 1)
