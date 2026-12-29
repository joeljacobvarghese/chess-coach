import json
import sqlite3
import threading
import time

from . import config

_l = threading.local()
SCHEMA = """
create table if not exists users(id integer primary key, site text, username text, tc text, target int, hours real,
  puzzle_rating real, created real, last_sync real, unique(site, username, tc));
create table if not exists games(id text primary key, user_id int, url text, end_time int, color text, my_rating int, opp_rating int, opponent text,
  score real, result text, opening text, moves text, clk text, plies text, summary text);
create index if not exists g_user on games(user_id, end_time);
create table if not exists moments(id integer primary key, user_id int, game_id text, ply int, key text, motif text, loss real, data text,
  p_own real, p_target real, reviewed int default 0, unique(user_id, game_id, ply));
create table if not exists cards(id integer primary key, user_id int, kind text, fen text, theme text, data text, fsrs text, due real,
  reps int default 0, lapses int default 0, streak int default 0, retired int default 0, unique(user_id, kind, fen));
create index if not exists c_due on cards(user_id, retired, due);
create table if not exists attempts(id integer primary key, user_id int, card_id int, puzzle text, kind text, theme text, ok int, ms int, ts real);
create table if not exists thoughts(id integer primary key, user_id int, moment_id int, text text, category text, reply text, ts real);
create table if not exists docs(user_id int, name text, body text, ts real, primary key(user_id, name));
create table if not exists spars(id integer primary key, user_id int, fen text, color text, rating int, result text, moves text, ts real);
create table if not exists drills(id integer primary key, user_id int, drill text, ok int, moves int, ts real);
"""


class Missing(Exception):
    """Asked for something that is not there."""


def con():
    if not hasattr(_l, 'c'):
        config.HOME.mkdir(parents=True, exist_ok=True)
        c = _l.c = sqlite3.connect(config.DB, timeout=30, isolation_level=None)
        c.row_factory = sqlite3.Row
        c.execute('pragma journal_mode=wal')
        c.executescript(SCHEMA)
    return _l.c


def q(sql, *a):
    return [dict(r) for r in con().execute(sql, a)]


def one(sql, *a):
    r = con().execute(sql, a).fetchone()
    return dict(r) if r else None


def run(sql, *a):
    return con().execute(sql, a).lastrowid


def many(sql, rows):
    c = con()
    c.execute('begin')
    try:
        c.executemany(sql, rows)
        c.execute('commit')
    except BaseException:
        c.execute('rollback')
        raise


def put(uid, name, body):
    run('insert or replace into docs values(?,?,?,?)', uid, name, json.dumps(body), time.time())


def get(uid, name, default=None):
    r = one('select body from docs where user_id=? and name=?', uid, name)
    return json.loads(r['body']) if r else default
