"""Hand-made positions where the right answer is obvious to a person."""

import unittest
from tests.test_app import engine
from app.claims import Claim, verify


def ask(fen, kind, played=None, **k):
    return verify(
        Claim(
            **dict(
                dict(
                    quote='',
                    kind=kind,
                    position='after' if played else 'before',
                    line=[],
                    move='',
                    squares=[],
                    piece='',
                    side='',
                ),
                **k,
            )
        ),
        fen,
        played,
    )[0]


BACK = '6k1/5ppp/8/8/8/8/5PPP/R5K1 w - - 0 1'
FORK = 'r3k3/8/8/1N6/8/8/8/4K3 w - - 0 1'
TAKE = '4k3/8/8/3r4/8/8/3Q4/4K3 w - - 0 1'
PIN = '4k3/4n3/8/8/8/8/8/4RK2 b - - 0 1'
SOFT = '3qk3/8/5n2/6B1/8/8/8/4K3 b - - 0 1'
EVEN = '4k3/8/2p5/3n4/8/8/3Q4/4K3 w - - 0 1'


class Claims(unittest.TestCase):
    @classmethod
    def tearDownClass(c):
        engine.shared.close()

    def yes(self, *a, **k):
        self.assertTrue(ask(*a, **k), (a, k))

    def no(self, *a, **k):
        self.assertFalse(ask(*a, **k), (a, k))

    def test_moves(self):
        self.yes(BACK, 'legal_move', move='Ra8#')
        self.no(BACK, 'legal_move', move='Rb8')
        self.yes(TAKE, 'capture', move='Qxd5', piece='rook')
        self.no(TAKE, 'capture', move='Qxd5', piece='queen')
        self.no(TAKE, 'capture', move='Qd4')
        self.yes(BACK, 'checkmate', move='Ra8#')
        self.no(BACK, 'checkmate', move='Ra7')
        self.yes(TAKE, 'gives_check', move='Qe2+')
        self.no(TAKE, 'gives_check', move='Qd4')

    def test_fork(self):
        self.yes(FORK, 'fork', move='Nc7+', squares=['e8', 'a8'])
        self.no(FORK, 'fork', move='Nd6+', squares=['e8', 'a8'])
        self.no(FORK, 'fork', move='Nc7+', squares=['e8'])

    def test_pins(self):
        self.yes(PIN, 'pinned', squares=['e7'])
        self.yes(SOFT, 'pinned', squares=['f6'])
        self.no(SOFT, 'pinned', squares=['d8'])
        self.no(TAKE, 'pinned', squares=['d5'])
        self.no(TAKE, 'pinned', squares=['a1'])

    def test_defenders(self):
        self.yes(TAKE, 'undefended', squares=['d5'])
        self.no(EVEN, 'undefended', squares=['d5'])
        self.yes(TAKE, 'attacks', squares=['d2', 'd5'])
        self.no(TAKE, 'attacks', squares=['d2', 'e8'])

    def test_threats(self):
        self.yes(TAKE.replace(' w ', ' b '), 'threat', side='white', move='Qxd5')
        self.no(EVEN.replace(' w ', ' b '), 'threat', side='white', move='Qxd5')
        self.yes(BACK.replace(' w ', ' b '), 'threat', side='white', move='Ra8#')

    def test_engine_claims(self):
        self.yes(TAKE, 'wins_material', move='Qxd5', piece='rook')
        self.no(EVEN, 'wins_material', move='Qxd5', piece='knight')
        self.yes(FORK, 'wins_material', move='Nc7+', piece='rook')
        self.yes(TAKE, 'better_side', side='white')
        self.no(TAKE, 'better_side', side='black')
        self.no(TAKE, 'better_side', side='equal')
        self.yes(BACK, 'best_move', move='Ra8#')
        self.yes(TAKE, 'mistake', move='Qd4')
        self.yes(BACK, 'forced_mate', move='Ra8#')
        self.no(FORK, 'forced_mate', move='Nd6+')

    def test_after_and_lines(self):
        self.yes(TAKE, 'capture', played='d2d4', move='Rxd4', piece='queen')
        self.yes(TAKE, 'capture', line=['Kf1', 'Kf8'], move='Qxd5')
        self.no(TAKE, 'capture', line=['Kf5'], move='Qxd5')

    def test_unknown_is_not_confirmed(self):
        self.no(TAKE, 'other')
        self.no(TAKE, 'pinned', squares=['z9'])
        self.no(TAKE, 'better_side')


if __name__ == '__main__':
    unittest.main()
