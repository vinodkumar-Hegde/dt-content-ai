"""Import the MedMCQA question bank into the tutor's database.

MedMCQA (Pal, Umapathi, Sankarasubbu, 2022), Apache-2.0: https://huggingface.co/datasets/openlifescienceai/medmcqa
  validation split = real NEET PG exam MCQs (2001 onward); train split = mock and online test-series MCQs.
Each has an answer key; most have an expert explanation. Keys are not perfect: a small share are known to be wrong.

    uv run --no-project --with pyarrow python tools/import_medmcqa.py <folder with train.parquet and validation.parquet> <path to brain.db>
"""
import json, sqlite3, sys, time
import pyarrow.parquet as pq

src, dbpath = sys.argv[1], sys.argv[2]
SUBJECT = {"Social & Preventive Medicine": "Community Medicine", "Gynaecology & Obstetrics": "Obstetrics & Gynaecology",
           "Pediatrics": "Paediatrics", "Skin": "Dermatology", "Unknown": ""}
db = sqlite3.connect(dbpath)
cols = {r[1] for r in db.execute("PRAGMA table_info(questions)")}
for c in ("explanation", "topic", "ext_id"):
    if c not in cols:
        db.execute(f"ALTER TABLE questions ADD COLUMN {c} TEXT DEFAULT ''")
db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS questions_fts USING fts5(stem, options, explanation, topic, tokenize='porter unicode61')")
db.execute("CREATE INDEX IF NOT EXISTS q_ext ON questions(ext_id)")
db.execute("CREATE INDEX IF NOT EXISTS q_filter ON questions(kind, exam, subject)")
have = {r[0] for r in db.execute("SELECT ext_id FROM questions WHERE ext_id!=''")}
n = 0
for split, source in (("validation", "NEET PG exam (MedMCQA)"), ("train", "test series (MedMCQA)")):
    for r in pq.read_table(f"{src}/{split}.parquet").to_pylist():
        if r["id"] in have or r["cop"] is None or str(r["cop"]) not in "0123" or not r["question"]:
            continue
        opts = [[k, (r[f"op{k.lower()}"] or "").strip()] for k in "ABCD"]
        if any(not o[1] for o in opts):
            continue
        exp = (r["exp"] or "").strip()
        topic = "" if (r["topic_name"] or "None") == "None" else r["topic_name"]
        subject = SUBJECT.get(r["subject_name"], r["subject_name"])
        cur = db.execute("INSERT INTO questions(kind,exam,subject,year,stem,options,answer,source,created,explanation,topic,ext_id) "
                         "VALUES('mcq','NEET PG',?,?,?,?,?,?,?,?,?,?)",
                         (subject, "", r["question"].strip(), json.dumps(opts), "ABCD"[int(r["cop"])], source, time.time(), exp, topic, r["id"]))
        db.execute("INSERT INTO questions_fts(rowid, stem, options, explanation, topic) VALUES(?,?,?,?,?)",
                   (cur.lastrowid, r["question"], " ; ".join(o[1] for o in opts), exp, topic))
        n += 1
# index anything already in the bank that the full-text table does not have yet
for row in db.execute("SELECT id, stem, options, explanation, topic FROM questions WHERE id NOT IN (SELECT rowid FROM questions_fts)").fetchall():
    db.execute("INSERT INTO questions_fts(rowid, stem, options, explanation, topic) VALUES(?,?,?,?,?)",
               (row[0], row[1], " ; ".join(o[1] for o in json.loads(row[2] or "[]")), row[3] or "", row[4] or ""))
db.commit()
print("imported", n, "| bank now holds", db.execute("SELECT COUNT(*) FROM questions").fetchone()[0])
for r in db.execute("SELECT source, COUNT(*), SUM(length(explanation)>60) FROM questions GROUP BY source"):
    print("  ", r)
