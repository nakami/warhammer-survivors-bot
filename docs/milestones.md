# Milestones

How the bot developed, and the runs that showed it. Updated as the project
goes on; the chart is generated from the local run history with
`python scripts/milestones_chart.py`.

Most runs: Warhammer 40,000, mission Imperial Bastion, Sister Superior
Amalia Novena (starting weapon Shield of Faith, a damage aura). From
2026-11-30 16:00 on: Age of Sigmar, The Great Parch, Lorai, Child of the Abyss
(Nebulous Sea-Fog, also an aura).

## Survival per run

![Minutes survived per finished run, the record, and numbered milestones](milestones.svg)

Each dot is one finished run (game over). The orange line is the record so
far; numbered markers show where a milestone (table below) first took effect.

## Records

| Run | Date | Survived | Level | Chests | What made it possible |
|---:|---|---:|---:|---:|---|
| 1 | 2026-11-27 | 8.4 min | 14 | 3 | First run with risk-aware steering and run history |
| 2 | 2026-11-27 | 12.4 min | 13 | 4 | Steering experiment "aggressive" (engage closer) |
| 12 | 2026-11-27 | 12.6 min | 20 | 2 | First learning-mode run |
| 20 | 2026-11-28 | 13.8 min | 13 | 2 | Learning mode, overnight session |
| 52 | 2026-11-28 | 15.3 min | 26 | 5 | Learning mode, overnight session |
| 79 | 2026-11-29 | 16.3 min | 28 | 8 | XP fix, elite avoidance, 19 enhancement ranks bought, chest seeking (only 9 hits) |
| 81 | 2026-11-29 | 16.8 min | 27 | 7 | Same, learned parameters leaning to strong XP and escape pull |
| 88 | 2026-11-29 | **23.5 min** | **40** | **11** | Gun no longer an enemy, elites kept in a ring, Strength maxed (milestones 6, 7); it unlocked a new map, Desert Wasteland |
| 165 | 2026-11-30 | **23.9 min** | 31 | | Age of Sigmar, Lorai on The Great Parch, a few hours after switching universe: enhancements bought there, whole rats seen, followers recognised (milestone 11) |

## Milestones

| # | When | Milestone | Effect |
|---:|---|---|---|
| | 2026-11-27 17:40 | Window capture (works when covered), layout-aware input (NEO 2) | The bot can see and play |
| | 2026-11-27 18:02 | Control window with Start/Stop and feature switches | |
| | 2026-11-27 18:09 | Level-up card reading, health-aware dodging | Runs no longer stall on level-ups |
| | 2026-11-27 19:04 | Background mode: virtual controller + in-memory focus hook | Plays while the PC is used for other things |
| | 2026-11-27 19:19 | Keys typed in other windows no longer reach the game | |
| | 2026-11-27 19:35 | Enhancement shop (off by default), equipment list overlay | |
| 1 | 2026-11-27 20:29 | Risk-aware steering (engage at a distance, escape gaps), mood display, live charts, run history | Data from here on (the chart) |
| 2 | 2026-11-27 22:42 | Learning mode (Thompson sampling over steering parameters), black box before each death | 66 runs overnight, mean 8.9 min |
| 3 | 2026-11-29 19:05 | Elites detected by their health bar and avoided; the character's own gun no longer taken for XP (it was about half of all XP targets) | Level 21 at 13.6 min instead of ~10 at 9 min |
| 4 | 2026-11-29 19:25 | 19 enhancement ranks bought once (new baseline); walking to chests marked with a green "V" | Mean 13.9 min over 7 runs; records 16.3 and 16.8 min |
| 5 | 2026-11-29 19:45 | Bosses detected by their long health bar | First baseline-1 death was a boss |
| 6 | 2026-11-29 21:16 | Strength switched to active and maxed (by the player) | New baseline |
| 7 | 2026-11-29 21:40 | The character's own gun no longer seen as an enemy (it pushed the steering away and was often the "engaged" enemy); elites and bosses kept in a ring just outside contact range instead of fled from; revised risk display | New baseline; measuring |
| | 2026-11-29 21:32 | Overlay on the game: detections, targets, direction and plan | Easier to see what the bot does |
| | 2026-11-29 22:00 | Universe and character dropdowns; character selection | Age of Sigmar not playable yet |
| | 2026-11-29 22:40 | Map dropdown and map selection | Needed: the game preselects newly unlocked maps |
| | 2026-11-29 23:00 - 11-30 01:20 | Age of Sigmar: menus, universe switch, colour profiles for Skrappa Spill and The Great Parch, corridor edges, followers | Lorai runs still short (almost no upgrades there) |
| 8 | 2026-11-30 01:30 | Steering for damage (enemies in the aura ring), escape routes, walls count as blocked, data-based risk display; level-ups: starting weapon first, then Bugman's Tankard (evolution) | Overnight: 26 runs, 15.5 min mean, 23.4 min best |
| 9 | 2026-11-30 09:27 | Elites: ring only while they don't approach (lunges), extra berth around bosses; faster vision (about 10.5 decisions per second) | 4 runs, 16.9 min mean; elites still close at 3 of 4 deaths |
| 10 | 2026-11-30 11:57 | New baseline: all 12 first-page enhancements maxed; game options for clean vision (no damage numbers, blood, flashing or screen shake); hits ignore a one-pixel health wobble; creeping into a wall counts as stuck (13:06); the bot repairs a shrunken game picture after the monitor slept (15:40) | 11 runs, median 19.4 min |
| 11 | 2026-11-30 16:00 | Age of Sigmar (Lorai, The Great Parch): enhancements bought there too; virtual PS4 controller (Windows no longer takes its inputs); whole rats, dice, the bell, chests, lava and the XP bar told apart; followers announced by level-up cards and recognised by their looks; pause button; game options switch | 5-8 min at first, 23.9 min after the fixes |

## Phases

| Phase | Runs | Mean survival |
|---|---:|---:|
| Steering experiments (4 variants) | 11 | 8.4 min |
| Learning round 1 (overnight) | 66 | 8.9 min |
| After milestone 3 | 1 | 13.6 min |
| Baseline 1 (milestone 4) | 7 | 13.9 min |
| Baseline 2 (milestone 6) | 1 | 16.4 min |
| Baseline 3 (milestone 7) | 3 | 16.9 min |
| Damage focus, escape routes, wall awareness (milestone 8), overnight | 26 | 15.5 min (median 16.5) |
| Elite lunges, boss berth, faster vision (milestone 9) | 4 | 16.9 min (median 17.3) |
| Maxed enhancements, clean game options (milestone 10) | 11 | 16.3 min (median 19.4) |
| Age of Sigmar, Lorai on The Great Parch (milestone 11) | 19 | 7.6 min (median 5.1; 2.8 first, 23.9 last) |

Few runs per phase after round 1: single runs vary by several minutes, so
only large differences mean something.

## What the deaths taught

- **Not encirclement but elites**: in 66 recorded deaths the median was 4
  enemies within 230 px; most were an elite walking into the character.
- **Elites only hit on contact**: hits came below ~90 px from an elite's body
  center and never at 90-150 px, so a ring just outside contact range is safe
  and keeps short-range weapons effective.
- **Bosses and walls**: later deaths came from a boss the elite detector missed
  and from being cornered in a bunker yard.
- **Elites still kill**: 16 of the 26 overnight deaths had an elite or boss
  within 150 px in the last 3 s; ordinary enemies were rarely close.
  After milestone 9 elites came close less often during play, but 3 of 4
  deaths still had one within 90 px.
- **Health reading flickers**: the health bar reading jumps by one pixel
  (94.7 % / 93.4 %) many times a second, so the recorded hit counts since
  milestone 9 (hundreds per run) are not real hits. It starts mid-run, so it
  is a game effect (likely regeneration against max health), not shaking.
- **Walls, again**: one run ended after 3.5 min with the character pressed
  into a bunker wall and an elite below it; the view crept ~1 px per frame,
  so the bot never noticed it was stuck.
- **A new map needs its own look**: on The Great Parch only rat tails and eyes
  matched the enemy colours, a bell counted as a follower, lava cracks as
  elites and chests as walls. Fixing what was seen there took Lorai from
  about 6 to 24 minutes within a few hours.
- **The monitor going to sleep** made the game draw a smaller picture inside
  its window; twice the bot waited on a level-up screen until someone looked.
- **The bot's own sprite**: twice the character's gun was mistaken for
  something else - first for XP (half of all XP targets), later for an enemy
  right next to the character. Fixing the second gave the jump to 23.5 min.
