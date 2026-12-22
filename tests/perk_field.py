"""Scenes for perks of trade, travel, lore and tracking (``tests/test_perks.py`` plays one for every perk)."""
# pyright: reportPrivateUsage=false
from __future__ import annotations

from dataclasses import replace
from typing import Any
from unittest.mock import patch

from classes import effects, perks, rng
from classes.bonuses import total
from classes.character_values import ranged_attack_sources, sight_sources
from classes.entity import Entity
from classes.game import Game
from classes.item import Equipment, Item
from classes.item_loader import all_consumables, all_equipment, forge_equipment
from classes.perks import Perk
from classes.shop import SHOP_CONFIG, clone_item, generate_stock, item_value, purse, sell_offer
from classes.spell_system import SPELLS
from classes.systems.ai_system import AISystem
from classes.traps import Trap, passive_detect

# A creature of every kind the perks name.
CREATURES = {'animal': 'Wolf', 'humanoid': 'Orc Warrior', 'undead': 'Zombie', 'construct': 'Iron Golem'}


def supply(name: str) -> Item:
    return clone_item(next(c for c in all_consumables if c.name == name))


def ring(cursed: bool = False) -> Equipment:
    """An unidentified ring."""
    piece = forge_equipment(next(t for t in all_equipment if t.slot == 'ring'), depth=1, enchant=False)
    piece.enchant_known = piece.curse_known = False
    piece.cursed = cursed
    return piece


def creature(g: Game, name: str, x: int = 6, y: int = 5) -> Entity:
    foe = Entity(x, y, 'c', name, 400, 1, 0)
    foe.ai_state.state, foe.perception, foe.base_damage = 'alert', 20, 40
    plate = forge_equipment(next(t for t in all_equipment if t.slot == 'armor'), depth=1, enchant=False)
    plate.ac = 8
    next(s for s in foe.equipment.values() if s['name'] == 'armor')['item'] = plate
    g.enemies.append(foe)
    return foe


def market(g: Game) -> dict[str, Any]:
    """Every number of trade a perk may change."""
    p = g.player
    ware = supply('Greater Health Potion')
    g.identification.identify(ware)
    unknown = ring()
    rng.seed(3)
    stock = [generate_stock(SHOP_CONFIG.kinds['armorer'], 1, customer=p) for _ in range(20)]
    g.shops = {}
    with patch('classes.rng.random', return_value=0.5):
        g._spawn_shop((1, 1, 38, 18))
    return {'price': perks.bargain(p), 'offers': (sell_offer(ware, 1, p), sell_offer(unknown, 1, p)), 'purse': purse(p),
            'stock': [len(s) for s in stock], 'worth': max(item_value(e.item) for s in stock for e in s),
            'dungeon': [shop.markup for shop in g.shops.values()],
            'markup': perks.modify(p, 'dungeon_markup', SHOP_CONFIG.dungeon_markup)}


def spoils(g: Game) -> dict[str, Any]:
    foe = creature(g, 'Wolf')
    foe.gold_reward, foe.loot = 100, [supply('Food Ration')]
    with patch('classes.rng.random', return_value=0.1):
        g.credit_kill(foe)
    return {'gold': g.player.money, 'drops': len(g.items)}


def finds(g: Game) -> dict[str, Any]:
    """An unknown cursed ring in view, picked up, put on and taken off."""
    p, piece = g.player, ring(cursed=True)
    g.items = [piece]
    piece.x, piece.y = 12, 5
    g.process_turn()
    glance = g.identification.is_fully_known(piece)
    p.skills.values['Item Lore'] = 0
    g._take_from_floor(piece)
    felt = piece.curse_known
    g.equip_item(piece)
    slot = next(key for key, s in p.equipment.items() if s['item'] is piece)
    p.unequip_item(slot)
    return {'glance': glance, 'felt': felt, 'off': piece in p.inventory}


def travel(g: Game) -> dict[str, Any]:
    """A meal, a step in the wild and a wanderer's chance in camp."""
    p = g.player
    p.status_comp.hunger = 300
    ration = supply('Food Ration')
    p.add_item(ration)
    g.use_item(ration)
    g.world = replace(g.world, encounter_chances={g.map[p.y][p.x]: 0.5})
    with patch('classes.rng.random', return_value=0.05):
        g._live_off_the_land()
    berries = sum(n for i, n in p.inventory.items() if i.name == 'Wild Berries')
    g.allow_enemy_spawning, g.rest_mode, g.last_spawn_turn = True, True, -1000
    with patch.object(Game, 'spawn_from_stairs') as came, patch('classes.rng.random', return_value=0.15):
        g.turn_system.process(g)  # type: ignore[arg-type]
    return {'hunger': p.hunger, 'berries': berries, 'visitor': came.called}


def fights(g: Game, perk: Perk) -> dict[str, Any]:
    """Blows and fire bolts at each kind of creature the perk names, and one of theirs."""
    p = g.player
    health: list[tuple[float, float]] = []
    kinds = {str(m.when['target_kind']) for m in perk.modifiers if 'target_kind' in m.when} or {'undead'}
    with patch('classes.rng.random', return_value=0.0):
        for kind in sorted(kinds):
            g.enemies = []
            foe = creature(g, CREATURES[kind])
            g.combat_system.combat(p, foe, g.messages)
            blow = foe.health
            g.cast_spell(SPELLS['fire_bolt'], (foe.x, foe.y))
            health.append((blow, foe.health))
            AISystem().run_action(foe, g)  # type: ignore[arg-type]
    return {'foes': health, 'me': p.health}


def field_scene(g: Game, perk: Perk) -> dict[str, Any] | None:
    """The scene for a perk of these skills; ``None`` for one the scenes of combat show."""
    p = g.player
    names = {m.name for m in perk.modifiers} | {key for b in perk.bonuses for key in b.add}
    events = {t.on for t in perk.triggers}
    kinds = {a['do'] for a in perk.actions()}
    conditions = {key for m in perk.modifiers for key in m.when}
    if names & {'buying', 'selling', 'unknown_sale', 'credit', 'stock', 'stock_worth', 'dungeon_shop', 'dungeon_markup'}:
        return market(g)
    if names & {'gold_found', 'loot'}:
        return spoils(g)
    if names & {'appraise', 'curse_hold'}:
        return finds(g)
    if names & {'forage', 'camp', 'food'}:
        return travel(g)
    if conditions & {'target_kind', 'target_size'}:
        return fights(g, perk)
    if 'dark_sight' in names:
        return {'sight': total(sight_sources(p)), 'shot': total(ranged_attack_sources(p, g.missile_weapon()))}
    if 'trap_range' in names:
        g.traps = [Trap(12, 5, 'dart')]
        with patch('classes.rng.random', return_value=0.6):
            passive_detect(g)
        return {'hidden': g.traps[0].hidden}
    if 'hearing' in names:
        p.skills.values['Perception'] = perk.milestone
        foe = creature(g, 'Wolf')
        with patch('classes.rng.random', return_value=0.9):
            g._hear_arrival(foe)
            perks.settle(g)
        with patch('classes.rng.random', return_value=0.0):
            AISystem().run_action(foe, g)  # type: ignore[arg-type]
        return {'me': p.health, 'wary': p.has_effect('wary')}
    if 'spare_item' in names:
        potion = supply('Health Potion')
        p.add_item(potion)
        with patch('classes.rng.random', return_value=0.1):
            g.use_item(potion)
        return {'left': p.inventory.get(potion, 0)}
    if 'control' in names:
        effects.apply(p, 'fear', 6)
        return {'turns': p.status_comp.turns('fear')}
    if 'resist_fire' in names:
        return {'lost': [p.resisted(kind, 100) for kind in ('fire', 'cold', 'poison')]}
    if events & {'arrive', 'rested', 'ate'} or 'sensing' in names or kinds & {'trade', 'quaff'}:
        jewel = ring()
        jewel.enchantment, jewel.x, jewel.y = 1, 35, 15
        g.items = [jewel]
        foe = creature(g, 'Wolf', 30, 5)
        g.map[5][20] = '#'
        g.visible[5][30] = False
        near = creature(g, 'Wolf', 21, 5)
        g.visible[5][21] = False
        p.add_item(supply('Health Potion'))
        g.identification.identify(supply('Health Potion'))
        for event in events:
            if event == 'hurt':
                p.health = 100
            elif event == 'ate':
                ration = supply('Food Ration')
                p.add_item(ration)
                g.use_item(ration)
            else:
                perks.emit(p, event)
        perks.settle(g)
        if 'trade' in kinds:
            g.enemies = []
            if perk.id in p.perks.chosen:
                assert perks.use(g, perk)
        return {'tracked': [e in g.tracked_enemies() for e in (foe, near)], 'seen': g.items[0].seen, 'health': p.health,
                'effects': sorted(p.status_comp.effects), 'potions': len(p.inventory), 'shop': g.active_shop is not None}
    return None
