# Decisions log

The full record of design decisions, newest first; grep by chunk number or session. Older decisions sit in their
chunk's entry in `docs/plan/done.md` (chunk 6's town and final-level choices, chunk 17's classes, ...). A short
digest of standing rules (`docs/decisions.md`) starts once this file passes ~8 KB.

## Session 10 (2026-12-10): chunk 21 part 3, deep balance

- **Measure what kills before tuning** (chunk 21). Raising deep monster health and damage (×1.12 to ×1.25 per
  CR past 3-4) moved nothing: all damage past depth 1 came from casters. Judge sweeps by deaths per depth and
  raise `--max-turns` (40k) so turn caps do not hide where runs end.
- **Loot materials follow depth** (user chose, s10): found and dropped equipment draws power `depth` - 4 to
  `depth` + 2 (10% lucky: +4 more), `loot_materials` in `data/game.json`. Shops keep their value cap; class
  kits are unchanged.
- **Armour defense weighted by slot** (user chose, s10): body armour 0.8 of material power, shield 0.4, helmet
  0.2, cloak/boots/gauntlets/bracers 0.15, girdle/amulet/ring 0.1; enchantment counts in full. Saves are
  unchanged (the weight applies when read).
- **Monster fighting skill** `monster_skill_per_cr` 0.5 into `base_damage` (attack score and damage). 3.0 put
  median deaths at depth 1-6, 1.5 at 1-9, 1.0 at 6-9, 0.5 at 6.5-10.5.
- **Deep scaling** kept at ×(1 + 0.12 per CR past 4) health and damage; uniques' JSON overrides still replace it.
- **The borg casts a bolt or beam at an adjacent foe** when it has the mana (a Mage meleed with its dagger at
  full mana and died on depth 1).

## Session 9 (2026-12-10): chunk 21 part 2, the borg

- **Monster stats from challenge rating alone** (chunk 21). The old formula multiplied CR by a depth term, so
  stats grew with depth squared (CR 10 on level 20: about 1300 HP, strength 540) while the player grows
  linearly (+10 HP, about +1.25 attack and defence per level). A level's pool already tracks depth (CR
  `(L-1)/2` to `L/2 + 0.5`), so now: HP `rand(25,45) × CR + 5`, strength `2 × (rand(3,6) + 4 × CR)`, defence
  stats from `rand(0,3) + 2.5 × CR`. Depth 1 stays close to the old numbers (median HP 26, was 21). JSON stat
  overrides (uniques, the final boss) are unchanged.
- **Food** (chunk 21): Food Ration 150 hunger (1,500 turns), Waybread 250, Berries 50; `food_spawn_chance` 0.75.
  0.8 left bots with 7-8 rations at the end; 0.65 brought starvation back.
- **Skill gain** (chunk 21): `progress_per_rank` 35 (was 12). Shields trains only when an attack misses the
  shield bearer (it trained on every attack), `shield_block` 0.3, `first_aid_heal` 0.2.
- **Starting gold** (chunk 21): 50-80 per class (was 10-40), enough for one potion or a cheap armour piece.
- **XP curve kept at ×1.5**: with the new monsters bots reach clvl 15-17 by depth 15-20.
- **The borg is part of the game** (user, s9: "keep this bot functionality in the game and accessible to players
  like Angband does with its Borg"). `classes/borg.py`; `Ctrl+B`, first press per run warns; any key stops it.
  In the game it reads only identified kinds (`knows_all=False`) and never descends without a stair
  (`forced_descent=False`); the harness sets both. A borg-played run is marked (`borg_used` in the save, morgue
  file and score row), like Angband marks borg characters; it is not removed from the score table.
- **Found traps stay a hard stop for auto-explore** (the player decides); the borg alone crosses them through
  `find_nearest_unexplored(cross_traps=True)` (disarm three times, then step over).
- **Wrap procedure** (user, s9): "wrap it" follows goldbox-remaster and grimoire-mods; the steps are in the local
  AGENTS.md.
