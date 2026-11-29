# Episode 2: Playing while you work

Source document for a short podcast episode about the Warhammer Survivors bot,
an educational hobby project. All facts below are from the project's history.

## The problem

The most important wish was to let the bot play while the PC is used for
other things. But the game ignores keyboard and mouse as soon as its window
is not the active one, and it even ignored a controller then. Sending key
messages directly to the window did not help either.

## The solution: a virtual controller and a small trick

- **A virtual Xbox controller**: a driver (ViGEmBus) lets software create a
  gamepad that Windows and the game treat like a real one. The bot "holds"
  this controller.
- **Making the game think it is focused**: the game asks Windows "which window
  is in front?" With the tool Frida the bot answers these questions inside
  the running game's memory: it is always the game. Nothing is changed on
  disk; the trick disappears when the bot stops.

## A side effect: keys leaking into the game

Because the game now believed it was always focused, it also reacted to keys
typed elsewhere: pressing Escape in another window paused the game. The fix
was to filter the game's view of the real keyboard and mouse while it is not
really in front, so only the virtual controller reaches it.

## Making it usable

- A small **control window** with Start and Stop, switches for features (for
  example buying upgrades between runs, off by default), a live log, a mood
  emoji for how dangerous the moment is, live charts and a table of recent
  runs.
- Only **one control window** may run at a time, so two bots never fight over
  one game.
- Test runs started from scripts show up in the control window with an orange
  "TEST RUN" banner and can be stopped from there.

## Why it mattered

From now on the bot could play for hours, also overnight, which made it
possible to collect data and to learn from it (episode 3).
