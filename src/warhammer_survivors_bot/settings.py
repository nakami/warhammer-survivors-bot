"""User-toggleable bot features, persisted to a small JSON file."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, fields
from pathlib import Path

SETTINGS_FILE = Path("settings.json")

WH40K, AOS = "Warhammer 40,000", "Warhammer Age of Sigmar"
UNIVERSES = [WH40K, AOS]
KEEP_CHARACTER = "(keep the game's selection)"  # characters: see characters.SLOTS
KEEP_MISSION = KEEP_CHARACTER                      # missions: see missions.ROWS


@dataclass
class Settings:
    background_mode: bool = False  # virtual controller + focus hook (game may be unfocused)
    move: bool = True              # dodge enemies and collect XP during a run
    pick_level_ups: bool = True    # choose a level-up card automatically
    open_chests: bool = True       # open "Wargear Acquired!" chests and accept the reward
    auto_restart: bool = True      # navigate menus / game over to start the next run
    buy_enhancements: bool = False  # spend coins on Enhancements between runs
    debug_overlays: bool = False   # save annotated frames to screenshots/overlay/
    record_test_data: bool = False  # telemetry CSV + raw frames for tuning
    learning_mode: bool = False    # vary steering per run and learn from the outcomes
    show_overlay: bool = True      # draw detections and plans over the game window
    stay_on_top: bool = False      # keep the control window above all other windows
    game_options: bool = False     # set the game's options for a clean picture (main menu)
    universe: str = WH40K          # game mode to play (chosen at the universe screen)
    character: str = KEEP_CHARACTER  # character to play, or keep the game's selection
    mission: str = "Imperial Bastion"  # map; the game preselects newly unlocked ones

    @classmethod
    def load(cls, path: Path = SETTINGS_FILE) -> Settings:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cls()
        defaults = cls()
        types = {f.name: type(getattr(defaults, f.name)) for f in fields(cls)}
        return cls(**{k: types[k](v) for k, v in data.items() if k in types})

    def save(self, path: Path = SETTINGS_FILE) -> None:
        path.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")


# Labels shown in the UI, in display order.
LABELS: dict[str, str] = {
    "background_mode": "Background mode: controller + focus hook (applies on Start)",
    "move": "Move (dodge enemies, collect XP)",
    "pick_level_ups": "Pick level-up cards",
    "open_chests": "Open wargear chests",
    "auto_restart": "Start the next run automatically",
    "buy_enhancements": "Buy enhancements with coins",
    "debug_overlays": "Save debug overlays (every 5 s)",
    "record_test_data": "Record test data: telemetry + frames (applies on Start)",
    "learning_mode": "Learning mode: try steering variants, learn from results",
    "show_overlay": "Show what the bot sees and plans on the game (overlay)",
    "stay_on_top": "Keep this window on top of other windows",
    "game_options": "Set recommended game options (no damage numbers, blood, flashing, "
                    "screen shake; at the main menu)",
}
