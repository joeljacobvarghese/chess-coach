"""Watch the agents work without an API key.   python run_tests.py --demo

The game, Stockfish and every check are real. Sample replies stand in for the language model,
and the first draft contains a false statement on purpose, to show it being caught and sent back.
"""

from tests.test_ai import AI, QUEUE, MATE, PIN, PLAN, claim, claims, found, reply, use
from app import agents


def main():
    AI.setUpClass()
    try:
        QUEEN = claim(
            'Nxh5 takes your queen', 'capture', position='after', move='Nxh5', piece='queen'
        )
        QUEUE.extend(
            [
                use(
                    ('try_moves', dict(moves=[])),
                    ('try_moves', dict(moves=['d3'])),
                    ('similar_mistakes', {}),
                ),
                found(MATE, QUEEN, PIN),
                reply(
                    'Qxf7# was mate, and the knight on c6 is pinned so it could not help. Instead Nxh5 takes your queen.'
                ),
                claims(MATE, PIN, QUEEN),
                reply(
                    'Qxf7# was mate on the spot. You played d3 to develop, and then Nxh5 takes your queen.'
                ),
                claims(MATE, QUEEN),
                *PLAN,
            ]
        )
        r = agents.review(AI.mid, 'I wanted to develop before attacking')
        print(
            '\nOffline demo: sample replies stand in for the model. Stockfish and the checks are real.\n\nPosition: 1.e4 e5 2.Qh5 Nc6 3.Bc4 Nf6, and White played 4.d3\n'
        )
        for t in r['trace']:
            print(f'  {t["agent"]:<9} {t["did"]}')
        print('\nWhat the player sees:\n ', r['explanation'], '\n\nNext session:')
        [print(f'  {b["count"]} x {b["title"]}: {b["why"]}') for b in r['plan']]
    finally:
        AI.tearDownClass()


if __name__ == '__main__':
    main()
