"""Background job: import, analyse, diagnose, build cards. One profile at a time."""

import json
import queue
import threading
import time
import traceback

from . import config, db, diagnose, engine, importer, openings, training

status, _q, _started, stop = {}, queue.Queue(), threading.Lock(), threading.Event()


def enqueue(uid):
    if status.get(uid, {}).get('busy'):
        return
    status[uid] = dict(busy=True, stage='Waiting to start', done=0, total=0, error=None)
    _q.put(uid)
    with _started:
        if not getattr(enqueue, 'on', False):
            threading.Thread(target=_loop, daemon=True).start()
            enqueue.on = True


def _loop():
    while True:
        uid = _q.get()
        try:
            sync(uid)
            status[uid].update(busy=False, stage='Up to date')
        except Exception as e:
            traceback.print_exc()
            status[uid].update(
                busy=False,
                error=str(e)
                if isinstance(e, (ValueError, RuntimeError))
                else 'Something went wrong while updating. Try again.',
            )


def _summaries(uid, tc):
    for g in db.q(
        'select *, ? tc from games where user_id=? and plies is not null and summary is null',
        tc,
        uid,
    ):
        s = diagnose.summarise(g)
        ms = s.pop('moments')
        db.many(
            'insert or ignore into moments(user_id,game_id,ply,key,motif,loss,data) values(?,?,?,?,?,?,?)',
            [(uid, g['id'], m['ply'], m['key'], m['motif'], m['loss'], json.dumps(m)) for m in ms],
        )
        db.run('update games set summary=? where id=?', json.dumps(s), g['id'])


def _maia(u, say):
    if not engine.maia.installed:
        return
    M = db.q(
        'select id, data from moments where user_id=? and p_target is null order by id desc limit 700',
        u['id'],
    )
    r = (
        db.one(
            'select my_rating r from games where user_id=? order by end_time desc limit 1', u['id']
        )
        or {}
    ).get('r', 1000)
    say('Comparing with players at your target rating', 0, len(M))
    for i, m in enumerate(M):
        d = json.loads(m['data'])
        a, t = engine.maia.probs(d['fen'], r), engine.maia.probs(d['fen'], u['target'])
        if a is None:
            return
        good = d['accept'] or d['pv'][:1]
        db.run(
            'update moments set p_own=?, p_target=? where id=?',
            sum(a.get(x, 0) for x in good),
            sum(t.get(x, 0) for x in good),
            m['id'],
        )
        say(done=i + 1)


def _finish(u, say):
    _summaries(u['id'], u['tc'])
    say('Finding your weaknesses', 0, 0)
    diagnose.diagnose(u['id'])


def sync(uid):
    u = db.one('select * from users where id=?', uid)

    def say(stage=None, done=None, total=None):
        s = status[uid]
        if stage:
            s['stage'] = stage
        if done is not None:
            s['done'] = done
        if total is not None:
            s['total'] = total

    say('Downloading your games', 0, 0)
    importer.store(u)
    todo = db.q(
        'select id, moves, clk from games where user_id=? and plies is null and id in (select id from games where user_id=? order by end_time desc limit ?) order by end_time desc',
        uid,
        uid,
        config.ANALYSE,
    )
    if not todo and not db.one('select 1 from games where user_id=?', uid):
        raise ValueError('No rated games found at this time control.')
    say('Analysing games with Stockfish', 0, len(todo))
    done = 0
    first = db.get(uid, 'diagnosis') is None
    with engine.Batch() as B:
        futs = {
            B.pool.submit(B.game, json.loads(g['moves']), json.loads(g['clk'])): g['id']
            for g in todo
        }
        from concurrent.futures import as_completed

        for f in as_completed(futs):
            if stop.is_set():
                [x.cancel() for x in futs]
                raise RuntimeError('Stopped. Unfinished games are analysed next time.')
            db.run('update games set plies=? where id=?', json.dumps(f.result()), futs[f])
            done += 1
            say(done=done)
            if first and done == config.FIRST_LOOK:
                _summaries(uid, u['tc'])
                diagnose.diagnose(uid)
                training.make_cards(uid)  # early look while the rest runs
    _finish(u, say)
    _maia(u, say)
    _finish(u, say)
    say('Building your puzzles', 0, 0)
    training.make_cards(uid)
    training.make_quiet(uid)
    openings.make_cards(uid)
    f = db.get(
        uid, 'focus'
    )  # the first focus is picked from a partial ranking; choose again unless training has begun
    if f and not db.one('select 1 from attempts where user_id=? and ts>=?', uid, f['since']):
        db.run("delete from docs where user_id=? and name in ('focus','session')", uid)
    db.run('update users set last_sync=? where id=?', time.time(), uid)
