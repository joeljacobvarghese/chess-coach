# Chess Coach

A chess trainer built around your own games. It imports them from Chess.com or Lichess, finds your mistakes with Stockfish, and turns them into spaced-repetition practice. A team of four LangGraph agents explains each mistake, and the claims in the explanation are checked against the board before you see it.

I built it because random puzzles weren't helping me. I'd solve fifty, then hang a knight in my next game.

![Going through a game](docs/game.jpg)

## Features

- **Game review.** Step through any of your games with a winning-chance graph, the better move at each mistake, and the option to try your own ideas on the board.
- **Weakness report.** Sorts your mistakes into types, such as loose pieces, missed threats and allowed tactics, and compares each with your opponents' rate.
- **Daily session.** Puzzles from your own games, similar ones from Lichess, openings and endgames, sized to the time you have.
- **Spaced repetition.** Get one wrong and you can try again before seeing the answer. Missed positions come back on an [FSRS](https://github.com/open-spaced-repetition/py-fsrs) schedule until you've learned them.
- **Mistake review.** Write what you were thinking, then see what went wrong and what to practise next.
- **Endgame drills.** Fourteen endings every player needs, from the basic mates to Lucena and Philidor, played against Stockfish. It tells you the moment a win or a draw slips.
- **Openings.** The lines you actually play, how they score, and the early mistakes you repeat.
- **Sparring.** Replay games you were winning and didn't win, against [Maia](https://github.com/CSSLab/maia2), a model trained to play like a human.
- **Progress.** Shows whether you make fewer of these mistakes in real games, not just in puzzles.

![Weakness report](docs/weaknesses.jpg)

![Today's training](docs/today.jpg)

## How the agents work

Language models explain chess well, but they often misread the board. So the model writes, and Stockfish and the rules of chess decide what's true.

```mermaid
graph LR
  A[Analyst] --> C[Coach] --> V[Verifier]
  V -- false claim --> C
  V -- all correct --> P[Planner]
  V -- three failed drafts --> E[Engine explanation] --> P
```

| Agent | Job |
|---|---|
| Analyst | Tests ideas with Stockfish, asks Maia what players at a given rating would choose, and looks up similar past mistakes |
| Coach | Writes the explanation from the engine facts and the analyst's confirmed findings |
| Verifier | Lists every claim in the draft. Code then checks each one against the board or Stockfish |
| Planner | Decides what goes into the next training session |

A few design choices:

- **The verifier doesn't see what the coach was told.** It reads the draft on its own, so it isn't primed to agree.
- **The model never judges a claim.** It pulls out structured claims (fork, pin, forced mate, material won and so on), and ordinary code marks them.
- **Choosing puzzles isn't an agent's job.** The planner sets the topic and the amount. Plain code picks the positions, which is faster and repeatable.
- **It always gives an answer.** If a model call fails or three drafts are rejected, the explanation is built from the engine lines.

## Getting started

You need [Python 3.12](https://www.python.org/downloads/) and about 3 GB of disk space.

```
git clone https://github.com/joeljacobvarghese/chess-coach.git
cd chess-coach
python setup.py
python run.py
```

Then open http://localhost:8765 and enter your username.

Setup downloads Stockfish, the Lichess puzzle database and Maia. Use `python setup.py --no-maia` to skip Maia and spar against a weakened Stockfish instead.

### AI explanations

The app works without an API key and uses engine-based explanations. To turn on the agents, the weekly letter and the chat, copy `.env.example` to `.env` and add a Claude API key. This sends positions, your stats and whatever you type to the Claude API. The default model needs 30-day data retention, and `CHESS_COACH_MODEL` changes it.

To watch the agent graph run without a key, using sample model replies:

```
python run_tests.py --demo
```

## Code layout

| Path | What it does |
|---|---|
| `app/agents.py` | The LangGraph graph and the four agents |
| `app/claims.py` | Checks one claim against the board or Stockfish |
| `app/diagnose.py`, `app/chesslib.py` | Turn engine output into weaknesses |
| `app/training.py` | Spaced repetition, puzzle selection and sessions |
| `app/engine.py` | Stockfish and Maia |
| `app/importer.py`, `app/pipeline.py` | Game import and background analysis |
| `app/games.py`, `app/endgames.py` | Game review and the endgame drills |
| `app/openings.py` | Opening explorer and repeated mistakes |
| `app/coach.py` | Facts for the agents, the weekly letter and the chat |
| `app/server.py` | FastAPI backend |
| `web/js/` | Plain JavaScript frontend, one file per page, no build step |

**Built with:** Python, FastAPI, LangGraph, Claude API, Stockfish, Maia, SQLite and JavaScript.

## Tests

```
python run_tests.py              # all tests
python run_tests.py --benchmark  # check the claim checker against Lichess puzzles
```

## Your data

Games, profiles and training history stay in `~/.chess-coach`, outside this repo. There are no logins, so the server only accepts connections from your own computer.

## Credits

[Stockfish](https://stockfishchess.org), [Maia](https://github.com/CSSLab/maia2), [python-chess](https://github.com/niklasf/python-chess), [FSRS](https://github.com/open-spaced-repetition/py-fsrs) and the [Lichess puzzle database](https://database.lichess.org). Chess pieces by Colin M.L. Burnett.

Licensed under GPL-3.0. Not affiliated with Chess.com or Lichess.
