"""python run_tests.py   Uses a temporary data folder, so real profiles are never touched."""

import json
import os
import pathlib
import tempfile
import time
import unittest

REAL = pathlib.Path(os.environ.get('CHESS_COACH_HOME', pathlib.Path.home() / '.chess-coach'))
TMP = tempfile.mkdtemp()
os.environ['CHESS_COACH_HOME'] = TMP
for k in ('ANTHROPIC_API_KEY', 'ANTHROPIC_AUTH_TOKEN', 'ANTHROPIC_PROFILE'):
    os.environ.pop(k, None)
from app import config

_find = config.stockfish
config.stockfish = lambda: _find(REAL)
if (REAL / 'puzzles.db').exists():
    config.PUZZLES = REAL / 'puzzles.db'
import chess
from fastapi.testclient import TestClient
from app import chesslib as L, coach, db, diagnose, engine, importer, openings, server, training

coach.available = lambda: False


def rec(fen, move, cp, pv, after, pva, clk=300):
    return dict(fen=fen, move=move, cp=cp, pv=pv, cp_after=after, pv_after=pva, clk=clk)


class Logic(unittest.TestCase):
    def test_win(self):
        self.assertAlmostEqual(L.win(0), 50)
        self.assertAlmostEqual(L.win(300) + L.win(-300), 100)
        self.assertGreater(L.win(9990), 99)

    def test_exchange(self):
        b = chess.Board('4k3/8/2p5/3p4/8/8/3Q4/4K3 w - - 0 1')
        self.assertEqual(L.see(b, chess.Move.from_uci('d2d5')), 1 - 9)
        self.assertEqual(
            L.see(chess.Board('4k3/8/8/3r4/8/8/3Q4/4K3 w - - 0 1'), chess.Move.from_uci('d2d5')), 5
        )

    def test_threat(self):
        v, m, _ = L.threat(chess.Board('4k3/8/8/3r4/8/8/3Q4/4K3 b - - 0 1'), chess.WHITE)
        self.assertEqual((v, m.uci()), (5, 'd2d5'))

    def test_fork(self):
        self.assertEqual(L.motif('r3k3/8/8/1N6/8/8/8/4K3 w - - 0 1', ['b5c7']), 'fork')

    def test_explains_a_stalemate(self):
        self.assertEqual(coach.idea('k7/2Q5/2K5/8/8/8/8/8 b - - 0 1', [], True), 'it is stalemate.')
        self.assertEqual(coach.idea(chess.STARTING_FEN, []), '')

    def test_label_mate(self):
        f = '6k1/5ppp/8/8/8/8/5PPP/R5K1 w - - 0 1'
        self.assertEqual(
            L.label(rec(f, 'g1f1', 9999, ['a1a8'], 500, ['g7g6']), chess.Board(f))[0],
            'missed_mates',
        )

    def test_label_loose(self):
        f = '4k3/8/2p5/8/8/8/3Q4/4K3 w - - 0 1'
        self.assertEqual(
            L.label(rec(f, 'd2d5', 900, ['d2d4'], -100, ['c6d5']), chess.Board(f))[0],
            'loose_pieces',
        )

    def test_legal(self):
        x = L.legal(chess.STARTING_FEN)
        self.assertEqual(len(x['moves']), 20)
        self.assertIsNone(x['over'])

    def test_time_controls(self):
        self.assertEqual(
            [importer.tc_label(x) for x in ('600', '180+2', '30')], ['10+0', '3+2', '0.5+0']
        )
        self.assertEqual(importer.base_inc('180+2'), (180, 2))

    def test_fact_check(self):
        f = '6k1/5ppp/8/8/8/8/5PPP/R5K1 w - - 0 1'
        m = dict(data=dict(fen=f, move='g1f1', pv=['a1a8'], after=['g7g6'], threat=None))
        self.assertEqual(coach.check('Ra8# ends it.', m), [])
        self.assertTrue(coach.check('Qh7 wins.', m))
        self.assertTrue(coach.check('This wins the queen.', m))


def seed(tc='180+2'):
    uid = db.run(
        "insert into users(site,username,tc,target,hours,puzzle_rating,created) values('lichess',?,?,1500,5,1300,?)",
        'tester%d' % time.time_ns(),
        tc,
        time.time(),
    )
    mv = 'e2e4 e7e5 d1h5 b8c6 f1c4 g8f6 d2d3 f6h5 g1f3 h5f6'.split()
    clk = [180 - i * 3 for i in range(len(mv))]
    with engine.Batch() as B:
        P = B.pool.submit(B.game, mv, clk).result()
    for i in range(9):
        db.run(
            'insert into games(id,user_id,url,end_time,color,my_rating,opp_rating,opponent,score,result,opening,moves,clk,plies) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
            f'{uid}:{i}',
            uid,
            'https://lichess.org/x',
            1.7e9 + i,
            'white',
            1200 + i,
            1200,
            'rival',
            0,
            'resign',
            'Kings Pawn Game',
            json.dumps(mv),
            json.dumps(clk),
            json.dumps(P),
        )
    from app import pipeline

    pipeline._summaries(uid, tc)
    d = diagnose.diagnose(uid)
    training.make_cards(uid)
    openings.make_cards(uid)
    db.run('update users set last_sync=? where id=?', time.time(), uid)
    return uid, d


class Flow(unittest.TestCase):
    @classmethod
    def setUpClass(c):
        c.uid, c.d = seed()
        c.web = TestClient(server.app, base_url='http://localhost')

    @classmethod
    def tearDownClass(c):
        engine.shared.close()

    def test_diagnosis(self):
        self.assertEqual(self.d['games'], 9)
        self.assertTrue(any(s['count'] for s in self.d['skills']))
        self.assertEqual(self.d['rating'], 1208)

    def test_mistake_card(self):
        c = db.one("select * from cards where user_id=? and kind='mistake' limit 1", self.uid)
        self.assertIsNotNone(c)
        a = json.loads(c['data'])
        self.assertTrue(
            self.web.post(f'/api/cards/{c["id"]}/move', json=dict(uci=a['accept'][0])).json()['ok']
        )
        self.assertFalse(
            self.web.post(f'/api/cards/{c["id"]}/move', json=dict(uci=a['played'])).json()['ok']
        )
        self.assertNotIn('accept', self.web.get(f'/api/cards/{c["id"]}').json())
        r = training.record(c['id'], False, 5000, False)
        self.assertLess(r['next'], time.time() + 90000)
        for _ in range(5):
            r = training.record(c['id'], True, 5000, False)
        self.assertTrue(r['retired'])

    def test_openings(self):
        x = self.web.get(f'/api/users/{self.uid}/explore?color=white&moves=e2e4,e7e5').json()
        self.assertEqual((x['games'], x['moves'][0]['san']), (9, 'Qh5'))
        self.assertTrue(openings.leaks(self.uid))

    def test_session(self):
        h = self.web.get(f'/api/users/{self.uid}/home').json()
        self.assertTrue(h['session']['blocks'])
        self.assertEqual(
            h['session'], self.web.get(f'/api/users/{self.uid}/home').json()['session']
        )

    def test_rule_plan(self):
        o = dict(
            positions=38, reviews_due=0, openings=3, endgames=6, focus_this_week='loose_pieces'
        )
        n = lambda **k: {
            b['activity']: b['count'] for b in training.rule_plan(0, dict(o, **k), 'endgame')
        }
        self.assertEqual(n(), dict(puzzles=19, endgames=3))
        self.assertEqual(n(reviews_due=60), dict(review=13, puzzles=19, endgames=3))
        self.assertIn('openings', {b['activity'] for b in training.rule_plan(0, o, 'opening')})

    def test_moment(self):
        m = self.web.get(f'/api/users/{self.uid}/moments').json()[0]
        r = self.web.post(
            f'/api/moments/{m["id"]}/think', json=dict(text='I liked it', category='rushed')
        ).json()
        self.assertEqual(r['category'], 'rushed')
        self.assertTrue(r['explanation'])

    def test_bot(self):
        r = self.web.post('/api/bot', json=dict(fen=chess.STARTING_FEN, rating=1100)).json()
        self.assertIn(chess.Move.from_uci(r['move']), chess.Board().legal_moves)

    def test_bad_input(self):
        self.assertEqual(
            self.web.post('/api/bot', json=dict(fen='nonsense', rating=1100)).status_code, 400
        )
        self.assertEqual(self.web.get('/api/users/999/home').status_code, 404)
        self.assertEqual(self.web.get('/api/cards/99999').status_code, 404)
        self.assertEqual(
            self.web.get('/api/users', headers={'host': 'evil.example'}).status_code, 400
        )
        self.assertEqual(
            self.web.post('/api/lookup', json=dict(site='chesscom', username='../x')).status_code,
            400,
        )

    def test_views(self):
        for p in ('progress', 'openings', 'spar', 'moments', 'moments?reviewed=1'):
            self.assertEqual(self.web.get(f'/api/users/{self.uid}/{p}').status_code, 200, p)
        self.assertTrue(self.web.post(f'/api/users/{self.uid}/letter').json()['body'])

    @unittest.skipUnless(config.PUZZLES.exists(), 'puzzle file not installed')
    def test_sibling(self):
        u = db.one('select * from users where id=?', self.uid)
        for key in diagnose.SKILLS:
            for cid in training.siblings(u, key, 3):
                d = json.loads(db.one('select data from cards where id=?', cid)['data'])
                st = 0
                while True:
                    r = self.web.post(
                        f'/api/cards/{cid}/move', json=dict(uci=d['line'][st], step=st)
                    ).json()
                    self.assertTrue(r['ok'])
                    if r['done']:
                        break
                    st = r['step']
                self.assertTrue(training.answer(cid)['text'])

    def test_delete(self):
        uid = db.run(
            "insert into users(site,username,tc,target,hours,puzzle_rating) values('lichess','gone','60',1000,1,900)"
        )
        self.web.delete(f'/api/users/{uid}')
        self.assertIsNone(db.one('select 1 from users where id=?', uid))
        self.assertIsNotNone(db.one('select 1 from users where id=?', self.uid))


if __name__ == '__main__':
    unittest.main()
