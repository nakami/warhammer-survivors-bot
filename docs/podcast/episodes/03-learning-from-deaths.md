# Episode 3: Learning from deaths

Source document for a short podcast episode about the Warhammer Survivors bot,
an educational hobby project. All facts below are from the project's history.

## Close, but not too close

The character, Sister Superior Amalia Novena, starts with the "Shield of
Faith": an aura that damages enemies near her. Running away wastes it; being
touched costs health. So the steering keeps the nearest enemy at a preferred
distance, backs off steeply only near contact range, and watches whether it
is getting surrounded (enemies in many of 16 directions around it), in which
case it heads for a gap.

## A first experiment

Four steering variants (normal, cautious, aggressive, no engaging at all) took
turns over eleven runs. Result: engaging enemies matters (the variant without
it reached lower levels); the exact distance did not make a clear difference.

## Learning mode

Instead of hand-tuning, the bot now varies five steering parameters per run
(for example the preferred distance and how strongly it is pulled towards XP)
and learns which values lead to good runs. The method is Thompson sampling, a
simple "multi-armed bandit": good values are tried more often, rarely tried
ones still get a chance. The score of a run is mostly minutes survived, plus
a bit for level and chests.

One overnight session gave 66 runs, mean survival 8.9 minutes, best 15.3.
Some values were clearly worse; the winners were not yet certain.

## The black box

Like a flight recorder, the bot keeps the last twelve seconds of images and
saves them when the character dies. 66 deaths were analysed:

- **The surprise**: the character was usually not surrounded. At the moment of
  death the median was only 4 enemies within reach.
- **The real killers were elites**: larger enemies with a yellow-green outline
  and their own health bar. They walked straight into the character, and the
  bot treated them like ordinary enemies, or even as targets to stay close to.

## The fix

Elites are now recognised by their health bar (dark frame, red fill from the
left), and the bot gives them more room. This turned out to be one of the
steps towards much longer runs, together with a bug that is the topic of
episode 4.
