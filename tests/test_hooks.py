from __future__ import annotations

import copy
import unittest
from decimal import Decimal

from sts2.cardcreation import CardCreationOptions
from sts2.hooks import (
    HookContextError,
    HookEngine,
    UnsupportedHookError,
)
from sts2.mapgen import UnknownOdds
from sts2.rewards import CardOption
from sts2.rewardspec import (
    CardRewardSpec,
    GoldRewardSpec,
    RelicRewardSpec,
)
from sts2.runview import CardInstance, RelicInstance, RunView
from sts2.save import SaveFile

from tests.helpers import load_fixture


class FixedRng:
    def __init__(self, value: float = 0.99) -> None:
        self.value = value
        self.calls = 0

    def next_float(self, maximum: float = 1.0) -> float:
        self.calls += 1
        return self.value


class HookTests(unittest.TestCase):
    def setUp(self) -> None:
        self.save, self.cards, self.pools = load_fixture()
        self.base = RunView.from_save(self.save)
        self.combat_reward = CardCreationOptions(
            ("Necrobinder",),
            "Encounter",
            "RegularEncounter",
            frozenset({"IsCardReward", "IsFromCombat"}),
        )

    def run_with(
        self,
        *relics: tuple[str, dict] | str,
        modifiers: tuple[str, ...] = (),
    ) -> RunView:
        run = copy.deepcopy(self.base)
        for item in relics:
            if isinstance(item, str):
                relic_id, props = item, {}
            else:
                relic_id, props = item
            run.player(0).relics.append(
                RelicInstance(relic_id, dict(props))
            )
        run.modifiers = list(modifiers)
        return run

    def option(self, class_name: str, upgraded: bool = False) -> CardOption:
        return CardOption(self.cards.get(class_name), upgraded)

    # ------------------------------------------------------------ gold
    def test_gold_hooks_and_dragon_fruit(self) -> None:
        run = self.run_with(
            ("RELIC.BOWLER_HAT", {}), ("RELIC.DRAGON_FRUIT", {})
        )
        engine = HookEngine(run)
        self.assertEqual(engine.modify_gold_gained(0, 15), Decimal("18.75"))
        self.assertEqual(engine.gain_gold(0, 15), 18)
        self.assertEqual(run.player(0).gold, 79 + 18)
        self.assertEqual(run.player(0).max_hp, 67)
        self.assertEqual(run.player(0).current_hp, 65)

    def test_ectoplasm_zeroes_gold_and_stops_after_gold(self) -> None:
        run = self.run_with(
            ("RELIC.ECTOPLASM", {}), ("RELIC.DRAGON_FRUIT", {})
        )
        engine = HookEngine(run)
        self.assertEqual(engine.modify_gold_gained(0, 15), Decimal(0))
        self.assertEqual(engine.gain_gold(0, 15), 0)
        self.assertEqual(run.player(0).gold, 79)
        self.assertEqual(run.player(0).max_hp, 66)

    # --------------------------------------------------------- potions
    def test_potion_force_and_procure_hooks(self) -> None:
        run = self.run_with("RELIC.WHITE_BEAST_STATUE")
        engine = HookEngine(run)
        self.assertTrue(engine.should_force_potion_reward(0, "monster"))
        self.assertTrue(engine.should_force_potion_reward(0, "elite"))
        self.assertFalse(engine.should_force_potion_reward(0, "shop"))
        self.assertTrue(engine.should_procure_potion(0, "POTION.X"))

        sozu_run = self.run_with("RELIC.SOZU")
        sozu = HookEngine(sozu_run)
        self.assertFalse(sozu.should_procure_potion(0, "POTION.X"))
        self.assertFalse(sozu.should_force_potion_reward(0, "monster"))

    # -------------------------------------------------------------- map
    def test_unknown_map_room_type_hooks(self) -> None:
        room_types = {"monster", "elite", "treasure", "shop", "event"}
        juzu = HookEngine(self.run_with("RELIC.JUZU_BRACELET"))
        self.assertEqual(
            juzu.modify_unknown_map_point_room_types(room_types),
            {"elite", "treasure", "shop", "event"},
        )
        adjacent = HookEngine(
            self.run_with(("RELIC.GOLDEN_COMPASS", {"GoldenPathAct": 1}))
        )
        self.assertEqual(
            adjacent.modify_unknown_map_point_room_types(room_types),
            {"event"},
        )
        inactive = HookEngine(
            self.run_with(("RELIC.GOLDEN_COMPASS", {"GoldenPathAct": 0}))
        )
        self.assertEqual(
            inactive.modify_unknown_map_point_room_types(room_types),
            room_types,
        )

    def test_lantern_key_map_and_next_event_hooks(self) -> None:
        run = self.run_with()
        run.current_act_index = 2
        run.player(0).deck.append(CardInstance("CARD.LANTERN_KEY"))
        engine = HookEngine(run)
        self.assertEqual(
            engine.modify_unknown_map_point_room_types(
                {"monster", "elite", "treasure", "shop", "event"}
            ),
            {"event"},
        )
        self.assertEqual(
            engine.modify_next_event("EVENT.SOMETHING"),
            "EVENT.WAR_HISTORIAN_REPY",
        )
        run.current_act_index = 1
        engine = HookEngine(run)
        self.assertEqual(
            engine.modify_next_event("EVENT.SOMETHING"),
            "EVENT.SOMETHING",
        )

    def test_mapgen_uses_unknown_room_hook(self) -> None:
        run = self.run_with(("RELIC.GOLDEN_COMPASS", {"GoldenPathAct": 1}))
        engine = HookEngine(run)
        rng = FixedRng()
        odds = UnknownOdds()
        self.assertEqual(
            odds.roll(rng, hook_engine=engine),
            "event",
        )
        self.assertEqual(rng.calls, 1)

    def test_deadly_events_odds_increase(self) -> None:
        run = self.run_with(modifiers=("MODIFIER.DEADLY_EVENTS",))
        engine = HookEngine(run)
        self.assertAlmostEqual(
            engine.modify_odds_increase_for_unrolled_room_type(
                "treasure", 0.02
            ),
            0.04,
            places=6,
        )
        self.assertEqual(
            engine.modify_odds_increase_for_unrolled_room_type(
                "shop", 0.03
            ),
            0.03,
        )

    # ---------------------------------------------------------- card pools
    def test_card_creation_pool_hooks(self) -> None:
        run = self.run_with(
            ("RELIC.DINGY_RUG", {}), ("RELIC.PRISMATIC_GEM", {})
        )
        engine = HookEngine(run)
        options = CardCreationOptions(
            ("Necrobinder",),
            "Encounter",
            "RegularEncounter",
            frozenset({"IsCardReward", "IsFromCombat"}),
        )
        result = engine.modify_card_reward_creation_options(0, options)
        self.assertEqual(
            result.card_pools,
            ("Ironclad", "Silent", "Regent", "Necrobinder", "Defect", "Colorless"),
        )
        inactive = CardCreationOptions(
            ("Necrobinder",),
            "Encounter",
            "RegularEncounter",
            frozenset({"IsCardReward", "IsFromCombat", "NoCardPoolModifications"}),
        )
        self.assertEqual(
            engine.modify_card_reward_creation_options(0, inactive),
            inactive,
        )

    def test_character_cards_adds_modifier_character_pool(self) -> None:
        run = self.run_with()
        run.add_modifier(
            "MODIFIER.CHARACTER_CARDS",
            {"CharacterModel": "CHARACTER.SILENT"},
        )
        engine = HookEngine(run)
        result = engine.modify_card_reward_creation_options(
            0, self.combat_reward
        )
        self.assertEqual(
            result.card_pools, ("Necrobinder", "Silent")
        )
        no_pools = CardCreationOptions(
            ("Necrobinder",),
            "Encounter",
            "RegularEncounter",
            frozenset(
                {
                    "IsCardReward",
                    "IsFromCombat",
                    "NoCardPoolModifications",
                }
            ),
        )
        self.assertEqual(
            engine.modify_card_reward_creation_options(0, no_pools),
            no_pools,
        )

    def test_character_cards_requires_saved_character(self) -> None:
        run = self.run_with(modifiers=("MODIFIER.CHARACTER_CARDS",))
        with self.assertRaises(HookContextError):
            HookEngine(run).modify_card_reward_creation_options(
                0, self.combat_reward
            )

    def test_saved_modifier_props_are_parsed(self) -> None:
        raw = copy.deepcopy(self.save.raw)
        raw["modifiers"] = [
            {
                "id": "MODIFIER.CHARACTER_CARDS",
                "props": {
                    "model_ids": [
                        {
                            "name": "CharacterModel",
                            "value": "CHARACTER.SILENT",
                        }
                    ]
                },
            }
        ]
        run = RunView.from_save(SaveFile(raw))
        instance = run.modifier_instance("MODIFIER.CHARACTER_CARDS")
        self.assertIsNotNone(instance)
        self.assertEqual(
            instance.props["CharacterModel"], "CHARACTER.SILENT"
        )

    def test_big_game_hunter_needs_card_factory_for_fallback(self) -> None:
        run = self.run_with()
        run.add_modifier("MODIFIER.BIG_GAME_HUNTER")
        options = CardCreationOptions(
            ("Necrobinder",),
            "Encounter",
            "EliteEncounter",
            frozenset({"IsCardReward", "IsFromCombat"}),
        )
        with self.assertRaises(HookContextError):
            HookEngine(run).modify_card_reward_creation_options(
                0, options
            )

    # ---------------------------------------------------------- card rewards
    def test_egg_reward_upgrades(self) -> None:
        run = self.run_with(
            ("RELIC.FROZEN_EGG", {}),
            ("RELIC.MOLTEN_EGG", {}),
            ("RELIC.TOXIC_EGG", {}),
        )
        engine = HookEngine(run)
        cards = [
            self.option("Bash"),
            self.option("Barricade"),
            self.option("Acrobatics"),
        ]
        engine.modify_card_reward_options(0, cards, self.combat_reward)
        self.assertTrue(all(card.upgraded for card in cards))
        no_upgrades = CardCreationOptions(
            ("Necrobinder",),
            "Encounter",
            "RegularEncounter",
            frozenset({"IsCardReward", "IsFromCombat", "NoHookUpgrades"}),
        )
        fresh = [
            self.option("Bash"),
            self.option("Barricade"),
            self.option("Acrobatics"),
        ]
        engine.modify_card_reward_options(0, fresh, no_upgrades)
        self.assertFalse(any(card.upgraded for card in fresh))

    def test_glitter_and_wing_charm_enchantments(self) -> None:
        run = self.run_with(
            ("RELIC.WING_CHARM", {}), ("RELIC.GLITTER", {})
        )
        engine = HookEngine(run)
        cards = [
            self.option("Bash"),
            self.option("Barricade"),
            self.option("Wound"),
        ]
        before = run.run_rng("niche").counter
        engine.modify_card_reward_options(0, cards, self.combat_reward)
        self.assertEqual(run.run_rng("niche").counter, before + 1)
        enchantments = [card.enchantment for card in cards]
        self.assertEqual(enchantments.count(("ENCHANTMENT.GLAM", 1)), 1)
        self.assertEqual(enchantments.count(("ENCHANTMENT.SWIFT", 1)), 1)
        self.assertIsNone(cards[2].enchantment)

    def test_silken_tress_is_used_after_triggering(self) -> None:
        run = self.run_with("RELIC.SILKEN_TRESS")
        engine = HookEngine(run)
        cards = [self.option("Bash")]
        engine.modify_card_reward_options(0, cards, self.combat_reward)
        self.assertEqual(cards[0].enchantment, ("ENCHANTMENT.GLAM", 1))
        self.assertTrue(
            run.player(0).relic("SILKEN_TRESS").props["IsUsed"]
        )
        second = [self.option("Acrobatics")]
        engine.modify_card_reward_options(0, second, self.combat_reward)
        self.assertIsNone(second[0].enchantment)

    def test_silver_crucible_uses_and_after_hooks(self) -> None:
        run = self.run_with("RELIC.SILVER_CRUCIBLE")
        engine = HookEngine(run)
        for expected in (1, 2, 3):
            cards = [self.option("Bash")]
            engine.modify_card_reward_options(
                0, cards, self.combat_reward
            )
            self.assertTrue(cards[0].upgraded)
            self.assertEqual(
                run.player(0).relic("SILVER_CRUCIBLE").props["TimesUsed"],
                expected,
            )
        cards = [self.option("Acrobatics")]
        engine.modify_card_reward_options(0, cards, self.combat_reward)
        self.assertFalse(cards[0].upgraded)
        self.assertEqual(
            run.player(0).relic("SILVER_CRUCIBLE").props["TimesUsed"], 3
        )
        self.assertFalse(engine.should_generate_treasure(0))
        run.player(0).relic("SILVER_CRUCIBLE").props[
            "TreasureRoomsEntered"
        ] = 2
        self.assertTrue(engine.should_generate_treasure(0))

    def test_lava_lamp_requires_combat_and_no_damage(self) -> None:
        run = self.run_with(("RELIC.LAVA_LAMP", {}))
        run.current_room_type = "monster"
        engine = HookEngine(run)
        cards = [self.option("Bash")]
        engine.modify_card_reward_options(0, cards, self.combat_reward)
        self.assertTrue(cards[0].upgraded)

        damaged = self.run_with(
            ("RELIC.LAVA_LAMP", {"TookDamageThisCombat": True})
        )
        damaged.current_room_type = "monster"
        cards = [self.option("Acrobatics")]
        HookEngine(damaged).modify_card_reward_options(
            0, cards, self.combat_reward
        )
        self.assertFalse(cards[0].upgraded)

        event = self.run_with(("RELIC.LAVA_LAMP", {}))
        event.current_room_type = "event"
        cards = [self.option("Acrobatics")]
        HookEngine(event).modify_card_reward_options(
            0, cards, self.combat_reward
        )
        self.assertFalse(cards[0].upgraded)

    def test_fresnel_lens_uses_card_gains_block_metadata(self) -> None:
        run = self.run_with("RELIC.FRESNEL_LENS")
        cards = [
            self.option("DefendNecrobinder"),
            self.option("Bash"),
            self.option("Barricade"),
        ]
        HookEngine(run).modify_card_reward_options(
            0, cards, self.combat_reward
        )
        self.assertEqual(cards[0].enchantment, ("ENCHANTMENT.NIMBLE", 2))
        self.assertIsNone(cards[1].enchantment)
        self.assertIsNone(cards[2].enchantment)

    def test_lasting_candy_early_creation_is_not_silently_ignored(self) -> None:
        run = self.run_with(
            ("RELIC.LASTING_CANDY", {"CombatRewardsSeen": 1})
        )
        engine = HookEngine(run)
        with self.assertRaises(UnsupportedHookError):
            engine.modify_card_reward_options(
                0, [self.option("Bash")], self.combat_reward
            )

    # ---------------------------------------------------------- reward lists
    def test_prayer_wheel_black_star_and_white_star(self) -> None:
        prayer_wheel = self.run_with("RELIC.PRAYER_WHEEL")
        rewards: list = []
        HookEngine(prayer_wheel).modify_rewards(
            0, rewards, "monster"
        )
        self.assertEqual(len(rewards), 1)
        self.assertIsInstance(rewards[0], CardRewardSpec)
        self.assertEqual(rewards[0].options.rarity_odds, "RegularEncounter")
        self.assertTrue(rewards[0].options.has_flag("IsCardReward"))

        white_star = self.run_with("RELIC.WHITE_STAR")
        rewards = []
        HookEngine(white_star).modify_rewards(0, rewards, "elite")
        self.assertEqual(len(rewards), 1)
        self.assertEqual(rewards[0].options.rarity_odds, "BossEncounter")

        black_star = self.run_with("RELIC.BLACK_STAR")
        rewards = []
        HookEngine(black_star).modify_rewards(0, rewards, "elite")
        self.assertEqual(len(rewards), 1)
        self.assertIsInstance(rewards[0], RelicRewardSpec)

    def test_amethyst_aubergine_and_lava_rock(self) -> None:
        amethyst = self.run_with("RELIC.AMETHYST_AUBERGINE")
        rewards: list = []
        HookEngine(amethyst).modify_rewards(0, rewards, "monster")
        self.assertEqual(len(rewards), 1)
        self.assertEqual(rewards[0].amount, 15)
        amethyst.current_act_index = 2
        rewards = []
        HookEngine(amethyst).modify_rewards(0, rewards, "boss")
        self.assertEqual(rewards, [])

        lava_rock = self.run_with("RELIC.LAVA_ROCK")
        lava_rock.current_act_index = 0
        rewards = []
        HookEngine(lava_rock).modify_rewards(0, rewards, "boss")
        self.assertEqual(len(rewards), 2)
        self.assertTrue(
            lava_rock.player(0).relic("LAVA_ROCK").props["HasTriggered"]
        )
        rewards = []
        HookEngine(lava_rock).modify_rewards(0, rewards, "boss")
        self.assertEqual(rewards, [])

    def test_wongo_ticket_is_marked_after_modifying_rewards(self) -> None:
        run = self.run_with(
            ("RELIC.WONGOS_MYSTERY_TICKET", {"CombatsFinished": 5})
        )
        rewards: list = []
        HookEngine(run).modify_rewards(0, rewards, "monster")
        self.assertEqual(len(rewards), 3)
        self.assertIsInstance(rewards[0], RelicRewardSpec)
        self.assertTrue(
            run.player(0).relic(
                "WONGOS_MYSTERY_TICKET"
            ).props["GaveRelic"]
        )

    def test_reward_after_hooks_can_be_deferred(self) -> None:
        run = self.run_with(
            ("RELIC.WONGOS_MYSTERY_TICKET", {"CombatsFinished": 5})
        )
        rewards: list = []
        engine = HookEngine(run)
        engine.modify_rewards(0, rewards, "monster", defer_after=True)
        self.assertEqual(len(rewards), 3)
        self.assertFalse(
            run.player(0).relic(
                "WONGOS_MYSTERY_TICKET"
            ).props.get("GaveRelic", False)
        )
        engine.after_modifying_rewards()
        self.assertTrue(
            run.player(0).relic(
                "WONGOS_MYSTERY_TICKET"
            ).props["GaveRelic"]
        )

    def test_driftwood_midas_and_vintage(self) -> None:
        driftwood = self.run_with("RELIC.DRIFTWOOD")
        card_reward = CardRewardSpec(0, self.combat_reward)
        HookEngine(driftwood).modify_rewards(
            0, [card_reward], "monster"
        )
        self.assertTrue(card_reward.can_reroll)

        midas = self.run_with(modifiers=("MODIFIER.MIDAS",))
        rewards: list = [
            GoldRewardSpec(0, amount=10),
            GoldRewardSpec(0, amount=15),
        ]
        HookEngine(midas).modify_rewards(0, rewards, "monster")
        self.assertEqual([r.amount for r in rewards], [20, 30])

        vintage = self.run_with(modifiers=("MODIFIER.VINTAGE",))
        rewards = [CardRewardSpec(0, self.combat_reward)]
        HookEngine(vintage).modify_rewards(0, rewards, "monster")
        self.assertIsInstance(rewards[0], RelicRewardSpec)

    def test_lasting_candy_counts_card_reward_sets(self) -> None:
        run = self.run_with("RELIC.LASTING_CANDY")
        engine = HookEngine(run)
        card_reward = CardRewardSpec(0, self.combat_reward)
        engine.before_combat_reward_offered(0, [card_reward])
        self.assertEqual(
            run.player(0).relic("LASTING_CANDY").props[
                "CombatRewardsSeen"
            ],
            1,
        )
        engine.before_combat_reward_offered(
            0, [GoldRewardSpec(0, amount=10)]
        )
        self.assertEqual(
            run.player(0).relic("LASTING_CANDY").props[
                "CombatRewardsSeen"
            ],
            1,
        )

    # ------------------------------------------------------------- merchant
    def test_merchant_price_discounts_and_local_context(self) -> None:
        run = self.run_with(
            ("RELIC.MEMBERSHIP_CARD", {}), ("RELIC.THE_COURIER", {})
        )
        run.current_room_type = "shop"
        engine = HookEngine(run)
        self.assertEqual(engine.modify_merchant_price(0, 100), 40)
        self.assertTrue(engine.should_refill_merchant_entry(0))

        # A remote player's Membership Card does not reduce the local view.
        remote_run = copy.deepcopy(self.base)
        remote_run.player(1).relics.append(
            RelicInstance("RELIC.MEMBERSHIP_CARD")
        )
        remote_run.current_room_type = "shop"
        remote = HookEngine(remote_run)
        self.assertEqual(remote.modify_merchant_price(1, 100), 100)

        run.current_room_type = "monster"
        self.assertEqual(engine.modify_merchant_price(0, 100), 100)

    def test_hoarder_disables_card_removal(self) -> None:
        run = self.run_with(modifiers=("MODIFIER.HOARDER",))
        engine = HookEngine(run)
        self.assertFalse(engine.should_allow_merchant_card_removal(0))
        plain = HookEngine(self.run_with())
        self.assertTrue(plain.should_allow_merchant_card_removal(0))

    def test_merchant_egg_upgrades_and_maw_bank(self) -> None:
        run = self.run_with(
            ("RELIC.FROZEN_EGG", {}),
            ("RELIC.MOLTEN_EGG", {}),
            ("RELIC.TOXIC_EGG", {}),
            ("RELIC.MAW_BANK", {}),
        )
        engine = HookEngine(run)
        cards = [
            self.option("Bash"),
            self.option("Barricade"),
            self.option("Acrobatics"),
        ]
        engine.modify_merchant_card_creation_results(0, cards)
        self.assertTrue(all(card.upgraded for card in cards))
        engine.after_item_purchased(0, 0)
        self.assertFalse(
            run.player(0).relic("MAW_BANK").props.get(
                "HasItemBeenBought", False
            )
        )
        engine.after_item_purchased(0, 10)
        self.assertTrue(
            run.player(0).relic("MAW_BANK").props["HasItemBeenBought"]
        )


if __name__ == "__main__":
    unittest.main()
