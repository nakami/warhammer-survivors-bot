# Game notes

Observations gathered by playing the game through the bot's own interface
(screen capture + simulated input). The game files are never read or modified.

## Environment

- Steam app id `3669620`; launch with `steam://rungameid/3669620`.
- Unity (IL2CPP) game, process `WarhammerSurvivors.exe`, window title
  `Warhammer Survivors`. Another window can share that title (e.g. an Explorer
  folder), so the bot matches on title **and** process name.
- Currently windowed, client area 1920x1080. All coordinates below are relative
  to the client area at that resolution.
- In-game options for clean vision (set 2026-11-30, baseline change):
  Gameplay > Damage Numbers off; Display > Reduce Flashing VFX, Disable blood
  and Reduce Screen Shake on. Options open with Y on the main menu.
- Turning the monitor off can leave the game rendering 1912x1049 inside its
  1920x1080 client (white band at the bottom and right, UI shifted). Resizing
  the window by 1 px and back makes it render at full size again.

## Input

- The game accepts `SendInput` keyboard and mouse events.
- **Letter keys are layout-translated.** With NEO 2 active, the on-screen hint
  "E" is triggered by the physical key that types `e` (QWERTY `F` position),
  not by the QWERTY `E` position. `inputs.press("e")` resolves characters
  through the active layout, so the bot can use the letters shown in the game.
- Named keys (Esc, Enter, Space, arrows, Ctrl, Shift) are layout independent.
- Movement: arrow keys and WASD (layout-translated) both work.
- Options > Gameplay > Keyboard Type is `QWERTY` (left unchanged). There is no
  key rebinding screen.

## Running in the background (game not focused)

- The game keeps running when it loses focus.
- **Capture** works in the background with `PrintWindow(PW_CLIENTONLY |
  PW_RENDERFULLCONTENT)` (~25 ms per 1920x1080 frame), also when covered by
  other windows. Not while minimized. Plain `PW_CLIENTONLY` returns a blank
  image.
- **Keyboard/mouse cannot reach it in the background.** Tested while the game
  was paused and unfocused: posted `WM_KEYDOWN`/`WM_KEYUP` (Esc), the same
  after posting `WM_ACTIVATE` + `WM_SETFOCUS`, and posted `WM_LBUTTONDOWN/UP`
  on the Resume button. None had any effect (the game most likely reads
  keyboard and mouse via Raw Input while focused only).
- **A virtual XInput controller does not work in the background either**
  (ViGEmBus + `vgamepad`, verified with `XInputGetState`). The game detects
  the controller while unfocused (button hints switch to gamepad icons) but
  ignores its button presses until the window is focused. With focus, the
  virtual controller works.
- When a controller that the game is using disconnects, the game shows a
  "Player disconnected – Please reconnect the controller" dialog.
- Faking focus from outside (sending `WM_ACTIVATEAPP`/`WM_ACTIVATE`/
  `WM_NCACTIVATE`/`WM_SETFOCUS`) is not enough.
- **What works (with the owner's permission to modify the game at runtime):**
  Frida hooks inside the game process making `GetForegroundWindow`,
  `GetActiveWindow` and `GetFocus` return the game window. With those, the
  virtual controller works while the game is unfocused. (The game uses
  Rewired for input, which ignores input when the app is not focused.)

- **Side effect of the focus hook, and its fix:** the game reads keyboard and
  mouse from *all* windows (Raw Input with an input sink, plus polling
  `GetKeyboardState` ~120x/s) and only discards them when it believes it is
  unfocused. With the hook, keys typed into other windows (e.g. Esc in a
  terminal) therefore reached the game. The hook now filters that input while
  the game is not really in front (checked via `GetGUIThreadInfo`): Raw Input
  keyboard/mouse events become no-ops, pressed bits from `GetKeyboardState`/
  `GetKeyState`/`GetAsyncKeyState` are cleared, `GetCursorPos` points outside
  the game. Verified: Esc in another window toggled pause with the filter off
  and had no effect with it on. Clicking the game itself restores normal
  keyboard/mouse play.

## Controller layout (Xbox)

- Move: left stick. Pause: START. Pause menu: B Resume, X Objectives,
  Y Quit, LB/RB tabs, LT/RT map zoom.
- Menus, chests, Game Over, Completed Objectives, Recap: A.
- Level Up: selection starts on card 1; D-pad/stick moves it (highlighted
  card has a bright green border); A takes it immediately. RB = Armoury.
- Enhancements: A Finish (then an "End Recap – Confirm" dialog: A Confirm,
  B Cancel), B Back, **Y Refund All**, LB/RB remove/buy a rank, X toggle
  active. Affordable prices are white, unaffordable red.
- If the controller disconnects, a "Player disconnected" dialog appears
  (A/Enter closes it).
- Pause menu Y (Quit) asks "Are you sure you want to quit this run? Any
  completed objectives will be saved." (A Confirm / B Cancel) and leads to
  the Recap.

## Enhancements shop

- 4-column grid; rows 1-3: Strength/Save/Reload/Wounds,
  Toughness/Sustain/Range/Attacks, Skill/Move/Aura/Chance; row 4 (needs
  scrolling): Veterancy/Tithe/Corruption/Redeployment, more below.
- Each cell: name, price with a coin icon (red = not affordable) or "MAX",
  rank squares. The selected cell has a brighter border.
- D-pad moves the selection; RB (keyboard E) buys a rank, LB (Q) removes one.
- After every purchase **all** prices rise (e.g. buying Strength for 416 made
  Wounds go from 416 to 438), so the screen has to be re-read each time.
- Purchases are confirmed by the coin counter (top right) changing.
- An enhancement toggled off (X) shows a red "Inactive" banner instead of its
  rank squares; the bot never toggles it. X (Xbox layout) switches an
  enhancement between active and inactive; inactive ones cannot be bought.

## Screen flow

1. Photosensitivity warning: "PRESS TO START", any key.
2. Title screen: "Click to Start / Press any button".
3. Universe select (Warhammer 40,000 / Age of Sigmar), `START` at (335, 957).
4. Main menu: `START` at (287, 207), Options at (1490, 45).
5. Character select: `Enter` = Next (last character preselected).
6. Mission select: `Enter` = START (last mission preselected).
7. In run.

## In run

- Player is always at the screen center (~960, 505), camera follows.
- Weapons fire automatically; the player only moves.
- HUD: XP bar + level (top), timer (top center), kills and coins (top right),
  weapon/equipment slots (top left), pause button (top right).
- Enemies drop XP skulls (grey / blue) that must be walked over.
- **Elites** (mini-bosses) have a yellow-green outline and their own health bar
  (about 128 px wide) below the sprite. In 66 recorded deaths they, not
  encirclement, were the usual killer.
- **Chests** on the ground are marked by a green "V" about 80 px above them
  (seen drawn red or green; the meaning of the colour is not known yet).
  Rings with a chest icon and a small triangle point to chests.
- The character's own gun looks like a grey XP skull; pink creep is walkable.
- **Level Up** pauses the game and shows 4 cards at roughly x = 425, 782,
  1138, 1495 (y ~ 600). Click a card to take it. `Ctrl` toggles item view,
  `E` opens the Armoury. Readable from pixels: a green **NEW** banner (item not
  owned yet), a damage-type tag such as "Fire"/"Default" (weapons only), and
  the inventory above the cards (6 weapon slots left, 6 passive slots right).
- `Esc` pauses: tabs Map / Statistics / Armoury / Options (Q/E to switch),
  map zoom with Z/X, buttons Resume / Objectives / Quit.
- The game does **not** pause when its window loses focus.
- Imperial Bastion has walls and buildings that block movement.
- **Wargear chests**: a "Wargear Acquired!" dialog (pauses the game) with
  `OPEN` (Enter), an opening animation, then the reward (coins + an item) with
  `Accept` (Enter).

## After a run

1. "GAME OVER" with `Quit` (Enter).
2. Recap: mission stats, weapons, enhancements; `Next` (Enter).
3. Enhancements shop: permanent upgrades bought with coins (costs 416+ at the
   time of writing; unaffordable prices are red). `Finish` (Enter) leaves
   without buying, `Esc` = Back.
4. Main menu.

## Vision

- Screens are recognised by template matching small UI crops
  (`src/warhammer_survivors_bot/templates/`) at fixed positions.
- On Imperial Bastion, enemies (Tyranids) are dark purple (HSV hue ~133),
  blue XP skulls hue ~100, grey XP skulls are unsaturated. The colour ranges
  in `vision.py` will need adjusting for other maps.

## Data baselines

Results are only comparable within one baseline.

- **Baseline 0** (up to 2026-11-29 19:22): original enhancements.
- **Baseline 1** (from 2026-11-29 19:25): 19 more enhancement ranks bought once
  (Wounds, Toughness, Range, Move, Aura now maxed; Strength is toggled
  inactive), elite avoidance, XP detection fixes, chest seeking. Learning
  statistics were restarted. 7 runs: 5 of them lasted 13.5-16.8 min.
- **Baseline 2** (from 2026-11-29 ~21:20): Strength switched to active and
  maxed by the player; boss detection. Learning statistics restarted again.
  1 run: 16.4 min, level 26.
- **Baseline 3** (from 2026-11-29 ~21:35): the character's own gun is no
  longer seen as an enemy (it distorted steering and risk until now), elites
  and bosses are kept in a ring instead of fled from, revised risk display.
  Learning statistics restarted again.
