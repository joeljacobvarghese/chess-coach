"""Filter the Lichess puzzle dump into a compact, theme-indexed SQLite file."""

import collections
import csv
import io
import os
import sqlite3
import sys
import zlib

import zstandard

THEMES = """hangingPiece defensiveMove fork pin skewer discoveredAttack mateIn1 mateIn2 mateIn3 backRankMate quietMove long endgame
 rookEndgame pawnEndgame queenEndgame deflection attraction trappedPiece exposedKing advancedPawn intermezzo advantage crushing equality opening middlegame""".split()
CAP = 2500  # puzzles kept per theme per 100-point rating band


def main(src, dst):
    tmp = dst + '.part'
    if os.path.exists(tmp):
        os.remove(tmp)
    db = sqlite3.connect(tmp)
    db.execute('pragma journal_mode=off')
    db.execute('pragma synchronous=off')
    db.execute(
        'create table puzzle(id text primary key, fen text, moves text, rating int, themes text, url text, opening text) without rowid'
    )
    db.execute('create table theme(theme text, rating int, id text)')
    n = collections.Counter()
    keep = 0
    P = []
    T = []
    with open(src, 'rb') as f:
        rd = csv.DictReader(
            io.TextIOWrapper(zstandard.ZstdDecompressor().stream_reader(f), encoding='utf-8')
        )
        for r in rd:
            if (
                int(r['Popularity']) < 85
                or int(r['NbPlays']) < 300
                or int(r['RatingDeviation']) > 95
            ):
                continue
            ra = int(r['Rating'])
            ts = [t for t in r['Themes'].split() if t in THEMES and n[t, ra // 100] < CAP]
            if not ts:
                continue
            for t in ts:
                n[t, ra // 100] += 1
                T.append((t, ra, r['PuzzleId']))
            P.append(
                (
                    r['PuzzleId'],
                    r['FEN'],
                    r['Moves'],
                    ra,
                    r['Themes'],
                    r['GameUrl'],
                    r['OpeningTags'],
                )
            )
            keep += 1
            if len(P) > 20000:
                db.executemany('insert into puzzle values(?,?,?,?,?,?,?)', P)
                db.executemany('insert into theme values(?,?,?)', T)
                P, T = [], []
    db.executemany('insert into puzzle values(?,?,?,?,?,?,?)', P)
    db.executemany('insert into theme values(?,?,?)', T)
    db.execute('create index ti on theme(theme, rating)')
    db.commit()
    db.close()
    os.replace(tmp, dst)
    print(keep, 'puzzles kept')


if __name__ == '__main__':
    main(*sys.argv[1:3])
