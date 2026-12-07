"""End-to-end checks of the image analyser's questions ("Read the image"), through the public API only.

    .venv/bin/python3 tests/test_imagelab.py
    APP=http://localhost:7701 DB=/path/to/copy/brain.db .venv/bin/python3 tests/test_imagelab.py

A pretend student (id starting ZZtest) answers image questions and is forgotten again. No figure is changed:
the admin checks only send requests that must be refused. The database is opened read-only.
"""
import json, os, sqlite3, sys, urllib.error, urllib.request, uuid

A = os.environ.get('APP', 'http://localhost:7700')
db = sqlite3.connect('file:' + os.environ.get('DB', '/Users/vinod/Desktop/VI/brain/memory/brain.db') + '?mode=ro', uri=True)
S1, S2 = 'ZZtestI' + uuid.uuid4().hex[:8], 'ZZtestJ' + uuid.uuid4().hex[:8]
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
    print(('PASS  ' if ok else 'FAIL  ') + name + (('   ' + str(detail)[:220]) if detail and not ok else ''))


try:
    c, subs = get('/api/imagelab/subjects')
    check('subjects with analysed figures of verified books are listed', c == 200 and isinstance(subs, list), subs)
    c, bad = post('/api/imagelab/next', {'owner': ''})
    check('a missing student id is refused', c == 400, bad)
    if not subs:
        print('SKIP  no figure has been analysed yet; the question checks need at least four of one kind')
    else:
        seen = set()
        for n in range(3):
            c, q = post('/api/imagelab/next', {'owner': S1, 'subject': subs[0]['subject']})
            check(f'question {n + 1}: served with an image and a first step', c == 200 and q.get('image') and q.get('step') and q['at'] == 0, q)
            row = db.execute('select chunk_id, steps from fq_try where token=?', (q['token'],)).fetchone()
            steps = json.loads(row[1])
            fig = db.execute('select f.key, f.kind, f.usable, f.status, f.features, c.ann, d.verified from fig_info f join kb_chunks c on c.id=f.chunk_id join kb_docs d on d.id=f.doc_id where f.chunk_id=?', (row[0],)).fetchone()
            cap = json.loads(fig[5]).get('caption') or ''
            check(f'question {n + 1}: the figure is from a verified book, analysed and not rejected', fig[6] == 1 and fig[2] == 1 and fig[3] != 'rejected')
            check(f'question {n + 1}: the caption and the answers are not sent before answering', 'caption' not in q and 'answer' not in json.dumps(q['step']) and 'notice' not in q, list(q))
            check(f'question {n + 1}: a different figure from the ones before', row[0] not in seen)
            seen.add(row[0])
            right1 = next(o[1] for o in steps[0]['options'] if o[0] == steps[0]['answer'])
            check(f'question {n + 1}: the right description is the book\'s own caption', right1 == fig[0] and all(w in cap.lower() for w in right1.lower().split()[:3]), (right1, cap[:80]))
            book_feats = [x['t'] for x in json.loads(fig[4]) if x.get('book')]
            for s in steps:
                if s['type'] == 'notice':
                    r = next(o[1] for o in s['options'] if o[0] == s['answer'])
                    check(f'question {n + 1}: the feature asked is one the book confirms', r in book_feats, r)
                if s['type'] == 'apply':
                    k = db.execute('select answer from questions where id=?', (s['qid'],)).fetchone()
                    check(f'question {n + 1}: the exam question keeps the bank\'s key', k and k[0].strip().upper()[:1] == s['answer'])
            c, other = post('/api/imagelab/answer', {'owner': S2, 'token': q['token'], 'pick': 'A'})
            check(f'question {n + 1}: another student cannot answer it', c == 404, other)
            for i, s in enumerate(steps):
                pick = s['answer'] if i % 2 == 0 else next(o[0] for o in s['options'] if o[0] != s['answer'])
                c, q = post('/api/imagelab/answer', {'owner': S1, 'token': q['token'], 'pick': pick})
                r = q['results'][-1]
                check(f'question {n + 1}, step {i + 1} ({s["type"]}): marked against the stored key', c == 200 and r['ok'] == (pick == s['answer']) and r['answer'] == s['answer'], r)
                if i == 0:
                    check(f'question {n + 1}: the book\'s caption and page appear once the first step is answered', q.get('caption') == cap and bool(q.get('source')))
            check(f'question {n + 1}: finished after its last step', q['done'] and q['at'] == len(steps) and 'step' not in q)
            c, again = post('/api/imagelab/answer', {'owner': S1, 'token': q['token'], 'pick': 'B'})
            check(f'question {n + 1}: answering again after the end changes nothing', c == 200 and again['results'] == q['results'])

    c, adm = get('/api/admin/imagelab?status=')
    check('the admin sees analysed figures with counts and the run\'s progress', c == 200 and 'counts' in adm and 'summary' in adm and 'kinds' in adm, adm)
    if adm.get('figures'):
        fid = adm['figures'][0]['chunk_id']
        before = db.execute('select kind, key, status, reviewer, features from fig_info where chunk_id=?', (fid,)).fetchone()
        c, r = post(f'/api/admin/imagelab/{fid}', {'status': 'approved', 'reviewer': ''})
        check('a figure cannot be approved without a name', c == 400, r)
        c, r = post(f'/api/admin/imagelab/{fid}', {'kind': 'hologram'})
        check('an unknown kind of image is refused', c == 400, r)
        c, r = post(f'/api/admin/imagelab/{fid}', {'status': 'published'})
        check('an unknown status is refused', c == 400, r)
        check('refused requests changed nothing', db.execute('select kind, key, status, reviewer, features from fig_info where chunk_id=?', (fid,)).fetchone() == before)
    c, r = post('/api/admin/imagelab/999999999', {'status': 'rejected'})
    check('a figure that was never analysed gives a clear answer', c == 404, r)
finally:
    for s in (S1, S2):
        post('/api/admin/path/forget?owner=' + s)
    check('the pretend students were forgotten, with their image answers', db.execute('select count(*) from fq_try where owner in (?,?)', (S1, S2)).fetchone()[0] == 0)

print(f'\n{sum(results)} of {len(results)} checks passed')
sys.exit(0 if all(results) else 1)
