"""Ember Rites: scripted effects for PRogue's gameplay API version 1 (see docs/modding.md)."""


def cinder_burst(ctx):
    """Scroll of Cinders: burn every monster within ``value`` steps of the reader."""
    reader = ctx.user
    radius = int(ctx.value or 3)
    targets = [c for c in ctx.creatures_near(reader.x, reader.y, radius) if not c.is_player]
    ctx.state['cinders_read'] = ctx.state.get('cinders_read', 0) + 1
    if not targets:
        ctx.message("Cinders swirl around you and settle.")
        return
    for creature in targets:
        dealt = ctx.damage(creature, ctx.randint(3, 6) + ctx.depth // 3, 'fire')
        ctx.message(f"Cinders scorch the {creature.name} for {dealt} damage.")


def ember_tithe(ctx):
    """Ember Tithe: burn the target and heal the caster by half the damage dealt."""
    dealt = ctx.damage(ctx.target, ctx.power, 'fire')
    if dealt <= 0:
        ctx.message(f"The {ctx.target.name} shrugs off the embers.")
        return
    healed = ctx.heal(ctx.user, dealt // 2)
    ctx.state['tithe_total'] = ctx.state.get('tithe_total', 0) + dealt
    ctx.message(f"Embers sear the {ctx.target.name} for {dealt} damage"
                + (f" and mend {ctx.user.name} by {healed}." if healed else "."))


def count_items(ctx):
    """Every tenth item used, the embers remember."""
    used = ctx.state.get('items_used', 0) + 1
    ctx.state['items_used'] = used
    if used % 10 == 0:
        ctx.message(f"The embers stir: {used} items used this run.")


def register(api):
    api.item_effect('cinder_burst', cinder_burst,
                    description="Burns every monster within {value} steps of the reader.")
    api.spell_effect('ember_tithe', ember_tithe,
                     description="Burns the target; half the damage heals the caster.")
    api.on('item_used', count_items)
