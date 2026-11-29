# Episode 4: The gun that fooled the bot twice

Source document for a short podcast episode about the Warhammer Survivors bot,
an educational hobby project. All facts below are from the project's history.

## Fooled the first time: the gun as a pickup

Looking at which XP pickups the bot chose as targets, half of all targets were
50 to 100 pixels away from the character. That is where the character holds
her gun - grey, skull-sized, exactly like an XP skull. The bot had been
"chasing" its own weapon. Pickups that close are collected anyway, so anything
that near is now ignored. Pickups on the pink alien ground were also missed
and are now found.

The next run reached level 21 at 13.6 minutes; before, around level 10 at
9 minutes was typical.

## Spending the savings

About 33,000 coins had piled up. The bot bought 19 upgrade ranks in the
game's shop once (health, toughness, range, speed and more maxed), then
stopped buying, so that all following runs are comparable: a new "baseline".
On the way it found an upgrade switched to "inactive" - the player switched
it back on later.

The bot also learned to walk to supply chests, which the game marks with a
green "V". Runs reached 16.3 and 16.8 minutes.

## Fooled the second time: the gun as an enemy

Data from tens of thousands of frames showed something odd: being hit was no
more likely with an enemy right next to the character than with nobody near.
In 28 percent of all frames an "enemy" sat about 60 pixels from the character.
It was the gun again: blue-violet, the colour of the alien enemies. All along
the steering had been pushed away from it, and had often treated it as the
enemy to stay close to.

## The ring

The same data showed that elites only hurt on contact: hits came at under
90 pixels from an elite's center, never at 90 to 150. So instead of fleeing,
the bot now keeps elites and bosses in a ring just outside that distance,
close enough for its aura to hurt them. It also estimates how fast they come
and steps sideways when one charges.

## The record

With the gun removed from the enemy list and the ring in place, the next run
lasted 23.5 minutes, reached level 40 and opened 11 chests - the record so
far. It also unlocked a new map.
