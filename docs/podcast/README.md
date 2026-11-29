# Podcast

Short episodes (about 1.5 minutes each) about how the bot came about, one
topic each. The source texts were written with Claude from the project
history; the audio was generated from them with NotebookLM's Audio Overview
(Google Gemini), see [INFO.txt](INFO.txt).

| # | Episode | Source | Audio |
|---:|---|---|---|
| 1 | Teaching a bot to see | [source](episodes/01-teaching-a-bot-to-see.md) | [listen](episodes/01-teaching-a-bot-to-see.m4a) (1:35) |
| 2 | Playing while you work | [source](episodes/02-playing-while-you-work.md) | [listen](episodes/02-playing-while-you-work.m4a) (1:25) |
| 3 | Learning from deaths | [source](episodes/03-learning-from-deaths.md) | [listen](episodes/03-learning-from-deaths.m4a) (1:28) |
| 4 | The gun that fooled the bot twice | [source](episodes/04-the-gun-that-fooled-the-bot.md) | [listen](episodes/04-the-gun-that-fooled-the-bot.m4a) (1:29) |
| 5 | New worlds | [source](episodes/05-new-worlds.md) | [listen](episodes/05-new-worlds.m4a) (1:40) |

## Making an episode

1. Create a notebook in NotebookLM and add **only that episode's source file**
   (one source per episode keeps it focused and short).
2. Open the Audio Overview options ("Customize"), choose the shortest length
   offered, and paste the instructions below, with the episode's focus line.
3. Generate, download, and save the audio as
   `episodes/NN-name.<extension>` (same name as the source). Add it to the
   table above.

**Instructions (all episodes)**

> Keep this episode very short: two to four minutes. Audience: curious
> people who like games and programming but do not know this project. Explain
> technical terms in one sentence each. Stick to the facts in the source; do
> not invent numbers or features. Do not summarise other episodes. End with
> one sentence on what comes next.

**Focus per episode**

1. How the bot sees the game: window capture, recognising screens, colours
   for enemies and pickups, choosing a direction.
2. Why playing in the background was hard and how the virtual controller and
   the focus trick solved it, including the leaking Escape key.
3. The aura weapon and the "close but not too close" idea, the learning mode,
   and what the black box revealed about elites.
4. The two times the character's own gun fooled the bot, and how fixing it
   and the elite ring led to the 23.5-minute record.
5. The overlay, choosing characters and maps, and the step into the second
   universe, Age of Sigmar.

## Adding episodes

New episodes follow the same pattern: a source file with only the facts for
that episode (numbers taken from [the milestones](../milestones.md)), a focus
line here, and the audio once generated.
