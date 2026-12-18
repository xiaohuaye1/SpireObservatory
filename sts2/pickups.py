"""Interactive relic effects shared by shop, chest, combat and event rewards."""
from __future__ import annotations

import copy
from dataclasses import replace

from .ancients import STARTER_CARDS
from .cardcreation import CardCreationOptions
from .event_effects import EventPlan, InvalidAction
from .mapgen import UnknownOdds
from .rng import shuffle
from .save import CHARACTER_POOLS


class PickupPlan(EventPlan):
    """Reuse the deck selectors and ancient effects without generating an event menu."""

    def __init__(self, room, relic):
        super().__init__(room)
        self.rng = room.run.player_model_rng(self.i, relic.id)

    def execute(self, name, relic):
        # A few ancient relics normally receive these fields when their menu
        # is rolled. A direct grant has no menu, so recover the owner context.
        if name == "SeaGlass":
            self.sea_character = CHARACTER_POOLS.get(relic.prop("CharacterId"), "Ironclad")
        elif name == "DustyTome":
            pool = [c for c in self.character_cards() if c.rarity == "Ancient"
                    and c.class_name not in STARTER_CARDS.values()]
            self.tome_card = self.p.rewards_rng.next_item(pool)
        elif name == "ArchaicTooth":
            self.basic = next((c for c in self.p.deck if self.db.cards.get(c.id).class_name in STARTER_CARDS), None)
            if self.basic is None:
                self.step["note"] = "牌组中没有可替换的起始牌。"
                return
        elif name == "TouchOfOrobas":
            self.starter = next((r for r in self.p.relics if self.db.relics.get(r.id).rarity == "Starter"), None)
            if self.starter is None:
                self.step["note"] = "没有可替换的起始遗物。"
                return
        getattr(self, "pickup_" + name)(relic)
        self.finish_effects()

    def pickup_Orrery(self, relic):
        # Each screen is drawn independently, before any optional picks.
        opts = CardCreationOptions.for_noncombat([self.p.character], no_upgrade_roll=False)
        for _ in range(5):
            self.reward(opts.with_flags("IsCardReward"))
        self.notes.append("五组牌，每组最多选一张")

    def pickup_Cauldron(self, relic):
        for _ in range(5):
            self.potion()

    def pickup_DollysMirror(self, relic):
        valid = (i for i, c in enumerate(self.p.deck) if self.db.cards.get(c.id).type != "Quest")
        for card in self.choose_targets(valid, 1, "targets", "复制"):
            clone = copy.deepcopy(card)
            clone.floor_added_to_deck = self.room.run.total_floor
            self.give(clone)

    def enchant_targets(self, kind, label, amount, *, optional=False, shuffled=False):
        valid = list(self.eligible(kind))
        if shuffled and valid:
            valid = shuffle(valid, self.niche)
        cards = self.choose_targets(valid, 3 if optional else 1, "targets", label, optional=optional)
        for card in cards:
            card.enchantment_id = "ENCHANTMENT." + kind
            card.enchantment_amount = amount

    def pickup_GnarledHammer(self, relic):
        self.enchant_targets("SHARP", "锋利 3", 3, optional=True)

    def pickup_Kifuda(self, relic):
        self.enchant_targets("ADROIT", "灵巧 3", 3, optional=True)

    def pickup_PunchDagger(self, relic):
        self.enchant_targets("MOMENTUM", "动量 5", 5)

    def pickup_RoyalStamp(self, relic):
        self.enchant_targets("ROYALLY_APPROVED", "王室认证", 1, shuffled=True)

    def pickup_Byrdpip(self, relic):
        relic.set_prop("Skin", self.rng.next_item(["version1", "version2", "version3", "version4"]))
        for card in list(self.p.deck):
            if card.short_id == "BYRDONIS_EGG":
                self.replace_card(card, self.db.cards.get("ByrdSwoop"))


def resolve_pickup(ops, player_index, relic, meta, action):
    # Import lazily because the route layer itself builds RunOperations.
    from .routes import _Branch, _Room, _tables

    if not isinstance(action, dict) or not isinstance(action.get("picks", {}), dict):
        raise InvalidAction("遗物选择格式无效。")
    run = ops.run
    if player_index != run.local_player_index:
        run = copy.copy(run)
        run.local_player_index = player_index
    tables = _tables()
    db = replace(tables, cards=ops.cards, relics=ops.hooks.relic_db,
                 pools=getattr(ops.hooks.card_factory, "pools", tables.pools))
    branch = _Branch(run, UnknownOdds(), run.current_room_type or "event")
    step = dict(room="pickup", id=meta.id, title=meta.title, groups=[], potions=[], relics=[],
                start=run.local_player.rewards_rng.counter)
    room = _Room(branch, db, step, action)
    PickupPlan(room, relic).execute(meta.class_name, relic)
    room.attach_pickups()
    step.update(end=room.player.rewards_rng.counter, estimated=branch.estimated)
    return step
