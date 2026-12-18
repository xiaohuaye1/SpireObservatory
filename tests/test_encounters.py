import copy
import unittest

from sts2 import RoutePredictor, RunView
from sts2.encounters import (encounter_rewards, encounter_table, enemy_label, gold_proportion,
                             monster_names, opening_monsters)
from sts2.routes import InvalidAction
from tests.helpers import load_fixture


class EncounterTests(unittest.TestCase):
    def setUp(self):
        self.save, *_ = load_fixture()
        self.rooms = self.save.act().raw["rooms"]

    def test_queues_filter_wrap_and_fork_independently(self):
        self.rooms.update(normal_encounters_visited=1, normal_encounter_ids=[
            "ENCOUNTER.DEPRECATED_ENCOUNTER", "ENCOUNTER.REMOVED", "ENCOUNTER.TOADPOLES_WEAK",
            "ENCOUNTER.TERROR_EEL_ELITE", "ENCOUNTER.SLIMES_NORMAL",
        ], second_boss_id="ENCOUNTER.THE_KIN_BOSS")
        q = RunView.from_save(self.save).encounters
        fork = copy.deepcopy(q)
        self.assertEqual(q.take("monster"), "ENCOUNTER.SLIMES_NORMAL")
        self.assertEqual(q.take("elite"), self.rooms["elite_encounter_ids"][0])
        self.assertEqual(q.take("monster"), "ENCOUNTER.TOADPOLES_WEAK")
        self.assertEqual(q.take("boss"), self.rooms["boss_id"])
        self.assertEqual(q.take("boss"), self.rooms["second_boss_id"])
        self.assertEqual((fork.normals_seen, fork.elites_seen, fork.bosses_seen), (1, 0, 0))

    def test_resolved_unknown_uses_correct_queue(self):
        predictor = RoutePredictor(self.save)
        for route in (0, 8, 47):
            seq = predictor.predict(route, actions={})["steps"]
            q = RunView.from_save(self.save).encounters
            for step in seq:
                if step["room"] in ("monster", "elite", "boss"):
                    self.assertEqual(step["encounterId"], q.take(step["room"]))
                    self.assertTrue(step["enemies"])
                    self.assertNotIn("未知", step["enemies"])
                else:
                    self.assertNotIn("encounterId", step)
        self.assertEqual(predictor.initial.run.encounters.normals_seen, 0)

    def test_all_encounters_have_localized_opening_lineups(self):
        run = RunView.from_save(self.save)
        for entry in encounter_table():
            with self.subTest(entry=entry):
                ids = opening_monsters(run, entry)
                self.assertTrue(ids)
                self.assertTrue(set(ids) <= monster_names().keys())
                self.assertNotIn("{", enemy_label(ids))
        self.assertEqual(enemy_label(opening_monsters(run, "ENCOUNTER.EXOSKELETONS_WEAK")), "外骨骼虫 ×3")
        self.assertEqual(enemy_label(opening_monsters(run, "ENCOUNTER.QUEEN_BOSS")), "火炬头聚合体、女王")
        self.assertEqual(opening_monsters(run, "ENCOUNTER.UNKNOWN"), ())

    def test_random_formations_are_floor_seeded_and_do_not_consume_rewards(self):
        run = RunView.from_save(self.save)
        before = run.local_player.rewards_rng.counter
        expected = {
            "BOWLBUGS_NORMAL": "盛碗虫（石）、盛碗虫（丝）、盛碗虫（卵）",
            "BOWLBUGS_WEAK": "盛碗虫（石）、盛碗虫（卵）",
            "RUBY_RAIDERS_NORMAL": "劫掠者弩手、劫掠者斧手、劫掠者刺客",
            "SLIMES_WEAK": "树叶史莱姆（小）、树枝史莱姆（中）、树枝史莱姆（小）",
            "SLIMES_NORMAL": "树枝史莱姆（中）、树叶史莱姆（中）、树叶史莱姆（小）、树枝史莱姆（小）",
            "FLYCONID_NORMAL": "树枝史莱姆（中）、飞蝇菌子",
            "SLITHERING_STRANGLER_NORMAL": "树枝史莱姆（小）、树叶史莱姆（小）、蛇行扼杀者",
        }
        self.assertEqual(set(expected), {m["formation"] for m in encounter_table().values() if "formation" in m})
        for name, label in expected.items():
            self.assertEqual(enemy_label(opening_monsters(run, "ENCOUNTER." + name)), label)
        run.total_floor += 12
        self.assertEqual(enemy_label(opening_monsters(run, "ENCOUNTER.BOWLBUGS_NORMAL")),
                         "盛碗虫（石）、盛碗虫（卵）、盛碗虫（蜜）")
        self.assertEqual(run.local_player.rewards_rng.counter, before)

    def test_victory_uses_recorded_monsters_only_for_matching_encounter(self):
        s = self.save
        entry = "ENCOUNTER.GREMLIN_MERC_NORMAL"
        s.raw["visited_map_coords"].append(dict(col=0, row=1))
        s.history[1].append({"rooms": [dict(room_type="monster", model_id=entry,
                                             monster_ids=["MONSTER.GREMLIN_MERC", "MONSTER.FAT_GREMLIN"])]})
        s.raw["pre_finished_room"] = dict(room_type="monster", encounter_id=entry, is_pre_finished=True)
        original = copy.deepcopy(s.raw)
        data = RoutePredictor(s).predict(0, actions={})
        self.assertEqual(data["steps"][0]["enemies"], "地精佣兵、胖地精")
        self.assertEqual(data["map"]["trail"][-1]["enemies"], data["steps"][0]["enemies"])
        self.assertEqual(s.raw, original)
        s.raw["pre_finished_room"]["encounter_id"] = "ENCOUNTER.TOADPOLES_WEAK"
        self.assertEqual(RoutePredictor(s).predict(0, actions={})["steps"][0]["enemies"], "蟾蜍蝌蚪 ×2")

    def test_encounter_metadata_and_overrides(self):
        self.assertEqual(len(encounter_table()), 89)
        for act in self.save.acts:
            rooms = act.raw["rooms"]
            for key in ("normal_encounter_ids", "elite_encounter_ids"):
                for entry in rooms[key]:
                    self.assertIn(entry, encounter_table())
        self.assertEqual(encounter_rewards("ENCOUNTER.FAKE_MERCHANT_EVENT_ENCOUNTER", "monster", 10),
                         ((300, 300), 1.0, True))
        for n in (1, 2, 3):
            self.assertFalse(encounter_rewards(
                f"ENCOUNTER.BATTLEWORN_DUMMY_EVENT_V{n}_ENCOUNTER", "monster", 10)[2])
        for kind, bounds in (("elite", (26, 33)), ("boss", (75, 75))):
            self.assertEqual(encounter_rewards(None, kind, 10, saved={"reward_proportion": 0}),
                             (bounds, 1.0, True))

    def test_fractional_escapes_change_budget_and_thresholds(self):
        predictor = RoutePredictor(self.save)
        escape = {"1": {"escape": {"escaped": 3, "spawned": 14}}}
        full = predictor.predict(0, actions={})["steps"]
        reduced = predictor.predict(0, actions=escape)["steps"]
        self.assertEqual((full[0]["goldDelta"], reduced[0]["goldDelta"]), (13, 11))
        self.assertEqual(reduced[0]["goldBounds"], [6, 12])
        self.assertEqual(full[0]["groups"], reduced[0]["groups"])
        self.assertEqual((full[8]["gold"], reduced[8]["gold"]), (162, 160))
        self.assertEqual(full[8]["groups"], reduced[8]["groups"])
        self.save.raw["events_seen"] = []
        self.rooms.update(events_visited=0, event_ids=["EVENT.TEA_MASTER", "EVENT.LUMINOUS_CHOIR",
                                                       "EVENT.SELF_HELP_BOOK", "EVENT.SYMBIOTE"])
        self.save.player(1).raw["gold"] = 160
        for gold, event in ((137, "EVENT.SELF_HELP_BOOK"), (138, "EVENT.LUMINOUS_CHOIR")):
            self.save.player(0).raw["gold"] = gold
            predictor = RoutePredictor(self.save)
            self.assertEqual(predictor.predict(0, actions={})["steps"][1]["eventId"], "EVENT.TEA_MASTER")
            self.assertEqual(predictor.predict(0, actions=escape)["steps"][1]["eventId"], event)

    def test_escape_can_make_purchase_unaffordable(self):
        self.save.player(0).raw["gold"] = 116
        p = RoutePredictor(self.save)
        purchase = {"9": {"buys": ["relic/2"]}}
        self.assertEqual(p.predict(0, actions=purchase)["steps"][8]["gold"], 0)
        purchase["1"] = {"escape": {"escaped": 3, "spawned": 14}}
        with self.assertRaisesRegex(InvalidAction, "金币不足"):
            p.predict(0, actions=purchase)

    def test_all_escaped_skips_gold_draw_and_moves_card_rolls(self):
        p = RoutePredictor(self.save)
        full = p.predict(0, actions={})["steps"][0]
        none = p.predict(0, actions={"1": {"escape": {"escaped": 4, "spawned": 4}}})["steps"][0]
        self.assertEqual((none["goldDelta"], none["goldBounds"]), (0, [0, 0]))
        self.assertNotEqual(none["groups"], full["groups"])
        self.assertEqual(none["groups"][0][0]["id"], "CARD.BLIGHT_STRIKE")
        for escaped, spawned in ((1, 0), (-1, 3), (4, 3), (True, 1), (1.5, 2), (1, None)):
            with self.subTest(escaped=escaped, spawned=spawned), self.assertRaises(InvalidAction):
                p.predict(0, actions={"1": {"escape": {"escaped": escaped, "spawned": spawned}}})

    def test_gremlin_merc_escape_rule(self):
        self.rooms["normal_encounter_ids"][0] = "ENCOUNTER.GREMLIN_MERC_NORMAL"
        p = RoutePredictor(self.save)
        for escaped, stolen, ratio in ((False, True, 1.0), (True, False, 0.5), (True, True, 0.0)):
            action = {"fatGremlinEscaped": escaped, "goldStolen": stolen}
            step = p.predict(0, actions={"1": {"escape": action}})["steps"][0]
            self.assertEqual(step["goldProportion"], ratio)

    def test_extra_cards_are_offered_before_optional_removal(self):
        s = self.save
        s.raw["visited_map_coords"].append({"col": 0, "row": 1})
        s.history[1].append({"rooms": [{"room_type": "monster"}]})
        self.rooms["normal_encounters_visited"] = 1
        rewards = [
            dict(reward_type="card", source="encounter", rarity_odds="regular_encounter",
                 card_pools=["CARD_POOL.NECROBINDER_CARD_POOL"], option_count=3),
            dict(reward_type="special_card", special_card={"id": "CARD.REAVE", "current_upgrade_level": 1}),
            dict(reward_type="remove_card"),
        ]
        s.raw["pre_finished_room"] = dict(
            room_type="monster", encounter_id=self.rooms["normal_encounter_ids"][0],
            is_pre_finished=True, reward_proportion=1,
            extra_rewards={str(s.player(0).raw["net_id"]): rewards})
        p = RoutePredictor(s)
        skipped = p.predict(0, actions={})["steps"][0]
        taken = p.predict(0, actions={"1": {"picks": {"0": [0]}, "remove": [0]}})["steps"][0]
        self.assertEqual([len(g) for g in taken["groups"]], [1, 3, 3])
        self.assertTrue(taken["groups"][0][0]["picked"])
        self.assertTrue(taken["groups"][0][0]["upgraded"])
        self.assertEqual((skipped["end"], taken["end"]), (124, 124))
        self.assertEqual([len(x["selections"][0]["options"]) for x in (skipped, taken)], [21, 22])
        self.assertEqual(taken["selections"][0]["picked"], [0])
        self.assertEqual(skipped["selections"][0]["picked"], [])

    def test_saved_encounter_with_parent_event_or_unrecognized_reward_stops(self):
        s = self.save
        s.raw["visited_map_coords"].append({"col": 0, "row": 1})
        s.history[1].append({"rooms": [{"room_type": "event"}, {"room_type": "monster"}]})
        s.raw["pre_finished_room"] = dict(
            room_type="monster", encounter_id="ENCOUNTER.FAKE_MERCHANT_EVENT_ENCOUNTER",
            is_pre_finished=True, reward_proportion=1, parent_event_id="EVENT.FAKE_MERCHANT")
        steps = RoutePredictor(s).predict(0, actions={})["steps"]
        self.assertEqual(len(steps), 1)
        self.assertTrue(steps[0]["incomplete"])
        s.raw["pre_finished_room"].update(should_resume_parent_event=False,
            extra_rewards={str(s.player(0).raw["net_id"]): [{"reward_type": "unknown"}]})
        steps = RoutePredictor(s).predict(0, actions={})["steps"]
        self.assertEqual(len(steps), 1)
        self.assertIn("unknown", steps[0]["stop"])

    def test_saved_combat_resumes_rewards_once_without_reroll(self):
        s = self.save
        s.raw["visited_map_coords"] += [{"col": 0, "row": 1}, {"col": 0, "row": 2}]
        s.history[1].extend([{"rooms": [{"room_type": "monster"}]}] * 2)
        self.rooms["normal_encounters_visited"] = 2
        current = "ENCOUNTER.FAKE_MERCHANT_EVENT_ENCOUNTER"
        s.raw["pre_finished_room"] = dict(room_type="monster", is_pre_finished=True,
            encounter_id=current, reward_proportion=0.5,
            extra_rewards={str(s.player(0).raw["net_id"]): [{"reward_type": "gold", "gold_amount": 19}],
                           str(s.player(1).raw["net_id"]): [{"reward_type": "gold", "gold_amount": 45}]})
        original = copy.deepcopy(s.raw)
        p = RoutePredictor(s)
        first, second = p.predict(0, actions={})["steps"][:2]
        self.assertEqual(first["raw"], "unknown")
        self.assertEqual((first["floor"], first["row"]), (s.total_floor, 2))
        self.assertTrue(first["savedCombat"])
        self.assertEqual((first["encounterId"], first["goldDelta"]), (current, 169))
        self.assertEqual(second["encounterId"], self.rooms["normal_encounter_ids"][2])
        self.assertEqual(second["floor"], s.total_floor + 1)
        self.assertEqual(second["start"], first["end"])
        after = RoutePredictor(s, position="after").predict(0, actions={})["steps"][0]
        self.assertEqual((after["row"], after["encounterId"]), (3, second["encounterId"]))
        with self.assertRaises(InvalidAction):
            p.predict(0, actions={"2": {"escape": {"escaped": 1, "spawned": 2}}})
        self.assertEqual(s.raw, original)
        s.raw["pre_finished_room"].update(encounter_id="ENCOUNTER.TOADPOLES_WEAK",
                                          reward_proportion=gold_proportion(3, 14), extra_rewards={})
        self.assertEqual(RoutePredictor(s).predict(0, actions={})["steps"][0]["goldBounds"], [6, 12])
        del s.raw["pre_finished_room"]["encounter_id"]
        s.history[1][-1]["rooms"][-1]["model_id"] = current
        self.assertEqual(RoutePredictor(s).predict(0, actions={})["steps"][0]["goldRange"], [300, 300])
        self.assertNotIn("encounter_id", s.raw["pre_finished_room"])
