"""Fetch rated games from Chess.com or Lichess into one common shape."""

import collections
import datetime
import io
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

import chess.pgn

from . import config, db


def _get(url, accept='application/json'):
    try:
        with urllib.request.urlopen(
            urllib.request.Request(url, headers={'User-Agent': config.UA, 'Accept': accept}),
            timeout=90,
        ) as r:
            return r.read().decode()
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise ValueError('No player with that username was found.')
        if e.code == 429:
            raise ValueError('The chess site is asking us to slow down. Try again in a minute.')
        raise ValueError(f'The chess site answered with an error ({e.code}). Try again later.')
    except urllib.error.URLError:
        raise ValueError('Could not reach the chess site. Check your internet connection.')


def _name(u):
    u = u.strip()
    if not re.fullmatch(r'[A-Za-z0-9_-]{2,40}', u):
        raise ValueError('That does not look like a username.')
    return u


def tc_label(tc):
    b, _, i = tc.partition('+')
    b = int(b)
    return f'{b / 60:g}+{i or 0}'


def base_inc(tc):
    b, _, i = tc.partition('+')
    return int(b), int(i or 0)


def chesscom(user, since=0, months=12):
    try:
        arch = json.loads(_get(f'https://api.chess.com/pub/player/{user.lower()}/games/archives'))[
            'archives'
        ]
    except KeyError:
        arch = []
    first = (
        datetime.datetime.fromtimestamp(since, datetime.timezone.utc).strftime('%Y/%m')
        if since
        else ''
    )
    for url in reversed(arch[-months:]):  # newest month first
        if url[-7:] < first:
            break
        for g in reversed(json.loads(_get(url))['games']):
            if (
                g.get('rules') != 'chess'
                or not g.get('rated')
                or not g.get('pgn')
                or '/' in g['time_control']
                or g['end_time'] <= since
            ):
                continue
            c = 'white' if g['white']['username'].lower() == user.lower() else 'black'
            o = 'black' if c == 'white' else 'white'
            s = 1 if g[c]['result'] == 'win' else 0 if g[o]['result'] == 'win' else 0.5
            yield dict(
                uid=g.get('uuid') or g['url'].split('/')[-1],
                url=g['url'],
                end_time=g['end_time'],
                color=c,
                my=g[c]['rating'],
                opp=g[o]['rating'],
                opponent=g[o]['username'],
                score=s,
                result=g[o]['result'] if s == 1 else g[c]['result'],
                tc=g['time_control'],
                pgn=g['pgn'],
            )
        time.sleep(0.2)


def lichess(user, since=0, months=12):
    since = since or time.time() - months * 30.4 * 86400
    p = urllib.parse.urlencode(
        dict(
            rated='true',
            clocks='true',
            opening='true',
            pgnInJson='true',
            perfType='bullet,blitz,rapid,classical',
            max=1500,
            since=int(since * 1000) + 1000,
        )
    )
    for line in _get(
        f'https://lichess.org/api/games/user/{user}?{p}', 'application/x-ndjson'
    ).splitlines():
        g = json.loads(line)
        if (
            g.get('variant') != 'standard'
            or 'clock' not in g
            or 'user' not in g['players']['white']
            or 'user' not in g['players']['black']
        ):
            continue
        c = 'white' if g['players']['white']['user']['id'] == user.lower() else 'black'
        o = 'black' if c == 'white' else 'white'
        ck = g['clock']
        tc = f'{ck["initial"]}' + (f'+{ck["increment"]}' if ck['increment'] else '')
        yield dict(
            uid=g['id'],
            url=f'https://lichess.org/{g["id"]}/{c}',
            end_time=g['lastMoveAt'] // 1000,
            color=c,
            my=g['players'][c]['rating'],
            opp=g['players'][o]['rating'],
            opponent=g['players'][o]['user']['name'],
            score=0.5 if 'winner' not in g else float(g['winner'] == c),
            result=g['status'],
            tc=tc,
            pgn=g['pgn'],
        )


SITES = {'chesscom': chesscom, 'lichess': lichess}


def lookup(site, user):
    """Which time controls does this player use? For the sign-up screen."""
    seen = collections.OrderedDict()
    for g in SITES[site](_name(user), months=4):
        s = seen.setdefault(
            g['tc'], dict(tc=g['tc'], label=tc_label(g['tc']), games=0, rating=g['my'])
        )
        s['games'] += 1
    r = sorted(seen.values(), key=lambda x: -x['games'])[:6]
    if not r:
        raise ValueError('No rated games found in the last 4 months.')
    return r


def store(u):
    """Import new games for a profile. Returns how many were added."""
    last = db.one('select max(end_time) t from games where user_id=?', u['id'])['t'] or 0
    rows = []
    for g in SITES[u['site']](u['username'], since=last):
        if g['tc'] != u['tc']:
            continue
        n = chess.pgn.read_game(io.StringIO(g['pgn']))
        h = n.headers
        if 'SetUp' in h or n.errors:
            continue
        mv, ck = [], []
        while n.variations:
            n = n.variations[0]
            mv.append(n.move.uci())
            ck.append(n.clock())
        if len(mv) < 8:
            continue
        op = h.get('Opening') or re.sub(
            r'-\d.*$|-with-\d.*$', '', h.get('ECOUrl', '').split('/')[-1]
        ).replace('-', ' ')
        rows.append(
            (
                f'{u["id"]}:{g["uid"]}',
                u['id'],
                g['url'],
                g['end_time'],
                g['color'],
                g['my'],
                g['opp'],
                g['opponent'],
                g['score'],
                g['result'],
                op,
                json.dumps(mv),
                json.dumps(ck),
            )
        )
        if len(rows) >= config.MAX_GAMES:
            break
    db.many(
        'insert or ignore into games(id,user_id,url,end_time,color,my_rating,opp_rating,opponent,score,result,opening,moves,clk) values(?,?,?,?,?,?,?,?,?,?,?,?,?)',
        rows,
    )
    return len(rows)
