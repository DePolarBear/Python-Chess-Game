# Python Chess Game

A fully playable two-player chess game built from scratch in Python with PyGame. It implements the complete rules of chess, a clickable board, move highlighting, a game clock, and a side panel - all rendered with sharp vector piece graphics.

This was written step by step as a learning project. The code is intentionally kept explicit and readable rather than clever, so it doubles as a walkthrough of how a chess engine's rules can be built up piece by piece.

> A Slovak-commented version of the source is also available in this repository.

## Features

### Core gameplay
- **8x8 board** rendered with alternating light/dark squares.
- **Click-to-move**: click a piece to select it, click a destination to move. Pixel coordinates are converted to board squares.
- **Move highlighting**: when a piece is selected, all of its legal destination squares are highlighted in translucent green.
- **Turn enforcement**: players alternate; you can only select and move pieces of the color whose turn it is. The side to move is shown by a green bar (bottom for white, top for black) and in the window title.

### Full movement rules
Every piece follows correct chess movement, validated in `is_move_valid`:
- **Rook** - horizontal and vertical lines.
- **Bishop** - diagonals.
- **Queen** - rook + bishop combined.
- **Knight** - L-shaped jumps (can leap over pieces).
- **King** - one square in any direction.
- **Pawn** - forward one, initial two-square advance, diagonal capture, all direction-aware by color.
- **Path blocking** (`is_path_clear`) - rooks, bishops and queens cannot jump over pieces; the pawn's two-square advance is also blocked if a piece stands in the way.

### Check, checkmate and stalemate
- **Check detection** (`is_check`) - determines whether a king is attacked by asking whether any enemy piece has a valid move onto the king's square.
- **Illegal move prevention** (`leaves_king_in_check`) - a move is rejected if it would leave (or place) your own king in check. This is done by making the move on a temporary basis, testing for check, and undoing it.
- **Checkmate / stalemate** (`has_legal_move`) - after every move the program checks whether the side to move has any legal reply. No legal moves + in check = checkmate; no legal moves + not in check = stalemate.

### Special moves
- **Castling** (`is_castling_possible`) - both kingside and queenside, with all five conditions verified: king hasn't moved, rook hasn't moved (and is still there), squares between are empty, king isn't currently in check, and the king doesn't pass through or land on an attacked square. Move history is tracked with `white_king_moved`, `black_king_moved` and a `rook_moved` dictionary.
- **En passant** - a pawn that has just advanced two squares can be captured "in passing" on the very next move. The target square is remembered in `en_passant_target` and cleared after one move.
- **Pawn promotion** - a pawn reaching the far rank is automatically promoted to a queen.

### Game clock and side panel
- **Clock per player**, counting down only for the side to move: 10 minutes by default (English version), in the Slovak version selectable with the `Čas:` button (1, 3, 5, 10, 15, 30, 60 minutes or no limit). A change made during a game applies after Restart.
- The clock starts on the **first move**, not when the window opens.
- Time is displayed as `M:SS` in a **side panel** to the right of the board (black's clock at the top, white's at the bottom).
- Running out of time ends the game.

### End-of-game screen
- A translucent banner across the board announces the result (checkmate, stalemate or time out).
- A **Restart** button in the panel resets the board, clocks and all state at any time.

### Computer opponent (Slovak version)
- Each side can be played by a **human**, the **hand-tuned PC**, the **learned PC** (latest weights from `vahy.json`), the **best PC** (the weights with the best performance against Stockfish, `vahy_najlepsie.json`, shown once `trening_okno.py` has created it) or **Stockfish**. Click the `Biely:` / `Čierny:` buttons in the panel to switch (you can even let two bots play each other).
- The bot uses **minimax with alpha-beta pruning**, iterative deepening (about 1.5 s per move) and a capture search at the end so it does not stop in the middle of an exchange.
- The bot thinks in a background thread, so the window stays responsive and its thinking time runs on its own clock.
- The last move is highlighted in yellow so you can see what the computer played.

## Reinforcement learning

The "learned" bot uses the same search as the hand-tuned one, but its evaluation weights (a value for every piece plus a bonus for every square, i.e. piece-square tables) were **not written by a human**. They were learned by `trening.py`:

1. Start with all weights at zero - the bot knows nothing except the rules.
2. Play a game against itself. For every move it tries all legal moves, checks whether the opponent could immediately capture something, evaluates the result and picks the best (with 10% random moves for exploration).
3. After the game, every position is nudged towards the **TD(lambda)** target - a mix of what the bot thinks about the next position and the real result of the game (win / draw / loss). The evaluation is turned into a winning probability with a sigmoid.
4. Repeat for tens of thousands of games. Because single updates are noisy, a moving average of the weights over roughly the last 2000 games is saved, and that is what the game plays with.

From this alone the bot discovers that material matters and roughly how much each piece is worth. The learned weights are saved to `vahy.json` (human-readable JSON) and loaded by the game.

Results of the included `vahy.json` (about 23 000 self-play games, roughly 35 minutes on 2 CPU cores):

| Piece | Learned value | Textbook value |
|---|---|---|
| Pawn | 1.00 | 1 |
| Knight | 2.31 | 3 |
| Bishop | 2.74 | 3 |
| Rook | 5.25 | 5 |
| Queen | 11.00 | 9 |

It also learned some positional ideas on its own, for example that a pawn on the 7th rank is worth several pawns and that rooks belong on the upper ranks rather than staying home.

Match results (10 games each, 0.3 s per move, colors alternated, random 4-ply openings):

- learned vs all-zero weights: **10 : 0**
- learned vs hand-tuned: **2 : 8** (0 wins, 4 draws, 6 losses) - decades of human chess knowledge still beat half an hour of self-play

```bash
python trening.py                 # continue training from vahy.json
python trening.py --od-nuly       # start again from zero
python trening.py --partii 50000  # number of games (default 20000), Ctrl+C saves and stops
python zapas.py                   # match: learned bot vs hand-tuned bot
python zapas.py --a naucny --b nula   # learned bot vs a bot with all-zero weights
python pravidla.py                # rule check (perft test)
```

## Opening book and endgame tablebase

Before thinking on its own, the computer (both hand-tuned and learned) first looks the position up in two databases:

1. **Opening book** - `kniha.bin` in the standard Polyglot format, read with [python-chess](https://python-chess.readthedocs.io/). It is generated by `vyrob_knihu.py` from the [Lichess database of named openings](https://github.com/lichess-org/chess-openings) (CC0). A move's weight is the number of named openings that contain it, so main lines such as 1.e4 and 1.d4 are played most often; moves under 5 % of the most common move are skipped. Any other Polyglot `.bin` book can be dropped in as `kniha.bin` instead.
2. **Endgame tablebase** - with 7 or fewer pieces on the board the bot asks the free [Lichess tablebase API](https://github.com/lichess-org/lila-tablebase) (Syzygy tables, no account needed) for the best move, so it plays such endgames perfectly. This needs an internet connection; without one the bot simply keeps using minimax.

The panel shows where the last computer move came from (`kniha otvorení`, `koncovky: výhra / remíza / prehra`, or `minimax, hĺbka N`), and the window title shows the name of the current opening.

```bash
python -m pip install chess      # needed for the opening book
python vyrob_knihu.py            # regenerate kniha.bin and otvorenia.json (downloads the data from GitHub)
```

## Stockfish as an opponent

[Stockfish](https://stockfishchess.org/) can be selected as a player too (`Biely:` / `Čierny:` buttons). Its strength is limited with the UCI options `UCI_LimitStrength` + `UCI_Elo` and adjusted with the small `-` / `+` buttons in 100 Elo steps (Stockfish 16+ allows 1320 to 3190). So you can play against it yourself or let our bot play against it.

Setup: download Stockfish from [stockfishchess.org/download](https://stockfishchess.org/download/) and unzip it anywhere inside the game folder (the program searches subfolders for the executable, and also the PATH). Stockfish is a separate GPL program that we only talk to over UCI via python-chess; it is not part of this repository (`stockfish*/` is in `.gitignore`).

First quick test (6 games each, our bot 1 s per move, Stockfish 0.3 s per move at Elo 1320): hand-tuned bot 3.5 : 2.5, learned bot 1 : 5. Too few games for a precise number, but it puts the hand-tuned bot around Stockfish's lowest level and the learned one a few hundred points below.

## Training against Stockfish with visualization

```bash
python trening_okno.py
```

Opens a window where our learned bot plays Stockfish game after game:

- the current game is shown live on the board
- after every game the bot learns from it (the same TD(lambda) as `trening.py`) and `vahy.json` is saved right away, so `PC naučený` in the game always uses the latest weights (on every start a dated backup is written to `zalohy/`)
- graphs show the learned piece values over time (dashed lines = textbook values) and Stockfish's Elo together with the bot's estimated Elo (performance rating over the last 20 games)
- **automatic difficulty (curriculum)**: when the bot scores at least 50 % in the last 10 games at the current level, Stockfish gets 100 Elo stronger. `Elo -` / `Elo +` change it by hand, `Pauza` (or space) pauses.
- the history is kept in `trening_stockfish.json`, so the graphs continue next time (`--od-zaciatku` starts them over)

**Lesson from the first run:** learning only from games against a stronger opponent slowly broke the evaluation. The bot was often a pawn or two up and still lost (Stockfish gives pawns for activity), so TD learning concluded that pawns are worth little: after 140 games the pawn weight dropped from 0.23 to 0.14, the queen grew to about 29 pawns relative to it, and the bot's performance fell from about 1400 to about 1250. Three safeguards were added:

- **mixing with self-play** - after every game against Stockfish the bot plays a few fast games against itself (`--samohra`, default 10), which keep the piece values sane; plus a smaller learning rate (`--alfa 0.002`)
- **checkpoints** - every 20 games (`--kontrola`) the bot's performance rating is computed; the best weights are saved to `vahy_najlepsie.json`, and if performance drops more than 150 Elo below the best (`--tolerancia`), training goes back to the best weights
- **dated backups** in `zalohy/` that are never overwritten

Quick check (80 games against Stockfish 1320 with very short thinking time, starting from the self-play weights, raw pawn weight):

| Setup | Pawn weight after 80 games | Queen in pawns |
|---|---|---|
| only Stockfish games, `--alfa 0.005` (first version) | 0.24 -> 0.15 | ~28 |
| + 10 self-play games per Stockfish game, `--alfa 0.002` (new defaults) | 0.24 -> 0.24 | ~10 |

With `--alfa 0.005` the drift came back after about 40 games even with self-play mixing, so the smaller learning rate matters too. These are single runs, so take them as a sanity check, not a precise measurement.

Options: `--cas` (seconds per move for our bot, default 0.5), `--cas-sf` (Stockfish, default 0.2), `--elo`, `--krok`, `--okno`, `--alfa`, `--samohra`, `--kontrola`, `--tolerancia`. Learning from games against a stronger opponent is slow, because at first the bot mostly loses; fast self-play training stays in `trening.py`.

## Requirements

- Python 3.x
- [pygame-ce](https://pyga.me/) (the Community Edition - it supports newer Python versions and the `load_sized_svg` function used to render sharp pieces)

- optional: [python-chess](https://python-chess.readthedocs.io/) for the opening book and Stockfish in the Slovak version
- optional: [Stockfish](https://stockfishchess.org/download/) for the Stockfish opponent and `trening_okno.py`

```bash
python -m pip install pygame-ce
python -m pip install chess
```

## Piece images

The game loads piece graphics from a `chess_pieces/` folder (the Slovak version uses `figurky/`). It expects 12 SVG files named by color and piece:

```
pieces/
  wP.svg  wR.svg  wN.svg  wB.svg  wQ.svg  wK.svg
  bP.svg  bR.svg  bN.svg  bB.svg  bQ.svg  bK.svg
```

`w`/`b` = white/black, and the letter is the piece (P, R, N, B, Q, K). The images used are the free **cburnett** chess set (available on Wikimedia Commons / Lichess). Loading them with `load_sized_svg` renders the vectors sharply at any board size.

## How to run

1. Make sure the `chess_pieces/` folder with the 12 SVG files sits next to the game file.
2. Run the Slovak version (with the computer opponent):

```bash
python PythonChessGameSK.py
```

or the original two-player English version:

```bash
python PythonChessGameEN.py
```

## Controls

- **Click** a piece to select it, **click** a destination to move.
- Selecting the wrong-color piece or clicking the panel does nothing.
- Castle by moving the **king two squares** toward a rook.
- **Restart** button resets the game at any time.
- **Čas:** button (Slovak version) cycles through the time controls.

## How the code is organized

Everything lives in a single file for simplicity. The main structure:

- **Setup** - constants (square size, board and panel dimensions, colors), fonts, window, and loading the piece images into a dictionary keyed by piece letter.
- **Drawing functions** - `draw_board`, `draw_pieces`, `draw_selection`, `draw_moves`, `draw_check`, `draw_turn`, `draw_clock`, `draw_end`.
- **Rule functions** - `is_path_clear`, `is_move_valid`, `is_check`, `leaves_king_in_check`, `has_legal_move`, `is_castling_possible`.
- **State** - the board (a list of lists), whose turn it is, selection, clocks, castling/en-passant tracking, and the game-over flag.
- **Main loop** - measures elapsed time, handles mouse clicks (selection, normal moves, castling, en passant), updates the clock, and redraws everything each frame.

The board is represented as a list of 8 lists of 8 characters. Uppercase letters are white pieces, lowercase are black, and `.` is an empty square.

### Files of the Slovak version with the computer opponent

- `PythonChessGameSK.py` - the game window (drawing, clicks, clock, side panel, PC in a thread)
- `pravidla.py` - all chess rules without pygame: game state, legal move generation (including castling, en passant and promotion), making a move, checkmate / stalemate / insufficient material. Verified with a perft test.
- `ai.py` - evaluation (hand-tuned or learned weights) and the minimax search
- `trening.py` - reinforcement learning (TD(lambda) self-play), saves `vahy.json`
- `zapas.py` - plays a match between two bots and prints the score
- `vahy.json` - the learned weights
- `databaza.py` - opening book lookup and the Lichess endgame tablebase
- `vyrob_knihu.py` - builds `kniha.bin` (Polyglot opening book) and `otvorenia.json` (opening names)
- `stockfish_hrac.py` - finds and runs Stockfish over UCI, sets its Elo
- `trening_okno.py` - training against Stockfish with live board, graphs, automatic Elo increase, self-play mixing and checkpoints

## Possible future improvements

- Choice of promotion piece (not just queen)
- Move history / notation display in the panel
- A resizable window
- Flipping the board when the human plays black
- A neural network instead of the linear evaluation

## License

Free to use and modify. The cburnett piece images are licensed separately (see Wikimedia Commons).