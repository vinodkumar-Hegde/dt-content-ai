"""One full fine-tuning experiment through the app's own Training lab API: build the data, score the base model on held-out real exam
questions, train, score the tuned model on the same questions. Everything it does appears in Admin → Training lab.

    .venv/bin/python3 tools/finetune_run.py [base] [iters] [bank_n] [eval_n]

Real NEET PG exam questions are never trained on: they are the test. The tuned model is NOT put to work by this script;
that is a person's decision in the Training lab, after reading the two scores.
"""
import json, os, sys, time, urllib.error, urllib.request

A = 'http://localhost:7700/api/admin/train'
base = sys.argv[1] if len(sys.argv) > 1 else 'mlx-community/Qwen2.5-7B-Instruct-4bit'
iters = int(sys.argv[2]) if len(sys.argv) > 2 else 1500
bank_n = int(sys.argv[3]) if len(sys.argv) > 3 else 20000
eval_n = int(sys.argv[4]) if len(sys.argv) > 4 else 200


def call(method, path, body=None):
    req = urllib.request.Request(A + path, data=json.dumps(body).encode() if body is not None else None, method=method, headers={'content-type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=600) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise SystemExit(f'{path}: {e.code} {e.read().decode()[:300]}')


def wait(rid, what):
    t0 = time.time(); last = ''
    while True:
        r = call('GET', f'/runs/{rid}')
        if r['status'] != 'running':
            print(f'{what}: {r["status"]} after {round((time.time() - t0) / 60)} min', (r.get('error') or '')[:300], flush=True)
            if r['status'] != 'done':
                raise SystemExit(1)
            return r
        if r.get('step') != last:
            last = r.get('step'); print(f'  {what}: {last}', flush=True)
        time.sleep(30)


name = f'exam-set-{bank_n}'
have = [d for d in call('GET', '/datasets').get('datasets', []) if d.get('name') == name] if os.environ.get('BASE_RUN') else []
ds = have[0] if have else call('POST', '/datasets', {'name': name, 'course': True, 'bank': True, 'bank_n': bank_n})
print('dataset:', ds['name'], ds['train'], 'training examples,', ds['valid'], 'held back;', ds['from_bank'], 'from the bank,', ds['from_course'], 'from verified course content;', ds.get('notes'), flush=True)
b = call('GET', '/runs/' + os.environ['BASE_RUN']) if os.environ.get('BASE_RUN') else wait(call('POST', '/eval', {'run_id': 0, 'base': base, 'n': eval_n})['id'], 'base model on real exam questions')   # BASE_RUN=<id> reuses a base score already measured
print('BASE  :', json.dumps({k: b['result'].get(k) for k in ('n', 'correct', 'accuracy')}), flush=True)
t = call('POST', '/start', {'name': 'tutor-' + time.strftime('%m%d-%H%M'), 'base': base, 'dataset': ds['name'], 'iters': iters, 'batch': 2, 'layers': 16, 'lr': 5e-5})
wait(t['id'], 'training')
e = wait(call('POST', '/eval', {'run_id': t['id'], 'n': eval_n})['id'], 'tuned model on the same questions')
print('TUNED :', json.dumps({k: e['result'].get(k) for k in ('n', 'correct', 'accuracy')}), flush=True)
print(f"RESULT: base {b['result'].get('accuracy')}% -> tuned {e['result'].get('accuracy')}% on {eval_n} real NEET PG questions (training run {t['id']})", flush=True)
