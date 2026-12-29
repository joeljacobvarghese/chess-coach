"""Game review, endgame drills and picking up a half-finished session."""

import json
import unittest

import chess
from fastapi.testclient import TestClient

from tests.test_app import db, engine, seed, server, training
from app import endgames


class Games(unittest.TestCase):
    @classmethod
    def setUpClass(c):
        c.uid, _ = seed()
        c.web = TestClient(server.app, base_url='http://localhost')

    @classmethod
    def tearDownClass(c):
        engine.shared.close()

    def get(self, path):
        return self.web.get(f'/api/users/{self.uid}/{path}')

    def test_list(self):
        x = self.get('games').json()
        self.assertEqual((x['total'], len(x['games'])), (9, 9))
        self.assertGreater(x['games'][0]['mistakes'], 0)
        self.assertEqual(self.get('games?result=won').json()['total'], 0)
        self.assertEqual(self.get('games?result=lost&skip=5').json()['games'][0]['score'], 0)
        self.assertEqual(self.get('games?result=nonsense').status_code, 422)

    def test_one_game(self):
        g = self.get(f'games/{self.uid}:0').json()
        self.assertEqual([s['san'] for s in g['steps'][:3]], ['e4', 'e5', 'Qh5'])
        slip = next(s for s in g['steps'] if s['mine'] and s['grade'] == 'mistake')
        self.assertTrue(slip['line'] and slip['moment'])
        self.assertIn(chess.Move.from_uci(slip['best']), chess.Board(slip['fen']).legal_moves)
        self.assertTrue(all(0 <= s['chance'] <= 100 for s in g['steps']))
        self.assertEqual(self.get('games/nope').status_code, 404)

    def test_other_players_game(self):
        other, _ = seed()
        self.assertEqual(self.get(f'games/{other}:0').status_code, 404)

    def test_check_a_skipped_game(self):
        gid = f'{self.uid}:8'
        db.run('update games set plies=null, summary=null where id=?', gid)
        g = self.get(f'games/{gid}').json()
        self.assertFalse(g['analysed'])
        self.assertNotIn('chance', g['steps'][0])
        g = self.web.post(f'/api/users/{self.uid}/games/{gid}/analyse').json()
        self.assertTrue(g['analysed'])
        self.assertIn('chance', g['steps'][0])

    def test_try_a_move(self):
        fen = '4k3/8/8/3r4/8/8/3Q4/4K3 w - - 0 1'
        go = lambda uci: self.web.post('/api/try', json=dict(fen=fen, uci=uci))
        self.assertTrue(go('d2d5').json()['good'])
        self.assertFalse(go('d2d1').json()['good'])
        self.assertEqual(go('a1a2').status_code, 400)


class Endgames(unittest.TestCase):
    @classmethod
    def setUpClass(c):
        c.uid, _ = seed()
        c.web = TestClient(server.app, base_url='http://localhost')

    @classmethod
    def tearDownClass(c):
        engine.shared.close()

    def test_positions(self):
        for key, d in endgames.DRILLS.items():
            b = chess.Board(d['fen'])
            self.assertTrue(b.is_valid(), key)
            self.assertIn(d['group'], endgames.GROUPS)
            cp, _ = endgames.score(b, b.turn)
            self.assertTrue(endgames.holds(d['goal'], cp), f'{key} {cp}')
            if d['goal'] == 'draw':
                self.assertLess(cp, endgames.WINNING, key)

    def test_a_slip(self):
        r = endgames.play('key_squares', ['e4d3'])
        self.assertEqual((r['ok'], r['done'], r['best']), (False, True, 'e2e3'))
        self.assertIn('lets the win go', r['text'])
        r = endgames.play('key_squares', ['e2e3'])
        self.assertTrue(r['ok'] and r['reply'] and not r['done'])

    def test_mate_and_draws(self):
        me = chess.WHITE
        win, draw = endgames.DRILLS['queen_mate'], endgames.DRILLS['hold_pawn']
        mate = chess.Board('4k3/4Q3/4K3/8/8/8/8/8 b - - 0 1')
        stale = chess.Board('k7/2Q5/2K5/8/8/8/8/8 b - - 0 1')
        self.assertTrue(endgames.finished(mate, win, me, False)['ok'])
        self.assertFalse(endgames.finished(stale, win, me, False)['ok'])
        self.assertTrue(endgames.finished(stale, draw, chess.BLACK, False)['ok'])
        late = chess.Board('4k3/8/4P3/4K3/8/8/8/8 b - - 0 13')
        self.assertTrue(endgames.finished(late, draw, chess.BLACK, False)['ok'])

    def test_play_one_through(self):
        moves = []
        for _ in range(endgames.LIMIT):
            moves.append(endgames.hint('king_leads', moves)['move'])
            r = endgames.play('king_leads', moves)
            if r['done']:
                break
            moves.append(r['reply']['uci'])
        self.assertTrue(r['ok'], r.get('text'))

    def test_bad_input(self):
        post = lambda key, moves: self.web.post(f'/api/endgames/{key}/move', json=dict(moves=moves))
        self.assertEqual(post('nope', ['e2e4']).status_code, 404)
        self.assertEqual(post('lucena', []).status_code, 400)
        self.assertEqual(post('lucena', ['a1a8']).status_code, 400)
        self.assertEqual(post('lucena', ['rubbish']).status_code, 400)
        self.assertEqual(self.web.get('/api/endgames/nope').status_code, 404)

    def test_solved(self):
        path = f'/api/users/{self.uid}/endgames'
        state = lambda: next(
            d for d in self.web.get(path).json()['drills'] if d['key'] == 'philidor'
        )
        self.assertFalse(state()['solved'])
        self.web.post(path + '/philidor', json=dict(ok=False, moves=3))
        self.assertEqual((state()['tries'], state()['solved']), (1, False))
        self.web.post(path + '/philidor', json=dict(ok=True, moves=12))
        self.assertTrue(state()['solved'])


class Session(unittest.TestCase):
    @classmethod
    def setUpClass(c):
        c.uid, _ = seed()
        c.web = TestClient(server.app, base_url='http://localhost')

    @classmethod
    def tearDownClass(c):
        engine.shared.close()

    def test_carries_on(self):
        home = lambda: self.web.get(f'/api/users/{self.uid}/home').json()
        first = lambda: next(b for b in home()['session']['blocks'] if b.get('cards'))
        b = first()
        self.assertEqual(b['left'], b['cards'])
        training.record(b['cards'][0], True, 5000, False)
        self.assertEqual(first()['left'], b['cards'][1:])
        for card in b['cards'][1:]:
            training.record(card, True, 5000, False)
        self.assertTrue(first()['done'])
        self.assertEqual(home()['week'][-1]['n'], len(b['cards']))

    def test_solution_steps(self):
        c = db.one("select * from cards where user_id=? and kind='mistake' limit 1", self.uid)
        steps = training.answer(c['id'])['steps']
        self.assertEqual(steps[0]['uci'], json.loads(c['data'])['pv'][0])
        self.assertNotEqual(steps[0]['fen'], c['fen'])

    def test_wrong_move_shows_the_reply(self):
        c = db.one("select * from cards where user_id=? and kind='mistake' limit 1", self.uid)
        r = training.judge(c['id'], 0, json.loads(c['data'])['played'])
        self.assertFalse(r['ok'])
        self.assertTrue(r['refute'])


if __name__ == '__main__':
    unittest.main()
