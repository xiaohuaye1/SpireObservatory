from __future__ import annotations

import unittest

from sts2.potions import PotionDatabase
from sts2.relics import RelicDatabase
from sts2.runops import RunOperations
from sts2.runview import CardInstance, RunView
from sts2.shopengine import ShopInventoryBuilder
from sts2.shop_session import ShopSession
from sts2.shops import ShopRelicOffer, ShopStock

from tests.helpers import load_fixture


class ShopSessionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.save, self.cards, self.pools = load_fixture()
        self.relic_db = RelicDatabase.load()
        self.potion_db = PotionDatabase.load()

    def _run(
        self,
        *,
        gold: int = 2000,
        relic_ids: tuple[str, ...] = (),
        free_potion: bool = False,
        hoarder: bool = False,
    ) -> RunView:
        run = RunView.from_save(self.save)
        player = run.player(0)
        player.gold = gold
        if free_potion:
            player.potions.pop(0)
        if hoarder:
            run.add_modifier("MODIFIER.HOARDER")
        ops = RunOperations(run, cards=self.cards)
        for relic_id in relic_ids:
            ops.obtain_relic(0, relic_id)
        return run

    def _builder(self, run: RunView) -> ShopInventoryBuilder:
        return ShopInventoryBuilder(
            run,
            self.cards,
            pools=self.pools,
            relic_db=self.relic_db,
            potion_db=self.potion_db,
        )

    def _session(self, run: RunView) -> ShopSession:
        return self._builder(run).generate_session(0)

    def _add_relic(self, run: RunView, relic_id: str) -> None:
        RunOperations(run, cards=self.cards).obtain_relic(0, relic_id)

    @staticmethod
    def _rng_counters(run: RunView) -> tuple[int, int]:
        player = run.player(0)
        return (
            player.rewards_rng.counter,
            player.shops_rng.counter,
        )

    def test_session_initial_stock_matches_builder_stock(self) -> None:
        stock_run = self._run()
        stock = self._builder(stock_run).generate(0)
        session_run = self._run()
        session = self._session(session_run)
        state = session.stock

        self.assertEqual(
            self._rng_counters(stock_run),
            self._rng_counters(session_run),
        )
        for generated, current in zip(
            stock.colored, state.colored
        ):
            self.assertIsNotNone(current)
            self.assertEqual(generated.card.id, current.card.id)
            self.assertEqual(generated.price, current.price)
            self.assertEqual(generated.on_sale, current.on_sale)
            self.assertEqual(generated.base_price, current.base_price)
        for generated, current in zip(
            stock.colorless, state.colorless
        ):
            self.assertIsNotNone(current)
            self.assertEqual(generated.card.id, current.card.id)
            self.assertEqual(generated.price, current.price)
        for generated, current in zip(
            stock.relic_offers, state.relic_offers
        ):
            self.assertIsNotNone(current)
            self.assertEqual(generated.relic.id, current.relic.id)
            self.assertEqual(generated.price, current.price)
        for generated, current in zip(
            stock.potion_offers, state.potion_offers
        ):
            self.assertIsNotNone(current)
            self.assertEqual(generated.potion.id, current.potion.id)
            self.assertEqual(generated.price, current.price)
        assert stock.card_removal is not None
        assert state.card_removal is not None
        self.assertEqual(
            stock.card_removal.price, state.card_removal.price
        )
        self.assertEqual(
            stock.card_removal.base_price,
            state.card_removal.base_price,
        )

    def test_card_purchase_and_gold_checks(self) -> None:
        run = self._run()
        player = run.player(0)
        session = self._session(run)
        counters = self._rng_counters(run)
        offers = session.stock
        sale_index = next(
            index
            for index, offer in enumerate(offers.colored)
            if offer is not None and offer.on_sale
        )
        offer = offers.colored[sale_index]
        assert offer is not None
        gold_before = player.gold
        result = session.purchase_colored(sale_index)
        self.assertTrue(result.success)
        self.assertEqual(result.gold_spent, offer.price)
        self.assertEqual(
            result.after_item_purchased_gold, offer.price
        )
        self.assertEqual(player.gold, gold_before - offer.price)
        self.assertIsNone(session.stock.colored[sale_index])
        self.assertEqual(self._rng_counters(run), counters)
        assert result.card is not None
        self.assertEqual(result.card.card.id, offer.card.id)
        self.assertEqual(
            result.card.card.upgrade_level,
            1 if offer.upgraded else 0,
        )

        player.gold = 0
        second = session.purchase_colored(
            next(
                index
                for index, current in enumerate(
                    session.stock.colored
                )
                if current is not None
            )
        )
        self.assertFalse(second.success)
        self.assertEqual(second.reason, "not_enough_gold")
        self.assertEqual(
            session.purchase_colored(99).reason, "out_of_stock"
        )

    def test_relic_purchase_and_cauldron_rewards(self) -> None:
        run = self._run()
        player = run.player(0)
        session = self._session(run)
        counters = self._rng_counters(run)
        offer = session.stock.relic_offers[1]
        assert offer is not None
        gold_before = player.gold
        max_hp_before = player.max_hp
        result = session.purchase_relic(1)
        self.assertTrue(result.success)
        self.assertEqual(result.gold_spent, offer.price)
        self.assertEqual(player.gold, gold_before - offer.price)
        self.assertEqual(player.max_hp, max_hp_before + 7)
        self.assertIsNone(session.stock.relic_offers[1])
        self.assertEqual(self._rng_counters(run), counters)
        self.assertIn(
            "RELIC.STRAWBERRY",
            [relic.id for relic in player.relics],
        )

        run = self._run()
        player = run.player(0)
        session = self._session(run)
        gold_before = player.gold
        counter = player.rewards_rng.counter
        result = session.purchase_relic(2)
        self.assertTrue(result.success)
        self.assertEqual(player.gold, gold_before - result.gold_spent)
        self.assertIsNone(session.stock.relic_offers[2])
        offer, = session.ops.pickups
        self.assertEqual(offer["id"], "RELIC.CAULDRON")
        self.assertEqual([p["id"] for p in offer["potions"]], [
            "POTION.OROBIC_ACID", "POTION.FRUIT_JUICE", "POTION.HEART_OF_IRON",
            "POTION.DUPLICATOR", "POTION.VULNERABLE_POTION",
        ])
        self.assertEqual(player.rewards_rng.counter - counter, 10)

    def test_potion_purchase_failures_and_success(self) -> None:
        run = self._run()
        player = run.player(0)
        session = self._session(run)
        full = session.purchase_potion(0)
        self.assertFalse(full.success)
        self.assertEqual(full.reason, "potion_too_full")
        self.assertIsNotNone(session.stock.potion_offers[0])

        run = self._run(free_potion=True)
        player = run.player(0)
        self._add_relic(run, "RELIC.SOZU")
        session = self._session(run)
        forbidden = session.purchase_potion(0)
        self.assertFalse(forbidden.success)
        self.assertEqual(forbidden.reason, "potion_not_allowed")
        self.assertIsNotNone(session.stock.potion_offers[0])

        run = self._run(free_potion=True)
        player = run.player(0)
        session = self._session(run)
        counters = self._rng_counters(run)
        offer = session.stock.potion_offers[0]
        assert offer is not None
        gold_before = player.gold
        result = session.purchase_potion(0)
        self.assertTrue(result.success)
        self.assertEqual(player.gold, gold_before - offer.price)
        self.assertIn(
            "POTION.FLEX_POTION", [p.id for p in player.potions]
        )
        self.assertIsNone(session.stock.potion_offers[0])
        self.assertEqual(self._rng_counters(run), counters)

    def test_card_removal_and_failures(self) -> None:
        run = self._run()
        player = run.player(0)
        session = self._session(run)
        counters = self._rng_counters(run)
        card = next(
            card
            for card in player.deck
            if self.cards.get(card.id).is_removable_at(
                card.upgrade_level
            )
        )
        card_id = card.id
        before_count = [c.id for c in player.deck].count(card_id)
        gold_before = player.gold
        used_before = player.card_shop_removals_used
        offer = session.stock.card_removal
        assert offer is not None
        result = session.purchase_card_removal(card)
        self.assertTrue(result.success)
        self.assertEqual(result.gold_spent, 150)
        self.assertEqual(
            player.gold, gold_before - offer.price
        )
        self.assertEqual(
            player.card_shop_removals_used, used_before + 1
        )
        self.assertFalse(
            any(current is card for current in player.deck)
        )
        self.assertEqual(
            [c.id for c in player.deck].count(card_id),
            before_count - 1,
        )
        self.assertEqual(self._rng_counters(run), counters)
        current = session.stock.card_removal
        assert current is not None
        self.assertTrue(current.used)
        self.assertEqual(current.price, 150)
        self.assertEqual(
            session.purchase_card_removal(
                player.deck[0]
            ).reason,
            "removal_used",
        )

        run = self._run()
        player = run.player(0)
        session = self._session(run)
        non_removable = next(
            card
            for card in player.deck
            if not self.cards.get(card.id).is_removable_at(
                card.upgrade_level
            )
        )
        self.assertEqual(
            session.purchase_card_removal(
                non_removable
            ).reason,
            "card_not_removable",
        )
        self.assertEqual(
            session.purchase_card_removal(
                CardInstance(id=self.cards.get("StrikeNecrobinder").id)
            ).reason,
            "card_not_in_deck",
        )
        self.assertEqual(
            session.purchase_card_removal(None).reason,
            "removal_canceled",
        )

        run = self._run(gold=100)
        session = self._session(run)
        self.assertEqual(
            session.purchase_card_removal(
                run.player(0).deck[0]
            ).reason,
            "not_enough_gold",
        )

        run = self._run(hoarder=True)
        session = self._session(run)
        current = session.stock.card_removal
        assert current is not None
        self.assertTrue(current.used)
        self.assertEqual(
            session.purchase_card_removal(
                run.player(0).deck[0]
            ).reason,
            "removal_used",
        )

    def test_courier_restocks_and_consumes_expected_rng(self) -> None:
        run = self._run(
            relic_ids=("RELIC.THE_COURIER",), free_potion=True
        )
        player = run.player(0)
        session = self._session(run)
        initial = session.stock
        old_card_ids = {
            offer.card.class_name
            for offer in initial.all_offers
            if offer is not None
        }

        counters = self._rng_counters(run)
        old_colored = initial.colored[0]
        assert old_colored is not None
        card_result = session.purchase_colored(0)
        self.assertTrue(card_result.success)
        new_colored = session.stock.colored[0]
        assert new_colored is not None
        self.assertNotIn(
            new_colored.card.class_name, old_card_ids
        )
        self.assertEqual(new_colored.card.type, old_colored.card.type)
        self.assertFalse(new_colored.on_sale)
        self.assertEqual(
            (
                player.rewards_rng.counter - counters[0],
                player.shops_rng.counter - counters[1],
            ),
            (2, 2),
        )

        counters = self._rng_counters(run)
        old_colorless = session.stock.colorless[0]
        assert old_colorless is not None
        colorless_result = session.purchase_colorless(0)
        self.assertTrue(colorless_result.success)
        new_colorless = session.stock.colorless[0]
        assert new_colorless is not None
        self.assertEqual(
            new_colorless.card.rarity, old_colorless.card.rarity
        )
        self.assertEqual(
            (
                player.rewards_rng.counter - counters[0],
                player.shops_rng.counter - counters[1],
            ),
            (1, 2),
        )

        counters = self._rng_counters(run)
        old_relic = session.stock.relic_offers[0]
        assert old_relic is not None
        relic_result = session.purchase_relic(0)
        self.assertTrue(relic_result.success)
        new_relic = session.stock.relic_offers[0]
        assert new_relic is not None
        self.assertNotEqual(
            new_relic.relic.id, old_relic.relic.id
        )
        self.assertEqual(
            (
                player.rewards_rng.counter - counters[0],
                player.shops_rng.counter - counters[1],
            ),
            (1, 1),
        )

        counters = self._rng_counters(run)
        old_potion = session.stock.potion_offers[0]
        assert old_potion is not None
        potion_result = session.purchase_potion(0)
        self.assertTrue(potion_result.success)
        new_potion = session.stock.potion_offers[0]
        assert new_potion is not None
        self.assertEqual(
            (
                player.rewards_rng.counter - counters[0],
                player.shops_rng.counter - counters[1],
            ),
            (0, 3),
        )

    def test_acquiring_courier_restocks_and_reports_post_purchase_cost(
        self,
    ) -> None:
        run = self._run()
        builder = self._builder(run)
        stock = builder.generate(0)
        courier = self.relic_db.get("TheCourier")
        courier_offer = ShopRelicOffer(
            relic=courier,
            price=200,
            requested_rarity="Shop",
            base_price=200,
        )
        custom = ShopStock(
            colored=stock.colored,
            colorless=stock.colorless,
            on_sale_index=stock.on_sale_index,
            relic_offers=[courier_offer, *stock.relic_offers[1:]],
            potion_offers=stock.potion_offers,
            card_removal=stock.card_removal,
        )
        session = ShopSession(builder, custom, 0)
        player = run.player(0)
        counters = self._rng_counters(run)
        result = session.purchase_relic(0)
        self.assertTrue(result.success)
        self.assertEqual(result.gold_spent, 200)
        self.assertEqual(result.after_item_purchased_gold, 160)
        self.assertIsNotNone(session.stock.relic_offers[0])
        self.assertEqual(
            (
                player.rewards_rng.counter - counters[0],
                player.shops_rng.counter - counters[1],
            ),
            (1, 1),
        )

    def test_price_hooks_apply_to_live_session_stock(self) -> None:
        run = self._run()
        session = self._session(run)
        initial = session.stock
        card_base = initial.colored[0].base_price
        relic_base = initial.relic_offers[0].base_price
        potion_base = initial.potion_offers[0].base_price
        removal_base = initial.card_removal.base_price
        assert card_base is not None
        assert relic_base is not None
        assert potion_base is not None
        assert removal_base is not None

        self._add_relic(run, "RELIC.MEMBERSHIP_CARD")
        discounted = session.stock
        self.assertEqual(
            discounted.colored[0].price, int(card_base * 0.5)
        )
        self.assertEqual(
            discounted.relic_offers[0].price,
            int(relic_base * 0.5),
        )
        self.assertEqual(
            discounted.potion_offers[0].price,
            int(potion_base * 0.5),
        )
        self.assertEqual(
            discounted.card_removal.price,
            int(removal_base * 0.5),
        )

        self._add_relic(run, "RELIC.THE_COURIER")
        both = session.stock
        self.assertEqual(
            both.colored[0].price, int(card_base * 0.5 * 0.8)
        )
        self.assertEqual(
            both.relic_offers[0].price,
            int(relic_base * 0.5 * 0.8),
        )
        self.assertEqual(
            both.potion_offers[0].price,
            int(potion_base * 0.5 * 0.8),
        )
        self.assertEqual(
            both.card_removal.price,
            int(removal_base * 0.5 * 0.8),
        )

    def test_purchase_updates_card_creation_results(self) -> None:
        run = self._run(free_potion=True)
        player = run.player(0)
        session = self._session(run)
        skills_before = [
            offer
            for offer in session.stock.all_offers
            if offer is not None and offer.card.type == "Skill"
        ]
        self.assertTrue(skills_before)
        self.assertTrue(
            all(not offer.upgraded for offer in skills_before)
        )
        self._add_relic(run, "RELIC.TOXIC_EGG")
        self.assertTrue(session.purchase_potion(0).success)
        skills_after = [
            offer
            for offer in session.stock.all_offers
            if offer is not None and offer.card.type == "Skill"
        ]
        self.assertTrue(skills_after)
        self.assertTrue(all(offer.upgraded for offer in skills_after))
        skill_index = next(
            index
            for index, offer in enumerate(session.stock.colored)
            if offer is not None and offer.card.type == "Skill"
        )
        purchased = session.purchase_colored(skill_index)
        self.assertTrue(purchased.success)
        assert purchased.card is not None
        self.assertEqual(purchased.card.card.upgrade_level, 1)

    def test_maw_bank_after_item_purchased(self) -> None:
        run = self._run(relic_ids=("RELIC.MAW_BANK",))
        player = run.player(0)
        session = self._session(run)
        self.assertTrue(session.purchase_colored(0).success)
        relic = player.relic("RELIC.MAW_BANK")
        self.assertIsNotNone(relic)
        assert relic is not None
        self.assertTrue(relic.props.get("HasItemBeenBought"))

    def test_hoarder_disables_removal_and_clones_bought_card(self) -> None:
        run = self._run(hoarder=True)
        player = run.player(0)
        session = self._session(run)
        self.assertTrue(session.stock.card_removal.used)
        deck_before = len(player.deck)
        self.assertTrue(session.purchase_colored(0).success)
        self.assertEqual(len(player.deck), deck_before + 3)


if __name__ == "__main__":
    unittest.main()
