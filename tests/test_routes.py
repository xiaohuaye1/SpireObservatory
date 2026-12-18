import copy
import unittest
from collections import Counter
from dataclasses import asdict
from itertools import product
from unittest.mock import patch

from sts2 import (CardRewardSpec, CombatRewardBuilder, RunView, ShopInventoryBuilder,
                  RoutePredictor, predict_route_cards)
from sts2.events import colorful_philosophers_screens
from sts2.route_map import remaining_map
from sts2.routes import InvalidAction, MAX_TOTAL_VARIANTS, MAX_VARIANTS

from .helpers import load_fixture


def steps(result, path=0, variant=0):
    return [result["steps"][i] for i in result["routes"][path]["variants"][variant]]


class RouteTests(unittest.TestCase):
    def setUp(self):
        self.save, self.cards, self.pools = load_fixture()

    def test_all_physical_routes_and_independent_replays(self):
        original = copy.deepcopy(self.save.raw)
        planner = RoutePredictor(self.save)
        result = planner.predict()
        self.assertEqual(len(result["routes"]), 63)
        self.assertEqual(len(set(tuple(p) for p in planner.map.paths)), 63)
        self.assertEqual(set(planner.map.paths), set(self.save.map_graph().enumerate_paths()))
        self.assertLessEqual(sum(len(r["variants"]) for r in result["routes"]), MAX_TOTAL_VARIANTS)
        self.assertEqual(result["limit"], min(MAX_VARIANTS, MAX_TOTAL_VARIANTS // len(result["routes"])))
        counts = Counter()
        for n, route in enumerate(result["routes"]):
            self.assertTrue(route["variants"])
            self.assertLessEqual(len(route["variants"]), result["limit"])
            seq = steps(result, n)
            counts.update(s["room"] for s in seq if s["raw"] == "unknown")
            self.assertFalse(route["limited"])
            # On this fixture the same choices remain legal after each earlier fork.
            # Detect duplicate branches as well as missing combinations.
            expected = set(product(*(tuple(s["choices"]) for s in seq if s.get("choices"))))
            actual = []
            for v in range(len(route["variants"])):
                branch = steps(result, n, v)
                self.assertFalse(any(s.get("stop") or s["estimated"] for s in branch), (n, v))
                self.assertEqual(branch[-1]["room"], "boss")
                self.assertEqual(len(branch), len(route["path"]))
                for a, b in zip(branch, branch[1:]):
                    self.assertEqual((a["end"], a["shopEnd"]), (b["start"], b["shopStart"]))
                actual.append(tuple(s["choice"] for s in branch if s.get("choice")))
            self.assertCountEqual(actual, expected, n)
        self.assertEqual(counts, Counter(event=181, shop=61, monster=24))
        for n in (62, 17, 0):
            for v in range(len(result["routes"][n]["variants"])):
                seq = steps(result, n, v)
                plan = {str(s["row"]): {"choice": s["choice"]} for s in seq if s.get("choice")}
                self.assertEqual(seq, steps(planner.predict(n, actions=plan)))
        self.assertEqual(original, self.save.raw)

    def test_branch_budget_reports_truncation_and_allows_manual_replay(self):
        planner = RoutePredictor(self.save)
        with patch("sts2.routes.MAX_VARIANTS", 2):
            result = planner.predict(0)
            route = result["routes"][0]
            self.assertTrue(route["limited"])
            self.assertEqual(len(route["variants"]), 2)
            first = steps(result)[1]
            omitted = set(first["choices"]) - {steps(result, variant=v)[1]["choice"] for v in range(2)}
            self.assertTrue(omitted)
            key = sorted(omitted)[0]
            replay = planner.predict(0, actions={str(first["row"]): {"choice": key}})
            self.assertEqual(steps(replay)[1]["choice"], key)
            self.assertFalse(replay["routes"][0]["limited"])

    def test_colorful_philosophers_and_first_combat_match_independent_primitive(self):
        result = predict_route_cards(self.save, 0)
        first, event = steps(result)[:2]
        self.assertEqual(first["start"], 104)
        self.assertEqual([c["title"] for c in first["groups"][0]], ["刺破帷幕", "幽冥之界", "守墓人"])
        self.assertEqual(event["eventId"], "EVENT.COLORFUL_PHILOSOPHERS")
        self.assertEqual(event["end"]-event["start"], 18)
        by_choice = {}
        for v in range(len(result["routes"][0]["variants"])):
            fork = next(s for s in steps(result, variant=v) if s.get("eventId") == event["eventId"])
            self.assertEqual(by_choice.setdefault(fork["choice"], fork), fork)
        self.assertEqual(set(by_choice), {"Ironclad", "Regent", "Defect"})
        self.assertEqual(set(by_choice), set(event["choices"]))
        for event in by_choice.values():
            pool = self.pools.character(event["choice"], self.cards, mode="multiplayer",
                                          unlocked_epochs=self.save.player(0).unlocked_epochs)
            rng = self.save.player(0).rewards_rng
            rng.skip(11)
            expected = colorful_philosophers_screens(rng, pool, act_index=1, ascension=10)
            self.assertEqual([[(o.card.id, o.upgraded) for o in group] for group in expected],
                             [[(o["id"], o["upgraded"]) for o in group] for group in event["groups"]])

    def test_display_keeps_graph_and_history_without_replaying_it(self):
        s = self.save
        initial = remaining_map(s).display
        s.raw.pop("pre_finished_room")
        s.raw["visited_map_coords"].extend([dict(col=0, row=1), dict(col=0, row=2)])
        s.history[1].append({"rooms": [dict(room_type="monster", monster_ids=["MONSTER.THIEVING_HOPPER"])]})
        before = copy.deepcopy(s.raw)
        data = predict_route_cards(s, 0, actions={})
        graph = data["map"]
        self.assertEqual(graph["nodes"], initial["nodes"])
        self.assertEqual(graph["edges"], initial["edges"])
        self.assertIn(((3, 0), (0, 1)), graph["edges"])
        self.assertIn(((0, 1), (0, 2)), graph["edges"])
        self.assertEqual([t["coord"] for t in graph["trail"]], [(3, 0), (0, 1), (0, 2)])
        self.assertEqual(graph["trail"][1]["enemies"], "偷窃草蜢")
        self.assertEqual(graph["trail"][-1], {"coord": data["current"]})
        self.assertTrue(data["pending"])
        self.assertEqual(data["steps"][0]["row"], 2)
        self.assertEqual(s.raw, before)
        s.history[1].append({"rooms": [dict(room_type="event")]})
        after = predict_route_cards(s, 0, actions={})
        self.assertFalse(after["pending"])
        self.assertEqual(after["steps"][0]["row"], 3)
        self.assertEqual(after["map"]["trail"][-1]["room"], "event")

    def test_map_cropping_before_and_after_room(self):
        s = self.save
        s.raw.pop("pre_finished_room")
        s.raw["visited_map_coords"].append({"col": 4, "row": 1})
        m = remaining_map(s)
        self.assertTrue(m.pending)
        self.assertEqual(len(m.paths), 16)
        self.assertTrue(all(p[0].coord == (4, 1) for p in m.paths))
        s.history[1].append({"rooms": [{"room_type": "monster"}]})
        m = remaining_map(s)
        self.assertFalse(m.pending)
        self.assertTrue(all(p[0].coord == (4, 2) for p in m.paths))
        self.assertTrue(remaining_map(s, "include").pending)
        self.assertEqual(steps(predict_route_cards(s, 0))[0]["start"], 104)
        s.raw["visited_map_coords"][-1] = s.act().map_data["boss"]["coord"]
        ended = predict_route_cards(s)
        self.assertEqual(ended["routes"], [])
        self.assertEqual(ended["map"]["trail"][-1]["coord"], ended["current"])
        self.assertTrue(ended["map"]["nodes"])

    def test_combat_shop_sequence(self):
        s = self.save
        s.raw["visited_map_coords"] = [{"col": 4, "row": 1}]
        seq = steps(predict_route_cards(s, 0, position="include", actions={}))
        self.assertEqual([r["room"] for r in seq[:2]], ["monster", "shop"])
        run = RunView.from_save(s)
        rewards = CombatRewardBuilder(run, self.cards).generate(0, "monster")
        shop = ShopInventoryBuilder(run, self.cards).generate(0)
        self.assertEqual([c.card.id for c in rewards.by_type(CardRewardSpec)[0].cards],
                         [c["id"] for c in seq[0]["groups"][0]])
        self.assertEqual([(c.card.id, c.price) for c in shop.all_offers],
                         [(c["id"], c["price"]) for group in seq[1]["groups"] for c in group])
        self.assertEqual(seq[1]["end"], run.local_player.rewards_rng.counter)
        self.assertEqual(seq[1]["shopEnd"], run.local_player.shops_rng.counter)

    @patch("sts2.routes.EventPlan.plan_TheArchitect", None)
    def test_unmodeled_event_and_manual_adjustment(self):
        # All active events have handlers. Disable one to simulate a new event.
        self.save.act().raw["rooms"]["event_ids"] = ["EVENT.THE_ARCHITECT"]
        self.save.raw["events_seen"] = []
        p = RoutePredictor(self.save)
        base = steps(p.predict(0, actions={}))
        self.assertEqual(base[1]["eventId"], "EVENT.THE_ARCHITECT")
        self.assertIn("warning", base[1])
        self.assertFalse(base[0]["estimated"])
        self.assertTrue(all(s["estimated"] for s in base[1:]))
        alt = steps(p.predict(0, actions={"2": {"offset": 4}}))
        self.assertEqual(alt[0], base[0])
        self.assertEqual(alt[1]["offset"], 4)
        self.assertEqual(alt[2]["start"], base[2]["start"] + 4)
        for offset in (-1, 257, True):
            with self.assertRaises(InvalidAction):
                p.predict(0, actions={"2": {"offset": offset}})

    def test_ancient_start_replays_history_once_and_advances_room_pointer(self):
        save = self.save
        completed = save.history[1].pop()
        save.raw.pop("pre_finished_room")
        save.act().raw["rooms"].update(events_visited=0, event_ids=[
            "EVENT.THE_ARCHITECT", "EVENT.SELF_HELP_BOOK", "EVENT.SYMBIOTE",
        ])
        save.raw["events_seen"] = []
        player = save.player(0)
        player.raw["rng"]["rngs"]["rewards"] = asdict(player.rewards_rng.rewind(15).state())
        player.raw["relics"].pop()
        player.raw["deck"] = [c for c in player.raw["deck"] if c.get("floor_added_to_deck") != 17]
        before = copy.deepcopy(save.raw)
        planner = RoutePredictor(save)
        result = planner.predict(0, actions={"0": {"choice": "GLASS_EYE", "picks": {"0": [0], "4": [1]}}})
        seq = steps(result)
        opening = seq[0]
        self.assertEqual((opening["row"], opening["raw"], opening["floor"]), (0, "ancient", 17))
        self.assertEqual((opening["start"], opening["end"], seq[1]["start"]), (89, 104, 104))
        self.assertEqual([c["id"] for g in opening["groups"] for c in g if c.get("picked")],
                         ["CARD.INVOKE", "CARD.SENTRY_MODE"])
        self.assertEqual(seq[2]["eventId"], "EVENT.SELF_HELP_BOOK")
        self.assertFalse(any(s["estimated"] or s.get("stop") for s in seq))
        self.assertEqual(save.raw, before)
        self.assertEqual(remaining_map(save, "after").paths[0][0].row, 1)
        for i, stats in enumerate(completed["player_stats"]):
            r = RoutePredictor(save, i).predict(0, actions={})
            self.assertEqual(list(steps(r)[0]["choices"]), [x["TextKey"] for x in stats["ancient_choice"]])
        with self.assertRaises(InvalidAction):
            planner.predict(0, actions={"0": {"choice": "GLASS_EYE", "picks": {"0": [0, 1]}}})
        save.history[1].append(completed)
        for position in ("auto", "include", "after"):
            self.assertEqual(remaining_map(save, position).paths[0][0].row, 1)

    def test_ancient_ids_and_choices_are_specific_to_player_and_act(self):
        save = self.save
        save.raw.pop("pre_finished_room")
        save.history[1].clear()
        save.raw["visited_map_coords"] = []
        save.act().raw["rooms"]["ancient_id"] = "EVENT.NEOW"
        for i, stats in enumerate(save.history[0][0]["player_stats"]):
            result = RoutePredictor(save, i).predict(0, actions={})
            first = steps(result)[0]
            self.assertEqual(first["eventId"], "EVENT.NEOW")
            self.assertEqual(list(first["choices"]), [x["TextKey"] for x in stats["ancient_choice"]])

    def test_conveyor_replay_stops_at_budget_and_preserves_next_rng(self):
        self.save.raw["events_seen"] = []
        self.save.act().raw["rooms"].update(events_visited=0, event_ids=[
            "EVENT.ENDLESS_CONVEYOR", "EVENT.SELF_HELP_BOOK", "EVENT.SYMBIOTE",
        ])
        for p in self.save.players:
            p.raw["gold"] = 200
        planner = RoutePredictor(self.save)
        seq = steps(planner.predict(0, actions={"2": {"choice": "GRAB_5"}}))
        self.assertEqual(seq[1]["eventId"], "EVENT.ENDLESS_CONVEYOR")
        self.assertEqual(seq[1]["goldDelta"], -200)
        self.assertEqual(seq[1]["groups"][0][-1]["id"], "CARD.FEEDING_FRENZY")
        self.assertEqual(seq[1]["end"], seq[2]["start"])
        self.assertNotIn("GRAB_6", seq[1]["choices"])
        with self.assertRaises(InvalidAction):
            planner.predict(0, actions={"2": {"choice": "GRAB_6"}})

    def test_architect_ends_run_without_a_phantom_reward_or_extra_floor(self):
        self.save.raw["events_seen"] = []
        self.save.act().raw["rooms"].update(events_visited=0, event_ids=["EVENT.THE_ARCHITECT"])
        seq = steps(RoutePredictor(self.save).predict(0, actions={}))
        self.assertEqual(len(seq), 2)
        self.assertTrue(seq[-1]["runEnded"])
        self.assertEqual(seq[-1]["start"], seq[-1]["end"])
        self.assertNotIn("stop", seq[-1])

        save, *_ = load_fixture()
        save.acts.pop()  # Exercise the final-act transition with the existing saved map.
        seq = steps(RoutePredictor(save).predict(0, actions={}))
        self.assertEqual((len(seq), seq[-1]["room"]), (14, "boss"))
        self.assertEqual(seq[-1]["endingEventId"], "EVENT.THE_ARCHITECT")
        self.assertTrue(seq[-1]["runEnded"])
        self.assertEqual(seq[-1]["groups"], [])
        save.act().raw["rooms"]["second_boss_id"] = "ENCOUNTER.SECOND"
        self.assertNotIn("runEnded", steps(RoutePredictor(save).predict(0, actions={}))[-1])

    def test_two_boss_names_and_trail_across_the_final_act(self):
        s = self.save
        s.acts.pop()
        raw = s.act().map_data
        rooms = s.act().raw["rooms"]
        rooms["second_boss_id"] = "ENCOUNTER.QUEEN_BOSS"
        raw["second_boss"] = dict(coord=dict(col=3, row=15), type="boss")
        data = predict_route_cards(s, 0, actions={})
        first, last = data["steps"][-2:]
        self.assertEqual((first["enemies"], last["enemies"]), ("知识恶魔", "火炬头聚合体、女王"))
        self.assertIn(((3, 14), (3, 15)), data["map"]["edges"])
        self.assertNotIn("runEnded", first)
        self.assertTrue(last["runEnded"])
        self.assertEqual(first["end"], last["start"])
        for step, name in ((first, "boss"), (last, "second_boss")):
            s.raw["visited_map_coords"].append(raw[name]["coord"])
            s.history[1].append({"rooms": [dict(room_type="boss", model_id=step["encounterId"])]})
            rooms["boss_encounters_visited"] = step["row"] - 13
            data = predict_route_cards(s, position="after")
            self.assertEqual(data["map"]["trail"][-1]["coord"], (3, step["row"]))
            self.assertEqual(data["map"]["trail"][-1]["enemies"], step["enemies"])
            if name == "boss":
                self.assertEqual([item["enemies"] for item in data["steps"]], [last["enemies"]])
            else:
                self.assertEqual(data["routes"], [])

    def test_modeled_events_and_shop(self):
        p = RoutePredictor(self.save)
        base = steps(p.predict(0, actions={}))
        self.assertEqual([s["eventId"] for s in base if s.get("eventId")],
                         ["EVENT.COLORFUL_PHILOSOPHERS", "EVENT.SELF_HELP_BOOK", "EVENT.SYMBIOTE"])
        self.assertFalse(any(s["estimated"] or s.get("warning") for s in base))
        self.assertEqual(base[5]["start"], base[5]["end"])
        self.assertTrue(base[5]["selections"])
        chest = base[6]
        self.assertEqual(chest["end"]-chest["start"], 1)
        self.assertEqual(len(chest["relics"]), 2)
        self.assertEqual(base[7]["start"], base[7]["end"])
        bought = steps(p.predict(0, actions={"9":{"buys":["colored/0"]}}))[8]
        self.assertEqual(len(bought["groups"][0]), 4)
        self.assertEqual(bought["gold"], base[8]["gold"] - base[8]["groups"][0][0]["price"])
        taken = steps(p.predict(0, actions={"1":{"picks":{"0":[1]}}}))
        self.assertTrue(taken[0]["groups"][0][1]["picked"])
        self.assertEqual(base, steps(p.predict(0, actions={})))

    def test_gorge_vs_search(self):
        s = self.save
        s.raw["events_seen"] = []
        s.act().raw["rooms"]["event_ids"] = ["EVENT.ROOM_FULL_OF_CHEESE"]
        result = predict_route_cards(s, 0)
        gorge = steps(result)[1]
        other = next(steps(result, variant=i)[1] for i, _ in enumerate(result["routes"][0]["variants"])
                     if steps(result, variant=i)[1]["choice"] == "SEARCH")
        self.assertEqual(gorge["end"]-gorge["start"], 8)
        self.assertEqual(len(gorge["groups"][0]), 8)
        self.assertEqual(sum(bool(c.get("picked")) for c in gorge["groups"][0]), 2)
        self.assertEqual(other["end"], other["start"])
        self.assertEqual(other["hp"], gorge["hp"]-14)

    def test_relic_trader_replay_never_converts_proceed_to_a_trade(self):
        self.save.raw["events_seen"] = []
        self.save.act().raw["rooms"].update(events_visited=0, event_ids=[
            "EVENT.RELIC_TRADER", "EVENT.SELF_HELP_BOOK", "EVENT.SYMBIOTE",
        ])
        for player in self.save.raw["players"]:
            player["relics"] = [{"id": "RELIC." + name} for name in (
                "ANCHOR", "MEAL_TICKET", "RAINBOW_RING", "NUNCHAKU", "POCKETWATCH",
            )]
        planner = RoutePredictor(self.save)
        result = planner.predict(0)
        trades = [result["steps"][ids[1]] for ids in result["routes"][0]["variants"]]
        self.assertEqual({s["choice"] for s in trades}, {"TOP", "MIDDLE", "BOTTOM"})
        with self.assertRaisesRegex(InvalidAction, "遗物交换商"):
            planner.predict(0, actions={"2": {"choice": "PROCEED"}})
        selected = steps(planner.predict(0, actions={"2": {"choice": "MIDDLE"}}))[1]
        self.assertEqual(selected, next(s for s in trades if s["choice"] == "MIDDLE"))

    def test_event_fight_stops_only_that_variant_and_replay(self):
        self.save.raw["events_seen"] = []
        self.save.act().raw["rooms"].update(events_visited=0, event_ids=[
            "EVENT.DENSE_VEGETATION", "EVENT.SELF_HELP_BOOK", "EVENT.SYMBIOTE",
        ])
        planner = RoutePredictor(self.save)
        result = planner.predict(0)
        seqs = [steps(result, variant=i) for i in range(len(result["routes"][0]["variants"]))]
        rest, = [seq for seq in seqs if seq[1]["choice"] == "REST"]
        self.assertEqual(len(rest), 2)
        self.assertEqual(rest[-1]["eventId"], "EVENT.DENSE_VEGETATION")
        self.assertTrue(rest[-1]["incomplete"])
        self.assertIn("未完成", rest[-1]["stop"])
        self.assertEqual(rest[-1]["hp"], 66)
        self.assertEqual(rest[-1]["hpDelta"], 2)
        self.assertEqual(rest[-1]["start"], rest[-1]["end"])
        # An old manual offset cannot stand in for a fight or resume later choices.
        replay = planner.predict(0, actions={"2": {"choice": "REST", "offset": 12}})
        self.assertEqual(steps(replay), rest)
        others = [seq for seq in seqs if seq[1]["choice"] == "TRUDGE_ON"]
        self.assertEqual(len(others), 6)
        for seq in others:
            self.assertEqual(seq[-1]["room"], "boss")
            self.assertEqual(seq[1]["hpDelta"], -8)
            self.assertFalse(any(s.get("stop") or s.get("incomplete") for s in seq))

    def test_dummy_has_three_distinct_terminal_choices(self):
        self.save.raw["events_seen"] = []
        self.save.act().raw["rooms"].update(events_visited=0, event_ids=["EVENT.BATTLEWORN_DUMMY"])
        result = predict_route_cards(self.save, 0)
        variants = result["routes"][0]["variants"]
        self.assertCountEqual([result["steps"][v[-1]]["choice"] for v in variants],
                              ["SETTING_1", "SETTING_2", "SETTING_3"])
        for v in variants:
            self.assertEqual(len(v), 2)
            end = result["steps"][v[-1]]
            self.assertTrue(end["incomplete"])
            self.assertEqual(end["groups"], [])
            self.assertEqual(end["potions"], [])
            self.assertEqual(end["relics"], [])

    def test_second_player_does_not_use_first_player_rng(self):
        seq = steps(predict_route_cards(self.save, 0, player_index=1))
        self.assertEqual(seq[0]["start"], 85)
        self.assertEqual([c["title"] for c in seq[0]["groups"][0]], ["铭记死亡", "精准", "先制打击"])

    def test_missing_map_cycle_and_unsupported_rules(self):
        save = self.save
        save.player(0).raw["relics"].append({"id":"RELIC.UNKNOWN_RELIC"})
        result = predict_route_cards(save, 0)
        self.assertIn("UNKNOWN_RELIC", steps(result)[0]["stop"])
        p = save.act().map_data["points"][0]
        p["children"] = [p["coord"]]
        with self.assertRaises(ValueError):
            remaining_map(save)
        del save.act().raw["saved_map"]
        with self.assertRaises(ValueError):
            remaining_map(save)
