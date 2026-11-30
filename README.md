# warhammer-survivors-bot

An educational bot for playing *Warhammer Survivors* (local, singleplayer).

The goal of this project is to learn about game automation techniques such as
screen capture, computer vision, and simulated input — not to gain any
advantage over other players.

## Requirements

- Windows 10/11
- Python 3.13+
- The game in windowed mode at 1920x1080 (the screen templates assume it)

## Setup

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
```

## Usage

Start the game, then open the control window:

```powershell
python -m warhammer_survivors_bot          # --start: press Start right away; --buy-once: spend all coins at the next shop visit
```

- **Start** / **Stop** run the bot. **F8** also stops it. When it stops during
  a run, it pauses the game.
- **Set recommended game options** (a feature switch): once per Start, at the
  main menu, the bot opens the game's options and turns damage numbers off
  and reduced flashing, disabled blood and reduced screen shake on. It only
  changes what is not set yet and only presses a checkbox after confirming
  the cursor is on it.
- **Pause** holds the bot without stopping it: in a run it opens the game's
  pause menu, and it hands keyboard and controller back to you. **Resume**
  continues where it left off.
- **Features** toggle parts of the bot while it runs (saved to `settings.json`):
  movement, level-up picks, opening wargear chests, starting the next run
  automatically, buying enhancements (off by default; see below), and
  saving annotated debug frames to `screenshots/overlay/` (off by default).
- **Buying enhancements** (off by default): after a run the bot spends coins in
  the Enhancements shop, highest priority first: Attacks, Strength, Wounds,
  Save, Reload, Toughness, Range, Move, Aura, Chance, Sustain, Skill. It only
  looks at the first three rows, so it never buys Corruption (makes the game
  harder) and never presses Refund All; at most 10 ranks per visit. A purchase
  counts when the coin total changes; items that are toggled "Inactive" or do
  not respond are skipped. `--buy-once` spends everything affordable at the
  next shop visit only, whatever the checkbox says.
- **Steering** keeps close to normal enemies (proximity weapons) without
  touching them, keeps a wide berth around **elites** (recognised by their own
  health bar), collects XP, and walks to **chests** the game marks with a
  green "V".
- **Overlay** (checkbox, on by default): a transparent, click-through layer on
  the game window shows what the bot sees and intends: elites/bosses (red) with
  the ring it keeps them in (dashed), chests (green), the XP target (yellow), the
  enemy it engages (pink), its direction (arrow) and what the move is mainly
  about ("get chest", "avoid elite", "close in on elite", ...). It stays directly
  above the game, so windows covering the game cover it too.
- **Situation** shows the bot's own risk assessment as a mood emoji, a word and
  a bar: relaxed, focused, tense, danger, critical (plus game over and not in a
  run). The risk combines how close the nearest enemy is (damage happens below
  ~80 px), how surrounded the character is, its health and the crowd size.
- The status panel and log show what the bot sees and does.
- A banner shows whether a bot is running: green when started from this window,
  **orange "TEST RUN"** when a bot was started elsewhere (e.g. a test run from a
  script). During a test run, Start is disabled (only one bot may control the
  game) and **Stop test run** asks that run to stop.
- **Background mode** (checkbox, applies on Start) lets you keep using your
  PC while the bot plays. The game ignores keyboard, mouse and controller input
  whenever it is not the active window, so this mode
  - plays with a **virtual Xbox controller** (requires the
    [ViGEmBus](https://github.com/nefarius/ViGEmBus) driver), and
  - attaches to the running game with [Frida](https://frida.re) and hooks
    `GetForegroundWindow`/`GetActiveWindow`/`GetFocus` **in memory**, so the
    game believes it is focused. No game files are changed; the hook is removed
    when the bot stops.

  Install the extra packages with `pip install -e ".[background]"`. The virtual
  controller stays connected while the control window is open; closing it makes
  the game show "Player disconnected" (press Enter to dismiss).
- Without background mode the bot uses keyboard/mouse and **the game must stay
  focused**: when you switch to another window the bot releases all keys and
  waits. The game keeps running unfocused, so stop the bot (which pauses the
  game) before switching away mid-run.
- The bot captures the game window directly, so other windows covering it do
  not disturb what it sees (minimizing does).
- Screens the bot does not recognise are left alone, and a screenshot is saved
  to `screenshots/`.

Exploration helper (one action, then a screenshot in `./screenshots`):

```powershell
python -m warhammer_survivors_bot.explore shot
python -m warhammer_survivors_bot.explore key e        # layout-aware letter
python -m warhammer_survivors_bot.explore key left 1.0 # hold for 1s
python -m warhammer_survivors_bot.explore click 960 540
```

See [docs/game-notes.md](docs/game-notes.md) for observations about the game and
[docs/game-knowledge.md](docs/game-knowledge.md) for mechanics collected from guides.
[docs/milestones.md](docs/milestones.md) tracks the development and the record runs.
[docs/podcast/](docs/podcast/README.md) has short podcast episodes about the project.

## Development

```powershell
pytest
```

## Disclaimer

This is an unofficial fan project for educational purposes only. It is not
affiliated with or endorsed by Games Workshop or the game's developers.
Use only in offline, singleplayer play.
