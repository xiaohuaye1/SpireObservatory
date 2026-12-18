"""Combat RewardsSet generation with hook-aware population.

This follows the game's post-combat flow:

1. create the initial room rewards (potion drop roll happens here),
2. populate every initial reward in list order,
3. run ModifyRewards early+late,
4. populate newly added/replaced unpopulated rewards,
5. sort by RewardsSetIndex,
6. run BeforeCombatRewardOffered.

The returned descriptors contain identities (potions, relics) and card
options. Out-of-combat claims delegate to RunOperations, including interactive
relic acquisitions. The caller owns the remaining reward-screen state.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

from .cardcreation import CardCreationOptions
from .cardfactory import CardFactory
from .cards import CardDatabase
from .hooks import HookEngine
from .pools import CardPools
from .potionfactory import PotionFactory
from .potions import PotionDatabase
from .relicfactory import RelicFactory
from .relics import RelicDatabase
from .rewards import combat_gold_range, roll_potion_drop
from .rewardspec import (
    CardRewardSpec,
    GoldRewardSpec,
    PotionRewardSpec,
    RelicRewardSpec,
    RewardSpec,
)
from .rng import f32
from .runops import (
    CardAddResult,
    PotionProcurement,
    RunOperations,
    card_instance_from_option,
)
from .runview import RelicInstance, RunView


class UnsupportedRewardContextError(RuntimeError):
    """The save/room triggers a reward rule that is not modeled yet."""


@dataclass
class GeneratedCombatRewards:
    player_index: int
    room_type: str
    rewards: list[RewardSpec]
    potion_drop: bool
    potion_reward_odds: float
    card_rarity_offset: float
    final_boss: bool
    rewards_from_room: bool = True

    def by_type(self, reward_type: type) -> list:
        return [reward for reward in self.rewards if isinstance(reward, reward_type)]


class CombatRewardBuilder:
    def __init__(
        self,
        run: RunView,
        cards: CardDatabase,
        *,
        pools: CardPools | None = None,
        potion_db: PotionDatabase | None = None,
        relic_db: RelicDatabase | None = None,
        hooks: HookEngine | None = None,
    ) -> None:
        self.run = run
        self.cards = cards
        self.hooks = hooks or HookEngine(run)
        self.card_factory = CardFactory(run, cards, pools, self.hooks)
        self.potion_factory = PotionFactory(
            run, potion_db or PotionDatabase.load()
        )
        self.relic_factory = RelicFactory(
            run, relic_db or RelicDatabase.load()
        )
        self.ops = RunOperations(run, cards=cards, hooks=self.hooks)

    # ------------------------------------------------------------ helpers
    def _is_tutorial_context(self, player_index: int) -> bool:
        player = self.run.player(player_index)
        return (
            player.number_of_runs == 0
            and len(player.unlocked_epochs) == 0
            and player.character == "Ironclad"
        )

    def _add_gold(
        self,
        rewards: list[RewardSpec],
        player_index: int,
        room_type: str,
        gold_range: tuple[int, int] | None,
        gold_proportion: float,
    ) -> None:
        low, high = gold_range if gold_range is not None else combat_gold_range(room_type, self.run.ascension)
        if room_type == "monster":
            proportion = f32(gold_proportion)
            if proportion <= 0.0:
                return
            # RewardsSet multiplies two floats before Math.Round widens the
            # product to double and rounds midpoint values to even.
            low = round(f32(f32(low) * proportion))
            high = round(f32(f32(high) * proportion))
        rewards.append(
            GoldRewardSpec(
                player_index,
                min_amount=low,
                max_amount=high,
            )
        )

    def _populate(self, reward: RewardSpec) -> None:
        player = self.run.player(reward.player_index)
        if isinstance(reward, GoldRewardSpec):
            if reward.min_amount is None or reward.max_amount is None:
                raise ValueError("gold reward has no range")
            reward.amount = player.rewards_rng.next_int(
                reward.min_amount, reward.max_amount + 1
            )
        elif isinstance(reward, CardRewardSpec):
            if reward.cards is None:
                # Hardening only: callers should supply the actual
                # character potion/card context.
                if player.character is None:
                    raise ValueError(
                        f"player {reward.player_index} has no character"
                    )
                reward.cards = self.card_factory.create_for_reward(
                    reward.player_index,
                    reward.options,
                    reward.option_count,
                )
        elif isinstance(reward, PotionRewardSpec):
            if reward.potion_id is None:
                potion = self.potion_factory.create_random_potion_out_of_combat(
                    reward.player_index
                )
                reward.potion_id = potion.id
        elif isinstance(reward, RelicRewardSpec):
            if reward.relic_id is None:
                relic = self.relic_factory.pull_next_relic_from_front(
                    reward.player_index,
                    rarity=reward.rarity,
                )
                reward.relic_id = relic.id
        else:
            raise TypeError(f"unsupported reward type: {type(reward).__name__}")

    def _populate_missing(self, rewards: Iterable[RewardSpec]) -> None:
        for reward in rewards:
            if not reward.populated:
                self._populate(reward)

    # ------------------------------------------------------------- public
    def generate(
        self,
        player_index: int,
        room_type: str,
        *,
        should_give_rewards: bool = True,
        extra_rewards: Iterable[RewardSpec] = (),
        gold_range: tuple[int, int] | None = None,
        gold_proportion: float = 1.0,
    ) -> GeneratedCombatRewards:
        """Generate one combat's rewards.

        gold_range overrides the inclusive encounter bounds after ascension
        adjustments, before GoldProportion. Only normal monsters scale gold.
        """
        if room_type not in ("monster", "elite", "boss"):
            raise ValueError(f"not a combat room: {room_type}")
        player = self.run.player(player_index)
        self.run.current_room_type = room_type
        final_boss = (
            room_type == "boss"
            and self.run.current_act_index >= self.run.act_count - 1
        )

        if not should_give_rewards:
            return GeneratedCombatRewards(
                player_index=player_index,
                room_type=room_type,
                rewards=[],
                potion_drop=False,
                potion_reward_odds=player.potion_reward_odds,
                card_rarity_offset=player.card_rarity_offset,
                final_boss=final_boss,
                rewards_from_room=False,
            )

        rewards: list[RewardSpec] = []
        potion_drop = False

        if not final_boss:
            if self._is_tutorial_context(player_index):
                raise UnsupportedRewardContextError(
                    "first-run tutorial rewards (number_of_runs == 0, no "
                    "unlocked epochs, Ironclad) are not modeled"
                )
            self._add_gold(
                rewards,
                player_index,
                room_type,
                gold_range,
                gold_proportion,
            )

            forced = self.hooks.should_force_potion_reward(
                player_index, room_type
            )
            if forced:
                potion_drop = True
            else:
                potion_drop, new_odds = roll_potion_drop(
                    player.rewards_rng,
                    player.potion_reward_odds,
                    room_type,
                )
                player.potion_reward_odds = f32(new_odds)
            if potion_drop:
                rewards.append(PotionRewardSpec(player_index))

            options = CardCreationOptions.for_room(
                player.character or "", room_type
            ).with_flags("IsFromCombat", "IsCardReward")
            rewards.append(
                CardRewardSpec(
                    player_index,
                    options,
                    3,
                )
            )
            if room_type == "elite":
                rewards.append(RelicRewardSpec(player_index))
            rewards.extend(extra_rewards)

        # Initial rewards (including EventRoom CombatRoom.ExtraRewards) are
        # all populated before ModifyRewards sees them.
        self._populate_missing(rewards)

        rewards = self.hooks.modify_rewards(
            player_index, rewards, room_type, defer_after=True
        )
        self._populate_missing(rewards)
        self.hooks.after_modifying_rewards()

        # RewardsSet.GenerateWithoutOffering sorts before BeforeCombatRewardOffered.
        rewards.sort(key=lambda reward: reward.set_index)
        self.hooks.before_combat_reward_offered(player_index, rewards)

        return GeneratedCombatRewards(
            player_index=player_index,
            room_type=room_type,
            rewards=rewards,
            potion_drop=potion_drop,
            potion_reward_odds=player.potion_reward_odds,
            card_rarity_offset=player.card_rarity_offset,
            final_boss=final_boss,
        )

    def claim_gold(self, reward: GoldRewardSpec) -> int:
        """Select a gold reward and apply ModifyGoldGained/AfterGoldGained.

        The caller decides whether to claim or skip the reward.  This models
        the gold-selection path only; card/potion/relic selection side effects
        remain separate layers.
        """
        if reward.amount is None:
            raise ValueError("gold reward has not been populated")
        return self.hooks.gain_gold(reward.player_index, reward.amount)

    def claim_potion(
        self, reward: PotionRewardSpec
    ) -> PotionProcurement:
        """Procure the potion out of combat.

        The caller manages the reward screen.  In the game, ``not_allowed``
        consumes a reward selection without awarding a potion while
        ``too_full`` leaves the reward available.
        """
        if reward.potion_id is None:
            raise ValueError("potion reward has not been populated")
        return self.ops.procure_potion(
            reward.player_index, reward.potion_id
        )

    def claim_card(
        self, reward: CardRewardSpec, option_index: int
    ) -> CardAddResult:
        """Add the chosen card option to the deck (caller removes the reward)."""
        if reward.cards is None:
            raise ValueError("card reward has not been populated")
        option = reward.cards[option_index]
        return self.ops.add_card_to_deck(
            reward.player_index,
            card_instance_from_option(option),
        )

    def claim_relic(self, reward: RelicRewardSpec, *, action=None) -> RelicInstance:
        """Obtain a relic; raises if its AfterObtained hook is unimplemented."""
        if reward.relic_id is None:
            raise ValueError("relic reward has not been populated")
        return self.ops.obtain_relic(
            reward.player_index, reward.relic_id, action=action
        )
