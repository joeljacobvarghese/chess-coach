"""Exercises the Claude calls against a local stand-in, so no key or network is needed."""

import http.server
import json
import threading
import unittest
from tests.test_app import seed, db, engine
import anthropic
from app import agents, coach, training

SEEN, QUEUE = [], []


class Fake(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        SEEN.append(
            (
                self.headers.get('anthropic-beta', ''),
                json.loads(self.rfile.read(int(self.headers['Content-Length']))),
            )
        )
        content, stop = QUEUE.pop(0)
        body = json.dumps(
            dict(
                id='msg_1',
                type='message',
                role='assistant',
                model='claude-opus-5-6',
                content=content,
                stop_reason=stop,
                stop_sequence=None,
                usage=dict(input_tokens=1, output_tokens=1),
            )
        ).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def say(t):
    return [dict(type='text', text=t if isinstance(t, str) else json.dumps(t))], 'end_turn'


def reply(x):
    return say(
        dict(
            category='rushed',
            explanation=x,
            takeaway='Look at checks first.',
            question='Which square is weak?',
        )
    )


def claim(quote, kind, **k):
    return dict(
        dict(
            quote=quote,
            kind=kind,
            position='before',
            line=[],
            move='',
            squares=[],
            piece='',
            side='',
        ),
        **k,
    )


def claims(*c):
    return say(dict(claims=list(c)))


def found(*c):
    return say(dict(cause='rushed', claims=list(c)))


def use(*t):
    return [
        dict(type='tool_use', id=f'toolu_{i}', name=n, input=x) for i, (n, x) in enumerate(t)
    ], 'tool_use'


MATE = claim('Qxf7# was mate', 'checkmate', move='Qxf7#')
PIN = claim('the knight on c6 is pinned', 'pinned', squares=['c6'])
PLAN = [
    use(
        ('training_options', {}),
        (
            'add_block',
            dict(
                activity='puzzles',
                topic='missed_mates',
                count=5,
                reason='You missed a mate, so practise spotting them.',
            ),
        ),
        ('add_block', dict(activity='openings', count=2, reason='You lose games early.')),
    ),
    say('Done.'),
]


class AI(unittest.TestCase):
    @classmethod
    def setUpClass(c):
        c.uid, _ = seed()
        c.srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Fake)
        threading.Thread(target=c.srv.serve_forever, daemon=True).start()
        c.old = coach.available
        coach.available = lambda: True
        coach._client = anthropic.Anthropic(
            api_key='test', base_url=f'http://127.0.0.1:{c.srv.server_port}', max_retries=0
        )
        c.mid = db.one('select id from moments where user_id=? order by loss desc limit 1', c.uid)[
            'id'
        ]

    @classmethod
    def tearDownClass(c):
        c.srv.shutdown()
        c.srv.server_close()
        coach.available = c.old
        coach._client = None
        engine.shared.close()

    def setUp(self):
        SEEN.clear()
        QUEUE.clear()

    def review(self, *q, thought=''):
        QUEUE.extend(q)
        r = agents.review(self.mid, thought)
        self.assertFalse(QUEUE, 'unused replies')
        return r

    def who(self, r):
        return [t['agent'] for t in r['trace']]

    def test_full_review(self):
        r = self.review(
            use(
                ('try_moves', dict(moves=[])),
                ('try_moves', dict(moves=['Ke5'])),
                ('similar_mistakes', {}),
            ),
            found(MATE, PIN),
            reply('Qxf7# was mate.'),
            claims(MATE),
            *PLAN,
            thought='I wanted to develop',
        )
        self.assertTrue(r['ai'])
        self.assertEqual(self.who(r), ['Analyst', 'Coach', 'Verifier', 'Planner'])
        self.assertEqual(r['category'], 'rushed')
        tools = json.dumps(SEEN[1][1])
        self.assertIn('Qxf7#', tools)
        self.assertIn('Ke5 is not possible', tools)
        brief = json.dumps(SEEN[2][1])
        self.assertIn('I wanted to develop', brief)
        self.assertIn('was mate', brief)
        self.assertNotIn('pinned', brief)  # the false finding never reaches the coach
        self.assertNotIn(
            'I wanted to develop', json.dumps(SEEN[3][1])
        )  # the verifier only sees the text and the board
        self.assertTrue(all(b['fallbacks'] == 'default' for _, b in SEEN))
        self.assertEqual(
            [(b['title'], b['count']) for b in r['plan']][0], ('Missing checkmates', 5)
        )
        s = training.session(self.uid, fresh=True)
        self.assertTrue(s['planned'])
        self.assertEqual(s['blocks'][0]['title'], 'Missing checkmates')

    def test_false_claim_is_sent_back(self):
        r = self.review(
            found(MATE),
            reply('Qxf7# was mate and the knight on c6 is pinned.'),
            claims(MATE, PIN),
            reply('Qxf7# was mate.'),
            claims(MATE),
            *PLAN,
        )
        self.assertTrue(r['ai'])
        self.assertEqual(
            self.who(r), ['Analyst', 'Coach', 'Verifier', 'Coach', 'Verifier', 'Planner']
        )
        self.assertNotIn('pinned', r['explanation'])
        self.assertIn('the knight on c6 is not pinned', json.dumps(SEEN[3][1]))

    def test_impossible_move_is_caught_even_if_not_listed(self):
        r = self.review(
            found(),
            reply('Rh8 wins the queen.'),
            claims(),
            reply('Qxf7# was mate.'),
            claims(MATE),
            *PLAN,
        )
        self.assertEqual(self.who(r).count('Coach'), 2)

    def test_gives_up_after_three_drafts(self):
        r = self.review(
            found(),
            *[
                x
                for _ in range(agents.DRAFTS)
                for x in (reply('The knight on c6 is pinned.'), claims(PIN))
            ],
            *PLAN,
        )
        self.assertFalse(r['ai'])
        self.assertIn('checkmate', r['explanation'])
        self.assertIn('fact check', r['note'])
        self.assertEqual(self.who(r)[-2:], ['Engine', 'Planner'])

    def test_model_failure_still_gives_an_answer(self):
        for q in (
            [([], 'refusal')],
            [found(), ([], 'refusal')],
            [found(), reply('Qxf7# was mate.'), ([], 'refusal')],
        ):
            r = self.review(*q)
            self.assertFalse(r['ai'])
            self.assertTrue(r['note'])
            self.assertTrue(r['plan'])

    def test_planner_failure_keeps_the_review(self):
        r = self.review(found(), reply('Qxf7# was mate.'), claims(MATE), ([], 'refusal'))
        self.assertTrue(r['ai'])
        self.assertTrue(r['plan'])
        self.assertIn('by rule', r['trace'][-1]['did'])

    def test_planner_limits(self):
        bad = use(
            ('add_block', dict(activity='puzzles', topic='nonsense', count=5, reason='x')),
            (
                'add_block',
                dict(
                    activity='puzzles',
                    topic='missed_mates',
                    count=5,
                    reason='You miss 90% of them.',
                ),
            ),
            (
                'add_block',
                dict(activity='puzzles', topic='missed_mates', count=999, reason='Practise mates.'),
            ),
        )
        r = self.review(found(), reply('Qxf7# was mate.'), claims(MATE), bad, say('Done.'))
        self.assertEqual(len(r['plan']), 1)
        self.assertEqual(r['plan'][0]['count'], training.options(self.uid)['positions'])

    def test_letter(self):
        QUEUE.append(say('A steady week.'))
        r = coach.letter(self.uid)
        self.assertEqual((r['body'], r['ai']), ('A steady week.', True))

    def test_chat_uses_tools(self):
        QUEUE.extend(
            [
                (
                    [
                        dict(type='tool_use', id='toolu_1', name='get_stats', input={}),
                        dict(
                            type='tool_use',
                            id='toolu_2',
                            name='find_my_mistakes',
                            input=dict(limit=2),
                        ),
                        dict(
                            type='tool_use',
                            id='toolu_3',
                            name='analyse_position',
                            input=dict(fen='bad'),
                        ),
                    ],
                    'tool_use',
                ),
                say('You rush in open positions.'),
            ]
        )
        r = coach.chat(self.uid, [dict(role='user', text='Why do I lose?')])
        self.assertEqual(r.get('text'), 'You rush in open positions.', r)
        sent = json.dumps(SEEN[1][1])
        self.assertIn('rival', sent)
        self.assertIn('not a valid position', sent)

    def test_errors_are_plain(self):
        QUEUE.append(([], 'refusal'))
        r = coach.chat(self.uid, [dict(role='user', text='Hi')])
        self.assertIn('error', r)


if __name__ == '__main__':
    unittest.main()
