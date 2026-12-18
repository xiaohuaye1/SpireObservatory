"""EventPlan contracts for the bundled multiplayer snapshot, isolated per choice."""
import copy
import unittest

from sts2 import RunView
from sts2.event_effects import EventPlan, InvalidAction
from sts2.event_runtime import EventRuntime
from sts2.mapgen import UnknownOdds
from sts2.modelrules import tradable_relics
from sts2.routes import _Branch, _Room, _tables
from sts2.runview import CardInstance, PotionInstance, RelicInstance

from .helpers import load_fixture


class EventPlanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        save, _, _ = load_fixture()
        cls.db = _tables()
        cls.initial = RunView.from_save(save)
        player = cls.initial.local_player
        # Keep room for healing and enough gold to exercise optional purchases.
        player.gold = 400
        player.max_hp = 100
        player.current_hp = 50

    def play(self, name, choice, *, event=0, rewards=0, shops=0, transformations=0,
             seed=None, action=None, setup=None):
        """Build the actual route room. Check all player streams before and after applying."""
        run = copy.deepcopy(self.initial)
        if seed is not None:
            run.seed = seed
        if setup:
            setup(run)
        p = run.local_player
        step = dict(room="event", groups=[], potions=[], relics=[])
        room = _Room(_Branch(run, UnknownOdds(), "monster"), self.db, step, action or {})
        streams = (p.rewards_rng, p.shops_rng, p.transformations_rng)
        before = [rng.copy() for rng in streams]
        plan = EventPlan(room, self.db.events.get(name))
        self.assertEqual([rng.state() for rng in streams], [rng.state() for rng in before])
        self.assertIn(choice, plan.choices)
        self.assertTrue(plan.choices[choice])
        plan.apply(choice)
        # Some plans precompute several alternatives from one local event stream.
        # This counter includes enumeration, never the draws on private copies.
        self.assertEqual(plan.rng.counter, event)
        for stream, start, draws in zip(streams, before, (rewards, shops, transformations)):
            self.assertEqual(stream.counter - start.counter, draws)
            self.assertEqual(stream.state(), start.skip(draws).state())
        return plan

    def test_coverage_matches_event_database_and_named_tests(self):
        classes = {name.removeprefix("plan_") for name in dir(EventPlan) if name.startswith("plan_")}
        handlers = {e.class_name for e in self.db.events.events
                    if e.entry in EventRuntime.supported_entries()}
        special = {"ColorfulPhilosophers", "RoomFullOfCheese"}
        self.assertEqual((len(classes), len(handlers)), (54, 10))
        for name in classes:
            self.assertTrue(callable(getattr(self, "test_" + name, None)), name)
        covered = classes | handlers | special
        all_names = {e.class_name for e in self.db.events.events}
        self.assertEqual((len(covered), len(all_names)), (66, 68))
        self.assertEqual(all_names - covered, {"DeprecatedAncientEvent", "DeprecatedEvent"})

    def test_EndlessConveyor(self):
        observe = self.play("EndlessConveyor", "OBSERVE_CHEF", event=2)
        self.assertEqual(observe.p.gold, 400)
        self.assertEqual(sum(c.upgraded for c in observe.p.deck), 4)
        meal = self.play("EndlessConveyor", "GRAB_6", event=8, rewards=2)
        self.assertEqual(set(meal.choices), {"OBSERVE_CHEF"} | {f"GRAB_{n}" for n in range(1, 11)})
        self.assertEqual((meal.p.gold, meal.p.current_hp, meal.p.max_hp), (160, 64, 104))
        self.assertEqual([c["id"] for c in meal.fixed],
                         ["CARD.SHOCKWAVE", "CARD.FEEDING_FRENZY", "CARD.BURY"])
        self.assertEqual(meal.step["selections"][0]["slot"], "dish_6")
        self.assertEqual(len(meal.p.deck), 24)
        self.assertIn("海洋混混沙拉", meal.choices["GRAB_10"])

    def test_conveyor_open_slots_and_free_golden_fysh(self):
        for seed, gold, count in ((1, 320, 10), (2, 435, 12)):
            with self.subTest(seed=seed):
                meal = self.play("EndlessConveyor", "GRAB_2", event=3, rewards=1, seed=seed,
                                 setup=lambda r: r.local_player.potions.clear())
                self.assertEqual(meal.p.gold, gold)
                self.assertEqual(len(meal.choices), count + 1)
                self.assertEqual(meal.step["potions"][0]["id"], "POTION.ENERGY_POTION")
        poor = self.play("EndlessConveyor", "OBSERVE_CHEF", event=2,
                         setup=lambda r: setattr(r.local_player, "gold", 39))
        self.assertEqual(list(poor.choices), ["OBSERVE_CHEF"])

    def test_TheArchitect(self):
        end = self.play("TheArchitect", "PROCEED")
        self.assertEqual(list(end.choices), ["PROCEED"])
        self.assertTrue(end.step["runEnded"])
        self.assertNotIn("stop", end.step)
        self.assertEqual(end.step["groups"], [])

    def test_Neow(self):
        plan = self.play("Neow", "NEW_LEAF", event=17)
        self.assertEqual(list(plan.choices), ["NEW_LEAF", "GOLDEN_PEARL", "LARGE_CAPSULE"])
        self.assertEqual(plan.p.deck[-1].short_id, "DEVOUR_LIFE")
        self.assertEqual(plan.niche.counter, self.initial.run_rng("niche").counter + 1)
        gold = self.play("Neow", "GOLDEN_PEARL", event=17)
        self.assertEqual(gold.p.gold, 550)
        poultice = self.play("Neow", "LEAFY_POULTICE", seed=0, event=18, transformations=2)
        self.assertEqual((poultice.p.max_hp, len(poultice.fixed)), (88, 2))

    def test_neow_card_bundles_and_rare_pick(self):
        for index in (0, 1):
            boxes = self.play("Neow", "SCROLL_BOXES", seed=1, event=18, rewards=6, action={"bundle": index})
            groups = boxes.step["groups"]
            self.assertEqual(len({c["id"] for g in groups for c in g}), 6)
            self.assertEqual([c.id for c in boxes.p.deck[-3:]], [c["id"] for c in groups[index]])
            self.assertTrue(all(c.get("picked") for c in groups[index]))
        tablet = self.play("Neow", "HEFTY_TABLET", seed=5, event=18, rewards=3,
                           action={"picks": {"0": [2]}})
        self.assertEqual(tablet.p.deck[-2].id, tablet.step["groups"][0][2]["id"])
        self.assertEqual(tablet.p.deck[-1].short_id, "INJURY")

    def test_neow_modifier_openings(self):
        for name, draws, gained in (("DRAFT", 60, 10), ("SEALED_DECK", 60, 10), ("ALL_STAR", 5, 5),
                                    ("SPECIALIZED", 1, 5), ("INSANITY", 30, 30)):
            with self.subTest(name=name):
                plan = self.play("Neow", name, rewards=draws, setup=lambda r: r.add_modifier("MODIFIER." + name))
                self.assertEqual(list(plan.choices), [name])
                self.assertEqual(len(plan.p.deck), 22 + gained)

    def test_ancient_option_pools_and_pickups_in_both_modes(self):
        # Walk different event seeds against one cloned deck. Run each distinct
        # pickup at least once, including the two single-player Neow relics.
        counts = {"Neow": 30, "Orobas": 10, "Darv": 12, "Pael": 10, "Tanx": 10,
                  "Tezcatara": 10, "Vakuu": 10, "Nonupeipe": 10}
        for name, count in counts.items():
            seen = set()
            for solo in ([False, True] if name == "Neow" else [False]):
                run = copy.deepcopy(self.initial)
                if solo:
                    run.players = run.players[:1]
                for seed in range(64):
                    run.seed = seed
                    step = dict(room="event", groups=[], potions=[], relics=[])
                    room = _Room(_Branch(run, UnknownOdds(), "monster"), self.db, step, {})
                    event = self.db.events.get(name)
                    choices = EventPlan(room, event).choices
                    self.assertEqual(len(choices), 3, (name, seed))
                    if name == "Neow":
                        barred = {"MASSIVE_SCROLL"} if solo else {"WINGED_BOOTS", "SILVER_CRUCIBLE"}
                        self.assertFalse(barred.intersection(choices))
                    for key in choices.keys() - seen:
                        with self.subTest(name=name, seed=seed, choice=key):
                            branch = _Room(copy.deepcopy(room.branch), self.db, copy.deepcopy(step), {})
                            EventPlan(branch, event).apply(key)
                            self.assertTrue(branch.player.has_relic(key))
                            seen.add(key)
            self.assertEqual(len(seen), count, name)

    def test_Orobas(self):
        save, *_ = load_fixture()
        stats = save.history[1][0]["player_stats"][0]
        plan = self.play("Orobas", "GLASS_EYE", event=5, rewards=15,
                         setup=lambda r: r.local_player.rewards_rng.rewind(15))
        self.assertEqual(list(plan.choices), [o["TextKey"] for o in stats["ancient_choice"]])
        groups = plan.step["groups"]
        self.assertEqual([g[0]["rarity"] for g in groups], ["Common"] * 2 + ["Uncommon"] * 2 + ["Rare"])
        self.assertTrue(all(len(g) == 3 and not any(c["upgraded"] for c in g) for g in groups))
        # History records screens in claim order and puts a claimed card first.
        history = [o["card"]["id"] for o in stats["card_choices"]]
        self.assertCountEqual([sorted(c["id"] for c in g) for g in groups],
                              [sorted(history[i:i+3]) for i in range(0, 15, 3)])
        touch = self.play("Orobas", "TOUCH_OF_OROBAS", event=5)
        self.assertTrue(touch.p.has_relic("PHYLACTERY_UNBOUND"))
        self.assertFalse(touch.p.has_relic("BOUND_PHYLACTERY"))

    def test_orobas_sea_glass_and_transcendence(self):
        plan = self.play("Orobas", "SEA_GLASS", event=5, seed=3, rewards=15,
                         action={"picks": {"0": [0, 5, 14]}})
        cards, = plan.step["groups"]
        self.assertEqual([c["rarity"] for c in cards], ["Common"] * 5 + ["Uncommon"] * 5 + ["Rare"] * 5)
        self.assertEqual([c.id for c in plan.p.deck[-3:]], [cards[i]["id"] for i in (0, 5, 14)])
        tooth = self.play("Orobas", "ARCHAIC_TOOTH", event=5, seed=2)
        self.assertTrue(tooth.p.has_card("PROTECTOR"))
        self.assertFalse(tooth.p.has_card("UNLEASH"))
        pot = self.play("Orobas", "ALCHEMICAL_COFFER", event=5, seed=11)
        self.assertEqual(pot.p.max_potion_slots, self.initial.local_player.max_potion_slots + 4)
        self.assertEqual(pot.room.run.run_rng("combat_potion_generation").counter,
                         self.initial.run_rng("combat_potion_generation").counter + 8)

    def test_Pael(self):
        plan = self.play("Pael", "PAELS_TOOTH", seed=0, event=3)
        self.assertEqual(list(plan.choices), ["PAELS_TEARS", "PAELS_TOOTH", "PAELS_BLOOD"])
        self.assertEqual(len(plan.p.deck), 17)
        stored = plan.p.relic_prop("PAELS_TOOTH", "SerializableCards")
        self.assertEqual(len(stored), 5)
        start = plan.p.rewards_rng.counter
        plan.room.return_stored_card()
        self.assertEqual((len(stored), len(plan.p.deck), plan.p.rewards_rng.counter), (4, 18, start + 1))
        self.assertTrue(plan.p.deck[-1].upgraded)
        claw = self.play("Pael", "PAELS_CLAW", seed=2, event=3)
        self.assertEqual(sum(c.enchantment_id == "ENCHANTMENT.GOOPY" for c in claw.p.deck), 3)

    def test_Tanx(self):
        plan = self.play("Tanx", "TRI_BOOMERANG", seed=1, event=9)
        self.assertEqual(len(plan.choices), 3)
        self.assertEqual(sum(c.enchantment_id == "ENCHANTMENT.INSTINCT" for c in plan.p.deck), 3)
        claws = self.play("Tanx", "CLAWS", seed=2, event=9, action={"targets": [0, 1]})
        self.assertEqual([c.short_id for c in claws.p.deck[-2:]], ["MAUL", "MAUL"])

    def test_Tezcatara(self):
        plan = self.play("Tezcatara", "YUMMY_COOKIE", event=3)
        self.assertEqual(list(plan.choices), ["YUMMY_COOKIE", "TOASTY_MITTENS", "GOLDEN_COMPASS"])
        self.assertEqual(sum(c.upgraded for c in plan.p.deck), 7)
        compass = self.play("Tezcatara", "GOLDEN_COMPASS", event=3)
        self.assertIn("重建", compass.step["stop"])
        toy = self.play("Tezcatara", "TOY_BOX", seed=1, event=3, rewards=5)
        self.assertEqual(len(toy.step["relics"]), 5)

    def test_Vakuu(self):
        plan = self.play("Vakuu", "PRESERVED_FOG", event=7)
        self.assertEqual(list(plan.choices), ["FIDDLE", "PRESERVED_FOG", "LORDS_PARASOL"])
        self.assertEqual(len(plan.p.deck), 20)
        self.assertEqual(plan.p.deck[-1].short_id, "FOLLY")
        cape = self.play("Vakuu", "DISTINGUISHED_CAPE", seed=0, event=7)
        self.assertEqual(cape.niche.counter, self.initial.run_rng("niche").counter + 2)
        self.assertEqual([c.short_id for c in cape.p.deck[-3:]], ["APPARITION"] * 3)
        self.assertNotEqual(cape.p.deck[-4].id, cape.p.deck[-5].id)

    def test_Darv(self):
        tome = self.play("Darv", "DUSTY_TOME", event=22, rewards=1)
        self.assertEqual(list(tome.choices), ["PANDORAS_BOX", "RUNIC_PYRAMID", "DUSTY_TOME"])
        self.assertEqual(tome.p.deck[-1].short_id, "FORBIDDEN_GRIMOIRE")
        self.assertTrue(tome.p.deck[-1].upgraded)
        # Previewing the tome also consumes one Rewards draw when it isn't chosen.
        box = self.play("Darv", "PANDORAS_BOX", event=22, rewards=1)
        self.assertEqual(len(box.fixed), 7)
        self.assertEqual(box.niche.counter, self.initial.run_rng("niche").counter + 7)
        astro = self.play("Darv", "ASTROLABE", seed=2, event=22)
        self.assertEqual(len(astro.fixed), 3)
        self.assertTrue(all(c["upgraded"] for c in astro.fixed))
        bell = self.play("Darv", "CALLING_BELL", seed=1, event=22, rewards=1)
        self.assertEqual(len(bell.step["relics"]), 3)
        self.assertTrue(bell.p.has_card("CURSE_OF_THE_BELL"))

    def test_Nonupeipe(self):
        plan = self.play("Nonupeipe", "JEWELRY_BOX", event=9)
        self.assertEqual(list(plan.choices), ["BLESSED_ANTLER", "JEWELRY_BOX", "DIAMOND_DIADEM"])
        self.assertEqual(plan.p.deck[-1].short_id, "APOTHEOSIS")
        self.assertEqual(plan.step["groups"][0][0]["id"], "CARD.APOTHEOSIS")
        self.assertTrue(plan.step["groups"][0][0]["fixed"])
        bracelet = self.play("Nonupeipe", "BEAUTIFUL_BRACELET", seed=0, event=9)
        self.assertEqual(bracelet.niche.counter, self.initial.run_rng("niche").counter + 18)
        self.assertEqual(sum(c.enchantment_id == "ENCHANTMENT.SWIFT" for c in bracelet.p.deck), 4)

    def test_SelfHelpBook(self):
        plan = self.play("SelfHelpBook", "READ_PASSAGE", action={"targets": [4]})
        self.assertEqual(set(plan.choices), {"READ_THE_BACK", "READ_PASSAGE", "READ_ENTIRE_BOOK"})
        card = plan.p.deck[4]
        self.assertEqual((card.enchantment_id, card.enchantment_amount), ("ENCHANTMENT.NIMBLE", 2))
        self.assertEqual(plan.p.deck[3].enchantment_id, "ENCHANTMENT.SPIRAL")
        with self.assertRaises(InvalidAction):
            self.play("SelfHelpBook", "READ_PASSAGE", action={"targets": [3]})

    def test_Symbiote(self):
        plan = self.play("Symbiote", "KILL_WITH_FIRE", event=1)
        self.assertEqual(len(plan.p.deck), len(self.initial.local_player.deck))
        self.assertEqual(plan.p.deck[-1].short_id, "BORROWED_TIME")
        self.assertTrue(plan.step["groups"][0][0]["fixed"])
        other = self.play("Symbiote", "APPROACH")
        self.assertEqual(other.p.deck[0].enchantment_id, "ENCHANTMENT.CORRUPTED")

    def test_SpiritGrafter(self):
        accept = self.play("SpiritGrafter", "LET_IT_IN")
        self.assertEqual(accept.p.current_hp, 75)
        self.assertTrue(accept.p.has_card("METAMORPHOSIS"))
        reject = self.play("SpiritGrafter", "REJECTION", action={"targets": [2]})
        self.assertEqual(reject.p.current_hp, 40)
        self.assertTrue(reject.p.deck[2].upgraded)
        self.assertFalse(accept.p.deck[2].upgraded)

    def test_Amalgamator(self):
        plan = self.play("Amalgamator", "COMBINE_STRIKES")
        self.assertEqual(sum(c.short_id == "STRIKE_NECROBINDER" for c in plan.p.deck), 1)
        self.assertTrue(plan.p.has_card("ULTIMATE_STRIKE"))
        with self.assertRaises(InvalidAction):
            self.play("Amalgamator", "COMBINE_STRIKES", action={"targets": [0, 0]})

    def test_AromaOfChaos(self):
        plan = self.play("AromaOfChaos", "LET_GO", event=1)
        self.assertEqual(plan.p.deck[-1].short_id, "RATTLE")
        self.assertEqual(plan.step["selections"][0]["picked"], [0])

    def test_DoorsOfLightAndDark(self):
        plan = self.play("DoorsOfLightAndDark", "LIGHT", event=16)
        self.assertEqual([i for i, c in enumerate(plan.p.deck) if c.upgraded], [1, 3, 10, 12, 16])

    def test_FieldOfManSizedHoles(self):
        p = self.play("FieldOfManSizedHoles", "RESIST").p
        self.assertEqual(len(p.deck), len(self.initial.local_player.deck) - 1)
        self.assertTrue(p.has_card("NORMALITY"))

    def test_GraveOfTheForgotten(self):
        plan = self.play("GraveOfTheForgotten", "ACCEPT")
        self.assertTrue(plan.p.has_relic("FORGOTTEN_SOUL"))
        self.assertNotIn("CONFRONT", plan.choices)

    def test_LuminousChoir(self):
        plan = self.play("LuminousChoir", "OFFER_TRIBUTE", event=1, rewards=1)
        self.assertEqual(plan.p.gold, 271)
        self.assertTrue(plan.p.has_relic("BLOOD_VIAL"))

    def test_MorphicGrove(self):
        plan = self.play("MorphicGrove", "GROUP", event=2)
        self.assertEqual(plan.p.gold, 0)
        self.assertEqual([c.short_id for c in plan.p.deck[-2:]], ["OBLIVION", "FETCH"])

    def test_SapphireSeed(self):
        plan = self.play("SapphireSeed", "EAT")
        self.assertEqual(plan.p.current_hp, 59)
        self.assertTrue(plan.p.deck[0].upgraded)

    def test_SpiralingWhirlpool(self):
        plan = self.play("SpiralingWhirlpool", "OBSERVE")
        self.assertEqual(plan.p.deck[0].enchantment_id, "ENCHANTMENT.SPIRAL")
        self.assertEqual(self.play("SpiralingWhirlpool", "DRINK").p.current_hp, 83)

    def test_SunkenStatue(self):
        dive = self.play("SunkenStatue", "DIVE_INTO_WATER", event=1)
        self.assertEqual((dive.p.gold, dive.p.current_hp), (516, 43))
        self.assertTrue(self.play("SunkenStatue", "GRAB_SWORD", event=1).p.has_relic("SWORD_OF_STONE"))

    def test_TeaMaster(self):
        plan = self.play("TeaMaster", "EMBER_TEA")
        self.assertEqual(plan.p.gold, 250)
        self.assertTrue(plan.p.has_relic("EMBER_TEA"))
        low = self.play("TeaMaster", "BONE_TEA", setup=lambda r: setattr(r.local_player, "gold", 50))
        self.assertNotIn("EMBER_TEA", low.choices)
        self.assertEqual(low.p.gold, 0)

    def test_WaterloggedScriptorium(self):
        plan = self.play("WaterloggedScriptorium", "PRICKLY_SPONGE")
        self.assertEqual(plan.p.gold, 301)
        self.assertEqual(sum(c.enchantment_id == "ENCHANTMENT.STEADY" for c in plan.p.deck), 2)

    def test_Wellspring(self):
        plan = self.play("Wellspring", "BOTTLE", rewards=1)
        self.assertEqual([o["id"] for o in plan.step["potions"]], ["POTION.ENERGY_POTION"])
        self.assertEqual(plan.p.potions, self.initial.local_player.potions)

    def test_WhisperingHollow(self):
        plan = self.play("WhisperingHollow", "GOLD", event=1, rewards=4)
        self.assertEqual(plan.p.gold, 359)
        self.assertEqual([o["id"] for o in plan.step["potions"]],
                         ["POTION.RADIANT_TINCTURE", "POTION.SNECKO_OIL"])

    def test_WoodCarvings(self):
        plan = self.play("WoodCarvings", "BIRD")
        self.assertEqual(len(plan.p.deck), len(self.initial.local_player.deck))
        self.assertEqual(plan.p.deck[-1].short_id, "PECK")

    def test_ZenWeaver(self):
        plan = self.play("ZenWeaver", "BREATHING_TECHNIQUES")
        self.assertEqual(plan.p.gold, 350)
        self.assertEqual([c.short_id for c in plan.p.deck[-2:]], ["ENLIGHTENMENT"] * 2)

    def test_BrainLeech(self):
        plan = self.play("BrainLeech", "SHARE_KNOWLEDGE", rewards=10, action={"picks": {"0": [2]}})
        self.assertEqual(len(plan.step["groups"][0]), 5)
        self.assertTrue(plan.step["groups"][0][2]["picked"])
        self.assertEqual(plan.p.deck[-1].short_id, "BONE_SHARDS")
        with self.assertRaises(InvalidAction):
            self.play("BrainLeech", "SHARE_KNOWLEDGE", action={"picks": {"0": []}})
        rip = self.play("BrainLeech", "RIP", rewards=6)
        self.assertEqual(rip.p.current_hp, 45)
        self.assertEqual(len(rip.step["groups"][0]), 3)

    def test_InfestedAutomaton(self):
        study = self.play("InfestedAutomaton", "STUDY", rewards=2)
        self.assertEqual(study.p.deck[-1].short_id, "SHROUD")
        core = self.play("InfestedAutomaton", "TOUCH_CORE", rewards=2)
        self.assertEqual(core.p.deck[-1].short_id, "RIGHT_HAND_HAND")


    def test_ColossalFlower(self):
        cases = {
            "EXTRACT_CURRENT_PRIZE_1": (50, 435),
            "EXTRACT_CURRENT_PRIZE_2": (45, 475),
            "EXTRACT_INSTEAD": (39, 535),
            "POLLINOUS_CORE": (32, 400),
        }
        for key, expected in cases.items():
            with self.subTest(choice=key):
                plan = self.play("ColossalFlower", key)
                self.assertEqual(set(plan.choices), set(cases))
                self.assertEqual((plan.p.current_hp, plan.p.gold), expected)
                self.assertEqual(plan.p.has_relic("POLLINOUS_CORE"), key == "POLLINOUS_CORE")

    def test_AbyssalBaths(self):
        for key, hp, maximum in (("ABSTAIN", 60, 100), ("IMMERSE", 49, 102), ("LINGER_2", 44, 106)):
            with self.subTest(choice=key):
                p = self.play("AbyssalBaths", key).p
                self.assertEqual((p.current_hp, p.max_hp), (hp, maximum))

    def test_SlipperyBridge(self):
        plan = self.play("SlipperyBridge", "HOLD_ON_2", event=8)
        self.assertIn("OVERCOME", plan.choices)
        self.assertEqual(plan.p.current_hp, 50 - 3 - 4)
        self.assertEqual(plan.p.deck, [c for c in self.initial.local_player.deck if c.short_id != "DEVOUR_LIFE"])
        self.assertIn("HOLD_ON_7", plan.choices)
        self.assertNotIn("HOLD_ON_8", plan.choices)

    def test_TabletOfTruth(self):
        for n, cost in enumerate((3, 9, 21, 45, 99), start=1):
            with self.subTest(times=n):
                plan = self.play("TabletOfTruth", f"DECIPHER_{n}", event=min(n, 4))
                self.assertEqual(plan.p.max_hp, 100 - cost)
                self.assertEqual(plan.p.current_hp, min(50, 100 - cost))
                if n < 5:
                    self.assertEqual(sum(c.upgraded for c in plan.p.deck), 3 + n)
                else:
                    self.assertFalse(list(plan.eligible("upgrade")))

    def test_DollRoom(self):
        # RANDOM draws from the original array, independently of the paid menus.
        plan = self.play("DollRoom", "RANDOM", event=2)
        self.assertEqual(plan.p.current_hp, 50)
        self.assertEqual(plan.p.relics[-1].short_id, "DAUGHTER_OF_THE_WIND")
        # The two paid menus both sort by model ID before the seeded shuffle.
        expected = ["DAUGHTER_OF_THE_WIND", "MR_STRUGGLES", "BING_BONG"]
        for i, doll in enumerate(expected):
            exam = self.play("DollRoom", f"EXAMINE_{i}", event=2)
            self.assertEqual(exam.p.current_hp, 35)
            self.assertEqual(exam.p.relics[-1].short_id, doll)
            if i < 2:
                short = self.play("DollRoom", f"TAKE_SOME_TIME_{i}", event=2)
                self.assertEqual(short.p.current_hp, 45)
                self.assertEqual(short.p.relics[-1].short_id, doll)
                self.assertNotIn("TAKE_SOME_TIME_2", short.choices)

    def test_JungleMazeAdventure(self):
        solo = self.play("JungleMazeAdventure", "SOLO_QUEST", event=2)
        self.assertEqual((solo.p.gold, solo.p.current_hp), (541, 32))

    def test_Reflections(self):
        mirror = self.play("Reflections", "TOUCH_A_MIRROR", event=6)
        self.assertEqual(sum(c.upgraded for c in mirror.p.deck), 3 - 2 + 4)
        shatter = self.play("Reflections", "SHATTER")
        self.assertEqual(len(shatter.p.deck), 2 * len(self.initial.local_player.deck) + 1)
        self.assertEqual(shatter.p.deck[-1].short_id, "BAD_LUCK")

    def test_RoundTeaParty(self):
        plan = self.play("RoundTeaParty", "ENJOY_TEA")
        self.assertEqual(plan.p.current_hp, plan.p.max_hp)
        self.assertTrue(plan.p.has_relic("ROYAL_POISON"))

    def test_StoneOfAllTime(self):
        lift = self.play("StoneOfAllTime", "LIFT", event=1)
        self.assertEqual([p.id for p in lift.p.potions], ["POTION.LIQUID_BRONZE"])
        self.assertEqual((lift.p.current_hp, lift.p.max_hp), (60, 110))

    def test_RanwidTheElder(self):
        plan = self.play("RanwidTheElder", "POTION", event=2, rewards=1)
        self.assertEqual([p.id for p in plan.p.potions], ["POTION.CLARITY"])
        self.assertTrue(plan.p.has_relic("BLOOD_VIAL"))

    def test_RelicTrader(self):
        def setup(run):
            run.local_player.relics.append(RelicInstance(id="RELIC.ANCHOR"))
            self.assertEqual(len(tradable_relics(run.local_player, self.db.relics)), 5)

        for key, old, new in (("TOP", "MEAL_TICKET", "BLOOD_VIAL"),
                              ("MIDDLE", "RAINBOW_RING", "NUNCHAKU"),
                              ("BOTTOM", "POCKETWATCH", "RED_MASK")):
            with self.subTest(choice=key):
                plan = self.play("RelicTrader", key, event=4, rewards=3, setup=setup)
                self.assertEqual(set(plan.choices), {"TOP", "MIDDLE", "BOTTOM"})
                self.assertFalse(plan.p.has_relic(old))
                self.assertTrue(plan.p.has_relic(new))
                self.assertEqual(len(plan.p.relics), len(self.initial.local_player.relics) + 1)
                for bag in (plan.p.relic_grab_bag, plan.room.run.shared_relic_grab_bag):
                    for ids in bag["relic_id_lists"].values():
                        self.assertNotIn("RELIC." + new, ids)

    def test_trader_without_tradable_relics_leaves_both_bags_untouched(self):
        plan = self.play("RelicTrader", "PROCEED", setup=lambda r: r.local_player.relics.clear())
        self.assertEqual(set(plan.choices), {"PROCEED"})
        self.assertEqual(plan.p.relic_grab_bag, self.initial.local_player.relic_grab_bag)
        self.assertEqual(plan.room.run.shared_relic_grab_bag, self.initial.shared_relic_grab_bag)
        self.assertEqual(plan.p.relics, [])
        self.assertNotIn("note", plan.step)

    def test_WelcomeToWongos(self):
        buy = self.play("WelcomeToWongos", "FEATURED_ITEM")
        self.assertEqual(buy.p.gold, 200)
        self.assertTrue(buy.p.has_relic("BIG_HAT"))
        self.assertTrue(buy.room.branch.estimated)
        self.assertIn("warning", buy.step)
        leave = self.play("WelcomeToWongos", "LEAVE", event=1)
        self.assertEqual(leave.p.gold, 400)
        self.assertFalse(leave.p.deck[12].upgraded)
        self.assertFalse(leave.p.has_relic("BIG_HAT"))

    def test_TheFutureOfPotions(self):
        plan = self.play("TheFutureOfPotions", "POTION_0", event=2, rewards=3)
        self.assertEqual([p.id for p in plan.p.potions], ["POTION.CLARITY"])
        group = plan.step["groups"][0]
        self.assertEqual(len(group), 3)
        self.assertTrue(all(c["type"] == "Power" and c["upgraded"] for c in group))

    def test_TrashHeap(self):
        dive = self.play("TrashHeap", "DIVE_IN", event=1)
        self.assertEqual(dive.p.current_hp, 42)
        self.assertTrue(dive.p.has_relic("THE_BOOT"))
        grab = self.play("TrashHeap", "GRAB", event=1)
        self.assertEqual(grab.p.gold, 500)
        self.assertTrue(grab.p.has_card("RIP_AND_TEAR"))

    def test_Trial(self):
        # Seeds select different defendants from the same three-way draw.
        noble = self.play("Trial", "INNOCENT", event=1)
        self.assertEqual(noble.p.gold, 700)
        self.assertTrue(noble.p.has_card("REGRET"))
        merchant = self.play("Trial", "INNOCENT", event=1, setup=lambda r: setattr(r, "seed", 1))
        self.assertTrue(merchant.p.has_card("SHAME"))
        self.assertEqual(sum(c.upgraded for c in merchant.p.deck), 5)
        stranger = self.play("Trial", "GUILTY", event=1, rewards=12, setup=lambda r: setattr(r, "seed", 4))
        self.assertTrue(stranger.p.has_card("DOUBT"))
        self.assertEqual([len(g) for g in stranger.step["groups"]], [1, 3, 3])

    def test_TinkerTime(self):
        plan = self.play("TinkerTime", "ATTACK_VIOLENCE", event=2)
        self.assertEqual(set(plan.choices), {"ATTACK_VIOLENCE", "ATTACK_SAPPING", "SKILL_ENERGIZED", "SKILL_WISDOM"})
        card = plan.p.deck[-1]
        self.assertEqual(card.short_id, "MAD_SCIENCE")
        self.assertEqual(card.props, {"TinkerTimeType": "ATTACK", "TinkerTimeRider": "VIOLENCE"})

    def test_DenseVegetation(self):
        plan = self.play("DenseVegetation", "TRUDGE_ON", event=1)
        self.assertEqual((plan.p.current_hp, plan.p.gold), (42, 486))
        self.assertNotIn("stop", plan.step)

    def test_vegetation_rest_heals_before_stopping_at_combat(self):
        for relics, night, expected in (
            ([], False, (49, 66)),
            (["REGAL_PILLOW"], False, (64, 66)),
            (["STONE_HUMIDIFIER"], False, (54, 71)),
            (["REGAL_PILLOW", "STONE_HUMIDIFIER"], True, (71, 71)),
            ([], True, (66, 66)),
        ):
            with self.subTest(relics=relics, night=night):
                def setup(run):
                    p = run.local_player
                    p.current_hp, p.max_hp = 30, 66
                    p.relics.extend(RelicInstance(id="RELIC." + r) for r in relics)
                    if night:
                        run.add_modifier("MODIFIER.NIGHT_TERRORS")

                rest = self.play("DenseVegetation", "REST", event=1, setup=setup)
                self.assertEqual((rest.p.current_hp, rest.p.max_hp), expected)
                self.assertEqual(rest.p.gold, 400)
                self.assert_combat_boundary(rest)
                self.assertEqual(rest.step["enemies"], "扭动虫 ×4")

    def assert_combat_boundary(self, plan):
        self.assertTrue(plan.step["enemies"])
        self.assertNotEqual(plan.step["enemies"], "敌人未知")
        self.assertTrue(plan.step["incomplete"])
        self.assertIn("战斗", plan.step["stop"])
        self.assertNotIn("offset", plan.step)
        self.assertNotIn("warning", plan.step)

    def test_PunchOff(self):
        plan = self.play("PunchOff", "NAB", rewards=1)
        self.assertTrue(plan.p.has_card("INJURY"))
        self.assertEqual([o["id"] for o in plan.step["relics"]], ["RELIC.BLOOD_VIAL"])
        self.assertFalse(plan.p.has_relic("BLOOD_VIAL"))
        self.assert_combat_boundary(self.play("PunchOff", "I_CAN_TAKE_THEM"))

    def test_TheLanternKey(self):
        plan = self.play("TheLanternKey", "RETURN_THE_KEY")
        self.assertEqual(plan.p.gold, 500)
        self.assertNotIn("warning", plan.step)
        self.assert_combat_boundary(self.play("TheLanternKey", "KEEP_THE_KEY"))

    def test_BattlewornDummy(self):
        for level in (1, 2, 3):
            with self.subTest(level=level):
                plan = self.play("BattlewornDummy", f"SETTING_{level}")
                self.assert_combat_boundary(plan)
                self.assertEqual(plan.step["enemies"], f"战斗好伙伴V{level}.0")

    def test_CrystalSphere(self):
        pay = self.play("CrystalSphere", "UNCOVER_FUTURE", event=1)
        self.assertEqual(pay.p.gold, 302)
        self.assertTrue(pay.room.branch.estimated)
        debt = self.play("CrystalSphere", "PAYMENT_PLAN", event=1)
        self.assertTrue(debt.p.has_card("DEBT"))
        self.assertEqual(debt.p.gold, 400)

    def test_FakeMerchant(self):
        visit = self.play("FakeMerchant", "LEAVE", event=8, shops=6)
        self.assertEqual([r["price"] for r in visit.step["relics"]], [55, 51, 47, 56, 56, 56])
        buy = self.play("FakeMerchant", "LEAVE", event=8, shops=6, action={"buys": ["fake/1"]})
        self.assertEqual((buy.p.gold, buy.p.max_hp), (349, 103))
        self.assertTrue(buy.p.has_relic("FAKE_MANGO"))
        self.assertEqual(len(buy.step["relics"]), 5)
        self.assertNotIn("FIGHT", visit.choices)
        fight = self.play("FakeMerchant", "FIGHT", event=8, shops=6,
                          setup=lambda r: r.local_player.potions.append(PotionInstance("POTION.FOUL_POTION", 2)))
        self.assert_combat_boundary(fight)
        with self.assertRaises(InvalidAction):
            self.play("FakeMerchant", "LEAVE", action={"buys": ["fake/1", "fake/1"]})

    def test_WarHistorianRepy(self):
        def add_key(run):
            run.local_player.deck.append(CardInstance("CARD.LANTERN_KEY"))

        rescue = self.play("WarHistorianRepy", "UNLOCK_CAGE", setup=add_key)
        self.assertFalse(rescue.p.has_card("LANTERN_KEY"))
        self.assertTrue(rescue.p.has_relic("HISTORY_COURSE"))
        chest = self.play("WarHistorianRepy", "UNLOCK_CHEST", setup=add_key, rewards=6)
        self.assertFalse(chest.p.has_card("LANTERN_KEY"))
        self.assertEqual((len(chest.step["potions"]), len(chest.step["relics"])), (2, 2))

