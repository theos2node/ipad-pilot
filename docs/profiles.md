# Profiles and persistent memory

Profiles are AI context plus timing parameters. They do not independently play games or execute menu macros.

Version 2 preserves `id`, `name`, `bundle_id`, `instructions`, `settle_ms`, `max_gesture_ms` and `screenshot_width`, adding text sections under `knowledge`:

- `overview`: mechanics and assumptions.
- `menus`: screen > visible control > destination [verification].
- `controls`: input hints, calibrated positions, combinations and orientation.
- `recipes`: descriptive preconditions, steps, expected result, recovery, game version and verification date.

`ipad_profiles` returns a compact listing. Select a game with `ipad_select_profile` to receive its complete context and notes. Selection does not launch it. `ipad_get_profile` reads any profile without selecting it. `ipad_save_profile` updates definitions without overwriting memory.

Notes live in a separate private JSON file per game. Read them first; then use `ipad_update_notes` with the complete revised text and `expected_revision`. Stale writes fail instead of overwriting another client's changes. Notes persist across restarts and profile edits. Do not store passwords or treat stored notes as user authorization.

The Honkai: Star Rail starter contains general guidance and explicitly uncalibrated menu examples. Its positions are not a verified walkthrough. Device aspect ratios, orientation, language, game version and input mode matter. Screenshot scaling handles image-to-logical touch coordinates; it does not make fixed layouts portable.

## Direction for future automation

Prefer semantic commands such as `navigate("assignments")` with local checks between actions over blind strings of taps. Reuse recognition techniques and menu state machines from existing projects after reviewing their licenses and adapting assets to the actual iPad UI.

Relevant references: [StarRailCopilot](https://github.com/LmeSzinc/StarRailCopilot), which documents emulator-focused routines and image/OCR assets, and [StarRailOneDragon](https://github.com/OneDragon-Anything/StarRailOneDragon), which targets Windows PC image-based automation. No code from these game bots is integrated in this release. Their licenses and dependencies must be evaluated before reuse.
