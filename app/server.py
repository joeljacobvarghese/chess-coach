import datetime
import json
import time
from contextlib import asynccontextmanager
from typing import Literal

import chess
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import (
    agents,
    coach,
    config,
    db,
    diagnose,
    endgames,
    engine,
    games,
    importer,
    openings,
    pipeline,
    training,
)
from .chesslib import legal, win


@asynccontextmanager
async def _life(_):
    yield
    pipeline.stop.set()
    engine.shared.close()  # otherwise Stockfish keeps the process alive


app = FastAPI(title='Chess coach', lifespan=_life)
app.add_middleware(
    TrustedHostMiddleware, allowed_hosts=['127.0.0.1', 'localhost']
)  # this app has no logins, so it only answers this computer


@app.exception_handler(ValueError)
def _bad(_: Request, e):
    return JSONResponse({'detail': str(e)}, 400)


@app.exception_handler(db.Missing)
def _missing(_: Request, e):
    return JSONResponse({'detail': str(e)}, 404)


@app.middleware('http')
async def _fresh(req, nxt):
    r = await nxt(req)
    r.headers['Cache-Control'] = 'no-cache'
    return r


class Lookup(BaseModel):
    site: Literal['chesscom', 'lichess']
    username: str


class NewUser(Lookup):
    tc: str = Field(pattern=r'^\d+(\+\d+)?$')
    rating: int
    target: int = Field(ge=200, le=3200)
    hours: float = Field(ge=0.5, le=60)


class Edit(BaseModel):
    target: int = Field(ge=200, le=3200)
    hours: float = Field(ge=0.5, le=60)


UCI = r'^[a-h][1-8][a-h][1-8][qrbn]?$'


class Move(BaseModel):
    uci: str = Field(pattern=UCI)
    step: int = 0


class Done(BaseModel):
    ok: bool
    ms: int = 0
    hinted: bool = False


class Think(BaseModel):
    text: str = Field('', max_length=2000)
    category: str = ''


class Bot(BaseModel):
    fen: str
    rating: int = Field(ge=400, le=2800)


class Spar(BaseModel):
    fen: str
    color: Literal['white', 'black']
    rating: int
    result: Literal['win', 'loss', 'draw', 'stopped']
    moves: list[str] = Field(max_length=600)


class Try(BaseModel):
    fen: str
    uci: str = Field(pattern=UCI)


class Drill(BaseModel):
    moves: list[str] = Field(max_length=200)


class Drilled(BaseModel):
    ok: bool
    moves: int = Field(ge=0, le=200)


class Msg(BaseModel):
    role: Literal['user', 'assistant']
    text: str


class Chat(BaseModel):
    history: list[Msg]


def user(uid):
    u = db.one('select * from users where id=?', uid)
    if not u:
        raise HTTPException(404, 'That profile does not exist.')
    return u


def card(cid):
    if not db.one('select 1 from cards where id=?', cid):
        raise HTTPException(404, 'That puzzle does not exist.')


def board(fen):
    try:
        b = chess.Board(fen)
        if not b.is_valid():
            raise ValueError
        return b
    except ValueError:
        raise ValueError('That position is not valid.')


@app.get('/api/status')
def status():
    return dict(
        ai=coach.available(),
        maia=engine.maia.installed,
        puzzles=config.PUZZLES.exists(),
        stockfish=bool(config.stockfish()),
    )


@app.get('/api/users')
def users():
    return [
        dict(
            u,
            tc_label=importer.tc_label(u['tc']),
            rating=(db.get(u['id'], 'diagnosis') or {}).get('rating'),
        )
        for u in db.q('select * from users order by id')
    ]


@app.post('/api/lookup')
def lookup(x: Lookup):
    return importer.lookup(x.site, x.username)


@app.post('/api/users')
def create(x: NewUser):
    old = db.one(
        'select id from users where site=? and lower(username)=lower(?) and tc=?',
        x.site,
        x.username.strip(),
        x.tc,
    )
    if old:
        return old
    uid = db.run(
        'insert into users(site,username,tc,target,hours,puzzle_rating,created) values(?,?,?,?,?,?,?)',
        x.site,
        importer._name(x.username),
        x.tc,
        x.target,
        x.hours,
        max(500, min(2800, x.rating + (200 if x.site == 'chesscom' else 0))),
        time.time(),
    )
    pipeline.enqueue(uid)
    return {'id': uid}


@app.patch('/api/users/{uid}')
def edit(uid: int, x: Edit):
    u = user(uid)
    db.run('update users set target=?, hours=? where id=?', x.target, x.hours, uid)
    if x.target != u['target']:
        db.run('update moments set p_target=null where user_id=?', uid)
        pipeline.enqueue(uid)
    return {'ok': True}


@app.delete('/api/users/{uid}')
def remove(uid: int):
    user(uid)
    if pipeline.status.get(uid, {}).get('busy'):
        raise ValueError('Wait until the update has finished, then delete the profile.')
    for t in ('games', 'moments', 'cards', 'attempts', 'thoughts', 'docs', 'spars', 'drills'):
        db.run(f'delete from {t} where user_id=?', uid)
    db.run('delete from users where id=?', uid)
    return {'ok': True}


@app.post('/api/users/{uid}/sync')
def sync(uid: int):
    user(uid)
    pipeline.enqueue(uid)
    return pipeline.status[uid]


@app.get('/api/users/{uid}/home')
def home(uid: int):
    u = user(uid)
    if (
        u['last_sync']
        and time.time() - u['last_sync'] > 43200
        and not pipeline.status.get(uid, {}).get('error')
    ):
        pipeline.enqueue(uid)
    if not u['last_sync'] and uid not in pipeline.status:
        pipeline.enqueue(uid)  # an interrupted first import resumes
    d = db.get(uid, 'diagnosis')
    s = training.session(uid) if d else None
    return dict(
        user=dict(u, tc_label=importer.tc_label(u['tc'])),
        job=pipeline.status.get(uid),
        diagnosis=d,
        session=training.resume(uid, s),
        recent=games.listing(uid, n=5)['games'],
        focus=training.focus(uid),
        due=db.one(
            'select count(*) n from cards where user_id=? and retired=0 and due<=?',
            uid,
            time.time() + 3600,
        )['n'],
        streak=streak(uid),
        week=week(uid),
        letter=db.get(uid, 'letter'),
        tilt=tilt(uid),
    )


def streak(uid):
    days = {
        time.strftime('%Y-%m-%d', time.localtime(r['ts']))
        for r in db.q('select ts from attempts where user_id=?', uid)
    }
    n = 0
    t = time.time()
    if time.strftime('%Y-%m-%d', time.localtime(t)) not in days:
        t -= 86400
    while time.strftime('%Y-%m-%d', time.localtime(t)) in days:
        n += 1
        t -= 86400
    return n


def week(uid):
    """Positions practised on each of the last seven days, oldest first."""
    n = {
        r['day']: r['n']
        for r in db.q(
            "select date(ts,'unixepoch','localtime') day, count(*) n from attempts where user_id=? and ts>? group by day",
            uid,
            time.time() - 8 * 86400,
        )
    }
    today = datetime.date.today()
    days = [today - datetime.timedelta(days=i) for i in range(6, -1, -1)]
    return [dict(day=d.strftime('%a'), n=n.get(d.isoformat(), 0)) for d in days]


def tilt(uid):
    g = db.q(
        'select score, end_time from games where user_id=? order by end_time desc limit 2', uid
    )
    return len(g) == 2 and all(x['score'] == 0 for x in g) and time.time() - g[0]['end_time'] < 7200


@app.post('/api/users/{uid}/session/new')
def session_new(uid: int):
    user(uid)
    return training.session(uid, fresh=True)


@app.post('/api/users/{uid}/session/{key}')
def session_done(uid: int, key: str):
    user(uid)
    s = db.get(uid, 'session')
    for b in s['blocks']:
        if b['key'] == key:
            b['done'] = True
    db.put(uid, 'session', s)
    return s


@app.get('/api/users/{uid}/practice/{key}')
def practice(uid: int, key: str, n: int = 8):
    """Extra puzzles outside the daily session."""
    u = user(uid)
    n = max(1, min(20, n))
    if key == 'warmup':
        k = training.focus(uid)['key']
        return training.siblings(u, k, 5, shift=-250)
    if key == 'openings':
        return training.new_cards(uid, n, 'opening') or [
            r['id']
            for r in db.q(
                "select id from cards where user_id=? and kind='opening' order by due limit ?",
                uid,
                n,
            )
        ]
    if key not in diagnose.SKILLS:
        raise ValueError('Unknown practice topic.')
    own = training.new_cards(uid, n // 3, 'mistake', key)
    return own + training.siblings(u, key, n - len(own))


@app.get('/api/cards/{cid}')
def get_card(cid: int):
    card(cid)
    return training.show(cid)


@app.post('/api/cards/{cid}/move')
def card_move(cid: int, x: Move):
    card(cid)
    try:
        return training.judge(cid, x.step, x.uci)
    except (AssertionError, IndexError):
        raise ValueError('That move is not possible here.')


@app.get('/api/cards/{cid}/answer')
def card_answer(cid: int):
    card(cid)
    return training.answer(cid)


@app.post('/api/cards/{cid}/done')
def card_done(cid: int, x: Done):
    card(cid)
    return training.record(cid, x.ok, max(0, x.ms), x.hinted)


@app.get('/api/users/{uid}/moments')
def moments(uid: int, key: str = '', reviewed: int = 0):
    user(uid)
    return db.q(
        """select m.id, m.key, m.motif, m.loss, m.ply, m.reviewed, json_extract(m.data,'$.fen') fen,
                  json_extract(m.data,'$.move') played, g.color,
                  g.opponent, g.end_time, g.url, g.score
           from moments m join games g on g.id = m.game_id
           where m.user_id = ? and (? = '' or m.key = ?) and m.reviewed = ?
           order by g.end_time desc, m.ply limit 60""",
        uid,
        key,
        key,
        reviewed,
    )


@app.get('/api/moments/{mid}')
def moment(mid: int):
    if not db.one('select 1 from moments where id=?', mid):
        raise HTTPException(404, 'That moment does not exist.')
    m = coach.moment(mid)
    d = m['data']
    return dict(
        id=mid,
        pos=legal(d['fen']),
        prev=d['prev'],
        played=d['move'],
        opponent=m['opponent'],
        date=m['end_time'],
        move=d['ply'] // 2 + 1,
        spent=d['spent'],
        game=m['game_id'],
        ply=d['ply'],
        url=m['url'],
        key=m['key'],
        name=diagnose.SKILLS[m['key']]['name'],
    )


@app.post('/api/moments/{mid}/think')
def think(mid: int, x: Think):
    moment(mid)
    return agents.review(mid, x.text, x.category if x.category in coach.CATS else '')


@app.get('/api/moments/{mid}/progress')
def think_progress(mid: int):
    return dict(doing=agents.progress.get(mid))


@app.get('/api/users/{uid}/games')
def game_list(uid: int, result: Literal['', 'won', 'lost', 'drawn'] = '', skip: int = 0):
    user(uid)
    return games.listing(uid, result, max(0, skip))


@app.get('/api/users/{uid}/games/{gid}')
def game(uid: int, gid: str):
    user(uid)
    return games.show(uid, gid)


@app.post('/api/users/{uid}/games/{gid}/analyse')
def game_analyse(uid: int, gid: str):
    user(uid)
    return games.analyse(uid, gid)


@app.post('/api/try')
def try_move(x: Try):
    if chess.Move.from_uci(x.uci) not in board(x.fen).legal_moves:
        raise ValueError('That move is not possible here.')
    return games.attempt(x.fen, x.uci)


def drill(key):
    if key not in endgames.DRILLS:
        raise db.Missing('That ending does not exist.')


@app.get('/api/users/{uid}/endgames')
def endgame_list(uid: int):
    user(uid)
    return endgames.listing(uid)


@app.get('/api/endgames/{key}')
def endgame(key: str):
    drill(key)
    return endgames.start(key)


@app.post('/api/endgames/{key}/move')
def endgame_move(key: str, x: Drill):
    drill(key)
    if not x.moves:
        raise ValueError('Play a move first.')
    return endgames.play(key, x.moves)


@app.post('/api/endgames/{key}/hint')
def endgame_hint(key: str, x: Drill):
    drill(key)
    return endgames.hint(key, x.moves)


@app.post('/api/users/{uid}/endgames/{key}')
def endgame_done(uid: int, key: str, x: Drilled):
    user(uid)
    drill(key)
    endgames.record(uid, key, x.ok, x.moves)
    return {'ok': True}


@app.get('/api/users/{uid}/openings')
def op(uid: int):
    user(uid)
    return dict(lines=openings.lines(uid), leaks=openings.leaks(uid))


@app.get('/api/users/{uid}/explore')
def ex(uid: int, color: Literal['white', 'black'], moves: str = ''):
    user(uid)
    return openings.explore(uid, color, [m for m in moves.split(',') if m])


@app.get('/api/users/{uid}/spar')
def spar_list(uid: int):
    """Winning positions the player let slip, to be played again."""
    user(uid)
    out = []
    for g in db.q(
        'select * from games where user_id=? and summary is not null and score<1 order by end_time desc',
        uid,
    ):
        p = json.loads(g['summary'])['peak']['me']
        if p is None:
            continue
        P = json.loads(g['plies'])
        out.append(
            dict(
                fen=P[p]['fen'],
                color=g['color'],
                opponent=g['opponent'],
                date=g['end_time'],
                move=p // 2 + 1,
                chance=round(win(P[p]['cp'])),
                result=g['result'],
                url=g['url'],
            )
        )
        if len(out) >= 18:
            break
    return dict(
        positions=out,
        past=db.q('select * from spars where user_id=? order by ts desc limit 10', uid),
        maia=engine.maia.installed,
    )


@app.post('/api/bot')
def bot(x: Bot):
    b = board(x.fen)
    if b.is_game_over():
        return dict(move=None, pos=legal(x.fen))
    m, by = engine.bot_move(x.fen, x.rating)
    s = b.san(chess.Move.from_uci(m))
    b.push_uci(m)
    return dict(move=m, san=s, by=by, pos=legal(b.fen()))


@app.get('/api/legal')
def leg(fen: str):
    board(fen)
    return legal(fen)


@app.get('/api/eval')
def evaluate(fen: str):
    b = board(fen)
    r = engine.shared(fen)[0]
    from .chesslib import san_line

    w = win(r[0])
    return dict(white=round(w if b.turn else 100 - w), line=san_line(fen, r[1], 6))


@app.post('/api/users/{uid}/spar')
def spar_save(uid: int, x: Spar):
    user(uid)
    board(x.fen)
    db.run(
        'insert into spars(user_id,fen,color,rating,result,moves,ts) values(?,?,?,?,?,?,?)',
        uid,
        x.fen,
        x.color,
        x.rating,
        x.result,
        json.dumps(x.moves),
        time.time(),
    )
    return {'ok': True}


@app.get('/api/users/{uid}/progress')
def progress(uid: int):
    u = user(uid)
    d = db.get(uid, 'diagnosis')
    return dict(
        diagnosis=d,
        puzzle_rating=round(u['puzzle_rating']),
        trained=db.q(
            'select theme, count(*) tries, avg(ok) solved, min(ts) since from attempts where user_id=? group by theme',
            uid,
        ),
        thinking=db.q(
            'select category, count(*) n from thoughts where user_id=? group by category order by n desc',
            uid,
        ),
        days=db.q(
            "select date(ts,'unixepoch','localtime') day, count(*) n, avg(ok) ok from attempts where user_id=? group by day order by day desc limit 28",
            uid,
        ),
        cards=db.one(
            'select count(*) total, sum(retired) learned from cards where user_id=? and reps>0', uid
        ),
    )


@app.post('/api/users/{uid}/letter')
def letter(uid: int):
    user(uid)
    if not db.get(uid, 'diagnosis'):
        raise ValueError('Your games need to be analysed first.')
    return coach.letter(uid)


@app.post('/api/users/{uid}/chat')
def chat(uid: int, x: Chat):
    user(uid)
    return coach.chat(uid, [m.model_dump() for m in x.history])


@app.get('/api/pieces.js')
def pieces():
    import chess.svg
    from fastapi import Response

    return Response(
        'export default '
        + json.dumps(
            {
                ('w' if k.isupper() else 'b')
                + k.lower(): f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 45 45">{v}</svg>'
                for k, v in chess.svg.PIECES.items()
            }
        ),
        media_type='text/javascript',
    )


app.mount('/', StaticFiles(directory=config.ROOT / 'web', html=True))
