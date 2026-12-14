# Ember Rites (example scripted pack)

Copy this folder into the `mods` folder of PRogue's per-user folder (`progue --data-dir` prints it),
then enable it on the main menu's Mods screen or check it with `progue --mods`.

It adds the Scroll of Cinders (burns every monster near the reader), the Ember Tithe spell (a fire
bolt that heals the caster by half the damage) and its spellbook, and counts the items you use.
The effects are Python in `scripts/embers.py`; the counts are kept in the save. See
`docs/modding.md` for the gameplay API.
