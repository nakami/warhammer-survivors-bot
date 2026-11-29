# Episode 1: Teaching a bot to see

Source document for a short podcast episode about the Warhammer Survivors bot,
an educational hobby project. All facts below are from the project's history.

## The idea

Warhammer Survivors is a "survivors-like" game: the player only moves; weapons
fire on their own; enemies come in ever larger waves; picking up experience
(XP) gives level-ups with a choice of new weapons or upgrades. A run ends when
the character dies or the time limit (25 minutes) is reached.

The project builds a bot that plays it like a person would: it looks at the
game window and presses buttons. It does not read the game's memory and does
not change any game file. The goal is learning: computer vision, control,
and later, learning from experience.

## Seeing the game

- **Capturing the window**: the bot asks the game window to draw itself into
  an image (a Windows function called PrintWindow). This works even when other
  windows cover the game, so the screen can be used for other things.
- **Which screen is it?** Menus, level-ups, the pause menu or the run itself
  are told apart by comparing small cut-outs of the image (for example the
  heading "Main Menu" or the pause button) with saved samples at fixed places
  (template matching).
- **What is on the battlefield?** Colours. The enemies on the first map,
  Tyranids, are dark purple; experience pickups are blue or grey skulls; walls
  are olive green. Masks of these colour ranges become lists of enemy and
  pickup positions.

## Deciding where to go

Every frame the bot scores eight directions plus standing still: enemies
near a direction push it away (strongly, only close by), the chosen XP pickup
pulls, walls ahead count against it. The best direction wins, about ten times
per second.

## Small things that were surprisingly hard

- **The keyboard layout**: the developer uses a non-QWERTY layout, so letter
  keys have to be translated through the active layout before pressing them.
- **Level-up cards** slide in with an animation; reading them too early gave
  wrong choices. The bot now waits until two readings agree. It reads whether
  a card is NEW (a coloured banner), whether it is a weapon, and how many
  weapon and passive slots are used, then prefers upgrading its weapons.
- **Walls and decoration**: the first steering walked into walls and took
  metal rivets for XP skulls. XP now only counts on open ground.

## Where this left the bot

The first finished runs lasted about 8 minutes. The bot could play by itself,
but only while its window had the keyboard focus. That was the next problem
(episode 2).
