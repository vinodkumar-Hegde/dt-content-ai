"""End-to-end checks of knowledge-point lessons, quizzes and weighted links, through the public API only.

    .venv/bin/python3 tests/test_mastery.py                      # against the running app
    APP=http://localhost:7701 DB=/path/to/copy/brain.db .venv/bin/python3 tests/test_mastery.py     # against a test copy

Pretend students (ids starting ZZtest) and one test link between two topics are created and removed again. The database is opened read-only.
"""
import json, os, sqlite3, sys, time, urllib.error, urllib.parse, urllib.request, uuid

A = os.environ.get('APP', 'http://localhost:7700')
db = sqlite3.connect('file:' + os.environ.get('DB', '/Users/vinod/Desktop/VI/brain/memory/brain.db') + '?mode=ro', uri=True)
S1, S2 = 'ZZtestM' + uuid.uuid4().hex[:8], 'ZZtestQ' + uuid.uuid4().hex[:8]
SKILL, BASE = 'anatomy|upper limb', 'anatomy|general anatomy'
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
key = lambda qid: db.execute('select answer from questions where id=?', (qid,)).fetchone()[0].strip().upper()[:1]
one = lambda sql, a=(): (db.execute(sql, a).fetchone() or [None])[0]


def check(name, ok, detail=''):
    results.append((name, bool(ok))); print(('PASS  ' if ok else 'FAIL  ') + name + (('   ' + str(detail)) if detail != '' else ''), flush=True)


def wrong(q):
    k = key(q['id']); return next(o[0] for o in q['options'] if o[0].upper() != k)


def answer(owner, st, right):
    q = st['question']
    return post('/api/path/answer', {'owner': owner, 'sid': st['sid'], 'qid': q['id'], 'pick': key(q['id']) if right else wrong(q), 'secs': 15})[1]


def main():
    c, adm = get('/api/admin/teach'); check('migration 3 is recorded', any(m['version'] == 3 and m['applied'] for m in adm['migrations']))
    post('/api/admin/path/weight', {'skill': SKILL, 'needs': BASE, 'weight': 0.5})
    c, ov = get('/api/admin/path'); link = [p for p in ov['prereqs'] if p['skill'] == SKILL and p['needs'] == BASE]
    check('a link between two topics carries a weight', link and abs(link[0]['weight'] - 0.5) < 1e-6)

    # ---- a lesson is a run of knowledge points: worked example, then practice
    c, st = post('/api/path/lesson/start', {'owner': S1, 'skill': SKILL})
    check('a lesson opens on a worked example for its first knowledge point', c == 200 and st['phase'] == 'example' and st['kp_no'] == 1 and st['kp_total'] >= 2 and st['example']['answer'], f"{st.get('kp')} (1 of {st.get('kp_total')})")
    ex1, kp1 = st['example'], st['kp']
    c, again = get(f"/api/path/resume?owner={S1}&sid={st['sid']}")
    check('coming back to the lesson shows the same worked example', again['example']['stem'] == ex1['stem'])
    c, st = post('/api/path/lesson/practise', {'owner': S1, 'sid': st['sid']})
    check('practice follows, on a different question about the same point', st['phase'] == 'practice' and st['question']['stem'] != ex1['stem'] and kp1.split()[0] in (st['question']['stem'] + ' ' + ' '.join(o[1] for o in st['question']['options'])).lower(), st['question']['stem'][:80])
    q1 = st['question']
    f = answer(S1, st, True)
    f2 = post('/api/path/answer', {'owner': S1, 'sid': st['sid'], 'qid': q1['id'], 'pick': wrong(q1)})[1]
    check('an answer sent twice inside a lesson is counted once', f2.get('repeat_request') and f2['ok'] and one('select count(*) from ad_log where owner=? and qid=?', (S1, q1['id'])) == 1)
    check('one right answer does not pass the point yet', f['next'].get('phase') == 'practice' and f['next']['kp'] == kp1)
    f = answer(S1, f['next'], True)
    check('two right, the last one right, passes the point and opens the next worked example', f['next'].get('phase') == 'example' and f['next']['kp_no'] == 2, f['next'].get('kp'))
    kp2, sid = f['next']['kp'], f['next']['sid']
    shown = one('select count(*) from ad_shown where owner=?', (S1,))
    check('worked examples are recorded so they are never used to test this student', shown == 2)
    # ---- three wrong on a point stops the lesson there
    st = post('/api/path/lesson/practise', {'owner': S1, 'sid': sid})[1]
    for _ in range(3):
        f = answer(S1, st, False); st = f['next']
    d = st.get('done') or {}
    check('three wrong answers stop the lesson at that point', d.get('outcome') == 'stopped' and d.get('stopped_at') == kp2 and d.get('points_passed') == [kp1], d.get('outcome'))
    check('the topic is not counted as known after a stopped lesson', (one('select stage from ad_state where owner=? and skill=?', (S1, SKILL)) or 0) == 0)
    # ---- second stop at the same point: remedial reviews of what the topic rests on
    for sk in (BASE,):                                   # make the earlier topic known first, by a two-question check
        qs = post('/api/path/start', {'owner': S1, 'kind': 'quick', 'skill': sk})[1]
        while 'question' in qs:
            qs = answer(S1, qs, True)['next']
    due_before = one('select due from ad_state where owner=? and skill=?', (S1, BASE))
    c, st = post('/api/path/lesson/start', {'owner': S1, 'skill': SKILL})
    check('starting again resumes at the point not yet passed', st['kp'] == kp2 and st['kp_no'] == 1, st.get('kp'))
    st = post('/api/path/lesson/practise', {'owner': S1, 'sid': st['sid']})[1]
    for _ in range(3):
        f = answer(S1, st, False); st = f['next']
    d = st.get('done') or {}
    due_after = one('select due from ad_state where owner=? and skill=?', (S1, BASE))
    check('stopped twice at the same point: the topic it rests on comes back for review now', d.get('outcome') == 'remedial' and 'General anatomy' in d.get('remedial', []) and due_after <= time.time() + 5 and due_after < due_before, d.get('remedial'))
    # ---- passing every point makes the topic known and pushes back what it encompasses
    c, st = post('/api/path/lesson/start', {'owner': S1, 'skill': SKILL}); guard = 0
    while 'done' not in st and guard < 60:
        guard += 1
        st = post('/api/path/lesson/practise', {'owner': S1, 'sid': st['sid']})[1] if st.get('phase') == 'example' else answer(S1, st, True)['next']
    d = st.get('done') or {}
    stage = one('select stage from ad_state where owner=? and skill=?', (S1, SKILL))
    due_credit = one('select due from ad_state where owner=? and skill=?', (S1, BASE))
    check('passing every point makes the topic known, with a first revision date', d.get('outcome') == 'passed' and stage >= 1 and d.get('next_due', 0) > time.time(), f"{d.get('right')} of {d.get('n')} right")
    check('...and pushes back the revision of the topic it encompasses, by the weight of the link', due_credit > due_after + 0.4 * 86400, f"+{round((due_credit - due_after) / 86400, 1)} days")
    lv = post('/api/path/start', {'owner': S1, 'kind': 'check', 'subject': 'Anatomy'})[1]        # the level check first, so the list moves on to new topics
    while 'question' in lv:
        lv = answer(S1, lv, False)['next']
    c, ovs = get('/api/path?owner=' + S1)
    check('the day list marks new-topic tasks that open as lessons of knowledge points', any(k.get('lesson') and k.get('points_list') for k in ovs['tasks']), [(k['kind'], k['topic'], k.get('lesson')) for k in ovs['tasks']][:4])
    c, none = post('/api/path/lesson/start', {'owner': S1, 'skill': SKILL})
    check('a topic whose points are all passed has no lesson left', c == 409)

    # ---- the quiz: timed, mixed, no feedback until the end, a remedial review for each miss
    c, nq = post('/api/path/quiz/start', {'owner': S2})
    check('a quiz is refused until three topics are known', c == 400)
    for sk in ('anatomy|thorax', 'anatomy|lower limb', 'anatomy|head and neck', 'anatomy|abdomen and pelvis'):
        qs = post('/api/path/start', {'owner': S2, 'kind': 'quick', 'skill': sk})[1]
        while 'question' in qs:
            qs = answer(S2, qs, True)['next']
    c, ovq = get('/api/path?owner=' + S2)
    check('with enough known topics the day list offers a timed quiz', any(k['kind'] == 'quiz' for k in ovq['tasks']))
    c, qz = post('/api/path/quiz/start', {'owner': S2})
    check('the quiz gives its questions with a time limit and no keys', c == 200 and len(qz['questions']) >= 3 and qz['seconds'] > 0 and all('answer' not in q and 'explanation' not in q for q in qz['questions']), f"{len(qz.get('questions', []))} questions, {qz.get('seconds')} s")
    c, qz2 = post('/api/path/quiz/start', {'owner': S2})
    check('opening the quiz again returns the same quiz', qz2['sid'] == qz['sid'] and [q['id'] for q in qz2['questions']] == [q['id'] for q in qz['questions']])
    ans = {str(q['id']): (key(q['id']) if i % 2 == 0 else wrong(q)) for i, q in enumerate(qz['questions'])}
    c, res = post('/api/path/quiz/submit', {'owner': S2, 'sid': qz['sid'], 'answers': ans, 'secs': 200})
    d = res['done']; n = len(qz['questions'])
    check('the quiz is marked at the end: score, key and explanation per question', d['n'] == n and d['right'] == (n + 1) // 2 and all('answer' in r for r in d['items']), f"{d['right']} of {d['n']}")
    c, res2 = post('/api/path/quiz/submit', {'owner': S2, 'sid': qz['sid'], 'answers': {}, 'secs': 1})
    check('submitting twice returns the first result and counts answers once', res2['done']['right'] == d['right'] and one("select count(*) from ad_log where owner=? and kind='quiz' and qid>0", (S2,)) == n)
    c, ov2 = get('/api/path?owner=' + S2)
    check('each missed topic comes back as a review today', bool(d['remedial']) and all(any(k['kind'] == 'review' and k['topic'] == t for k in ov2['tasks']) for t in d['remedial'][:2]), d['remedial'])
    check('no second quiz is offered straight away', not any(k['kind'] == 'quiz' for k in ov2['tasks']))

    # ---- suggested links for the admin, measured from the question bank
    post('/api/admin/path/links/suggest')
    for _ in range(100):
        time.sleep(3); c, lk = get('/api/admin/path/links')
        if not lk['job']['running'] and lk['job']['finished']: break
    check('links are suggested from how often one topic\'s questions use another\'s key terms; none is applied by itself', isinstance(lk['suggested'], list) and all(0.05 <= s['weight'] <= 1 for s in lk['suggested']) and not lk['job']['error'],
          [(s['topic'], 'uses', s['needs_topic'], s['weight']) for s in lk['suggested'][:12]])


try:
    main()
finally:
    for o in (S1, S2):
        post('/api/admin/path/forget?owner=' + o)
    post('/api/admin/path/prereq', {'skill': SKILL, 'needs': BASE, 'on': False})
    bad = [r for r in results if not r[1]]
    print(f"\n{len(results) - len(bad)} passed, {len(bad)} failed. Test students and the test link removed.")
    sys.exit(1 if bad else 0)
