"""Ancient rooms. Option rolls are event-local except Darv's Dusty Tome preview.

This mixin uses EventPlan's room, target selection and reward helpers. Only
effects with a route-specific UI or state transition belong here. Other relics
go through the normal guarded RunOperations.obtain_relic path.
"""
from __future__ import annotations

from functools import partial

from .cardcreation import CardCreationOptions
from .events import GLASSEYE_SCREEN_RARITIES
from .modelrules import can_enchant, has_event_pet, tags
from .rewards import CardOption
from .rewardspec import CardRewardSpec, RelicRewardSpec
from .rng import f32, shuffle
from .runops import _remove_relic_from_bag
from .runview import CardInstance

STARTER_RELICS = {
    "BurningBlood": "BlackBlood", "RingOfTheSnake": "RingOfTheDrake",
    "DivineRight": "DivineDestiny", "BoundPhylactery": "PhylacteryUnbound",
    "CrackedCore": "InfusedCore",
}
STARTER_CARDS = {
    "Bash": "Break", "Neutralize": "Suppress", "Unleash": "Protector",
    "FallingStar": "MeteorShower", "Dualcast": "Quadcast",
}
NEOW_CURSES = (
    "CursedPearl", "DowsingRod", "HeftyTablet", "LargeCapsule", "LeafyPoultice",
    "NeowsBones", "NeowsSacrifice", "PrecariousShears", "SilkenTress", "SilverCrucible",
)
NEOW_POSITIVE = (
    "ArcaneScroll", "BoomingConch", "FishingRod", "GoldenPearl", "Kaleidoscope",
    "LeadPaperweight", "LostCoffer", "MassiveScroll", "NeowsTorment", "NewLeaf",
    "PhialHolster", "PreciseScissors", "ScrollBoxes", "WingedBoots",
)
NEOW_EXTRA = ("LavaRock", "NeowsTalisman", "NutritiousOyster", "Pomander", "SmallCapsule", "StoneHumidifier")
CHARACTERS = {"Ironclad": "铁甲战士", "Silent": "静默猎手", "Necrobinder": "亡灵契约师",
              "Regent": "储君", "Defect": "故障机器人"}


class AncientEvents:
    @property
    def niche(self):
        return self.room.run.run_rng("niche")

    def ancient_options(self, *names):
        for name in names:
            meta = self.db.relics.get(name)
            title = meta.title
            if name == "SeaGlass":
                title += " · " + CHARACTERS[self.sea_character]
            if name == "DustyTome":
                title += " · " + self.db.cards.title(self.tome_card) + "+"
            self.add(meta.entry, partial(self.take_ancient, name), title=title)

    def take_ancient(self, name):
        # SetupForPlayer runs while displaying the offer, even on another choice.
        if getattr(self, "tome_card", None):
            self.p.rewards_rng.next_item(self.tome_pool)
        self.pickup(name)

    def pickup(self, name):
        meta = self.db.relics.get(name)
        effect = getattr(self, "pickup_" + name, None)
        if effect is None:
            existing = {id(c) for c in self.p.deck}
            self.relic(name)()
            for card in self.p.deck:
                if id(card) not in existing:
                    self.show_fixed_card(card)
            return
        relic = self.ops.register_relic(self.i, meta)
        effect(relic)

    def plan_Orobas(self):
        others = [c for c in self.p.unlocked_character_pools if c != self.p.character]
        self.sea_character = self.rng.next_item(others) if others else self.p.character
        third = "PrismaticGem" if self.rng.next_float() < f32(0.3333333) else "SeaGlass"
        first = self.rng.next_item(["ElectricShrymp", "GlassEye", third])
        second = self.rng.next_item(["AlchemicalCoffer", "Driftwood", "RadiantPearl", "SandCastle"])
        self.starter = next((r for r in self.p.relics if self.db.relics.get(r.id).rarity == "Starter"), None)
        self.basic = next((c for c in self.p.deck if self.db.cards.get(c.id).class_name in STARTER_CARDS), None)
        last = []
        if self.starter:
            last.append("TouchOfOrobas")
        if self.basic:
            last.append("ArchaicTooth")
        # The locked placeholder still participates in NextItem.
        final = self.rng.next_item(last or [None])
        self.ancient_options(first, second)
        if final:
            self.ancient_options(final)

    def plan_Pael(self):
        middle = ["PaelsWing"]
        if len(list(self.eligible("GOOPY"))) >= 3:
            middle.append("PaelsClaw")
        if len(list(self.eligible("remove"))) >= 5:
            middle.append("PaelsTooth")
        last = ["PaelsEye", "PaelsBlood"]
        if not has_event_pet(self.p, self.db.relics):
            last.append("PaelsLegion")
        self.ancient_options(
            self.rng.next_item(["PaelsFlesh", "PaelsHorn", "PaelsTears"]),
            self.rng.next_item(middle * 2 + ["PaelsGrowth"]), self.rng.next_item(last),
        )

    def plan_Tanx(self):
        pool = ["Claws", "Crossbow", "IronClub", "MeatCleaver", "Sai",
                "SpikedGauntlets", "TanxsWhistle", "ThrowingAxe", "WarHammer"]
        if len(list(self.eligible("INSTINCT"))) >= 3:
            pool.append("TriBoomerang")
        self.ancient_options(*shuffle(pool, self.rng)[:3])

    def plan_Tezcatara(self):
        first = ["VeryHotCocoa", "YummyCookie"]
        if any(self.db.cards.get(c.id).rarity == "Basic" and "Strike" in tags(self.db.cards.get(c.id), c)
               for c in self.p.deck):
            first.append("NutritiousSoup")
        self.ancient_options(
            self.rng.next_item(first),
            self.rng.next_item(["BiiigHug", "Storybook", "ToastyMittens"]),
            self.rng.next_item(["GoldenCompass", "PumpkinCandle", "ToyBox", "SealOfGold"]),
        )

    def plan_Vakuu(self):
        pools = (["BloodSoakedRose", "WhisperingEarring", "Fiddle"],
                 ["PreservedFog", "SereTalon", "DistinguishedCape"],
                 ["ChoicesParadox", "MusicBox", "LordsParasol", "JeweledMask"])
        self.ancient_options(*(shuffle(pool, self.rng)[0] for pool in pools))

    def plan_Nonupeipe(self):
        pool = ["BlessedAntler", "BrilliantScarf", "DelicateFrond", "DiamondDiadem", "FurCoat",
                "Glitter", "JewelryBox", "LoomingFruit", "SignetRing"]
        if len(list(self.eligible("SWIFT"))) >= 4:
            pool.append("BeautifulBracelet")
        self.ancient_options(*shuffle(pool, self.rng)[:3])

    def plan_Darv(self):
        run = self.room.run
        pool = ["Astrolabe", "BlackStar", "CallingBell", "EmptyCage"]
        if not any(run.modifier_instance(k) for k in ("DRAFT", "INSANITY", "SEALED_DECK")):
            pool.append("PandorasBox")
        pool += ["RunicPyramid", "SneckoEye"]
        if run.current_act_index == 1:
            pool += ["Ectoplasm", "Sozu"]
        if run.current_act_index >= 1:
            pool += ["PhilosophersStone", "VelvetChoker"]
        # Each ValidRelicSet rolls separately even though all sets currently have one item.
        choices = shuffle([self.rng.next_item([name]) for name in pool], self.rng)[:3]
        if self.rng.next_bool():
            self.tome_pool = [c for c in self.character_cards() if c.rarity == "Ancient"
                              and c.class_name not in STARTER_CARDS.values()]
            self.tome_card = self.p.rewards_rng.copy().next_item(self.tome_pool)
            choices[2] = "DustyTome"
        self.ancient_options(*choices)

    def character_cards(self):
        return self.room.builder.card_factory.possible_cards(
            self.i, CardCreationOptions.for_noncombat([self.p.character]))

    def neow_allowed(self, name):
        if name == "MassiveScroll":
            return self.room.run.is_multiplayer
        if name in ("SilverCrucible", "WingedBoots"):
            return not self.room.run.is_multiplayer
        if name == "Kaleidoscope":
            return len(self.p.unlocked_character_pools) == 5
        if name == "ScrollBoxes":
            rarities = [c.rarity for c in self.character_cards()]
            return rarities.count("Common") >= 4 and rarities.count("Uncommon") >= 2
        return True

    def plan_Neow(self):
        if self.room.run.modifiers:
            # A modified run has no vanilla boon menu.
            active = [m.short_id for m in self.room.run.modifier_instances if m.short_id in
                      ("ALL_STAR", "DRAFT", "INSANITY", "SEALED_DECK", "SPECIALIZED")]
            if active:
                self.add(active[0], partial(self.modifier_start, active), title="特殊开局 · " + active[0])
            else:
                self.add("PROCEED", title="继续")
            return
        curse = self.rng.next_item(x for x in NEOW_CURSES if self.neow_allowed(x))
        excluded = {
            "CursedPearl": ["GoldenPearl"], "HeftyTablet": ["ArcaneScroll"],
            "LeafyPoultice": ["NewLeaf"], "PrecariousShears": ["PreciseScissors"],
            "NeowsSacrifice": ["PhialHolster", "LostCoffer"],
        }.get(curse, ())
        good = [x for x in NEOW_POSITIVE if x not in excluded]
        if curse != "LargeCapsule":
            good.append("LavaRock" if self.rng.next_bool() else "SmallCapsule")
        good.append("NutritiousOyster" if self.rng.next_bool() else "StoneHumidifier")
        good.append("NeowsTalisman" if self.rng.next_bool() else "Pomander")
        positive = shuffle([x for x in good if self.neow_allowed(x)], self.rng)
        self.ancient_options(*positive[:2], curse)

    def modifier_start(self, active):
        for name in active:
            if name in ("INSANITY", "ALL_STAR", "SPECIALIZED"):
                pool = "Colorless" if name == "ALL_STAR" else self.p.character
                opts = CardCreationOptions.for_noncombat([pool], uniform=True).with_flags(
                    "NoRarityModification")
                if name == "ALL_STAR":
                    opts = opts.with_flags("NoCardPoolModifications")
                for _ in range({"INSANITY": 30, "ALL_STAR": 5, "SPECIALIZED": 1}[name]):
                    card, = self.room.builder.card_factory.create_for_reward(self.i, opts, 1)
                    for _ in range(5 if name == "SPECIALIZED" else 1):
                        self.give(CardInstance(card.card.id))
            elif name in ("DRAFT", "SEALED_DECK"):
                sealed = name == "SEALED_DECK"
                opts = CardCreationOptions.for_noncombat([self.p.character])
                if sealed:
                    opts = opts.with_flags("ForceRarityOddsChange", "IsCardReward")
                for _ in range(1 if sealed else 10):
                    group = str(len(self.step["groups"]))
                    self.step.setdefault("pickCounts", {})[group] = 10 if sealed else 1
                    self.reward(opts, 30 if sealed else 3)
                    self.room.rewards(self.pending)
                    self.pending.clear()
            if name in ("INSANITY", "DRAFT", "SEALED_DECK"):
                for player in self.room.run.players:
                    _remove_relic_from_bag(player.relic_grab_bag, "RELIC.PANDORAS_BOX")
                _remove_relic_from_bag(self.room.run.shared_relic_grab_bag, "RELIC.PANDORAS_BOX")

    def pickup_GlassEye(self, relic):
        base = CardCreationOptions.for_noncombat([self.p.character], uniform=True).with_flags(
            "NoRarityModification")
        for rarity in GLASSEYE_SCREEN_RARITIES:
            self.reward(base.with_filter(lambda c, r=rarity: c.rarity == r))
        self.notes.append("玻璃眼 · 五组牌，每组最多选一张")

    def pickup_SeaGlass(self, relic):
        relic.set_prop("CharacterId", "CHARACTER." + self.sea_character.upper())
        base = CardCreationOptions.for_noncombat([self.sea_character], uniform=True).with_flags(
            "NoRarityModification", "NoCardPoolModifications")
        cards = []
        for rarity in ("Common", "Uncommon", "Rare"):
            opts = base.with_filter(lambda c, r=rarity: c.rarity == r)
            cards.extend(self.room.builder.card_factory.create_for_reward(self.i, opts, 5))
        self.pending.append(CardRewardSpec(self.i, base, len(cards), cards=cards))
        self.step["pickLimit"] = len(cards)
        self.notes.append("可选任意张牌")

    def pickup_TouchOfOrobas(self, relic):
        original = self.db.relics.get(self.starter.id)
        upgraded = self.db.relics.get(STARTER_RELICS.get(original.class_name, "Circlet"))
        index = self.p.relics.index(self.starter)
        self.p.relics.remove(self.starter)
        self.relic(upgraded.id)()
        self.p.relics.insert(index, self.p.relics.pop())
        relic.set_prop("StarterRelic", original.id)
        relic.set_prop("UpgradedRelic", upgraded.id)

    def replace_card(self, card, replacement, *, preserve=False, upgrade=False):
        new = CardInstance(replacement.id)
        if upgrade or (preserve and card.upgraded):
            self.ops.upgrade_card(new)
        if preserve and card.enchantment_id and can_enchant(replacement, new, card.enchantment_id):
            new.enchantment_id = card.enchantment_id
            new.enchantment_amount = card.enchantment_amount
        self.ops.remove_card_from_deck(self.i, card)
        self.give(new)

    def pickup_ArchaicTooth(self, relic):
        target = STARTER_CARDS[self.db.cards.get(self.basic.id).class_name]
        self.replace_card(self.basic, self.db.cards.get(target), preserve=True)

    def pickup_ElectricShrymp(self, relic):
        self.target("IMBUED")()

    def pickup_SandCastle(self, relic):
        upgraded = self.ops.upgrade_random_cards(self.i, self.niche, 6, stable=True)
        self.notes.append("升级 " + "、".join(map(self.display, upgraded)))

    def potion_slots(self, slots, count, *, new_slots=False):
        original = self.p.max_potion_slots
        self.p.max_potion_slots += slots
        potions = self.room.builder.potion_factory.create_random_potions_out_of_combat(
            self.i, count, rng=self.room.run.run_rng("combat_potion_generation"))
        for i, potion in enumerate(potions):
            result = self.ops.procure_potion(self.i, potion.id)
            if result.success:
                if new_slots:
                    self.p.potions[-1].slot_index = original + i
                self.notes.append("获得 " + potion.title)

    def pickup_AlchemicalCoffer(self, relic):
        self.potion_slots(4, 4, new_slots=True)

    def pickup_DustyTome(self, relic):
        relic.set_prop("AncientCard", self.tome_card.id)
        self.give(CardInstance(self.tome_card.id, upgrade_level=1))

    def transform_targets(self, count, *, upgrade=False):
        for card in self.choose_targets(self.eligible("transform"), count, "targets", "变化"):
            self.replace_card(card, self.transform_result(card, self.niche), upgrade=upgrade)

    def pickup_Astrolabe(self, relic):
        self.transform_targets(3, upgrade=True)

    def pickup_NewLeaf(self, relic):
        self.transform_targets(1)

    def pickup_EmptyCage(self, relic):
        self.target("remove", 2)()

    def pickup_PandorasBox(self, relic):
        targets = [self.p.deck[i] for i in self.eligible("basic")]
        for card in targets:
            if tags(self.db.cards.get(card.id), card).intersection({"Strike", "Defend"}):
                self.replace_card(card, self.transform_result(card, self.niche))

    def relic_offer(self, rarity=None):
        meta = self.room.builder.relic_factory.pull_next_relic_from_front(self.i, rarity=rarity)
        self.pending.append(RelicRewardSpec(self.i, meta.id))

    def pickup_CallingBell(self, relic):
        self.add_card("CurseOfTheBell")()
        for rarity in ("Common", "Uncommon", "Rare"):
            self.relic_offer(rarity)

    def pickup_PaelsClaw(self, relic):
        for i in self.eligible("GOOPY"):
            self.enchant(i, "GOOPY", 1)

    def pickup_PaelsTooth(self, relic):
        upgradable = set(self.eligible("upgrade"))
        targets = self.choose_targets((i for i in self.eligible("remove") if i in upgradable),
                                      5, "targets", "暂存")
        relic.set_prop("SerializableCards", sorted(targets, key=lambda c: c.id))
        for card in targets:
            self.ops.remove_card_from_deck(self.i, card)

    def pickup_PaelsGrowth(self, relic):
        self.target("CLONE", amount=4)()

    def pickup_PaelsEye(self, relic):
        relic.set_prop("WasOwnerPartOfLastPlayerTurn", False)

    def pickup_PaelsLegion(self, relic):
        # Pet appearance uses a private model RNG. It has no effect on room rewards.
        self.notes.append("宠物将在战斗中出场")

    def pickup_Claws(self, relic):
        chosen = self.choose_targets(self.eligible("transform"), 6, "targets", "替换为撕咬", optional=True)
        for card in chosen:
            self.replace_card(card, self.db.cards.get("Maul"), preserve=True)

    def pickup_TriBoomerang(self, relic):
        self.target("INSTINCT", 3)()

    def enchant(self, index, name, amount):
        card = self.p.deck[index]
        card.enchantment_id = "ENCHANTMENT." + name
        card.enchantment_amount = amount
        self.notes.append("附魔 " + self.display(card))

    def pickup_NutritiousSoup(self, relic):
        for i in self.eligible("Strike"):
            card = self.p.deck[i]
            if can_enchant(self.db.cards.get(card.id), card, "TEZCATARAS_EMBER"):
                self.enchant(i, "TEZCATARAS_EMBER", 1)

    def pickup_YummyCookie(self, relic):
        self.target("upgrade", 4)()

    def pickup_BiiigHug(self, relic):
        self.target("remove", 4)()

    def pickup_GoldenCompass(self, relic):
        relic.set_prop("GoldenPathAct", self.room.run.current_act_index)
        self.step["stop"] = "黄金罗盘会重建本幕地图。请等游戏保存新地图后再查看路线。"

    def pickup_PumpkinCandle(self, relic):
        relic.set_prop("KindleCount", 5)

    def pickup_ToyBox(self, relic):
        for _ in range(5):
            self.relic_offer()
        self.notes.append("每 3 场战斗后，最左侧的一件蜡制遗物会融化")
        if self.room.action.get("relics"):
            self.uncertain("暂未模拟蜡制遗物消失后的效果。")

    def pickup_PreservedFog(self, relic):
        self.target("remove", 3)()
        self.add_card("Folly")()

    def add_curses(self, count):
        excluded = {"AscendersBane", "BadLuck", "CurseOfTheBell", "Enthralled",
                    "Folly", "Greed", "PoorSleep", "SporeMind"}
        candidates = self.room.builder.card_factory.possible_cards(
            self.i, CardCreationOptions.for_noncombat(["Curse"]))
        available = sorted((c for c in candidates if c.class_name not in excluded), key=lambda c: c.id)
        for _ in range(count):
            curse = self.niche.next_item(available)
            available.remove(curse)
            self.give(CardInstance(curse.id))

    def pickup_DistinguishedCape(self, relic):
        self.add_curses(2)
        for _ in range(3):
            self.add_card("Apparition")()

    def pickup_FurCoat(self, relic):
        # Marked encounters only affect combat HP, not the reward stream.
        relic.set_prop("FurCoatActIndex", self.room.run.current_act_index)

    def pickup_BeautifulBracelet(self, relic):
        for i in shuffle(self.eligible("SWIFT"), self.niche)[:4]:
            self.enchant(i, "SWIFT", 2)

    def pickup_ArcaneScroll(self, relic):
        opts = CardCreationOptions.for_noncombat([self.p.character], uniform=True)
        self.reward(opts.with_filter(lambda c: c.rarity == "Rare"), 1, immediate=True)

    def pickup_Kaleidoscope(self, relic):
        other = sorted(c for c in self.p.unlocked_character_pools if c != self.p.character)
        for _ in range(2):
            cards = []
            for pool in shuffle(other, self.niche)[:3]:
                opts = CardCreationOptions.for_noncombat([pool], no_upgrade_roll=False).with_flags(
                    "NoCardPoolModifications")
                cards.extend(self.room.builder.card_factory.create_for_reward(self.i, opts, 1))
            self.pending.append(CardRewardSpec(self.i, opts, len(cards), cards=cards))

    def pickup_LeadPaperweight(self, relic):
        self.reward(CardCreationOptions.for_noncombat(["Colorless"], no_upgrade_roll=False), 2)

    def pickup_LostCoffer(self, relic):
        self.reward(CardCreationOptions.for_noncombat([self.p.character], no_upgrade_roll=False))
        self.potion()

    def pickup_MassiveScroll(self, relic):
        opts = CardCreationOptions.for_noncombat([self.p.character, "Colorless"], no_upgrade_roll=False)
        self.reward(opts.with_filter(lambda c: c.multiplayer == "MultiplayerOnly"))

    def pickup_PhialHolster(self, relic):
        self.potion_slots(1, 2)

    def pickup_PreciseScissors(self, relic):
        self.target("remove")()

    def pickup_ScrollBoxes(self, relic):
        base = CardCreationOptions.for_noncombat([self.p.character], uniform=True).with_flags(
            "NoRarityModification")
        pools = {}
        for rarity in ("Common", "Uncommon"):
            opts = base.with_filter(lambda c, r=rarity: c.rarity == r)
            opts = self.room.hooks.modify_card_reward_creation_options(self.i, opts)
            pools[rarity] = self.room.builder.card_factory.possible_cards(self.i, opts)
        rng = self.p.rewards_rng
        self.step["bundle"] = self.room.action.get("bundle", 0)
        for _ in range(2):
            if self.p.character == "Defect" and rng.next_int(0, 100) < 1:
                bundle = [self.db.cards.get("Claw")] * 3
            else:
                bundle = []
                for rarity in ("Common", "Common", "Uncommon"):
                    card = rng.next_item(pools[rarity])
                    pools[rarity].remove(card)
                    bundle.append(card)
            cards = [CardOption(c, False) for c in bundle]
            self.pending.append(CardRewardSpec(self.i, base, 3, cards=cards))
        self.notes.append("两组中选择一整组，默认第一组")

    def pickup_Pomander(self, relic):
        self.target("upgrade")()

    def pickup_SmallCapsule(self, relic):
        self.relic_offer()

    def pickup_HeftyTablet(self, relic):
        opts = CardCreationOptions.for_noncombat([self.p.character], uniform=True)
        self.reward(opts.with_filter(lambda c: c.rarity == "Rare"))
        # Resolve the optional pick before inserting the mandatory curse.
        self.room.rewards(self.pending)
        self.pending.clear()
        self.add_card("Injury")()

    def pickup_LargeCapsule(self, relic):
        self.random_relic()
        self.random_relic()
        for kind in ("Strike", "Defend"):
            self.add_card(kind + self.p.character)()

    def pickup_LeafyPoultice(self, relic):
        self.max_hp(-12)()
        for kind in ("Strike", "Defend"):
            index = next(self.eligible(kind), None)
            if index is not None:
                card = self.p.deck[index]
                self.replace_card(card, self.transform_result(card, self.p.transformations_rng))

    def pickup_NeowsBones(self, relic):
        pool = [x for x in NEOW_CURSES + NEOW_POSITIVE + NEOW_EXTRA
                if x != "NeowsBones" and self.neow_allowed(x)]
        offers = shuffle(pool, self.p.rewards_rng)[:2]
        for name in offers:
            self.pickup(name)
        self.add_curses(1)

    def pickup_PrecariousShears(self, relic):
        self.target("remove", 2)()
        self.hp(-16)()
