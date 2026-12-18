"""Route-specific event choices. Never consume player RNG while listing options.

Each EventPlan is rebuilt on its own branch before applying a choice. The
event RNG restarts from BeginEvent's seed, including any initial option rolls.
Only effects that the player actually chooses run against the branch.
"""
from __future__ import annotations

import copy
from dataclasses import replace
from functools import partial

from .cardcreation import CardCreationOptions
from .ancients import AncientEvents
from .encounters import describe_encounter
from .modelrules import can_enchant, is_removable, tags, tradable_relics
from .rng import f32, shuffle
from .rewardspec import CardRewardSpec, PotionRewardSpec, RelicRewardSpec
from .runops import card_instance_from_option
from .runview import CardInstance
from .shopengine import ShopInventoryBuilder


class InvalidAction(ValueError):
    """A replay requested a target or reward no longer available."""


# Canonical zero-energy character cards, excluding HasEnergyCostX overrides.
# Card metadata in cardinfo.tsv doesn't include energy costs.
ZERO_COST = frozenset("""
Adrenaline Alignment Anger Anticipate Assassinate AstralPulse Backstab BattleTrance
BeamCell BigBang Bloodletting BoostAway BootSequence Brand Bully CalculatedGamble
Chill Claw CloakOfStars CollisionCourse Comet Concoct Constellation DecisionsDecisions
Deflect DemonicShield EscapePlan Expose Fade FallingStar Fetch Ftl GammaBlast
GoForTheEyes GrandFinale HelixDrill HiddenDaggers Hotfix KnowThyPlace Largesse
LunarBlast MakeItSo MeteorShower Misery Modded Monologue Neurosurge Neutralize
Oblivion Offering Outrage Overclock PactsEnd ParticleWall Poke PreciseCut Prepared
PrimalForce Quasar Radiate Rage Reboot RightHandHand RoyalGamble SharedFate Sidestep
Slice Spite Stardust Supercritical Suppress TeslaCoil Turbo Undeath Wisp
""".split())
ENERGY_X = frozenset("Cascade Dirge Eradicate HeavenlyDrill Malaise MultiCast Skewer Tempest Volley Whirlwind".split())
ENCHANT_NAMES = {
    "INSTINCT": "本能", "IMBUED": "灌注", "CLONE": "克隆",
    "SHARP": "锋利", "NIMBLE": "灵巧", "SWIFT": "迅速", "CORRUPTED": "腐化",
    "SOWN": "播种", "SOULS_POWER": "灵魂之力", "PERFECT_FIT": "完美契合",
    "SLITHER": "蛇行", "STEADY": "稳定", "SPIRAL": "涡旋", "VIGOROUS": "活力",
}


class EventPlan(AncientEvents):
    def __init__(self, room, event=None):
        self.setup_effects(room)
        if event is None:
            # Direct relic grants and saved removal rewards only need the deck operations.
            return
        self.event = event
        self.rng = room.run.event_rng(event.id, self.i, is_shared=event.is_shared)
        self.titles = {o.key: o.title for page in event.pages for o in page.options}
        self.choices = {}
        self.effects = {}
        build = getattr(self, "plan_" + event.class_name, None)
        if build:
            build()

    def setup_effects(self, room):
        self.room = room
        self.p = room.player
        self.i = room.i
        self.db = room.db
        self.ops = room.builder.ops
        self.step = room.step
        self.notes = []
        self.fixed = []
        self.pending = []

    def add(self, key, *effects, title=None):
        self.choices[key] = title or self.titles[key]
        self.effects[key] = effects

    def apply(self, key):
        if key not in self.effects:
            raise InvalidAction("此事件选项已变化，请重新选择。")
        for effect in self.effects[key]:
            if self.p.current_hp <= 0:
                break
            effect()
        self.finish_effects()

    def finish_effects(self):
        if self.notes:
            self.step["note"] = " · ".join(self.notes)
        if self.fixed:
            self.step["groups"].append(self.fixed)
        if self.pending:
            self.room.rewards(self.pending)

    def uncertain(self, why):
        self.room.estimate(why)

    def combat(self, encounter):
        describe_encounter(self.step, self.room.run, "ENCOUNTER." + encounter)
        # A reward offset cannot reconstruct the post-fight deck, health or inventory.
        self.step.update(incomplete=True, stop="事件战斗推演未完成。仅显示战前状态，后续牌表已停止推演。")

    def hp(self, amount):
        op = self.ops.heal if amount > 0 else self.ops.lose_hp
        return partial(op, self.i, abs(amount))

    def max_hp(self, amount):
        op = self.ops.gain_max_hp if amount > 0 else self.ops.lose_max_hp
        return partial(op, self.i, abs(amount))

    def gold(self, amount):
        op = self.ops.gain_gold if amount > 0 else self.ops.lose_gold
        return partial(op, self.i, abs(amount))

    def relic(self, name):
        return partial(self.ops.obtain_relic, self.i, self.db.relics.get(name).id)

    def random_relic(self):
        drawn = self.room.builder.relic_factory.pull_next_relic_from_front(self.i)
        self.relic(drawn.id)()

    def potion(self, uniform=False):
        if uniform:
            options = self.db.potions.options_for(self.p.character, self.p.unlocked_epochs)
            potion = self.p.rewards_rng.next_item(options)
        else:
            potion = self.room.builder.potion_factory.create_random_potion_out_of_combat(self.i)
        self.pending.append(PotionRewardSpec(self.i, potion.id))

    def add_card(self, name, props=None):
        return partial(self.give, CardInstance(self.db.cards.get(name).id, props=props or {}))

    def give(self, instance):
        result = self.ops.add_card_to_deck(self.i, instance).card
        self.show_fixed_card(result)

    def show_fixed_card(self, result):
        meta = self.db.cards.get(result.id)
        self.fixed.append(dict(id=meta.id, title=self.db.cards.title(meta), type=meta.type,
                               rarity=meta.rarity, upgraded=result.upgraded, fixed=True))

    def display(self, card):
        return self.db.cards.title(card.id) + ("+" if card.upgraded else "")

    def eligible(self, method, kind=None):
        for i, card in enumerate(self.p.deck):
            meta = self.db.cards.get(card.id)
            if kind and kind != meta.type:
                continue
            if method == "upgrade":
                ok = card.upgrade_level < meta.max_upgrade_level
            elif method in ("remove", "transform", "basic", "Strike", "Defend"):
                ok = is_removable(meta, card)
                if method not in ("remove", "transform"):
                    ok = ok and meta.rarity == "Basic" and (method == "basic" or method in tags(meta, card))
            else:
                ok = can_enchant(meta, card, method)
                if method in ("CORRUPTED", "VIGOROUS", "SHARP"):
                    ok = ok and meta.type == "Attack"
                if method == "SLITHER":
                    ok = ok and meta.class_name not in ENERGY_X
            if ok:
                yield i

    def target(self, method, count=1, *, kind=None, amount=1, into=None, slot="targets"):
        return partial(self.select, method, count, kind, amount, into, slot)

    def choose_targets(self, valid, count, slot, name, *, optional=False):
        valid = list(valid)
        take = min(count, len(valid))
        if not take:
            self.notes.append("牌组无可用目标")
            return []
        picks = self.room.action.get(slot, [] if optional else valid[:take])
        if (not isinstance(picks, list) or len(picks) > take or (not optional and len(picks) != take) or
                any(type(i) is not int or i not in valid for i in picks) or len(set(picks)) != len(picks)):
            raise InvalidAction("目标牌已变化，请按当前牌组重新选择。")
        options = [{"id": i, "title": self.display(self.p.deck[i])} for i in valid]
        self.step.setdefault("selections", []).append(
            dict(slot=slot, title=name, options=options, picked=picks, limit=take, optional=optional))
        return [self.p.deck[i] for i in picks]

    def select(self, method, count, kind, amount, into, slot):
        name = {"upgrade": "升级", "transform": "变化", "basic": "变化",
                "remove": "移除", "Strike": "融合", "Defend": "融合"}.get(method)
        if not name:
            name = ENCHANT_NAMES[method] + (str(amount) if amount > 1 else "")
        chosen = self.choose_targets(self.eligible(method, kind), count, slot, name)
        for card in chosen:
            if method == "upgrade":
                self.ops.upgrade_card(card)
            elif method in ("transform", "basic"):
                replacement = self.db.cards.get(into) if into else self.transform_result(card)
                self.ops.remove_card_from_deck(self.i, card)
                self.give(CardInstance(replacement.id))
            elif method in ("remove", "Strike", "Defend"):
                self.ops.remove_card_from_deck(self.i, card)
            else:
                card.enchantment_id = "ENCHANTMENT." + method
                card.enchantment_amount = amount

    def transform_result(self, card, rng=None):
        # CardFactory.GetDefaultTransformationOptions uses the original pool,
        # including off-character cards, and excludes the original model id.
        meta = self.db.cards.get(card.id)
        pool = "Colorless"
        if meta.rarity in ("Curse", "Status"):
            pool = meta.rarity
        elif meta.rarity not in ("Ancient", "Token", "Event") and meta.type != "Quest":
            for name in self.db.pools.index["characters"]:
                if meta.class_name in self.db.pools.raw_pool("characters", name):
                    pool = name
                    break
        options = CardCreationOptions.for_noncombat([pool])
        candidates = self.room.builder.card_factory.possible_cards(self.i, options)
        return (rng or self.rng).next_item(c for c in candidates if c.id != meta.id and
                                          (pool in ("Curse", "Status") or c.is_reward_rarity))

    def upgrade_random(self, number=1):
        upgraded = self.ops.upgrade_random_cards(self.i, self.rng, number, stable=True)
        if upgraded:
            self.notes.append("升级 " + "、".join(map(self.display, upgraded)))

    def reward(self, options, count=3, *, upgraded=False, required=False, immediate=False):
        cards = self.room.builder.card_factory.create_for_reward(self.i, options, count)
        if immediate:
            for option in cards:
                self.give(card_instance_from_option(option))
            return
        if upgraded:
            cards = [replace(c, upgraded=True) for c in cards]
        if required:
            self.step["requiredPick"] = True
        self.pending.append(CardRewardSpec(self.i, options, count, cards=cards))

    def plan_SelfHelpBook(self):
        for key, kind, enchant in (("READ_THE_BACK", "Attack", "SHARP"),
                                   ("READ_PASSAGE", "Skill", "NIMBLE"),
                                   ("READ_ENTIRE_BOOK", "Power", "SWIFT")):
            if list(self.eligible(enchant, kind)):
                self.add(key, self.target(enchant, kind=kind, amount=2),
                         title=self.titles[key] + " · " + ENCHANT_NAMES[enchant] + "2")
        if not self.choices:
            self.add("NO_OPTIONS")

    def plan_Symbiote(self):
        if list(self.eligible("CORRUPTED")):
            self.add("APPROACH", self.target("CORRUPTED"), title="靠近 · 腐化")
        self.add("KILL_WITH_FIRE", self.target("transform"), title="用火烧杀 · 变化")

    def plan_SpiritGrafter(self):
        self.add("LET_IT_IN", self.hp(25), self.add_card("Metamorphosis"))
        self.add("REJECTION", self.target("upgrade"), self.hp(-10))

    def plan_Amalgamator(self):
        for tag in ("Strike", "Defend"):
            if len(list(self.eligible(tag))) >= 2:
                self.add("COMBINE_" + tag.upper() + "S", self.target(tag, 2), self.add_card("Ultimate" + tag))

    def plan_AromaOfChaos(self):
        self.add("LET_GO", self.target("transform"))
        self.add("MAINTAIN_CONTROL", self.target("upgrade"))

    def plan_DoorsOfLightAndDark(self):
        self.add("LIGHT", partial(self.upgrade_random, 2))
        self.add("DARK", self.target("remove"))

    def plan_FieldOfManSizedHoles(self):
        self.add("RESIST", self.target("remove", 2), self.add_card("Normality"))
        self.add("ENTER_YOUR_HOLE", self.target("PERFECT_FIT"))

    def plan_GraveOfTheForgotten(self):
        if list(self.eligible("SOULS_POWER")):
            self.add("CONFRONT", self.add_card("Decay"), self.target("SOULS_POWER"))
        self.add("ACCEPT", self.relic("ForgottenSoul"))

    def plan_LuminousChoir(self):
        price = 149 - self.rng.next_int(0, 50)
        self.add("REACH_INTO_THE_FLESH", self.target("remove", 2), self.add_card("SporeMind"))
        if self.p.gold >= price:
            self.add("OFFER_TRIBUTE", self.gold(-price), self.random_relic)

    def plan_MorphicGrove(self):
        self.add("GROUP", self.gold(-self.p.gold), self.target("transform", 2))
        self.add("LONER", self.max_hp(5))

    def plan_SapphireSeed(self):
        self.add("EAT", self.hp(9), self.target("upgrade"))
        self.add("PLANT", self.target("SOWN"))

    def plan_SpiralingWhirlpool(self):
        self.add("OBSERVE", self.target("SPIRAL"))
        self.add("DRINK", self.hp(self.p.max_hp * 33 // 100))

    def plan_SunkenStatue(self):
        self.add("GRAB_SWORD", self.relic("SwordOfStone"))
        self.add("DIVE_INTO_WATER", self.gold(111 + self.rng.next_int(-10, 11)), self.hp(-7))

    def plan_TeaMaster(self):
        if self.p.gold >= 50:
            self.add("BONE_TEA", self.gold(-50), self.relic("BoneTea"))
        if self.p.gold >= 150:
            self.add("EMBER_TEA", self.gold(-150), self.relic("EmberTea"))
        self.add("TEA_OF_DISCOURTESY", self.relic("TeaOfDiscourtesy"))

    def plan_WaterloggedScriptorium(self):
        self.add("BLOODY_INK", self.max_hp(6))
        if self.p.gold >= 55:
            self.add("TENTACLE_QUILL", self.gold(-55), self.target("STEADY"))
        if self.p.gold >= 99:
            self.add("PRICKLY_SPONGE", self.gold(-99), self.target("STEADY", 2))

    def plan_Wellspring(self):
        self.add("BOTTLE", partial(self.potion, True))
        self.add("BATHE", self.target("remove"), self.add_card("Guilty"))

    def plan_WhisperingHollow(self):
        price = 35 + self.rng.next_int(-9, 10)
        self.add("GOLD", self.gold(-price), self.potion, self.potion)
        self.add("HUG", self.target("transform"), self.hp(-9))

    def plan_WoodCarvings(self):
        self.add("BIRD", self.target("basic", into="Peck"))
        if list(self.eligible("SLITHER")):
            self.add("SNAKE", self.target("SLITHER"))
        self.add("TORUS", self.target("basic", into="ToricToughness"))

    def plan_ZenWeaver(self):
        if self.p.gold >= 50:
            self.add("BREATHING_TECHNIQUES", self.gold(-50), self.add_card("Enlightenment"), self.add_card("Enlightenment"))
        if self.p.gold >= 125:
            self.add("EMOTIONAL_AWARENESS", self.gold(-125), self.target("remove"))
        if self.p.gold >= 250:
            self.add("ARACHNID_ACUPUNCTURE", self.gold(-250), self.target("remove", 2))

    def plan_BrainLeech(self):
        options = CardCreationOptions.for_noncombat([self.p.character])
        colorless = CardCreationOptions.for_noncombat(["Colorless"]).with_flags(
            "NoRarityModification", "NoCardPoolModifications")
        self.add("SHARE_KNOWLEDGE", partial(self.reward, options, 5, required=True))
        self.add("RIP", self.hp(-5), partial(self.reward, colorless))

    def plan_InfestedAutomaton(self):
        options = CardCreationOptions.for_noncombat([self.p.character])
        power = options.with_filter(lambda c: c.type == "Power")
        free = options.with_filter(lambda c: c.class_name in ZERO_COST).with_flags("NoCardPoolModifications")
        self.add("STUDY", partial(self.reward, power, 1, immediate=True))
        self.add("TOUCH_CORE", partial(self.reward, free, 1, immediate=True))


    def plan_ColossalFlower(self):
        # Final outcomes of the two successive ReachDeeper prompts.
        self.add("EXTRACT_CURRENT_PRIZE_1", self.gold(35), title="直接摘取 · 35 金")
        self.add("EXTRACT_CURRENT_PRIZE_2", self.hp(-5), self.gold(75), title="深入一次 · 75 金")
        self.add("EXTRACT_INSTEAD", self.hp(-11), self.gold(135), title="深入两次 · 135 金")
        self.add("POLLINOUS_CORE", self.hp(-18), self.relic("PollinousCore"))

    def plan_AbyssalBaths(self):
        self.add("ABSTAIN", self.hp(10))
        hp = self.p.current_hp
        for n in range(1, 65):
            hp -= n  # gain 2 max HP and heal 2 before taking 3, 4, ... damage
            key = "IMMERSE" if n == 1 else f"LINGER_{n-1}"
            self.add(key, self.max_hp(2*n), self.hp(-(n*(n+5)//2)),
                     title=f"浸泡 {n} 次 · 上限 +{2*n}，生命 −{n*(n+1)//2}")
            if hp <= 0:
                break

    def plan_SlipperyBridge(self):
        available = list(self.eligible("remove"))
        if not available:
            return
        pool = [i for i in available if self.db.cards.get(self.p.deck[i].id).rarity != "Basic"]
        skipped = set()
        loss = 0
        for n in range(64):
            pick = self.rng.next_item(pool or available)
            card = self.p.deck[pick]
            label = ("直接通过" if not n else f"坚持 {n} 次，失去 {loss} 生命")
            self.add("OVERCOME" if not n else f"HOLD_ON_{n}", self.hp(-loss),
                     partial(self.ops.remove_card_from_deck, self.i, card),
                     title=f"{label} · 移除{self.display(card)}")
            loss += 3 + n
            if loss >= self.p.current_hp:
                break
            skipped.add(pick)
            pool = [i for i in available if i not in skipped and self.p.deck[i].id != card.id]

    def plan_TabletOfTruth(self):
        self.add("SMASH", self.hp(20))
        losses = [3, 6, 12, 24, self.p.max_hp - 46]
        for n in range(1, 6):
            amount = sum(losses[:n])
            if amount >= self.p.max_hp or losses[n-1] <= 0:
                break
            self.add(f"DECIPHER_{n}", self.max_hp(-amount),
                     partial(self.decipher, n), title=f"解读 {n} 次 · 上限 −{amount}")

    def decipher(self, times):
        for n in range(times):
            valid = list(self.eligible("upgrade"))
            if not valid:
                break
            for i in (valid if n == 4 else [self.rng.next_item(valid)]):
                self.ops.upgrade_card(self.p.deck[i])
                self.notes.append("升级 " + self.display(self.p.deck[i]))

    def plan_DollRoom(self):
        dolls = ["DaughterOfTheWind", "MrStruggles", "BingBong"]
        random_doll = copy.deepcopy(self.rng).next_item(dolls)
        self.add("RANDOM", self.relic(random_doll),
                 title="随机 · " + self.db.relics.get(random_doll).title)
        # DollChoice.CompareTo compares the relic models. RANDOM uses the original order.
        ordered = shuffle(sorted(dolls, key=lambda name: self.db.relics.get(name).id), self.rng)
        for key, count, loss in (("TAKE_SOME_TIME", 2, 5), ("EXAMINE", 3, 15)):
            for n, doll in enumerate(ordered[:count]):
                self.add(f"{key}_{n}", self.hp(-loss), self.relic(doll),
                         title=f"{self.titles[key]} · {self.db.relics.get(doll).title}")

    def plan_JungleMazeAdventure(self):
        solo = int(150 + self.rng.next_float_range(-15, 15))
        team = int(50 + self.rng.next_float_range(-15, 15))
        self.add("SOLO_QUEST", self.hp(-18), self.gold(solo))
        self.add("JOIN_FORCES", self.gold(team))

    def plan_Reflections(self):
        self.add("TOUCH_A_MIRROR", partial(self.downgrade, 2), self.mirror_upgrades)
        self.add("SHATTER", self.duplicate_deck, self.add_card("BadLuck"))

    def downgrade(self, count):
        valid = [i for i, card in enumerate(self.p.deck) if card.upgraded]
        for _ in range(min(count, len(valid))):
            index = self.rng.next_item(valid)
            valid.remove(index)
            card = self.p.deck[index]
            card.upgrade_level = 0
            self.notes.append("降级 " + self.display(card))

    def mirror_upgrades(self):
        valid = list(self.eligible("upgrade"))
        for _ in range(min(4, len(valid))):
            index = self.rng.next_item(valid)
            valid.remove(index)
            card = self.p.deck[index]
            self.ops.upgrade_card(card)
            self.notes.append("升级 " + self.display(card))

    def duplicate_deck(self):
        for card in list(self.p.deck):
            self.ops.add_card_to_deck(self.i, copy.deepcopy(card))
        self.notes.append("复制原牌组")

    def plan_RoundTeaParty(self):
        self.add("ENJOY_TEA", self.relic("RoyalPoison"), self.hp(self.p.max_hp))
        self.add("PICK_FIGHT", self.hp(-11), self.random_relic)

    def plan_StoneOfAllTime(self):
        if self.p.potions:
            potion = self.rng.next_item(self.p.potions)
            self.add("LIFT", partial(self.p.potions.remove, potion), self.max_hp(10),
                     title=f"举起 · 失去{self.db.potions.get(potion.id).title}")
        if list(self.eligible("VIGOROUS")):
            self.add("PUSH", self.hp(-6), self.target("VIGOROUS", amount=8))

    def plan_RanwidTheElder(self):
        if self.p.potions:
            potion = self.rng.next_item(self.p.potions)
            self.add("POTION", partial(self.p.potions.remove, potion), self.random_relic,
                     title="交出" + self.db.potions.get(potion.id).title)
        if self.p.gold >= 100:
            self.add("GOLD", self.gold(-100), self.random_relic, title="支付 100 金")
        valid = tradable_relics(self.p, self.db.relics)
        if valid:
            relic = self.rng.next_item(valid)
            self.add("RELIC", partial(self.p.relics.remove, relic), self.random_relic, self.random_relic,
                     title="交出" + self.db.relics.get(relic.id).title)

    def plan_RelicTrader(self):
        valid = tradable_relics(self.p, self.db.relics)
        owned = shuffle(sorted(valid, key=lambda r: r.id), self.rng)[:3]
        for i, old in enumerate(owned):
            self.add(("TOP", "MIDDLE", "BOTTOM")[i], partial(self.trade, old, i),
                     title="交换" + self.db.relics.get(old.id).title)
        if not owned:
            self.add("PROCEED", title="离开")

    def trade(self, old, index):
        # CalculateVars only accesses the lazy NewRelics list when a trade exists.
        new = [self.room.builder.relic_factory.pull_next_relic_from_front(self.i) for _ in range(3)]
        self.notes.append("展示 " + "、".join(r.title for r in new))
        self.p.relics.remove(old)
        self.relic(new[index].id)()

    def plan_WelcomeToWongos(self):
        for key, price in (("BARGAIN_BIN", 100), ("FEATURED_ITEM", 200), ("MYSTERY_BOX", 300), ("LEAVE", 0)):
            if self.p.gold >= price:
                self.add(key, partial(self.wongo, key, price))

    def wongo(self, key, price):
        pull = self.room.builder.relic_factory.pull_next_relic_from_front
        def allowed(r):
            return r.is_allowed_in_shops
        featured = pull(self.i, rarity="Rare", filter_fn=allowed)
        self.notes.append("精选商品 " + featured.title)
        self.gold(-price)()
        if key == "LEAVE":
            self.downgrade(1)
            return
        if key == "BARGAIN_BIN":
            self.relic(pull(self.i, rarity="Common", filter_fn=allowed).id)()
        if key == "FEATURED_ITEM":
            self.relic(featured.id)()
        if key == "MYSTERY_BOX":
            self.relic("WongosMysteryTicket")()
        self.uncertain("缺少局外旺购积分，未计算徽章和延迟兑现。")

    def plan_TheFutureOfPotions(self):
        for i, potion in enumerate(self.p.potions[:3]):
            meta = self.db.potions.get(potion.id)
            rarity = {"Token": "Common", "Event": "Rare"}.get(meta.rarity, meta.rarity)
            kind = self.rng.next_item(["Attack", "Skill"] if rarity == "Common" else ["Attack", "Skill", "Power"])
            opts = CardCreationOptions.for_noncombat([self.p.character], uniform=True).with_flags(
                "NoRarityModification", "NoCardPoolModifications").with_filter(
                lambda c, r=rarity, k=kind: c.type == k and c.rarity == r)
            kind_name = {"Attack": "攻击", "Skill": "技能", "Power": "能力"}[kind]
            self.add(f"POTION_{i}", partial(self.p.potions.remove, potion),
                     partial(self.reward, opts, upgraded=True), title=f"{meta.title} → {kind_name}牌+")

    def plan_TrashHeap(self):
        relics = ["DarkstonePeriapt", "DreamCatcher", "HandDrill", "MawBank", "TheBoot"]
        cards = ["Caltrops", "Clash", "Distraction", "DualWield", "Entrench",
                 "HelloWorld", "Outmaneuver", "Rebound", "RipAndTear", "Stack"]
        self.add("DIVE_IN", self.hp(-8), self.relic(copy.deepcopy(self.rng).next_item(relics)))
        self.add("GRAB", self.gold(100), self.add_card(self.rng.next_item(cards)))

    def plan_Trial(self):
        which = self.rng.next_int(0, 3)
        if which == 0:
            self.add("GUILTY", self.add_card("Regret"), self.random_relic, self.random_relic, title="商人 · 有罪")
            self.add("INNOCENT", self.add_card("Shame"), self.target("upgrade", 2), title="商人 · 无罪")
        elif which == 1:
            self.add("GUILTY", self.hp(10), title="贵族 · 有罪")
            self.add("INNOCENT", self.add_card("Regret"), self.gold(300), title="贵族 · 无罪")
        else:
            offer = partial(self.reward, CardCreationOptions.for_noncombat([self.p.character]))
            self.add("GUILTY", self.add_card("Doubt"), offer, offer, title="路人 · 有罪")
            self.add("INNOCENT", self.add_card("Doubt"), self.target("transform", 2), title="路人 · 无罪")

    def plan_TinkerTime(self):
        riders = {"ATTACK": ["SAPPING", "VIOLENCE", "CHOKING"],
                  "SKILL": ["ENERGIZED", "WISDOM", "CHAOS"],
                  "POWER": ["EXPERTISE", "CURIOUS", "IMPROVEMENT"]}
        for kind in shuffle(riders, self.rng)[:2]:
            for rider in shuffle(riders[kind], copy.deepcopy(self.rng))[:2]:
                props = {"TinkerTimeType": kind, "TinkerTimeRider": rider}
                self.add(f"{kind}_{rider}", self.add_card("MadScience", props),
                         title=self.titles[kind] + " · " + self.titles[rider])

    def plan_TheArchitect(self):
        # Dialogue and score animations use only the event-local RNG.
        self.add("PROCEED", self.finish_run, title="结束本局")

    def finish_run(self):
        self.step["runEnded"] = True
        self.notes.append("建筑师对话结束，本局胜利，无后续牌表。")

    def plan_EndlessConveyor(self):
        # Every reachable prefix is a complete choice (take N dishes and leave).
        # Effects such as transformations consume the SAME stream as the next dish.
        self.add("OBSERVE_CHEF", partial(self.conveyor, 0))
        memo = {id(table): table for table in vars(self.db).values()}
        preview = copy.deepcopy(self, memo)
        last = None
        for n in range(1, 49):
            if preview.p.gold < 40:
                break
            last = preview.roll_dish(n, last)
            title = self.titles[last].removeprefix("从传送带上拿份")
            self.add(f"GRAB_{n}", partial(self.conveyor, n), title=f"拿 {n} 份 · {title}")
            try:
                preview.eat_dish(last, n)
            except (RuntimeError, ValueError, KeyError):
                # Do not discard earlier prefixes if a later pickup has an unsupported hook.
                break

    def roll_dish(self, n, last):
        if n % 5 == 0:
            return "SEAPUNK_SALAD"
        dishes = [("CAVIAR", 6), ("SPICY_SNAPPY", 3), ("JELLY_LIVER", 3), ("FRIED_EEL", 3)]
        if len(self.p.potions) < self.p.max_potion_slots:
            dishes.append(("SUSPICIOUS_CONDIMENT", 3))
        if self.p.current_hp < self.p.max_hp:
            dishes.append(("CLAM_ROLL", 6))
        if n > 1:
            dishes.append(("GOLDEN_FYSH", 1))
        candidates = [(key, weight) for key, weight in dishes if key != last]
        roll = f32(self.rng.next_float() * sum(weight for _, weight in candidates))
        for key, weight in candidates:
            if roll < weight:
                return key
            roll -= weight
        return candidates[-1][0]

    def conveyor(self, count):
        dish = self.roll_dish(1, None)
        if not count:
            self.upgrade_one()
            return
        for n in range(1, count + 1):
            if self.p.gold < 40:
                raise InvalidAction("金币不足，无法继续取餐。")
            self.notes.append(self.titles[dish].removeprefix("从传送带上拿份"))
            self.eat_dish(dish, n)
            dish = self.roll_dish(n + 1, dish)

    def upgrade_one(self):
        candidates = list(self.eligible("upgrade"))
        if candidates:
            card = self.p.deck[self.rng.next_item(candidates)]
            self.ops.upgrade_card(card)
            self.notes.append("升级 " + self.display(card))

    def eat_dish(self, dish, n):
        if dish == "GOLDEN_FYSH":
            self.gold(75)()
            return
        self.gold(-40)()
        if dish == "CAVIAR":
            self.max_hp(4)()
        elif dish == "SPICY_SNAPPY":
            self.upgrade_one()
        elif dish == "JELLY_LIVER":
            self.target("transform", slot=f"dish_{n}")()
        elif dish == "FRIED_EEL":
            self.reward(CardCreationOptions.for_noncombat(["Colorless"]), 1, immediate=True)
        elif dish == "CLAM_ROLL":
            self.hp(10)()
        elif dish == "SEAPUNK_SALAD":
            self.add_card("FeedingFrenzy")()
        elif dish == "SUSPICIOUS_CONDIMENT":
            self.potion(uniform=True)

    def plan_DenseVegetation(self):
        self.add("TRUDGE_ON", self.hp(-8), self.gold(self.rng.next_int(61, 100)))
        self.add("REST", self.mimic_rest_heal, partial(self.combat, "DENSE_VEGETATION_EVENT_ENCOUNTER"))

    def mimic_rest_heal(self):
        # HealRestSiteOption.ExecuteRestSiteHeal(isMimicked: true). The game
        # truncates fractional HP and applies Stone Humidifier after healing.
        before = self.p.current_hp
        amount = self.p.max_hp * 3 // 10
        if self.p.has_relic("REGAL_PILLOW"):
            amount += 15
        if self.room.run.modifier_instance("NIGHT_TERRORS"):
            amount = self.p.max_hp  # No max-HP penalty on mimicked rests.
        self.ops.heal(self.i, amount)
        if self.p.has_relic("STONE_HUMIDIFIER"):
            self.ops.gain_max_hp(self.i, 5)
        self.notes.append(f"战前休息回复 {self.p.current_hp - before} 点生命，"
                          f"当前生命 {self.p.current_hp}/{self.p.max_hp}")

    def plan_PunchOff(self):
        def nab():
            relic = self.room.builder.relic_factory.pull_next_relic_from_front(self.i)
            self.pending.append(RelicRewardSpec(self.i, relic.id))
        self.add("NAB", self.add_card("Injury"), nab)
        self.add("I_CAN_TAKE_THEM", partial(self.combat, "PUNCH_OFF_EVENT_ENCOUNTER"))

    def plan_TheLanternKey(self):
        self.add("RETURN_THE_KEY", self.gold(100))
        self.add("KEEP_THE_KEY", partial(self.combat, "MYSTERIOUS_KNIGHT_EVENT_ENCOUNTER"))

    def plan_BattlewornDummy(self):
        for level in (1, 2, 3):
            self.add(f"SETTING_{level}", partial(self.combat, f"BATTLEWORN_DUMMY_EVENT_V{level}_ENCOUNTER"))

    def plan_CrystalSphere(self):
        cost = 50 + self.rng.next_int(1, 50)
        future = partial(self.uncertain, "水晶球翻牌取决于小游戏操作，未计入翻牌奖励。")
        if self.p.gold >= cost:
            self.add("UNCOVER_FUTURE", self.gold(-cost), future, title=f"支付 {cost} 金 · 占卜 3 次")
        self.add("PAYMENT_PLAN", self.add_card("Debt"), future)

    def plan_FakeMerchant(self):
        self.add("LEAVE", self.fake_stock, title="查看摊位")
        if any(p.id == "POTION.FOUL_POTION" for p in self.p.potions):
            self.add("FIGHT", self.fake_stock, partial(self.combat, "FAKE_MERCHANT_EVENT_ENCOUNTER"),
                     title="投掷恶臭药水")

    def fake_stock(self):
        stock = shuffle(["FakeAnchor", "FakeBloodVial", "FakeHappyFlower",
                         "FakeLeesWaffle", "FakeMango", "FakeOrichalcum",
                         "FakeSneckoEye", "FakeStrikeDummy", "FakeVenerableTeaSet"], self.rng)[:6]
        offers = {}
        for item in stock:
            relic = self.db.relics.get(item)
            price = ShopInventoryBuilder.relic_price_base(self.p.shops_rng, relic)
            offers["fake/" + str(len(offers))] = relic, price
        self.step["bought"] = []
        buys = self.room.action.get("buys", [])
        if not isinstance(buys, list) or len(buys) > 6:
            raise InvalidAction("假商人最多出售六件商品。")
        for code in buys:
            if not isinstance(code, str) or code not in offers:
                raise InvalidAction("该商品已售出或不存在。")
            relic, base = offers.pop(code)
            price = self.room.hooks.modify_merchant_price(self.i, base)
            if price > self.p.gold:
                raise InvalidAction("金币不足。")
            self.gold(-price)()
            self.relic(relic.id)()
            self.room.hooks.after_item_purchased(self.i, price)
            self.step["bought"].append(relic.title)
        for code, (relic, base) in offers.items():
            self.step["relics"].append(dict(id=relic.id, title=relic.title, buy=code,
                price=self.room.hooks.modify_merchant_price(self.i, base)))

    def plan_WarHistorianRepy(self):
        if not self.p.has_card("LANTERN_KEY"):
            self.add("NO_KEY", partial(self.uncertain, "未确定队友持有的灯火钥匙。"), title="由队友解锁")
            return
        def unlock():
            self.ops.remove_card_from_deck(self.i, self.p.card("LANTERN_KEY"))
        def chest():
            self.potion()
            self.potion()
            for _ in range(2):
                relic = self.room.builder.relic_factory.pull_next_relic_from_front(self.i)
                self.pending.append(RelicRewardSpec(self.i, relic.id))
        self.add("UNLOCK_CAGE", unlock, self.relic("HistoryCourse"))
        self.add("UNLOCK_CHEST", unlock, chest)

