# Episode 5: New worlds

Source document for a short podcast episode about the Warhammer Survivors bot,
an educational hobby project. All facts below are from the project's history.

## Seeing what the bot sees

A transparent overlay now sits on the game window and shows what the bot
detects and intends: elites in red with the ring it keeps them in, chests in
green, its XP target in yellow, an arrow for its direction and a short label
such as "get chest", "avoid elite" or "collect XP". The label is derived from
the decision itself: the part of the score that favoured the chosen direction
most. The overlay never covers other applications, and the bot's own image of
the game does not contain it - that was checked pixel by pixel.

## A diary for the project

A milestones document with a chart shows every run's survival time, the
record line, and when features arrived: from 8 minutes at the start to 23.5.

## More characters, more maps, a second universe

- **Characters and maps** can now be chosen in the control window. The bot
  finds the highlighted character by its coloured frame and the selected map
  by its green title, then moves there with the controller.
- **A surprise**: after the record run the game preselected the newly unlocked
  map on its own. Without an explicit choice the bot would have wandered onto
  a map it had never seen.
- **Different maps need different eyes**: on the spaceship map Gallowdark the
  enemies are beige, not purple, and the bot barely sees them.

## Age of Sigmar

The game has a second "universe", fantasy instead of science fiction, with its
own menus in a gold theme, its own characters and maps, and upgrades that
carry over once maxed in both. The bot learned to recognise both themes, to
switch universes, and to read the gold-themed level-up cards. One detail:
on the universe screen the back button quits the whole game, so the bot must
never press it there.

What is still missing is the vision in Age of Sigmar battles: different
ground, goblins with yellow shields instead of purple aliens. Calibrating
that is the next chapter.
