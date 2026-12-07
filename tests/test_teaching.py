"""End-to-end checks of the teaching engine against the running app (http://localhost:7700), through its public API only.

Run:  .venv/bin/python3 tests/test_teaching.py
Everything it creates belongs to pretend students whose ids start with ZZtest, or is an evaluation item whose text starts with
[TEST FIXTURE]; all of it is removed at the end. The database is opened read-only, to look up answer keys and to count rows.
"""
import json, sqlite3, sys, time, urllib.error, urllib.parse, urllib.request, uuid

A = 'http://localhost:7700'
db = sqlite3.connect('file:/Users/vinod/Desktop/VI/brain/memory/brain.db?mode=ro', uri=True)
S1, S2 = 'ZZtestA' + uuid.uuid4().hex[:8], 'ZZtestB' + uuid.uuid4().hex[:8]
SKILL = 'anatomy|upper limb'
results = []


def call(method, path, body=None):
    req = urllib.request.Request(A + path, data=json.dumps(body).encode() if body is not None else None, method=method, headers={'content-type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=600) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.load(e)


post = lambda p, b=None: call('POST', p, b if b is not None else {})
get = lambda p: call('GET', p)
key = lambda qid: db.execute('select answer from questions where id=?', (qid,)).fetchone()[0].strip().upper()[:1]
one = lambda sql, a=(): db.execute(sql, a).fetchone()[0]


def check(name, ok, detail=''):
    results.append((name, bool(ok), detail)); print(('PASS  ' if ok else 'FAIL  ') + name + (('   ' + str(detail)) if detail else ''), flush=True)


def wrong_letter(q):
    k = key(q['id']); return next(o[0] for o in q['options'] if o[0].upper() != k)


def main():
    c, mig = get('/api/admin/teach'); check('migration 1 is recorded', c == 200 and any(m['version'] == 1 and m['applied'] for m in mig['migrations']))

    # ---- a student misses a question; the same answer sent twice counts once
    c, s = post('/api/path/start', {'owner': S1, 'kind': 'learn', 'skill': SKILL}); q1 = s['question']
    w = wrong_letter(q1)
    c, f1 = post('/api/path/answer', {'owner': S1, 'sid': s['sid'], 'qid': q1['id'], 'pick': w, 'secs': 12})
    c, f1b = post('/api/path/answer', {'owner': S1, 'sid': s['sid'], 'qid': q1['id'], 'pick': key(q1['id']), 'secs': 1})
    check('wrong answer is recorded as wrong', f1['ok'] is False and f1['counted'] is True)
    check('re-sending an answer returns the first reply (even with a different pick)', c == 200 and f1b.get('repeat_request') and f1b['ok'] is False and f1b['points'] == f1['points'])
    check('the attempt is stored once, with the original pick', one('select count(*) from ad_log where owner=? and qid=?', (S1, q1['id'])) == 1 and one('select pick from ad_log where owner=? and qid=?', (S1, q1['id'])) == w)
    nxt = f1['next']['question']['id']

    # ---- help: one optional clarification first, never a guessed misconception
    k1 = 'ZZtest' + uuid.uuid4().hex
    c, h1 = post('/api/teach/help', {'owner': S1, 'key': k1, 'request': 'mistake', 'sid': s['sid'], 'qid': q1['id'], 'attempt': f1['attempt']})
    check('"Explain my mistake" on a wrong answer asks which two options (no model call)', c == 200 and h1['action'] == 'clarify' and h1['rule'] == 'clarify' and h1['calls'] == 0, h1.get('action'))
    c, h1b = post('/api/teach/help', {'owner': S1, 'key': k1, 'request': 'mistake', 'sid': s['sid'], 'qid': q1['id']})
    check('the same help request twice gives the same stored reply', h1b['id'] == h1['id'] and h1b.get('repeat_request'))
    c, hx = post('/api/teach/help', {'owner': S2, 'key': k1, 'request': 'mistake', 'qid': q1['id']})
    check("another student cannot read that reply with the same key", c == 400)
    c, hy = post('/api/teach/help', {'owner': S2, 'key': 'ZZtest' + uuid.uuid4().hex, 'request': 'explain', 'qid': q1['id']})
    check('help on a question the student has not answered is refused (no key leak)', c == 400, hy.get('detail'))

    # ---- the student names two options: a comparison, from verified sources only
    t0 = time.time()
    c, h2 = post('/api/teach/help', {'owner': S1, 'key': 'ZZtest' + uuid.uuid4().hex, 'request': 'compare', 'sid': s['sid'], 'qid': q1['id'], 'a': w, 'b': key(q1['id'])})
    check('naming two options selects the comparison rule', c == 200 and h2['action'] == 'compare' and h2['rule'] == 'compare', f"{round(time.time() - t0)} s, {h2.get('calls')} model calls, abstained={h2.get('abstained')}")
    check('every source cited is a verified file', all(x['verified_source'] for x in h2['cites']) and (h2['abstained'] or len(h2['cites']) > 0), [f"{x['doc'][:30]} {x['loc']}" for x in h2['cites']][:3])
    check('an explanation is either supported text with sources, or an honest "not in the books"', (bool(h2['text']) and not h2['abstained']) or (h2['abstained'] and not h2['text'] and h2['note']))
    check('the reply records the source version it was built on', bool(h2.get('src_version')))

    # ---- a different, unseen question on the same topic, answered beside the open task
    fu = h2.get('followup') or {}
    check('a fresh follow-up question is offered and says whether it is reviewed', fu.get('available') is True and 'reviewed' in fu, fu)
    c, f = post('/api/teach/followup', {'owner': S1, 'help_id': h2['id']})
    c2, fdup = post('/api/teach/followup', {'owner': S1, 'help_id': h2['id']})
    check('the follow-up is a different question the student has not seen', c == 200 and f['question']['id'] not in (q1['id'], nxt))
    check('asking for the follow-up twice opens the same one', fdup['sid'] == f['sid'] and fdup['question']['id'] == f['question']['id'])
    c, ff = post('/api/path/answer', {'owner': S1, 'sid': f['sid'], 'qid': f['question']['id'], 'pick': key(f['question']['id']), 'secs': 9})
    check('the follow-up answer counts as independent evidence', ff['ok'] and ff['counted'] and ff['next']['done']['kind'] == 'followup')
    c, r = get(f"/api/path/resume?owner={S1}&sid={s['sid']}")
    check('the original task resumes on the question it had already chosen', c == 200 and r['question']['id'] == nxt and r['at'] == 2, f"question {r.get('at')} of {r.get('total')}")
    c, tr = get('/api/admin/teach/trace?owner=' + S1)
    t = next(x for x in tr if x['id'] == h2['id'])
    check('the admin trace shows rule, evidence, first attempt and follow-up result', t['rule'] == 'compare' and t['first_attempt']['pick'] == w and t['followup'] and t['followup']['ok'] is True and t['now'] is not None)

    # ---- saving to revision; it is private
    c, sv = post('/api/teach/save', {'owner': S1, 'kind': 'doubt', 'help_id': h2['id'], 'prompt': 'What separates these two options?', 'note': 'my own note: I mixed these up'})
    c, rv = get('/api/teach/revision?owner=' + S1)
    check('the saved doubt is on the student\'s revision page with their own prompt', any(x['id'] == sv['id'] and x['prompt'].startswith('What separates') for x in rv['later'] + rv['due']))
    c, other = post(f"/api/teach/revision/{sv['id']}/try", {'owner': S2, 'recall': 'x'})
    c3, other2 = get('/api/teach/revision?owner=' + S2)
    check("another student cannot open it (404) and does not see it listed", c == 404 and not (other2['later'] + other2['due']))
    c, tr1 = post(f"/api/teach/revision/{sv['id']}/try", {'owner': S1, 'recall': 'I think the difference is ...'})
    check('recall comes first; then the verified explanation and the personal note are shown separately', c == 200 and tr1['my_note'].startswith('my own note') and tr1['verified'] is not None and 'my_recall' in tr1)
    c, gr = post(f"/api/teach/revision/{sv['id']}/grade", {'owner': S1, 'grade': 'got'})
    c, gr2 = post(f"/api/teach/revision/{sv['id']}/grade", {'owner': S1, 'grade': 'got'})
    check('a self-grade moves the item\'s date once; a second press is refused', gr['stage'] == 1 and c == 400)
    c, dl = post('/api/teach/followup', {'owner': S1, 'rev_id': sv['id']})
    c, dla = post('/api/path/answer', {'owner': S1, 'sid': dl['sid'], 'qid': dl['question']['id'], 'pick': key(dl['question']['id'])})
    c, rv2 = get('/api/teach/revision?owner=' + S1)
    check('a delayed check with a fresh question is counted under retention, apart from other answers', rv2['progress']['delayed']['n'] == 1 and rv2['progress']['after_help']['n'] == 1 and rv2['progress']['independent']['n'] >= 1, rv2['progress'])

    # ---- right but guessed
    c, a2 = post('/api/path/answer', {'owner': S1, 'sid': s['sid'], 'qid': nxt, 'pick': key(nxt)})
    c, hg = post('/api/teach/help', {'owner': S1, 'key': 'ZZtest' + uuid.uuid4().hex, 'request': 'guess', 'sid': s['sid'], 'qid': nxt, 'attempt': a2['attempt']})
    row = db.execute('select ok, guessed, pick from ad_log where id=?', (a2['attempt'],)).fetchone()
    check('"I guessed" keeps the answer as given, marks it, and offers a check', hg['action'] == 'check' and row[0] == 1 and row[1] == 1 and row[2] == key(nxt) and hg['followup']['available'])

    # ---- the books cannot answer: say so, and send it to the admin's list
    doubt = f'What is the recommended adult dose of remdesivir for COVID-19 pneumonia in a {40 + int(time.time()) % 50} kg patient?'
    c, hd = post('/api/teach/help', {'owner': S1, 'key': 'ZZtest' + uuid.uuid4().hex, 'request': 'direct', 'text': doubt, 'subject': 'Anatomy'})
    c, adm = get('/api/admin/teach')
    check('a doubt the verified books do not cover is not answered', hd['action'] == 'answer' and hd['abstained'] and not hd['text'], hd.get('note'))
    check('...and it appears in the admin list of unresolved doubts', any('remdesivir' in g['question'].lower() for g in adm['gaps']))

    # ---- no unseen follow-up exists
    c, cov = get('/api/admin/path')
    tiny = [(t['key'], t['questions']) for sub in cov['coverage']['subjects'] for t in sub['topics'] if 1 <= t['questions'] <= 2]
    if tiny:
        sk = tiny[0][0]
        c, st = post('/api/path/start', {'owner': S2, 'kind': 'learn', 'skill': sk}); last = None
        while 'question' in st:
            qq = st['question']; c, fa = post('/api/path/answer', {'owner': S2, 'sid': st['sid'], 'qid': qq['id'], 'pick': wrong_letter(qq)}); last = (qq, fa); st = fa['next']
            if one('select count(distinct qid) from ad_log where owner=? and skill=?', (S2, sk)) >= tiny[0][1]: break
        c, hn = post('/api/teach/help', {'owner': S2, 'key': 'ZZtest' + uuid.uuid4().hex, 'request': 'guess', 'qid': last[0]['id'], 'attempt': last[1]['attempt']})
        c, hn = post('/api/teach/help', {'owner': S2, 'key': 'ZZtest' + uuid.uuid4().hex, 'request': 'visual', 'qid': last[0]['id']}) if hn.get('followup', {}).get('available') else (c, hn)
        check('with every question on a topic already seen, transfer is recorded as not assessed', hn['followup']['available'] is False and hn['followup'].get('transfer') == 'not assessed', f"topic {sk} ({tiny[0][1]} questions): {hn['followup']}")
    else:
        check('no-unseen-follow-up case', False, 'no topic with 1 or 2 questions exists to test this on')

    # ---- a two-question skip keeps the real count of answers
    c, qs = post('/api/path/start', {'owner': S2, 'kind': 'quick', 'skill': 'anatomy|thorax'})
    while 'question' in qs:
        c, fa = post('/api/path/answer', {'owner': S2, 'sid': qs['sid'], 'qid': qs['question']['id'], 'pick': key(qs['question']['id'])}); qs = fa['next']
    n, stage, placed = db.execute("select n, stage, placed from ad_state where owner=? and skill='anatomy|thorax'", (S2,)).fetchone()
    check('a quick-check skip stores 2 answers (not an inflated number) and is marked as a skip', qs['done']['outcome'] == 'skipped' and n == 2 and stage == 2 and placed == 1, f'answers={n}')

    # ---- teaching-step rules on labelled scenarios (fixtures), through the evaluation runner
    fixtures = [('wrong_answer', {'request': 'mistake', 'wrong': True, 'n_options': 4}, 'clarify'), ('wrong_answer', {'request': 'compare', 'wrong': True, 'options_named': True, 'n_options': 4}, 'compare'),
                ('direct', {'request': 'direct'}, 'answer'), ('ambiguous', {'request': 'explain', 'wrong': True, 'missing_prereq': 'Thorax', 'n_options': 4}, 'prerequisite'),
                ('image', {'request': 'visual', 'has_figure': True}, 'image'), ('image', {'request': 'visual', 'has_figure': False}, 'explain'), ('delayed', {'request': 'guess', 'wrong': False}, 'check')]
    ids = [post('/api/admin/teach/eval', {'kind': k, 'prompt': '[TEST FIXTURE] scenario for the rule check', 'action': act, 'facts': facts})[1]['id'] for k, facts, act in fixtures]
    post('/api/admin/teach/eval-run?include_drafts=true')
    for _ in range(120):
        time.sleep(1); c, adm = get('/api/admin/teach')
        if not adm['eval']['job']['running'] and adm['eval']['last'] and adm['eval']['last']['finished']: break
    rep = adm['eval']['last']['report']['kinds']
    n = sum(v['action']['n'] for v in rep.values()); right = sum(v['action']['right'] for v in rep.values())
    check('the rules choose the labelled step on all fixture scenarios', n >= len(fixtures) and right == n, f'{right} of {n}')
    for i in ids: post(f'/api/admin/teach/eval/{i}?delete=true')

    # ---- a lesson before a task: chosen from what the exam asks most, taught from the books, then a question on that very thing
    c, menu = get('/api/teach/lessons?skill=' + urllib.parse.quote(SKILL))
    check('the lesson list for the pilot unit comes from exam-question counts', c == 200 and len(menu) >= 5 and all(m['asked'] >= 3 for m in menu), [(m['name'], m['asked']) for m in menu[:5]])
    c, ls = post('/api/teach/lesson', {'owner': S2, 'key': 'ZZtest' + uuid.uuid4().hex, 'skill': SKILL, 'name': menu[0]['name']})
    check('a lesson is supported text with verified sources, or an honest refusal', c == 200 and ((ls['text'] and ls['cites'] and all(x['verified_source'] for x in ls['cites'])) or (ls['abstained'] and ls['note'])), f"{menu[0]['name']}: abstained={ls.get('abstained')}")
    c, lq = post('/api/teach/followup', {'owner': S2, 'help_id': ls['id']})
    stem_key = (lq['question']['stem'] + ' ' + ' '.join(o[1] for o in lq['question']['options'])).lower() if c == 200 else ''
    check('the question after a lesson asks about the thing just taught', c == 200 and menu[0]['name'].split()[0] in stem_key, lq['question']['stem'][:90] if c == 200 else lq)
    c, bad = post('/api/teach/lesson', {'owner': S2, 'key': 'ZZtest' + uuid.uuid4().hex, 'skill': SKILL, 'name': 'something not on the list'})
    check('a lesson can only be asked for from the list', c == 400)

    # ---- an admin corrects the question: preview, publish a version, old explanations go stale, withdraw restores it
    enc = urllib.parse.quote(SKILL)
    c, d0 = post('/api/admin/teach/fix', {'qid': q1['id'], 'explanation': '[TEST FIXTURE] corrected explanation', 'note': 'test'})
    c, it0 = get(f"/api/admin/teach/items?skill={enc}&qid={q1['id']}")
    check('a drafted correction is previewed and changes nothing for students yet', d0['preview']['explanation'].startswith('[TEST FIXTURE]') and not it0['items'][0]['explanation'].startswith('[TEST FIXTURE]'))
    c, pub = post(f"/api/admin/teach/fix/{d0['id']}/publish?reviewer=ZZtest%20reviewer")
    c, it1 = get(f"/api/admin/teach/items?skill={enc}&qid={q1['id']}")
    c, tr2 = get('/api/admin/teach/trace?owner=' + S1)
    check('publishing makes the corrected explanation the one students get, as a numbered version, keeping the original', it1['items'][0]['explanation'].startswith('[TEST FIXTURE]') and pub['version'] >= 1 and it1['items'][0]['bank_explanation'] == it0['items'][0]['bank_explanation'])
    check('explanations already given for that question are marked out of date', pub['stale_explanations'] >= 1 and any(x['qid'] == q1['id'] and x['status'] == 'stale' for x in tr2))
    post(f"/api/admin/teach/fix/{d0['id']}/withdraw")
    c, it2 = get(f"/api/admin/teach/items?skill={enc}&qid={q1['id']}")
    check('withdrawing the correction restores the earlier explanation', it2['items'][0]['explanation'] == it0['items'][0]['explanation'])
    call('DELETE', f"/api/admin/teach/fix/{d0['id']}")

    # ---- essay: marking list from the books, marks only where the student's own words show the point
    t0 = time.time()
    c, rb = post('/api/teach/essay/rubric', {'question': 'Describe the brachial plexus under the headings: formation, branches and applied anatomy.', 'subject': 'Anatomy', 'marks': 10})
    check('an essay marking list is built from verified passages', c == 200 and rb['n_points'] >= 3, f"{rb.get('n_points')} points, status {rb.get('status')}, {round(time.time() - t0)} s" if c == 200 else rb)
    if c == 200:
        essay = ("Formation:\nThe brachial plexus is formed by the anterior rami of C5, C6, C7, C8 and T1 nerves.\n- The roots join to form upper, middle and lower trunks.\n- Each trunk divides into anterior and posterior divisions.\n"
                 "- The divisions form lateral, medial and posterior cords around the axillary artery.\n\nBranches:\n1. Musculocutaneous nerve from the lateral cord.\n2. Median nerve from lateral and medial cords.\n3. Ulnar nerve from the medial cord.\n"
                 "4. Radial and axillary nerves from the posterior cord.\n\nApplied anatomy:\nInjury to the upper trunk causes Erb's palsy. I would draw a labelled diagram of the plexus here.")
        ek = 'ZZtest' + uuid.uuid4().hex; t0 = time.time()
        c, m = post('/api/teach/essay/mark', {'owner': S1, 'key': ek, 'rubric_id': rb['id'], 'text': essay})
        c2, m2 = post('/api/teach/essay/mark', {'owner': S1, 'key': ek, 'rubric_id': rb['id'], 'text': essay})
        flat = ' '.join(essay.lower().split())
        check('the essay is marked point by point with a score within the marks', c == 200 and 0 <= m['score'] <= m['marks'] and len(m['points']) == rb['n_points'], f"{m.get('score')} / {m.get('marks')}, {round(time.time() - t0)} s" if c == 200 else m)
        if c == 200:
            import re as _re; ws = set(_re.findall(r'[a-z0-9]+', essay.lower()))
            check('every credited point quotes words that are really in the essay', all(p['covered'] == 'no' or sum(w in ws for w in _re.findall(r'[a-z0-9]+', p['your_words'].lower())) >= 0.8 * max(1, len(_re.findall(r'[a-z0-9]+', p['your_words'].lower()))) for p in m['points']), [(p['covered'], p['your_words'][:40]) for p in m['points']])
            check('every missed point shows its source passage', all(p['doc'] and p['quote'] for p in m['points'] if p['covered'] != 'yes'))
            check('marking the same submission twice returns the stored result', m2['id'] == m['id'] and m2.get('repeat_request'))
            check('structure advice is given (length, headings, lists, diagram)', len(m['structure']) == 4)
        c, e2 = get('/api/teach/essays?owner=' + S2)
        check("another student does not see this student's essays", e2 == [])


try:
    main()
finally:
    asked = set()
    for o in (S1, S2):
        asked |= {' '.join(x['asked_books'].lower().split()) for x in get('/api/admin/teach/trace?owner=' + o)[1] if x.get('asked_books')}
        post('/api/admin/path/forget?owner=' + o)
    for g in get('/api/admin/kb/gaps')[1]['open']:           # doubts logged by this test are not real students' doubts: take them off the admin's list
        if ' '.join(g['question'].lower().split()) in asked:
            call('DELETE', f"/api/admin/kb/gaps/{g['id']}")
    bad = [r for r in results if not r[1]]
    print(f"\n{len(results) - len(bad)} passed, {len(bad)} failed. Test students removed.")
    sys.exit(1 if bad else 0)
