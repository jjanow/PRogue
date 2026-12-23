# Perk and mastery balance (chunks 59 and 61)

Bound: no single perk and no whole mastery moves the deaths of a depth slice by more than 10 percentage points, at every depth where at
least 5% of the characters without it die. Past 5% it can show; below, no perk could save that many. Measured on 2026-12-22 (session 53).

## Verdicts so far

| Set | Verdict |
|---|---|
| Archery | all 8 inside at every depth |
| Daggers | 7 inside at 9 and 19. Quicksilver did nothing at +7 speed, now +15: measure again |
| Axes | inside at 19 but close: Hamstring -9.9, Momentum -8.4 (error 1.8-1.9). Repeat on fresh seeds; Hamstring should come down |
| Swords | inside; Riposte, Parry and Perfect Edge were changed since: measure again |
| Shields | Spell Guard was over (-13.4) and is weaker now; Steady Guard, Bulwark and Unbroken changed too: measure all four again |
| Warden, Duelist, Shadow Archer | inside at 10 and 19 |
| Spellblade | -4.8 +- 3.8 at 19: repeat |
| Battle Priest | -9.7 +- 1.2 at 19 before its healing was cut (now 20% for 3%, Consecrate 5%): measure again |
| everything else | not measured |

Not probed because they do nothing in a fight (they have direct tests): at_a_glance back_room good_provider good_salesman haggler house_call
long_nose loose_grip on_the_slate quiet_camp read_the_ground salvage spoils_of_war steady_fingers trap_wise treasure_sense well_connected.

## Still to run, the riskiest first

Each line is one run: skill, then its perks. `a+b` is measured as a set: if the set is inside by two errors and 'low' isn't worse, its perks pass; if
not, measure them singly. Command (seed 5001; confirm anything over or near the bound on seed 9001 before changing it):

    SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy nice -n 19 python tools/simulate.py perks --skills "Item Lore" --perks awaken_arms,... \
      --looks 30,60,160,250,400 --jobs 8 --seed 5001 > FILE
    python tools/simulate.py masteries --masteries battle_priest --depths 10,19 --jobs 8 --seed 9001

- Heavy Armour | all (was running; living_fortress, dig_in and lined_plates singly)
- Evocation | all 8 singly (was running)
- Item Lore | awaken_arms,nothing_wasted+made_to_measure,volatile_mix+quick_draught
- Tracking | quarry,grave_lore+lie_in_wait+cover_your_tracks+big_game,hunter
- Dodging | fool_me_once,ready_answer+friendly_fire+wrong_foot+fools_dance,turnabout+tumble+uncanny_dodge
- Perception | foresight,sharp_ears+size_up+telling_blow,anticipation+see_the_opening,keen_eyes
- Survival | hardened,weathered+good_nights_sleep+tough_as_roots+hot_meal+stubborn
- Light Armour | blur,moving_target+unburdened+never_cornered,spring_back+cut_and_run+vault+wind_dance
- Shields | steady_guard,spell_guard,bulwark,unbroken
- Meditation | quiet_reserve,stillness+flow+clear_focus+transcendence,drink_the_storm+deep_breath+boundless_mind
- Unarmed | death_touch,combination+redirect+pressure_points+hundred_hands,hip_throw+flying_kick+joint_lock
- Backstab | exploit_weakness,blind_side,quiet_work+heartseeker+feint+death_mark,dread+from_nowhere
- Dual Wielding | crossed_blades,sinister_edge+follow_through+find_the_gap+endless_rhythm,cross_cut+break_out+eye_of_the_storm
- Conjuration | hard_shell,lasting_magic+choking_fumes+answering_shell+bursting_shell,slipstream+banish+miasma
- Blunt Weapons | broken_bones,ringing_blows+knockdown+titans_blow,dent_armour+concussive_blow+earthshaker+aftershock
- Polearms | phalanx,brace+hold_at_bay+trip,long_thrust+hook+wide_sweep+impale
- Axes | unstoppable,cleave+momentum+blood_rush,overhead_chop+hamstring+headlong+rampage (depths 5,14)
- Daggers | quicksilver,quick_hands+footwork+opportunist,open_vein+twist_the_knife+throat_jab+knife_dance
- Swords | riposte,parry+perfect_edge
- Thrown Weapons | snap_throw+volley+skirmisher+steel_rain,sure_catch+pin_down+heavy_throw+ricochet
- Stealth | feather_step+ambush+vanish+phantom,shade+flash_powder+shadowstep+last_shadow
- First Aid | steady_recovery+stimulant+healers_touch+second_wind,quick_binding+field_surgery+clean_wounds+last_stand
- Restoration | afterglow+sanctuary+radiance+wellspring,cleansing+desperate_prayer+calm_heart+reprieve
- Lockpicking | soft_step+weak_points+snares,borrowed_trap+hidden_stash+master_key
- Bartering | buy_off
- masteries | battle_priest, and spellblade at depth 19

Then: `python tools/simulate.py check --jobs 6 --update-baseline`, once every perk is inside the bound (now +2/-7, z -1.7 against the old one).

## Notes

- Speed: 3-5 runs a minute a process on a busy machine, about 40,000 runs left: 5-15 hours with 16 processes. PyPy 3.11 gives the same runs in
  about 60% of the time once warm (pygame has to be stubbed for it). Probe a copy of the tree (`git archive`), not a worktree being edited.
- Conjuration is slow because Mages end up in stalemates with regenerating vampires. Don't end those early: 4 of 32 such runs still died later.
- Past depth 9 nearly all damage taken is from spells, so flat defense and accuracy do little there.
- Many cells are measured, so a few land past two errors by chance.

## Tables

### Archery (5b1179c, seeds 5001+)

```
Archery (Ranger)
perk          depth  runs  deaths  change  error  used   low  error     
------------  -----  ----  ------  ------  -----  ----  ----  -----  ---
long_shot         1    30      1%    -1.1    3.5  100%  +0.5    1.9  few
long_shot         5    60      2%    +1.1    2.7  100%  +3.3    2.1  few
long_shot         9    60      6%    +0.6    3.3   98%  +1.3    2.2  few
long_shot        14   160     12%    +2.5    2.6   99%  +0.7    1.5     
long_shot        19   160     41%    +1.9    3.7   99%  +0.9    1.8     
aimed_shot        1    30      1%    -1.1    3.5  100%  +5.1    2.8  few
aimed_shot        5    30      2%    -2.2    3.7  100%  +4.8    4.7  few
aimed_shot        9    60      6%    +0.6    3.3  100%  +3.5    2.7  few
aimed_shot       14   160     12%    -0.6    2.6  100%  +4.1    1.6     
aimed_shot       19   160     41%    -3.1    3.9  100%  +2.9    1.9    ?
pinning_shot      5    30      2%    +1.1    4.0  100%  +4.6    3.2  few
pinning_shot      9    60      6%    +2.2    3.3  100%  +3.0    2.3  few
pinning_shot     14   160     12%    +0.6    2.7  100%  +1.0    1.6     
pinning_shot     19   160     41%    -1.3    3.8  100%  +0.8    2.0     
double_nock       5    30      2%    +1.1    4.0  100%  +2.9    3.7  few
double_nock       9    60      6%    +2.2    3.6  100%  +5.8    2.6  few
double_nock      14   400     11%    -2.2    1.4  100%  +4.0    1.0     
double_nock      19   400     41%    -2.3    2.4  100%  +0.5    1.2     
broadheads        5    30      2%    -2.2    3.7  100%  +2.8    3.7  few
broadheads        9    60      6%    +2.2    3.6   98%  +4.8    2.4  few
broadheads       14   160     12%    +2.5    2.8   98%  +0.1    1.6     
broadheads       19   160     41%    +0.0    3.8   98%  +3.3    1.9     
point_blank       5    60      2%    +1.1    2.7  100%  +5.7    2.5  few
point_blank       9    60      6%    +3.9    3.7   98%  +2.3    2.2    ?
point_blank      14   160     12%    +2.5    2.7   99%  +0.4    1.6     
point_blank      19   160     41%    -0.6    3.9   99%  +4.4    2.3     
deadeye           9   160      8%    +1.0    2.4   99%  +0.4    1.5  few
deadeye          14   160     12%    +1.9    2.6   99%  -0.3    1.5     
deadeye          19   160     41%    -1.3    3.7   99%  +2.8    1.8     
arrow_storm       9    60      6%    -1.1    2.9  100%  +4.0    2.4  few
arrow_storm      14   160     12%    +0.0    2.5  100%  +1.2    1.6     
arrow_storm      19   160     41%    -3.1    3.7  100%  +5.6    1.9    ?
```

### Swords (b7258c5, seeds 1+; Riposte, Parry, Perfect Edge changed since)

```
Swords (Warrior)
perk            depth  runs  deaths  change  error  used   low  error     
--------------  -----  ----  ------  ------  -----  ----  ----  -----  ---
riposte             1    30      0%    +0.0    3.4   87%  +4.4    2.3  few
riposte             5    30      0%    +0.0    3.4  100%  +4.1    2.5  few
riposte             9    30      0%    +0.0    3.4  100%  +5.3    3.6  few
riposte            14    60      2%    +5.0    3.4   97%  +3.7    2.1    ?
riposte            19   400     22%    -6.8    1.9   99%  +2.9    1.3    ?
lunge               1    30      0%    +0.0    3.4   87%  +4.9    2.6  few
lunge               5    30      0%    +0.0    3.4  100%  +5.9    2.3  few
lunge               9    30      0%    +0.0    3.4  100%  -1.6    3.4  few
lunge              14    60      2%    +1.7    3.0   97%  +2.7    2.7  few
lunge              19   400     22%    -2.3    2.1   99%  +0.4    1.3     
deep_cut            5    30      0%    +0.0    3.4  100%  +4.6    2.7  few
deep_cut            9    30      0%    +0.0    3.4  100%  -5.5    3.9  few
deep_cut           14    60      2%    +1.7    3.0   97%  +6.0    2.5  few
deep_cut           19   160     22%    -3.5    3.2   99%  +0.3    1.9     
parry               5    30      0%    +0.0    3.4  100%  -0.2    0.8  few
parry               9    30      0%    +0.0    3.4  100%  +2.2    2.0  few
parry              14    30      2%    +1.1    4.0   93%  +0.2    0.1  few
parry              19   160     22%    -1.0    2.7   99%  +0.1    0.2     
finishing_blow      5    30      0%    +0.0    3.4  100%  +1.1    2.7  few
finishing_blow      9    30      0%    +0.0    3.4  100%  +5.3    3.8  few
finishing_blow     14    60      2%    +1.7    2.7   97%  +2.3    2.3  few
finishing_blow     19   160     22%    -2.9    3.3   99%  +0.6    2.2     
flurry              5    30      0%    +0.0    3.4  100%  +3.9    2.9  few
flurry              9    30      0%    +0.0    3.4  100%  +8.6    3.6  few
flurry             14    30      2%    -2.2    3.7   93%  +2.3    3.1  few
flurry             19   160     22%    -1.0    3.4   99%  -1.0    1.9     
perfect_edge        9    30      0%    +0.0    3.4  100%  -0.4    1.4  few
perfect_edge       14    30      2%    +1.1    4.0   93%  +0.6    1.5  few
perfect_edge       19   160     22%    +3.3    3.1   99%  -0.1    1.3     
whirling_blade      9    30      0%    +0.0    3.4  100%  +3.4    4.5  few
whirling_blade     14    60      2%    +1.7    3.0   97%  +0.4    2.4  few
whirling_blade     19   160     22%    +2.1    3.4   99%  -2.4    1.9
```

### Shields (2be98a2, seeds 1+; before four were weakened)

```
Shields (Warrior, Cleric)
perk              depth  runs  deaths  change  error  used    low  error      
----------------  -----  ----  ------  ------  -----  ----  -----  -----  ----
steady_guard          1    30      0%    +0.0    3.4  100%   +3.0    1.2   few
steady_guard          5    30      0%    +0.0    3.4  100%   +1.0    1.7   few
steady_guard          9    30      2%    -2.2    3.7  100%   +4.2    1.6   few
steady_guard         14    30      2%    -2.2    3.7  100%   +6.3    1.8   few
steady_guard         19   160     18%    +0.6    2.8  100%   +1.3    0.7      
shield_wall           1    30      0%    +0.0    3.4  100%   +8.3    3.5   few
shield_wall           5    30      0%    +0.0    3.4  100%   +0.2    3.0   few
shield_wall           9    30      2%    -2.2    3.7  100%   +7.4    4.6   few
shield_wall          14    30      2%    -2.2    3.7  100%   +5.8    3.3   few
shield_wall          19   400     18%    -5.7    1.8  100%   +5.6    1.2      
missile_ward          5    30      0%    +0.0    3.4   97%   +1.8    0.6   few
missile_ward          9    30      2%    -2.2    3.7  100%   +1.7    1.4   few
missile_ward         14    30      2%    -2.2    3.7  100%   +5.3    2.4   few
missile_ward         19   400     18%    -4.2    1.7  100%   +2.9    0.6      
shield_bash           5    30      0%    +0.0    3.4  100%   -7.6    3.2   few
shield_bash           9    60      3%    +2.2    3.2  100%   -1.7    2.6   few
shield_bash          14    30      2%    -2.2    3.7  100%   +4.5    3.8   few
shield_bash          19   160     18%    -3.1    3.1  100%   +3.0    2.2      
spell_guard           5    30      0%    +0.0    3.4   83%   +2.4    1.0   few
spell_guard           9    30      2%    -2.2    3.7   83%   +4.5    1.5   few
spell_guard          14    30      2%    -2.2    3.7  100%   +9.9    2.1   few
spell_guard          19   400     18%   -13.4    1.3   97%  +10.8    0.7  OVER
staggering_block      5    30      0%    +0.0    3.4  100%   -4.8    2.6   few
staggering_block      9    30      2%    -2.2    3.7  100%   +3.4    3.4   few
staggering_block     14    60      1%    +3.9    3.3  100%   +1.6    2.7     ?
staggering_block     19   160     18%    -3.8    2.9  100%   +2.9    1.8      
bulwark               9    30      2%    -2.2    3.7   93%   +3.1    1.3   few
bulwark              14    30      2%    -2.2    3.7  100%   +4.5    2.1   few
bulwark              19   400     18%    -7.2    1.6   99%   +2.9    0.6     ?
unbroken              9    30      2%    -2.2    3.7   27%   +1.8    1.0   few
unbroken             14    60      1%    +2.2    2.9   67%   +2.2    0.8   few
unbroken             19   400     18%    -7.7    1.6   74%   +3.7    0.6     ?
```

### Daggers (d3c65e2, seeds 1+)

```
Daggers (Rogue)
perk             depth  runs  deaths  change  error  used   low  error            
---------------  -----  ----  ------  ------  -----  ----  ----  -----  ----------
quick_hands          9    60      6%    -2.2    3.0  100%  +2.5    3.1         few
quick_hands         19   400     12%    -3.3    1.6  100%  +3.3    1.2            
open_vein            9   160      7%    -2.3    2.0   99%  -1.3    1.6         few
open_vein           19   160     13%    +2.3    3.1  100%  -0.2    2.0            
footwork             9    60      6%    -2.2    3.3   98%  -1.3    2.5         few
footwork            19   160     13%    -1.5    2.6  100%  -2.2    2.0            
twist_the_knife      9    60      6%    -0.6    3.1  100%  -2.5    2.4         few
twist_the_knife     19   160     13%    -1.5    2.8  100%  +1.3    2.1            
opportunist          9    60      6%    -2.2    3.0   98%  -0.7    2.8         few
opportunist         19   160     13%    -4.0    2.6  100%  +2.8    1.9            
throat_jab           9   160      7%    +2.7    2.6   99%  -5.0    1.8         few
throat_jab          19   400     12%    -5.1    1.6   99%  +6.3    1.3            
quicksilver          9   160      7%    +4.0    2.5    0%  -1.8    1.6  NEVER USED
quicksilver         19   160     13%    -0.2    2.9    0%  -2.4    2.1  NEVER USED
thousand_cuts        9    60      6%    -0.6    3.4   98%  +0.5    2.7         few
thousand_cuts       19   160     13%    -0.8    2.9  100%  -1.1    2.0
```

### Daggers again (4416e81, seeds 1+)

```
Daggers (Rogue)
perk             depth  runs  deaths  change  error  used   low  error     
---------------  -----  ----  ------  ------  -----  ----  ----  -----  ---
twist_the_knife      9    60      6%    +2.8    3.8  100%  +0.3    2.4    ?
twist_the_knife     19   160     13%    +1.7    3.0  100%  +2.0    2.0     
knife_dance          9    60      6%    -3.9    2.6   98%  +0.9    2.9  few
knife_dance         19   160     13%    -2.7    2.8  100%  +3.1    2.2
```

### Axes (4416e81, seeds 1+)

```
Axes (Warrior)
perk           depth  runs  deaths  change  error  used   low  error     
-------------  -----  ----  ------  ------  -----  ----  ----  -----  ---
cleave             9    30      3%    +0.0    4.1  100%  -5.6    4.3  few
cleave            19   160     23%    -2.3    3.4   99%  -1.9    2.0     
overhead_chop      9    30      3%    -3.3    3.8  100%  +2.0    5.4    ?
overhead_chop     19   400     22%    -6.9    1.9   98%  +2.2    1.3    ?
momentum           9    30      3%    +0.0    4.1  100%  +1.1    3.0  few
momentum          19   400     22%    -8.4    1.9   98%  +4.4    1.3    ?
hamstring          9    60      3%    +2.2    3.2   98%  +1.2    3.0  few
hamstring         19   400     22%    -9.9    1.8   98%  +6.2    1.4    ?
blood_rush         9    30      3%    +0.0    4.1  100%  +5.5    1.7  few
blood_rush        19   400     22%    -6.4    1.8   98%  +4.5    0.6     
headlong           9    30      3%    -3.3    3.8  100%  -1.8    3.9    ?
headlong          19   160     23%    -4.2    3.4   99%  -2.3    2.2    ?
unstoppable        9    30      3%    -3.3    3.8  100%  -0.9    3.6    ?
unstoppable       19   400     22%    -2.9    2.0   98%  +0.5    1.3     
rampage            9    30      3%    -3.3    3.8  100%  +2.4    3.2    ?
rampage           19   160     23%    -2.9    3.4   99%  +0.4    2.0
```

### Mastery battle_priest (abc3339, seeds 5001+)

```
battle_priest (Cleric)
perk           depth  runs  deaths  change  error  used    low  error   
-------------  -----  ----  ------  ------  -----  ----  -----  -----  -
battle_priest     10    30      3%    -3.3    3.8  100%  +20.6    4.3  ?
battle_priest     19   400     12%    -9.7    1.2  100%  +32.0    1.2  ?
  used at 10: healing_blows 100%, fervour 40%, consecrate 100%
  used at 19: healing_blows 100%, fervour 82%, consecrate 100%
```

### Mastery shadow_archer (abc3339, seeds 5001+)

```
shadow_archer (Ranger)
perk           depth  runs  deaths  change  error  used   low  error     
-------------  -----  ----  ------  ------  -----  ----  ----  -----  ---
shadow_archer     10    30      1%    -1.1    3.5  100%  +7.4    3.7  few
shadow_archer     19   160     40%    -2.7    3.8  100%  +1.9    2.1    ?
  used at 10: from_hiding 73%, fading_shot 100%, silencing_arrow 100%
  used at 19: from_hiding 61%, fading_shot 100%, silencing_arrow 100%
```

### Mastery warden (abc3339, seeds 5001+)

```
warden (Warrior)
perk    depth  runs  deaths  change  error  used   low  error     
------  -----  ----  ------  ------  -----  ----  ----  -----  ---
warden     10    30      0%    +0.0    3.4  100%  -2.8    3.4  few
warden     19   160     19%    -1.9    3.3  100%  +1.1    2.1     
  used at 10: rebuke 100%, juggernaut 100%, hold_the_line 57%
  used at 19: rebuke 100%, juggernaut 100%, hold_the_line 65%
```

### Mastery duelist (abc3339, seeds 5001+)

```
duelist (Rogue)
perk     depth  runs  deaths  change  error  used   low  error   
-------  -----  ----  ------  ------  -----  ----  ----  -----  -
duelist     10    30      4%    -4.4    4.0  100%  +7.7    3.8  ?
duelist     19    60     10%    -1.7    4.2  100%  +8.0    3.6   
  used at 10: en_garde 83%, opening 100%, decisive_thrust 100%
  used at 19: en_garde 73%, opening 100%, decisive_thrust 98%
```

### Mastery spellblade (abc3339, seeds 5001+)

```
spellblade (Warrior, Mage, Rogue)
perk        depth  runs  deaths  change  error  used   low  error     
----------  -----  ----  ------  ------  -----  ----  ----  -----  ---
spellblade     10    60      7%    -3.3    3.1  100%  +4.8    2.4  few
spellblade     19   160     37%    -4.8    3.8  100%  +4.0    2.1    ?
  used at 10: spellstrike 100%, flowing_steel 100%, drink_magic 93%
  used at 19: spellstrike 100%, flowing_steel 100%, drink_magic 94%
```
