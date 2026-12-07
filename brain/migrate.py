"""Versioned changes to the database. Each change has a number, runs once, and is recorded in `schema_migrations`.

Changes only ever add (tables, columns, indexes), so the app before a change can still run on a database after it.
To roll one back see ROLLBACK below: it lists what each change added, so it can be dropped by hand from a stopped server.
"""
from __future__ import annotations

import sqlite3
import time

from .config import MEMORY
from .memory import store

store.x("CREATE TABLE IF NOT EXISTS schema_migrations(version INTEGER PRIMARY KEY, name TEXT, applied REAL)")


def _cols(table: str) -> set[str]:
    return {r["name"] for r in store.q(f"PRAGMA table_info({table})")}


def _add(table: str, col: str, decl: str) -> None:
    if col not in _cols(table):
        store.x(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")


def _m1_teaching() -> None:
    # attempts: what kind of evidence each answer is
    _add("ad_log", "helped", "INTEGER DEFAULT 0")        # answered after the student opened help on this same question
    _add("ad_log", "guessed", "INTEGER DEFAULT 0")       # the student said afterwards that it was a guess
    _add("ad_log", "repeat", "INTEGER DEFAULT 0")        # the student had seen this question before
    _add("ad_log", "skilltype", "TEXT DEFAULT ''")       # recall / visual / application, only where a reviewer tagged the question
    _add("ad_log", "sid", "TEXT DEFAULT ''")
    _add("ad_state", "placed", "INTEGER DEFAULT 0")      # passed by a two-question check, not by the full number of answers
    _add("ad_session", "last", "TEXT DEFAULT ''")        # the feedback already given for the last answer, so a retry gets the same reply
    _add("ad_session", "parent", "TEXT DEFAULT ''")      # a follow-up sitting opened from inside another one
    store.x("""CREATE TABLE IF NOT EXISTS tc_help(id INTEGER PRIMARY KEY AUTOINCREMENT, key TEXT UNIQUE, owner TEXT, sid TEXT DEFAULT '', qid INTEGER DEFAULT 0,
        skill TEXT DEFAULT '', request TEXT, detail TEXT DEFAULT '{}', action TEXT, rule TEXT, evidence TEXT DEFAULT '[]', reply TEXT DEFAULT '{}',
        status TEXT DEFAULT 'ok', ms INTEGER DEFAULT 0, calls INTEGER DEFAULT 0, src_version TEXT DEFAULT '', created REAL)""")
    store.x("CREATE INDEX IF NOT EXISTS tc_help_o ON tc_help(owner, created)")
    store.x("""CREATE TABLE IF NOT EXISTS tc_rev(id INTEGER PRIMARY KEY AUTOINCREMENT, owner TEXT, kind TEXT, prompt TEXT, note TEXT DEFAULT '', ref TEXT DEFAULT '{}',
        skill TEXT DEFAULT '', due REAL DEFAULT 0, stage INTEGER DEFAULT 0, tries TEXT DEFAULT '[]', created REAL, last REAL DEFAULT 0, archived INTEGER DEFAULT 0)""")
    store.x("CREATE INDEX IF NOT EXISTS tc_rev_o ON tc_rev(owner, due)")
    store.x("""CREATE TABLE IF NOT EXISTS tc_item(qid INTEGER PRIMARY KEY, skilltype TEXT DEFAULT '', status TEXT DEFAULT 'reviewed', reviewer TEXT, at REAL)""")
    store.x("""CREATE TABLE IF NOT EXISTS tc_fix(id INTEGER PRIMARY KEY AUTOINCREMENT, qid INTEGER, version INTEGER, explanation TEXT DEFAULT '', answer TEXT DEFAULT '',
        skill TEXT DEFAULT '', note TEXT DEFAULT '', reviewer TEXT DEFAULT '', status TEXT DEFAULT 'draft', created REAL, published REAL DEFAULT 0)""")
    store.x("CREATE INDEX IF NOT EXISTS tc_fix_q ON tc_fix(qid, status)")
    store.x("""CREATE TABLE IF NOT EXISTS tc_rubric(id INTEGER PRIMARY KEY AUTOINCREMENT, qnorm TEXT UNIQUE, question TEXT, subject TEXT DEFAULT '', marks INTEGER DEFAULT 10,
        points TEXT DEFAULT '[]', status TEXT DEFAULT 'draft', reviewer TEXT DEFAULT '', src_version TEXT DEFAULT '', created REAL, reviewed REAL DEFAULT 0)""")
    store.x("""CREATE TABLE IF NOT EXISTS tc_essay(id INTEGER PRIMARY KEY AUTOINCREMENT, key TEXT UNIQUE, owner TEXT, rubric_id INTEGER, text TEXT, result TEXT DEFAULT '{}', created REAL)""")
    store.x("CREATE INDEX IF NOT EXISTS tc_essay_o ON tc_essay(owner, created)")
    store.x("""CREATE TABLE IF NOT EXISTS tc_eval(id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, prompt TEXT, expect TEXT DEFAULT '{}', status TEXT DEFAULT 'draft',
        reviewer TEXT DEFAULT '', created REAL)""")
    store.x("""CREATE TABLE IF NOT EXISTS tc_evalrun(id INTEGER PRIMARY KEY AUTOINCREMENT, started REAL, finished REAL DEFAULT 0, report TEXT DEFAULT '{}', error TEXT DEFAULT '')""")


def _m2_sources() -> None:
    _add("kb_docs", "url", "TEXT DEFAULT ''")            # the web address a source was added from (a YouTube lecture)
    _add("kb_docs", "title", "TEXT DEFAULT ''")
    store.x("CREATE TABLE IF NOT EXISTS kb_topic(chunk_id INTEGER PRIMARY KEY, doc_id INTEGER, skill TEXT, sim REAL)")
    store.x("CREATE INDEX IF NOT EXISTS kb_topic_s ON kb_topic(skill)")
    store.x("CREATE INDEX IF NOT EXISTS kb_topic_d ON kb_topic(doc_id)")


def _m3_mastery() -> None:
    _add("ad_session", "state", "TEXT DEFAULT '{}'")     # where a lesson of knowledge points, or a quiz, has got to
    _add("ad_prereq", "weight", "REAL DEFAULT 0")        # how much of the earlier topic is exercised by the later one (0 = needed first, but not exercised)
    store.x("CREATE TABLE IF NOT EXISTS ad_kp(owner TEXT, skill TEXT, kp TEXT, passed REAL DEFAULT 0, fails INTEGER DEFAULT 0, last REAL DEFAULT 0, PRIMARY KEY(owner,skill,kp))")
    store.x("CREATE TABLE IF NOT EXISTS ad_shown(owner TEXT, qid INTEGER, at REAL, PRIMARY KEY(owner,qid))")      # questions shown with their key as worked examples
    store.x("CREATE TABLE IF NOT EXISTS ad_link_suggest(skill TEXT, needs TEXT, weight REAL, PRIMARY KEY(skill,needs))")


MIGRATIONS = [(1, "teaching engine: help, personal revision, reviewed items, corrections, essay rubrics, evaluation", _m1_teaching),
              (2, "sources: web address of a source; each passage filed under a syllabus topic", _m2_sources),
              (3, "mastery learning: knowledge-point lessons, quizzes, weighted links between topics", _m3_mastery)]

ROLLBACK = {
    3: "Stop the server. DROP TABLE ad_kp, ad_shown, ad_link_suggest; the added columns ad_session.state and ad_prereq.weight are ignored by older code and can stay. Then DELETE FROM schema_migrations WHERE version=3.",
    2: "Stop the server. DROP TABLE kb_topic; the added columns kb_docs.url and kb_docs.title are ignored by older code and can stay. Then DELETE FROM schema_migrations WHERE version=2.",
    1: "Stop the server. Restore memory/backups (a copy is made before the change runs) or, to undo by hand: DROP TABLE tc_help, tc_rev, tc_item, tc_fix, tc_rubric, "
       "tc_essay, tc_eval, tc_evalrun; the added columns (ad_log.helped/guessed/repeat/skilltype/sid, ad_state.placed, ad_session.last/parent) are ignored by older code "
       "and can stay. Then DELETE FROM schema_migrations WHERE version=1.",
}


def run() -> list[int]:
    done = {r["version"] for r in store.q("SELECT version FROM schema_migrations")}
    ran = []
    for version, name, fn in MIGRATIONS:
        if version in done:
            continue
        if not ran:                               # one copy of the database before the first pending change
            dest = MEMORY / "backups" / f"before-migration-{version}.db"
            dest.parent.mkdir(parents=True, exist_ok=True)
            if not dest.exists():
                out = sqlite3.connect(dest)
                store.db.backup(out)
                out.close()
        fn()
        store.x("INSERT INTO schema_migrations(version,name,applied) VALUES(?,?,?)", (version, name, time.time()))
        ran.append(version)
    return ran


def status() -> list[dict]:
    done = {r["version"]: r["applied"] for r in store.q("SELECT version, applied FROM schema_migrations")}
    return [{"version": v, "name": n, "applied": done.get(v, 0), "rollback": ROLLBACK.get(v, "")} for v, n, _ in MIGRATIONS]
