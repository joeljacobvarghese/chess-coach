"""Cards, spaced repetition, puzzle choice and the daily session."""

import datetime
import json
import random
import sqlite3
import time

import chess
from fsrs import Card, Rating, Scheduler

from . import config, db, engine
from .chesslib import legal, san_line, win
from .diagnose import SKILLS

SCHED = Scheduler(desired_retention=0.88)


def add_card(uid, kind, fen, theme, data, due=None):
    db.run(
        'insert or ignore into cards(user_id,kind,fen,theme,data,fsrs,due) values(?,?,?,?,?,null,?)',
        uid,
        kind,
        fen,
        theme,
        json.dumps(data),
        due,
    )


def make_cards(uid):
    """Turn a player's own mistakes into cards. Strict on purpose: a bad puzzle is worse than none."""
    for m in db.q(
        'select m.*, g.url, g.opponent, g.end_time from moments m join games g on g.id=m.game_id where m.user_id=? order by m.loss desc',
        uid,
    ):
        d = json.loads(m['data'])
        human = m['p_target'] is None or m['p_target'] >= 0.04
        src = dict(
            url=m['url'], opponent=m['opponent'], date=m['end_time'], ply=m['ply'], moment=m['id']
        )
        if d['w0'] >= 20 and not d['low'] and human and len(d['accept']) <= 2 and d['gap'] >= 8:
            add_card(
                uid,
                'mistake',
                d['fen'],
                m['key'],
                dict(
                    src,
                    accept=d['accept'],
                    pv=d['pv'],
                    played=d['move'],
                    refute=d['after'],
                    w0=d['w0'],
                    w1=d['w1'],
                    prev=d['prev'],
                    motif=m['motif'],
                ),
            )
        if m['key'] == 'ignored_threats' and d['threat']:
            add_card(
                uid,
                'threat',
                d['threat'][0],
                m['key'],
                dict(src, accept=[d['threat'][1]], pv=[d['threat'][1]], prev=d['prev']),
            )


def make_quiet(uid, limit=40):
    """Calm positions the player handled well: the answer is 'no tactic here, just play a sound move'."""
    if db.one("select count(*) n from cards where user_id=? and kind='quiet'", uid)['n'] >= limit:
        return
    for g in db.q(
        'select * from games where user_id=? and plies is not null order by end_time desc limit 40',
        uid,
    ):
        P = json.loads(g['plies'])
        mine = 0 if g['color'] == 'white' else 1
        c = [
            i
            for i in range(16, len(P))
            if i % 2 == mine
            and abs(P[i]['cp']) < 200
            and win(P[i]['cp']) - win(P[i]['cp_after']) < 2
            and not chess.Board(P[i]['fen']).is_check()
        ]
        if not c:
            continue
        i = random.choice(c)
        a = engine.shared(P[i]['fen'], 120_000, 4)
        if len(a) == 4 and win(a[0][0]) - win(a[3][0]) <= 4:
            add_card(
                uid,
                'quiet',
                P[i]['fen'],
                'quiet',
                dict(
                    url=g['url'],
                    opponent=g['opponent'],
                    date=g['end_time'],
                    ply=i,
                    accept=[x[1][0] for x in a],
                    pv=a[0][1],
                    prev=P[i - 1]['move'],
                ),
            )


def puzzle_db():
    c = sqlite3.connect(f'file:{config.PUZZLES.as_posix()}?mode=ro', uri=True)
    c.row_factory = sqlite3.Row
    return c


def siblings(u, key, n, themes=None, shift=0):
    """Fresh Lichess puzzles with the same pattern as one of this player's weaknesses."""
    if not config.PUZZLES.exists() or n <= 0:
        return []
    themes = themes or SKILLS[key]['themes']
    seen = {
        r['puzzle']
        for r in db.q(
            'select distinct puzzle from attempts where user_id=? and puzzle is not null', u['id']
        )
    }
    seen |= {
        json.loads(r['data']).get('puzzle')
        for r in db.q("select data from cards where user_id=? and kind='sibling'", u['id'])
    }
    c = puzzle_db()
    mid = u['puzzle_rating'] - 120 + shift
    out = []
    ex = db.one(
        'select g.url, g.opponent, m.id from moments m join games g on g.id=m.game_id where m.user_id=? and m.key=? order by g.end_time desc limit 1',
        u['id'],
        key,
    )
    weights = [len(themes) - i for i in range(len(themes))]
    tries = 0
    while len(out) < n and tries < n * 6:
        tries += 1
        t = random.choices(themes, weights)[0]
        for span in (90, 200, 500, 3000):
            r = c.execute(
                'select p.* from theme t join puzzle p on p.id=t.id where t.theme=? and t.rating between ? and ? order by random() limit 8',
                (t, mid - span, mid + span),
            ).fetchall()
            r = [x for x in r if x['id'] not in seen]
            if r:
                break
        if not r:
            continue
        p = r[0]
        seen.add(p['id'])
        mv = p['moves'].split()
        b = chess.Board(p['fen'])
        b.push_uci(mv[0])
        data = dict(
            puzzle=p['id'],
            line=mv[1:],
            pv=mv[1:],
            prev=mv[0],
            rating=p['rating'],
            url=f'https://lichess.org/training/{p["id"]}',
            pattern=t,
            because=ex,
        )
        db.run(
            'insert or ignore into cards(user_id,kind,fen,theme,data,due) values(?,?,?,?,?,null)',
            u['id'],
            'sibling',
            b.fen(),
            key,
            json.dumps(data),
        )
        out.append(
            db.one(
                "select id from cards where user_id=? and kind='sibling' and fen=?",
                u['id'],
                b.fen(),
            )['id']
        )
    c.close()
    return out


WORDS = {
    'hangingPiece': 'a free piece',
    'defensiveMove': 'finding the only defence',
    'fork': 'a fork',
    'pin': 'a pin',
    'skewer': 'a skewer',
    'discoveredAttack': 'a discovered attack',
}


def why(c, d):
    day = datetime.datetime.fromtimestamp(d['date']).strftime('%d %b') if d.get('date') else ''
    name = SKILLS.get(c['theme'], {}).get('name', '')
    if c['kind'] == 'mistake':
        return f'You had this position against {d["opponent"]} on {day}. Weakness: {name.lower()}.'
    if c['kind'] == 'threat':
        return (
            f'From your game against {d["opponent"]} on {day}. You did not react to a threat here.'
        )
    if c['kind'] == 'quiet':
        return f'From your game against {d["opponent"]} on {day}.'
    if c['kind'] == 'opening':
        return f'This opening position has come up {d["n"]} times in your games.'
    ex = f' It links to your game against {d["because"]["opponent"]}.' if d.get('because') else ''
    return f'Same pattern as one of your weaknesses: {name.lower()}.{ex}'


def show(cid):
    """A card as the browser sees it. The answer stays on the server."""
    c = db.one('select * from cards where id=?', cid)
    d = json.loads(c['data'])
    ask = {
        'threat': 'Your opponent moves next. What are they threatening?',
        'opening': 'What is your move here?',
    }.get(c['kind'], 'Find the best move.')
    return dict(
        id=cid,
        kind=c['kind'],
        theme=c['theme'],
        pos=legal(c['fen']),
        prev=d.get('prev') if c['kind'] != 'threat' else None,
        ask=ask,
        why=why(c, d),
        reps=c['reps'],
        rating=d.get('rating'),
        url=d.get('url'),
        moment=d.get('moment'),
    )


def judge(cid, step, uci):
    """Check one move. Returns what to play next, or the result."""
    c = db.one('select * from cards where id=?', cid)
    d = json.loads(c['data'])
    b = chess.Board(c['fen'])
    if c['kind'] == 'sibling':
        line = d['line']
        for m in line[:step]:
            b.push_uci(m)
        mv = chess.Move.from_uci(uci)
        b2 = b.copy()
        b2.push(mv)
        ok = uci == line[step] or b2.is_checkmate()
        done = not ok or b2.is_checkmate() or step + 1 >= len(line)
        r = dict(ok=ok, done=done)
        if ok and not done:
            b2.push_uci(line[step + 1])
            r.update(reply=line[step + 1], pos=legal(b2.fen()), step=step + 2)
        return r
    if uci in d['accept']:
        return dict(ok=True, done=True)
    if c['kind'] == 'threat':
        from .chesslib import see

        mv = chess.Move.from_uci(uci)
        return dict(
            ok=b.gives_check(mv)
            and win(-engine.shared(_after(b, uci))[0][0]) > 85
            or b.is_capture(mv)
            and see(b, mv) >= 2,
            done=True,
        )
    loss, _, after = engine.move_loss(c['fen'], uci)
    ok = loss <= config.ACCEPT
    r = dict(ok=ok, done=True, loss=round(loss))
    if not ok and after[1]:
        r['refute'] = san_line(_after(b, uci), after[1], 3)
    return r


def _after(b, uci):
    b = b.copy()
    b.push_uci(uci)
    return b.fen()


def walk(fen, line):
    """The positions along a line, so the solution can be stepped through."""
    b = chess.Board(fen)
    out = []
    for u in line[:9]:
        m = chess.Move.from_uci(u)
        if m not in b.legal_moves:
            break
        san = b.san(m)
        b.push(m)
        out.append(dict(uci=u, san=san, fen=b.fen()))
    return out


def answer(cid, played=None):
    """Full solution with a plain-language reason."""
    from .coach import plain

    c = db.one('select * from cards where id=?', cid)
    d = json.loads(c['data'])
    line = d.get('line') or d['pv']
    r = dict(
        best=line[0],
        line=san_line(c['fen'], line, 8),
        text=plain(c, d),
        steps=walk(c['fen'], line),
        url=d.get('url'),
        moment=d.get('moment'),
    )
    if d.get('played'):
        r['played'] = san_line(c['fen'], [d['played'], *d.get('refute', [])], 5)
    return r


def record(cid, ok, ms, hinted):
    """Log the first try, reschedule, and nudge the puzzle level."""
    c = db.one('select * from cards where id=?', cid)
    d = json.loads(c['data'])
    u = db.one('select * from users where id=?', c['user_id'])
    db.run(
        'insert into attempts(user_id,card_id,puzzle,kind,theme,ok,ms,ts) values(?,?,?,?,?,?,?,?)',
        u['id'],
        cid,
        d.get('puzzle'),
        c['kind'],
        c['theme'],
        int(ok),
        ms,
        time.time(),
    )
    if c['kind'] == 'sibling' and c['reps'] == 0:
        e = 1 / (1 + 10 ** ((d['rating'] - u['puzzle_rating']) / 400))
        db.run(
            'update users set puzzle_rating=? where id=?',
            max(400, min(3000, u['puzzle_rating'] + 32 * (ok - e))),
            u['id'],
        )
        if ok and not hinted:
            db.run('update cards set reps=1, streak=1, retired=1 where id=?', cid)
            return dict(
                next=None, retired=True
            )  # solved first time: the pattern returns in new positions
    g = (
        Rating.Again
        if not ok
        else Rating.Hard
        if hinted or ms > 90_000
        else Rating.Easy
        if ms < 8_000 and c['reps']
        else Rating.Good
    )
    f = Card.from_json(c['fsrs']) if c['fsrs'] else Card()
    f, _ = SCHED.review_card(f, g)
    streak = c['streak'] + 1 if ok else 0
    due = max(f.due.timestamp(), time.time() + (72000 if ok else 600))
    gone = streak >= 5 or (c['kind'] in ('sibling', 'quiet') and streak >= 3)
    db.run(
        'update cards set fsrs=?, due=?, reps=reps+1, lapses=lapses+?, streak=?, retired=? where id=?',
        f.to_json(),
        due,
        int(not ok),
        streak,
        int(gone),
        cid,
    )
    return dict(next=None if gone else due, retired=gone)


def due_cards(uid, n):
    return [
        r['id']
        for r in db.q(
            'select id from cards where user_id=? and retired=0 and due is not null and due<=? order by due limit ?',
            uid,
            time.time() + 3600,
            n,
        )
    ]


def new_cards(uid, n, kind=None, key=None):
    w, a = '', []
    if kind:
        w += ' and kind=?'
        a.append(kind)
    if key:
        w += ' and theme=?'
        a.append(key)
    return [
        r['id']
        for r in db.q(
            f"select id from cards where user_id=? and reps=0 and retired=0 and due is null and kind!='sibling'{w} order by id limit ?",
            uid,
            *a,
            n,
        )
    ]


def focus(uid):
    """This week's single focus. Fixed for the week so training has time to work."""
    wk = datetime.date.today().strftime('%G-W%V')
    p = db.get(uid, 'focus')
    d = db.get(uid, 'diagnosis')
    if p and p['week'] == wk:
        return p
    if not d:
        return None
    ranked = [s for s in d['skills'] if s['enough'] and SKILLS[s['key']]['train'] >= 0.5] or d[
        'skills'
    ]
    k = ranked[0]['key']
    if p and p.get('weeks', 1) >= 2 and p['key'] == k and len(ranked) > 1:
        k = ranked[1]['key']  # move on after two weeks
    f = dict(
        week=wk,
        key=k,
        weeks=(p['weeks'] + 1 if p and p['key'] == k else 1),
        start={s['key']: s['per_game'] for s in d['skills']}[k],
        since=time.time(),
    )
    db.put(uid, 'focus', f)
    return f


def size(u):
    """Minutes per day and how many positions fit: half the time is puzzles, about 80 seconds each."""
    mins = max(15, min(120, u['hours'] * 60 / 6))
    return mins, round(mins * 0.5 / 1.3)


def options(uid):
    """What the planner can choose from."""
    f = focus(uid)
    d = db.get(uid, 'diagnosis')
    if not f:
        return None
    u = db.one('select * from users where id=?', uid)
    new = lambda kind: db.one(
        'select count(*) n from cards where user_id=? and kind=? and reps=0 and retired=0 and due is null',
        uid,
        kind,
    )['n']
    last = {
        r['theme']: round(r['ok'], 2)
        for r in db.q(
            'select theme, avg(ok) ok from attempts where user_id=? and ts>? group by theme',
            uid,
            time.time() - 28 * 86400,
        )
    }
    return dict(
        positions=size(u)[1],
        reviews_due=len(due_cards(uid, 60)),
        openings=min(6, new('opening')),
        endgames=6 if config.PUZZLES.exists() else 0,
        focus_this_week=f['key'],
        hours_per_week=u['hours'],
        weaknesses={
            s['key']: dict(
                name=s['name'],
                cost_per_game=s['cost'],
                sure=s['enough'],
                solved_recently=last.get(s['key']),
            )
            for s in d['skills']
            if SKILLS[s['key']]['train'] >= 0.5
        },
    )


def rule_plan(uid, o, phase='', key=''):
    """The session without a planner: due reviews, the weekly focus, then openings or endgames."""
    n = o['positions']
    r = min(o['reviews_due'], round(n * 0.35))
    B = []
    if r:
        B.append(
            dict(activity='review', topic='', count=r, why='Positions you are due to see again.')
        )
    B.append(
        dict(
            activity='puzzles',
            topic=o['focus_this_week'],
            count=max(3, min(n - r - 3, round(n * 0.5))),
            why="This week's focus. Some positions have no tactic at all, so check before you strike.",
        )
    )
    op = o['openings'] and (
        phase == 'opening' or phase != 'endgame' and datetime.date.today().toordinal() % 2
    )
    if op:
        B.append(
            dict(
                activity='openings',
                topic='',
                count=min(3, o['openings']),
                why='Positions you keep reaching, where your usual move costs you.',
            )
        )
    elif o['endgames']:
        B.append(dict(activity='endgames', topic='', count=3, why='Short endings at your level.'))
    return B


TITLE = {'review': 'Review', 'openings': 'Your openings', 'endgames': 'Endgames'}


def describe(p):
    return p and [
        dict(
            title=TITLE.get(b['activity']) or SKILLS[b['topic']]['name'],
            count=b['count'],
            why=b['why'],
        )
        for b in p['blocks']
    ]


def pick(uid, u, b):
    """The positions for one planned block. Plain code does this, so it is fast and repeatable."""
    n = b['count']
    if b['activity'] == 'review':
        return due_cards(uid, n)
    if b['activity'] == 'openings':
        return new_cards(uid, n, 'opening')
    if b['activity'] == 'endgames':
        return siblings(u, 'endgame', n)
    k = b['topic']
    own = (new_cards(uid, max(1, n // 3), 'mistake', k) + new_cards(uid, 1, 'threat', k))[:n]
    calm = new_cards(uid, min(n - len(own), 1 + (n > 8)), 'quiet')
    mix = own + calm + siblings(u, k, n - len(own) - len(calm))
    random.shuffle(mix)
    return mix


def session(uid, fresh=False):
    """Today's session. Built once a day, from the planner's last plan if there is a new one."""
    day = datetime.date.today().isoformat()
    s = db.get(uid, 'session')
    if s and s['day'] == day and not fresh:
        return s
    u = db.one('select * from users where id=?', uid)
    f = focus(uid)
    if not f:
        return None
    p = db.get(uid, 'plan')
    p = (
        p
        if p and (p['ts'] > (s or {}).get('built', 0) or fresh and p['ts'] > time.time() - 86400)
        else None
    )
    B = []
    for i, b in enumerate(p['blocks'] if p else rule_plan(uid, options(uid))):
        cards = pick(uid, u, b)
        if cards:
            B.append(
                dict(
                    key=f'{b["activity"]}{i}',
                    title=TITLE.get(b['activity']) or SKILLS[b['topic']]['name'],
                    why=b['why'],
                    cards=cards,
                )
            )
    m = db.one(
        "select m.id from moments m join games g on g.id=m.game_id where m.user_id=? and m.reviewed=0 and m.key!='positional' order by g.end_time desc, m.loss desc limit 1",
        uid,
    )
    if m:
        B.append(
            dict(
                key='moment',
                title='One moment from your games',
                why='Say what you were thinking before you see the answer.',
                moment=m['id'],
            )
        )
    h = (db.get(uid, 'diagnosis') or {}).get('habits') or []
    B.append(
        dict(key='play', title='Play a game', why=h[0]['rule'] if h else SKILLS[f['key']]['rule'])
    )
    s = dict(
        day=day,
        built=time.time(),
        minutes=round(size(u)[0]),
        focus=f['key'],
        planned=bool(p and p['by'] == 'coach'),
        blocks=[dict(b, done=False) for b in B],
    )
    db.put(uid, 'session', s)
    return s


def resume(uid, s):
    """The session with what is left of each block, so a half-finished one carries on."""
    if not s:
        return None
    tried = {
        r['card_id']
        for r in db.q('select card_id from attempts where user_id=? and ts>=?', uid, s['built'])
    }
    blocks = []
    for b in s['blocks']:
        left = [c for c in b.get('cards', []) if c not in tried]
        blocks.append(dict(b, left=left, done=b['done'] or bool(b.get('cards')) and not left))
    return dict(s, blocks=blocks)
