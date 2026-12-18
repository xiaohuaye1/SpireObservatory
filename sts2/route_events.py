"""Initial-page event alternatives used by the route predictor."""
from __future__ import annotations

from .cardcreation import CardCreationOptions
from .event_runtime import EventRuntime
from .eventdb import EventDefinition
from .events import COLORFUL_PHILOSOPHERS_SCREEN_RARITIES, GORGE_CARD_COUNT
from .rewardengine import CombatRewardBuilder
from .rewardspec import CardRewardSpec
from .runview import RunView


def philosopher_pools(run: RunView) -> list[str]:
    # dump_event_ColorfulPhilosophers: CardPoolColorOrder, GenerateInitialOptions
    player = run.local_player
    choices = [
        pool for pool in ("Necrobinder", "Ironclad", "Regent", "Silent", "Defect")
        if pool != player.character and pool in player.unlocked_character_pools
    ]
    rng = run.event_rng("EVENT.COLORFUL_PHILOSOPHERS", player.index)
    while len(choices) > 3:
        choices.pop(rng.next_int(0, len(choices)))
    return choices


def event_choices(run: RunView, event: EventDefinition, runtime: EventRuntime | None):
    if runtime:
        return {c.key: c.title for c in runtime.choices}
    if event.entry == "COLORFUL_PHILOSOPHERS":
        return {p: event.page("INITIAL").option(p.upper()).title for p in philosopher_pools(run)}
    if event.entry == "ROOM_FULL_OF_CHEESE":
        return {c.key: c.title for c in event.page("INITIAL").options}
    return {}


def special_rewards(builder: CombatRewardBuilder, event: EventDefinition, key: str):
    """Use the hooked factory so upgrades, enchantments and pool filters still apply."""
    player = builder.run.local_player
    index = player.index
    if event.entry == "ROOM_FULL_OF_CHEESE":
        if key == "SEARCH":
            builder.ops.lose_hp(index, 14)
            if player.current_hp > 0:
                builder.ops.obtain_relic(index, "RELIC.CHOSEN_CHEESE")
            return []
        base = CardCreationOptions.for_noncombat(
            [player.character], uniform=True
        ).with_flags("NoRarityModification")
        rarities, count = ["Common"], GORGE_CARD_COUNT
    elif event.entry == "COLORFUL_PHILOSOPHERS":
        base = CardCreationOptions.for_noncombat(
            [key], uniform=True, no_upgrade_roll=False
        ).with_flags("NoRarityModification", "NoCardPoolModifications")
        rarities, count = COLORFUL_PHILOSOPHERS_SCREEN_RARITIES, 3
    else:
        raise ValueError("没有该事件的卡牌效果。")
    rewards = []
    for rarity in rarities:
        opts = base.with_filter(lambda c, r=rarity: c.rarity == r)
        cards = builder.card_factory.create_for_reward(index, opts, count)
        rewards.append(CardRewardSpec(index, opts, count, cards=cards))
    return rewards
