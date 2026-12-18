"""Card/relic semantics shared by event conditions and the hook engine."""
from __future__ import annotations

from typing import Any

from .cards import Card
from .relics import RelicDefinition
from .runview import CardInstance, RelicInstance, PlayerView


_KEYWORD_DELTAS: dict[str, tuple[set[str], set[str]]] = {
    "GOOPY": ({"Exhaust"}, set()),
    "ROYALLY_APPROVED": ({"Innate", "Retain"}, set()),
    "STEADY": ({"Retain"}, set()),
    "TEZCATARAS_EMBER": ({"Eternal"}, set()),
    "SOULS_POWER": (set(), {"Exhaust"}),
}


def _short_model_id(model_id: str | None) -> str:
    return (model_id or "").rsplit(".", 1)[-1]


def effective_keywords(card: Card, instance: CardInstance) -> frozenset[str]:
    keywords = set(card.keywords_at(instance.upgrade_level))
    added, removed = _KEYWORD_DELTAS.get(
        _short_model_id(instance.enchantment_id), (set(), set())
    )
    keywords.update(added)
    keywords.difference_update(removed)
    return frozenset(keywords)


def is_removable(card: Card, instance: CardInstance) -> bool:
    return "Eternal" not in effective_keywords(card, instance)


def is_transformable_in_deck(card: Card, instance: CardInstance) -> bool:
    # CardModel.IsTransformable: for a card in the deck, IsRemovable is the
    # effective gate.
    return is_removable(card, instance)


def tags(card: Card, instance: CardInstance) -> frozenset[str]:
    return card.tags_at(instance.upgrade_level)


def can_enchant(
    card: Card,
    instance: CardInstance,
    enchantment: str,
    *,
    in_deck: bool = True,
) -> bool:
    """CanEnchant for the event/reward enchantments used in this library.

    ``enchantment`` is the short model entry (e.g. ``NIMBLE``, ``SPIRAL``).
    EnchantmentModel.CanEnchant rejects Status/Curse/Quest cards, an existing
    non-stackable enchantment, and (only for cards in the deck) Unplayable
    cards.  The class-specific overrides used by events are applied below.
    """
    name = _short_model_id(enchantment)
    if card.type not in ("Attack", "Skill", "Power"):
        return False
    if instance.enchantment_id is not None:
        # All enchantments modeled here are non-stackable.
        return False
    if in_deck and "Unplayable" in effective_keywords(card, instance):
        return False
    if name == "NIMBLE":
        return card.gains_block_at(instance.upgrade_level)
    if name in ("INSTINCT", "MOMENTUM", "SHARP"):
        return card.type == "Attack"
    if name == "ROYALLY_APPROVED":
        return card.type in ("Attack", "Skill")
    if name == "IMBUED":
        return card.type == "Skill"
    if name == "GOOPY":
        return "Defend" in tags(card, instance)
    if name == "SOULS_POWER":
        return "Exhaust" in effective_keywords(card, instance)
    if name == "SPIRAL":
        if card.rarity != "Basic":
            return False
        card_tags = tags(card, instance)
        return "Strike" in card_tags or "Defend" in card_tags
    return True


def can_enchant_any(
    cards: list[CardInstance],
    card_db: Any,
    enchantment: str,
    *,
    in_deck: bool = True,
) -> bool:
    for instance in cards:
        card = card_db.get(instance.id)
        if can_enchant(card, instance, enchantment, in_deck=in_deck):
            return True
    return False


def is_used_up(relic: RelicInstance) -> bool:
    """Evaluate the IsUsedUp overrides used by tradeable-relic conditions."""
    name = relic.short_id
    props = relic.props
    if name in ("BONE_TEA", "EMBER_TEA", "TEA_OF_DISCOURTESY"):
        defaults = {"BONE_TEA": 1, "EMBER_TEA": 5, "TEA_OF_DISCOURTESY": 1}
        return int(props.get("CombatsLeft", defaults[name])) <= 0
    if name == "LIZARD_TAIL":
        return bool(props.get("WasUsed", False))
    if name == "MAW_BANK":
        return bool(props.get("HasItemBeenBought", False))
    if name == "SILKEN_TRESS":
        return bool(props.get("IsUsed", False))
    if name == "SILVER_CRUCIBLE":
        return int(props.get("TimesUsed", 0)) >= 3 and int(
            props.get("TreasureRoomsEntered", 0)
        ) > 0
    if name == "TOY_BOX":
        return int(props.get("CombatsSeen", 0)) >= 15
    if name == "WINGED_BOOTS":
        return int(props.get("TimesUsed", 0)) >= 3
    if name == "WONGOS_MYSTERY_TICKET":
        return bool(props.get("GaveRelic", False))
    return False


def is_tradable(meta: RelicDefinition, relic: RelicInstance) -> bool:
    if meta.rarity in ("Starter", "Event", "Ancient"):
        return False
    if meta.has_upon_pickup_effect or meta.spawns_pets:
        return False
    if is_used_up(relic):
        return False
    return True


def tradable_relics(
    player: PlayerView, relic_db: Any
) -> list[RelicInstance]:
    result: list[RelicInstance] = []
    for relic in player.relics:
        meta = relic_db.get(relic.short_id)
        if is_tradable(meta, relic):
            result.append(relic)
    return result


def has_event_pet(player: PlayerView, relic_db: Any) -> bool:
    if any(
        relic_db.get(relic.short_id).adds_pet for relic in player.relics
    ):
        return True
    return any(card.short_id == "BYRDONIS_EGG" for card in player.deck)


def relic_bag_has_available(player: PlayerView) -> bool:
    """Conservative HasAvailableRelics check based on the saved deques.

    RelicGrabBag.HasAvailableRelics checks the serialized rarity deques after
    filtering disallowed relics.  The save contains no refreshable originals,
    so an empty deque means no available relic for that rarity.
    """
    lists = player.relic_grab_bag.get("relic_id_lists", {})
    return any(
        bool(lists.get(rarity))
        for rarity in ("common", "uncommon", "rare", "shop")
    )
