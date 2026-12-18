"""Relic/modifier hook engine for the non-combat run systems.

The engine mirrors the order in ``RunState.IterateHookListeners`` for the
listener kinds that can affect the modeled systems:

    deck cards -> relics -> potions -> run modifiers

Enchantment listeners are checked separately by the extractor; none of the
hooks implemented here have enchantment/potion overrides in the current game
build.  Unsupported overrides are a hard error rather than being ignored.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from decimal import Decimal
from functools import lru_cache
from typing import Any, Iterable, Iterator

from .cardcreation import CardCreationOptions
from .cards import Card, CardDatabase
from .modifiers import ModifierDatabase
from .relics import RelicDatabase
from .rewards import CardOption
from .rewardspec import (
    CardRewardSpec,
    GoldRewardSpec,
    RelicRewardSpec,
    RewardSpec,
)
from .rng import f32
from .runview import CardInstance, PlayerView, RelicInstance, RunView
from .save import CHARACTER_POOLS


class UnsupportedHookError(RuntimeError):
    """Raised when a present model overrides a hook the engine does not model."""


class HookContextError(RuntimeError):
    """Raised when a hook needs state that the supplied run view lacks."""


@lru_cache(maxsize=1)
def _default_relics() -> RelicDatabase:
    return RelicDatabase.load()


@lru_cache(maxsize=1)
def _default_modifiers() -> ModifierDatabase:
    return ModifierDatabase.load()


@lru_cache(maxsize=1)
def _default_cards() -> CardDatabase:
    return CardDatabase.load()


# Relic models whose override of each hook is implemented below.  Stateful
# side-effect hooks (AfterModifyingCardRewardOptions, AfterGoldGained, ...) are
# listed too so a present but unimplemented relic can never be silently skipped.
_SUPPORTED_RELICS: dict[str, set[str]] = {
    "ModifyCardRewardCreationOptions": {"DingyRug", "PrismaticGem"},
    "ModifyCardRewardCreationOptionsLate": set(),
    "TryModifyCardRewardOptions": {"LastingCandy"},  # guarded separately
    "TryModifyCardRewardOptionsLate": {
        "FresnelLens",
        "FrozenEgg",
        "Glitter",
        "LavaLamp",
        "MoltenEgg",
        "SilkenTress",
        "SilverCrucible",
        "ToxicEgg",
        "WingCharm",
    },
    "ModifyCardRewardAlternatives": set(),  # PaelsWing not modeled yet
    "TryModifyRewards": {
        "AmethystAubergine",
        "BlackStar",
        "LavaRock",
        "PrayerWheel",
        "WhiteStar",
        "WongosMysteryTicket",
    },
    "TryModifyRewardsLate": {"Driftwood"},
    "BeforeCombatRewardOffered": {"LastingCandy"},
    "AfterModifyingRewards": {"AmethystAubergine", "WongosMysteryTicket"},
    "ModifyGoldGained": {"BowlerHat", "Ectoplasm"},
    "AfterGoldGained": {"DragonFruit"},
    "AfterItemPurchased": {"MawBank"},
    "ModifyMerchantPrice": {"MembershipCard", "TheCourier"},
    "ModifyMerchantCardCreationResults": {
        "FresnelLens",
        "FrozenEgg",
        "MoltenEgg",
        "ToxicEgg",
    },
    "ShouldRefillMerchantEntry": {"TheCourier"},
    "ShouldForcePotionReward": {"WhiteBeastStatue"},
    "ShouldProcurePotion": {"Sozu"},
    "ShouldGenerateTreasure": {"SilverCrucible"},
    "ModifyUnknownMapPointRoomTypes": {"GoldenCompass", "JuzuBracelet"},
    "ModifyOddsIncreaseForUnrolledRoomType": set(),
    "ModifyNextEvent": set(),
    "ShouldAllowMerchantCardRemoval": set(),
    "TryModifyCardBeingAddedToDeck": {
        "FresnelLens",
        "FrozenEgg",
        "MoltenEgg",
        "ToxicEgg",
    },
    "TryModifyCardBeingAddedToDeckLate": set(),
    "AfterCardChangedPiles": {
        "BingBong",
        "BookOfFiveRings",
        "DarkstonePeriapt",
        "LuckyFysh",
    },
    "AfterCardChangedPilesLate": set(),
    "AfterPotionProcured": {"BeltBuckle"},
    "AfterObtained": {
        "BigMushroom",
        "BeltBuckle",
        "BloodSoakedRose",
        "CursedPearl",
        "DowsingRod",
        "FakeSneckoEye",
        "FakeLeesWaffle",
        "FakeMango",
        "FragrantMushroom",
        "GoldenPearl",
        "JewelryBox",
        "LeesWaffle",
        "LoomingFruit",
        "Mango",
        "NeowsSacrifice",
        "NeowsTalisman",
        "NeowsTorment",
        "NutritiousOyster",
        "OldCoin",
        "PaelsHorn",
        "Pear",
        "PotionBelt",
        "SereTalon",
        "SilkenTress",
        "SignetRing",
        "SneckoEye",
        "Storybook",
        "Strawberry",
        "TanxsWhistle",
        "WarPaint",
        "Whetstone",
    },
}


# Modifiers with implemented overrides.  CharacterCards/BigGameHunter can
# still be legitimate no-ops depending on creation options; their callers
# handle that condition inside the hook implementation.
_SUPPORTED_MODIFIERS: dict[str, set[str]] = {
    "ModifyCardRewardCreationOptions": {
        "CharacterCards",
        "BigGameHunter",
    },
    "ModifyMerchantCardPool": {"CharacterCards"},
    "TryModifyRewardsLate": {"Midas", "Vintage"},
    "ModifyOddsIncreaseForUnrolledRoomType": {"DeadlyEvents"},
    "ShouldAllowMerchantCardRemoval": {"Hoarder"},
    "TryModifyCardBeingAddedToDeck": set(),
    "TryModifyCardBeingAddedToDeckLate": set(),
    "AfterCardChangedPiles": {"Hoarder"},
    "AfterCardChangedPilesLate": set(),
    "AfterPotionProcured": set(),
}


# The extractor shows that only LanternKey implements any of the hook methods
# modeled here.  If a modded game adds another card hook, this table must be
# extended (or the engine must start using extracted card hook tables).
_CARD_HOOKS: dict[str, set[str]] = {
    "ModifyUnknownMapPointRoomTypes": {"LANTERN_KEY"},
    "ModifyNextEvent": {"LANTERN_KEY"},
}


@dataclass(frozen=True)
class _Listener:
    kind: str
    player_index: int | None
    short_id: str
    obj: Any = field(compare=False, hash=False)


class HookEngine:
    def __init__(
        self,
        run: RunView,
        *,
        relic_db: RelicDatabase | None = None,
        modifier_db: ModifierDatabase | None = None,
        card_db: CardDatabase | None = None,
    ) -> None:
        self.run = run
        self.relic_db = relic_db or _default_relics()
        self.modifier_db = modifier_db or _default_modifiers()
        self._card_db = card_db
        self.card_factory: Any = None
        self.card_ops: Any = None
        # Local to a single room (including its ShopSession). Keep offers out
        # of the saved run so later rooms cannot replay a prior selection.
        self.pickup_actions = {}
        self.pickups = []
        self._pending_after_reward_listeners: list[_Listener] = []

    # ------------------------------------------------------------------
    # Listener iteration and coverage guards
    # ------------------------------------------------------------------
    def _players(
        self, player_indices: Iterable[int] | None
    ) -> list[PlayerView]:
        if player_indices is None:
            return list(self.run.players)
        return [self.run.player(i) for i in player_indices]

    def _player_listeners(
        self, player_indices: Iterable[int] | None = None
    ) -> Iterator[_Listener]:
        for player in self._players(player_indices):
            for card in player.deck:
                yield _Listener("card", player.index, card.short_id, card)
            for relic in player.relics:
                yield _Listener(
                    "relic",
                    player.index,
                    self._relic_meta(relic.short_id).class_name,
                    relic,
                )
            for potion in player.potions:
                yield _Listener(
                    "potion", player.index, potion.short_id, potion
                )
        for modifier in self.run.modifiers:
            short = modifier.rsplit(".", 1)[-1]
            yield _Listener(
                "modifier",
                None,
                self._modifier_meta(short).class_name,
                modifier,
            )

    def _run_listeners(self) -> Iterator[_Listener]:
        # Run-level hook iteration (RunState.IterateHookListeners): all
        # players' cards first, then all relics/potions, then modifiers.
        for player in self.run.players:
            for card in player.deck:
                yield _Listener(
                    "card", player.index, card.short_id, card
                )
        for player in self.run.players:
            for relic in player.relics:
                yield _Listener(
                    "relic",
                    player.index,
                    self._relic_meta(relic.short_id).class_name,
                    relic,
                )
            for potion in player.potions:
                yield _Listener(
                    "potion", player.index, potion.short_id, potion
                )
        for modifier in self.run.modifiers:
            short = modifier.rsplit(".", 1)[-1]
            yield _Listener(
                "modifier",
                None,
                self._modifier_meta(short).class_name,
                modifier,
            )

    def _relic_meta(self, short_id: str):
        try:
            return self.relic_db.get(short_id)
        except KeyError as exc:
            raise UnsupportedHookError(
                f"unknown relic model in hook listener: {short_id}"
            ) from exc

    def _modifier_meta(self, short_id: str):
        try:
            return self.modifier_db.get(short_id)
        except KeyError as exc:
            raise UnsupportedHookError(
                f"unknown modifier model in hook listener: {short_id}"
            ) from exc

    def _check_relics(
        self, hook: str, player_indices: Iterable[int] | None
    ) -> None:
        supported = _SUPPORTED_RELICS.get(hook, set())
        unsupported: list[str] = []
        for player in self._players(player_indices):
            for relic in player.relics:
                meta = self._relic_meta(relic.short_id)
                if hook not in meta.overrides:
                    continue
                implemented = (self.supports_after_obtained(meta.class_name)
                               if hook == "AfterObtained" else meta.class_name in supported)
                if not implemented:
                    unsupported.append(
                        f"player {player.index}: {meta.class_name}.{hook}"
                    )
        if unsupported:
            raise UnsupportedHookError(
                "; ".join(sorted(unsupported))
            )

    def _check_modifiers(
        self, hook: str, *, ignore: set[str] | None = None
    ) -> None:
        supported = _SUPPORTED_MODIFIERS.get(hook, set())
        ignored = ignore or set()
        unsupported: list[str] = []
        for modifier in self.run.modifiers:
            short = modifier.rsplit(".", 1)[-1]
            meta = self._modifier_meta(short)
            if meta.class_name in ignored:
                continue
            if hook in meta.overrides and meta.class_name not in supported:
                unsupported.append(f"{meta.class_name}.{hook}")
        if unsupported:
            raise UnsupportedHookError("; ".join(sorted(unsupported)))

    def _relic(self, player: PlayerView, class_name: str) -> RelicInstance | None:
        for relic in player.relics:
            if self._relic_meta(relic.short_id).class_name == class_name:
                return relic
        return None

    def _check_cards(
        self, hook: str, player_indices: Iterable[int] | None
    ) -> None:
        # No card in this game build overrides the hooked methods other than
        # LanternKey's two map/event overrides, both implemented here.  This
        # method is the extension point for extracted card-hook tables.
        return

    def _check_all(
        self,
        hook: str,
        player_indices: Iterable[int] | None,
        *,
        modifiers_ignore: set[str] | None = None,
    ) -> None:
        self._check_relics(hook, player_indices)
        self._check_cards(hook, player_indices)
        self._check_modifiers(hook, ignore=modifiers_ignore)

    def _character_cards_pool_name(self, modifier_id: str) -> str:
        instance = self.run.modifier_instance(modifier_id)
        if instance is None:
            raise HookContextError(
                "CharacterCards needs its saved CharacterModel property; "
                "the modifier instance is missing"
            )
        character_id = instance.props.get("CharacterModel")
        if not isinstance(character_id, str):
            raise HookContextError(
                "CharacterCards saved property CharacterModel is missing or "
                "not a ModelId string"
            )
        try:
            return CHARACTER_POOLS[character_id]
        except KeyError as exc:
            raise HookContextError(
                f"unknown CharacterCards character id: {character_id}"
            ) from exc

    def character_cards_pool_names(self) -> list[str]:
        """Character card pools added by each active CharacterCards modifier."""
        names: list[str] = []
        for modifier in self.run.modifiers:
            meta = self._modifier_meta(modifier.rsplit(".", 1)[-1])
            if meta.class_name == "CharacterCards":
                names.append(self._character_cards_pool_name(modifier))
        return names

    # ------------------------------------------------------------------
    # Card creation options
    # ------------------------------------------------------------------
    def modify_card_reward_creation_options(
        self, player_index: int, options: CardCreationOptions
    ) -> CardCreationOptions:
        """Apply ``ModifyCardRewardCreationOptions`` for one player."""
        self._check_relics(
            "ModifyCardRewardCreationOptions", [player_index]
        )
        self._check_cards(
            "ModifyCardRewardCreationOptions", [player_index]
        )
        self._check_modifiers("ModifyCardRewardCreationOptions")
        player = self.run.player(player_index)
        for relic in player.relics:
            meta = self._relic_meta(relic.short_id)
            relic_class = meta.class_name
            if "ModifyCardRewardCreationOptions" not in meta.overrides:
                continue
            if relic_class == "DingyRug":
                if options.has_flag("NoCardPoolModifications"):
                    continue
                if not options.has_flag("IsCardReward"):
                    continue
                options = options.with_card_pools(
                    (*options.card_pools, "Colorless")
                )
            elif relic_class == "PrismaticGem":
                if options.has_flag("NoCardPoolModifications"):
                    continue
                if not options.has_flag("IsCardReward"):
                    continue
                if options.all_colorless:
                    continue
                options = options.with_card_pools(
                    (
                        *player.unlocked_character_pools,
                        *options.card_pools,
                    )
                )
        # Modifier listeners run after cards, relics and potions.
        for modifier in self.run.modifiers:
            meta = self._modifier_meta(modifier.rsplit(".", 1)[-1])
            if (
                "ModifyCardRewardCreationOptions"
                not in meta.overrides
            ):
                continue
            if meta.class_name == "CharacterCards":
                if options.has_flag("NoCardPoolModifications"):
                    continue
                if not options.has_flag("IsCardReward"):
                    continue
                pool_name = self._character_cards_pool_name(modifier)
                options = options.with_card_pools(
                    (*options.card_pools, pool_name)
                )
            elif meta.class_name == "BigGameHunter":
                if options.source != "Encounter":
                    continue
                if options.rarity_odds != "EliteEncounter":
                    continue
                if options.has_flag("NoCardPoolModifications"):
                    continue
                if options.has_flag("NoRarityModification"):
                    continue
                options = options.with_rarity_odds(
                    "Uniform"
                ).with_filter(lambda card: card.rarity == "Rare")
                if self.card_factory is None:
                    raise HookContextError(
                        "BigGameHunter.ModifyCardRewardCreationOptions needs "
                        "a CardFactory to check its possible-card fallback"
                    )
                if not self.card_factory.possible_cards(
                    player_index, options
                ):
                    if player.character is None:
                        raise HookContextError(
                            f"player {player_index} has no character"
                        )
                    options = options.with_card_pools(
                        (player.character,)
                    )
        # No relic/modifier currently overrides the Late part.  Keep the
        # coverage guard so a future change cannot be silently missed.
        self._check_relics(
            "ModifyCardRewardCreationOptionsLate", [player_index]
        )
        self._check_modifiers("ModifyCardRewardCreationOptionsLate")
        return options

    # ------------------------------------------------------------------
    # Card reward options (early + late modification)
    # ------------------------------------------------------------------
    @staticmethod
    def _upgrade_option(option: CardOption) -> CardOption:
        if not option.card.upgradable or option.upgraded:
            return option
        return CardOption(option.card, True, option.enchantment)

    @staticmethod
    def _can_enchant(option: CardOption) -> bool:
        # Base EnchantmentModel.CanEnchant: Status/Curse/Quest cannot be
        # enchanted.  Reward/merchant cards are not in the deck, so the
        # unplayable-in-deck check does not apply.
        return option.card.type in ("Attack", "Skill", "Power") and (
            option.enchantment is None
        )

    @staticmethod
    def _can_enchant_nimble(option: CardOption) -> bool:
        # Nimble.CanEnchant adds card.GainsBlock to the base check.  Reward
        # cards are not in a pile, so the deck-only unplayable check does not
        # apply here.
        level = 1 if option.upgraded else 0
        return (
            option.card.type in ("Attack", "Skill", "Power")
            and option.enchantment is None
            and option.card.gains_block_at(level)
        )

    def modify_card_reward_options(
        self,
        player_index: int,
        cards: list[CardOption],
        creation: CardCreationOptions,
    ) -> list[CardOption]:
        """Run TryModifyCardRewardOptions early+late and after-hooks."""
        if creation.has_flag("NoModifyHooks"):
            return cards
        self._check_relics("TryModifyCardRewardOptions", [player_index])
        self._check_cards("TryModifyCardRewardOptions", [player_index])
        self._check_modifiers("TryModifyCardRewardOptions")
        self._check_relics(
            "TryModifyCardRewardOptionsLate", [player_index]
        )
        self._check_cards("TryModifyCardRewardOptionsLate", [player_index])
        self._check_modifiers("TryModifyCardRewardOptionsLate")

        player = self.run.player(player_index)
        # Lasting Candy's early hook performs a nested CardFactory call.  It
        # is only active under these conditions; raise rather than silently
        # discard the extra card/RNG consumption when it would act.
        candy = self._relic(player, "LastingCandy")
        if candy is not None and "TryModifyCardRewardOptions" in (
            self._relic_meta("LASTING_CANDY").overrides
        ):
            seen = int(candy.props.get("CombatRewardsSeen", 0))
            if (
                seen > 0
                and seen % 2 == 1
                and creation.source == "Encounter"
                and creation.has_flag("IsCardReward")
                and creation.has_flag("IsFromCombat")
            ):
                if self.card_factory is None:
                    raise UnsupportedHookError(
                        "LastingCandy.TryModifyCardRewardOptions needs a "
                        "CardFactory for its nested one-card creation"
                    )
                self.card_factory.create_extra_reward_card(
                    player_index, creation, cards
                )

        modified: list[_Listener] = []
        for relic in player.relics:
            meta = self._relic_meta(relic.short_id)
            relic_class = meta.class_name
            if "TryModifyCardRewardOptionsLate" not in meta.overrides:
                continue
            if relic_class in {"FrozenEgg", "MoltenEgg", "ToxicEgg"}:
                if creation.has_flag("NoHookUpgrades"):
                    continue
                card_type = {
                    "FrozenEgg": "Power",
                    "MoltenEgg": "Attack",
                    "ToxicEgg": "Skill",
                }[relic_class]
                cards[:] = [
                    self._upgrade_option(o)
                    if o.card.type == card_type
                    else o
                    for o in cards
                ]
            elif relic_class == "Glitter":
                cards[:] = [
                    CardOption(o.card, o.upgraded, ("ENCHANTMENT.GLAM", 1))
                    if self._can_enchant(o)
                    else o
                    for o in cards
                ]
            elif relic_class == "SilkenTress":
                if not creation.has_flag("IsCardReward"):
                    continue
                if relic.props.get("IsUsed", False):
                    continue
                cards[:] = [
                    CardOption(o.card, o.upgraded, ("ENCHANTMENT.GLAM", 1))
                    if self._can_enchant(o)
                    else o
                    for o in cards
                ]
            elif relic_class == "SilverCrucible":
                if int(relic.props.get("TimesUsed", 0)) >= 3:
                    continue
                if not creation.has_flag("IsCardReward"):
                    continue
                cards[:] = [self._upgrade_option(o) for o in cards]
            elif relic_class == "WingCharm":
                eligible = [
                    i for i, option in enumerate(cards) if self._can_enchant(option)
                ]
                if not eligible:
                    continue
                niche = self.run.run_rng("niche")
                chosen = eligible[niche.next_int(0, len(eligible))]
                option = cards[chosen]
                cards[chosen] = CardOption(
                    option.card, option.upgraded, ("ENCHANTMENT.SWIFT", 1)
                )
            elif relic_class == "LavaLamp":
                if self.run.current_room_type is None:
                    raise HookContextError(
                        "LavaLamp needs run.current_room_type to be set"
                    )
                if not self.run.is_combat_room:
                    continue
                if relic.props.get("TookDamageThisCombat", False):
                    continue
                cards[:] = [self._upgrade_option(o) for o in cards]
            elif relic_class == "FresnelLens":
                cards[:] = [
                    CardOption(
                        o.card, o.upgraded, ("ENCHANTMENT.NIMBLE", 2)
                    )
                    if self._can_enchant_nimble(o)
                    else o
                    for o in cards
                ]
            else:
                raise UnsupportedHookError(
                    f"{relic_class}.TryModifyCardRewardOptionsLate"
                )
            # The hook returns true whenever it applied, even if no individual
            # card changed (Slay the Spire uses this to drive after-hooks).
            if relic_class in {
                "LavaLamp",
                "Glitter",
                "SilkenTress",
                "SilverCrucible",
                "WingCharm",
            }:
                modified.append(
                    _Listener("relic", player.index, relic_class, relic)
                )

        self._after_modifying_card_reward_options(modified)
        return cards

    def _after_modifying_card_reward_options(
        self, modified: Iterable[_Listener]
    ) -> None:
        for listener in modified:
            if listener.kind != "relic":
                continue
            relic: RelicInstance = listener.obj
            if listener.short_id == "SilkenTress":
                relic.props["IsUsed"] = True
            elif listener.short_id == "SilverCrucible":
                if int(relic.props.get("TimesUsed", 0)) < 3:
                    relic.props["TimesUsed"] = (
                        int(relic.props.get("TimesUsed", 0)) + 1
                    )

    # ------------------------------------------------------------------
    # Reward lists
    # ------------------------------------------------------------------
    def modify_rewards(
        self,
        player_index: int,
        rewards: list[RewardSpec],
        room_type: str | None,
        *,
        defer_after: bool = False,
    ) -> list[RewardSpec]:
        """Apply TryModifyRewards early+late and AfterModifyingRewards.

        Callers are responsible for populating the initial rewards before this
        method and for populating any newly appended, non-fixed rewards after
        it, matching ``RewardsSet.GenerateWithoutOffering``.

        With ``defer_after=True`` the event/relic listeners are remembered and
        ``after_modifying_rewards`` must be called after new rewards have been
        populated.  This matches the game's order exactly.
        """
        self._check_relics("TryModifyRewards", [player_index])
        self._check_cards("TryModifyRewards", [player_index])
        self._check_modifiers("TryModifyRewards")
        self._check_relics("TryModifyRewardsLate", [player_index])
        self._check_cards("TryModifyRewardsLate", [player_index])
        self._check_modifiers("TryModifyRewardsLate")
        self._check_relics("AfterModifyingRewards", [player_index])
        self._check_cards("AfterModifyingRewards", [player_index])
        self._check_modifiers("AfterModifyingRewards")

        player = self.run.player(player_index)
        modified: list[_Listener] = []
        is_combat = room_type in ("monster", "elite", "boss")
        act_count = self.run.act_count
        for relic in player.relics:
            meta = self._relic_meta(relic.short_id)
            relic_class = meta.class_name
            if "TryModifyRewards" not in meta.overrides:
                continue
            did_modify = False
            if relic_class == "AmethystAubergine":
                if room_type is not None and is_combat:
                    if not (
                        room_type == "boss"
                        and self.run.current_act_index >= act_count - 1
                    ):
                        rewards.append(
                            GoldRewardSpec(player_index, amount=15)
                        )
                        did_modify = True
            elif relic_class == "BlackStar":
                if room_type == "elite":
                    rewards.append(RelicRewardSpec(player_index))
                    did_modify = True
            elif relic_class == "LavaRock":
                if (
                    room_type == "boss"
                    and self.run.current_act_index == 0
                    and not relic.props.get("HasTriggered", False)
                ):
                    rewards.extend(
                        RelicRewardSpec(player_index) for _ in range(2)
                    )
                    relic.props["HasTriggered"] = True
                    did_modify = True
            elif relic_class == "PrayerWheel":
                if room_type == "monster":
                    rewards.append(
                        CardRewardSpec(
                            player_index,
                            CardCreationOptions.for_room(
                                player.character or "", "monster"
                            ).with_flags("IsCardReward"),
                            3,
                        )
                    )
                    did_modify = True
            elif relic_class == "WhiteStar":
                if room_type == "elite":
                    rewards.append(
                        CardRewardSpec(
                            player_index,
                            CardCreationOptions.for_room(
                                player.character or "", "boss"
                            ).with_flags("IsCardReward"),
                            3,
                        )
                    )
                    did_modify = True
            elif relic_class == "WongosMysteryTicket":
                finished = int(relic.props.get("CombatsFinished", 0))
                if (
                    is_combat
                    and not relic.props.get("GaveRelic", False)
                    and finished >= 5
                ):
                    rewards.extend(
                        RelicRewardSpec(player_index) for _ in range(3)
                    )
                    did_modify = True
            if did_modify:
                modified.append(
                    _Listener("relic", player.index, relic_class, relic)
                )

        # Late relic hooks.
        for relic in player.relics:
            meta = self._relic_meta(relic.short_id)
            relic_class = meta.class_name
            if "TryModifyRewardsLate" not in meta.overrides:
                continue
            if relic_class == "Driftwood":
                for reward in rewards:
                    if isinstance(reward, CardRewardSpec):
                        reward.can_reroll = True
                modified.append(
                    _Listener("relic", player.index, relic_class, relic)
                )

        # Late modifier hooks.
        for modifier in self.run.modifiers:
            short = modifier.rsplit(".", 1)[-1]
            meta = self._modifier_meta(short)
            modifier_class = meta.class_name
            if "TryModifyRewardsLate" not in meta.overrides:
                continue
            if modifier_class == "Midas":
                for reward in rewards:
                    if isinstance(reward, GoldRewardSpec):
                        if reward.amount is None:
                            raise HookContextError(
                                "Midas: GoldReward must be populated"
                            )
                        reward.amount *= 2
                        reward.min_amount = reward.amount
                        reward.max_amount = reward.amount
            elif modifier_class == "Vintage":
                if room_type == "monster":
                    for i, reward in enumerate(list(rewards)):
                        if isinstance(reward, CardRewardSpec):
                            rewards[i] = RelicRewardSpec(player_index)
            modified.append(
                _Listener("modifier", None, modifier_class, None)
            )

        if defer_after:
            self._pending_after_reward_listeners = modified
        else:
            self._after_modifying_rewards(modified)
        return rewards

    def after_modifying_rewards(self) -> None:
        pending = self._pending_after_reward_listeners
        self._pending_after_reward_listeners = []
        self._after_modifying_rewards(pending)

    # ------------------------------------------------------------------
    # Card pile changes and reward/potion acquisition
    # ------------------------------------------------------------------
    def _card_meta(self, card: CardInstance) -> Card:
        if self._card_db is None:
            self._card_db = _default_cards()
        return self._card_db.get(card.id)

    def _upgrade_card_instance(
        self, card: CardInstance, meta: Card
    ) -> CardInstance | None:
        if card.upgrade_level >= meta.max_upgrade_level:
            return None
        new_card = copy.deepcopy(card)
        new_card.upgrade_level += 1
        return new_card

    def _enchant_nimble(
        self, card: CardInstance, meta: Card
    ) -> CardInstance | None:
        if card.enchantment_id is not None:
            return None
        if meta.type not in ("Attack", "Skill", "Power"):
            return None
        if not meta.gains_block_at(card.upgrade_level):
            return None
        new_card = copy.deepcopy(card)
        new_card.enchantment_id = "ENCHANTMENT.NIMBLE"
        new_card.enchantment_amount = 2
        return new_card

    def modify_card_being_added_to_deck(
        self, player_index: int, card: CardInstance
    ) -> tuple[CardInstance, list[str]]:
        """Apply TryModifyCardBeingAddedToDeck and its Late phase."""
        self._check_relics("TryModifyCardBeingAddedToDeck", None)
        self._check_modifiers("TryModifyCardBeingAddedToDeck")
        self._check_relics("TryModifyCardBeingAddedToDeckLate", None)
        self._check_modifiers("TryModifyCardBeingAddedToDeckLate")
        player = self.run.player(player_index)
        modifiers: list[str] = []
        # In this build only relic listeners implement the early phase.
        for relic in player.relics:
            meta = self._relic_meta(relic.short_id)
            relic_class = meta.class_name
            if "TryModifyCardBeingAddedToDeck" not in meta.overrides:
                continue
            card_meta = self._card_meta(card)
            new_card = None
            if relic_class == "FrozenEgg":
                if card_meta.type == "Power":
                    new_card = self._upgrade_card_instance(
                        card, card_meta
                    )
            elif relic_class == "MoltenEgg":
                if card_meta.type == "Attack":
                    new_card = self._upgrade_card_instance(
                        card, card_meta
                    )
            elif relic_class == "ToxicEgg":
                if card_meta.type == "Skill":
                    new_card = self._upgrade_card_instance(
                        card, card_meta
                    )
            elif relic_class == "FresnelLens":
                new_card = self._enchant_nimble(card, card_meta)
            if new_card is not None:
                card = new_card
                modifiers.append(relic_class)
        # No supported listener implements the Late variant in this build.
        return card, modifiers

    def after_card_changed_piles(
        self,
        player_index: int,
        card: CardInstance,
        *,
        old_pile: str | None = None,
        cloned_by: Any = None,
    ) -> None:
        """Apply AfterCardChangedPiles for a card now in the player's deck."""
        self._check_relics("AfterCardChangedPiles", None)
        self._check_modifiers("AfterCardChangedPiles")
        self._check_relics("AfterCardChangedPilesLate", None)
        self._check_modifiers("AfterCardChangedPilesLate")
        player = self.run.player(player_index)
        card_meta = self._card_meta(card)
        # Hook.IterateHookListeners builds its listener list before yielding;
        # cards added by BingBong/Hoarder during this pass are not part of the
        # outer pass.  Take the same snapshot here.
        listeners = list(self._run_listeners())
        for listener in listeners:
            if listener.kind == "card":
                # Only SovereignBlade overrides this phase in this build; its
                # effect is combat VFX/state, not a run-state mutation.
                continue
            if listener.kind == "relic":
                if listener.player_index != player_index:
                    continue
                relic: RelicInstance = listener.obj
                relic_class = listener.short_id
                if relic_class == "BingBong":
                    if old_pile is not None or cloned_by is not None:
                        continue
                    if self.card_ops is None:
                        raise HookContextError(
                            "BingBong needs a card-add callback"
                        )
                    self.card_ops.add_card_to_deck(
                        player_index,
                        copy.deepcopy(card),
                        cloned_by=listener,
                    )
                elif relic_class == "BookOfFiveRings":
                    count = int(relic.props.get("CardsAdded", 0)) + 1
                    relic.props["CardsAdded"] = count
                    if count % 5 == 0:
                        player.current_hp = min(
                            player.max_hp, player.current_hp + 20
                        )
                elif relic_class == "DarkstonePeriapt":
                    if card_meta.type == "Curse":
                        player.max_hp += 6
                        player.current_hp = min(
                            player.max_hp, player.current_hp + 6
                        )
                elif relic_class == "LuckyFysh":
                    self.gain_gold(player_index, 15)
            elif listener.kind == "modifier":
                if listener.short_id != "Hoarder":
                    continue
                if old_pile is not None or cloned_by is not None:
                    continue
                if self.card_ops is None:
                    raise HookContextError(
                        "Hoarder needs a card-add callback"
                    )
                for _ in range(2):
                    self.card_ops.add_card_to_deck(
                        player_index,
                        copy.deepcopy(card),
                        cloned_by=listener,
                    )
        # The Late phase has no run-state listeners in this build.

    def after_potion_procured(
        self, player_index: int, *, in_combat: bool = False
    ) -> None:
        self._check_relics("AfterPotionProcured", [player_index])
        self._check_modifiers("AfterPotionProcured")
        if in_combat:
            player = self.run.player(player_index)
            for relic in player.relics:
                meta = self._relic_meta(relic.short_id)
                if "AfterPotionProcured" in meta.overrides:
                    raise UnsupportedHookError(
                        "AfterPotionProcured in combat (BeltBuckle power "
                        "changes) is not modeled"
                    )

    def supports_after_obtained(self, relic_class: str) -> bool:
        from .pickups import PickupPlan
        return (relic_class in _SUPPORTED_RELICS["AfterObtained"]
                or callable(getattr(PickupPlan, "pickup_" + relic_class, None)))

    def _require_card_ops(self) -> Any:
        if self.card_ops is None:
            raise HookContextError(
                "this AfterObtained handler needs a card-operation callback"
            )
        return self.card_ops

    def _fixed_card_instance(self, class_name: str) -> CardInstance:
        if self._card_db is None:
            self._card_db = _default_cards()
        meta = self._card_db.get(class_name)
        return CardInstance(id=meta.id)

    def _add_fixed_card(self, player_index: int, class_name: str) -> None:
        ops = self._require_card_ops()
        ops.add_card_to_deck(
            player_index, self._fixed_card_instance(class_name)
        )

    @staticmethod
    def _gain_max_hp(player: PlayerView, amount: int) -> None:
        player.max_hp += amount
        player.current_hp = min(
            player.max_hp, player.current_hp + amount
        )

    def after_obtained(
        self, player_index: int, relic: RelicInstance, *, action=None
    ) -> None:
        """Run the acquired relic's own AfterObtained (no other listeners)."""
        meta = self._relic_meta(relic.short_id)
        if "AfterObtained" not in meta.overrides:
            return
        relic_class = meta.class_name
        if relic_class not in _SUPPORTED_RELICS["AfterObtained"]:
            if not self.supports_after_obtained(relic_class):
                raise UnsupportedHookError(f"{relic_class}.AfterObtained is not implemented")
            from .pickups import resolve_pickup
            key = f"{len(self.pickups)}:{meta.entry}"
            if action is None:
                action = self.pickup_actions.get(key, {})
            result = resolve_pickup(self._require_card_ops(), player_index, relic, meta, action)
            self.pickups.append(dict(result, key=key))
            return
        player = self.run.player(player_index)
        if relic_class in {
            "Strawberry",
            "Mango",
            "Pear",
            "LeesWaffle",
            "BigMushroom",
            "FakeMango",
            "NutritiousOyster",
            "LoomingFruit",
        }:
            amount = {
                "Strawberry": 7,
                "Mango": 14,
                "Pear": 10,
                "LeesWaffle": 7,
                "BigMushroom": 20,
                "FakeMango": 3,
                "NutritiousOyster": 11,
                "LoomingFruit": 31,
            }[relic_class]
            self._gain_max_hp(player, amount)
            if relic_class == "LeesWaffle":
                player.current_hp = player.max_hp
        elif relic_class == "FakeLeesWaffle":
            amount = (
                Decimal(player.max_hp) * Decimal("10") / Decimal("100")
            )
            player.current_hp = int(
                min(
                    Decimal(player.max_hp),
                    Decimal(player.current_hp) + amount,
                )
            )
        elif relic_class == "PotionBelt":
            player.max_potion_slots += 2
        elif relic_class == "OldCoin":
            self.gain_gold(player_index, 300)
        elif relic_class == "SignetRing":
            self.gain_gold(player_index, 888)
        elif relic_class == "GoldenPearl":
            self.gain_gold(player_index, 150)
        elif relic_class == "CursedPearl":
            self._require_card_ops()
            self._add_fixed_card(player_index, "Greed")
            self.gain_gold(player_index, 333)
        elif relic_class == "SilkenTress":
            self._require_card_ops().lose_gold(
                player_index, player.gold
            )
        elif relic_class == "BloodSoakedRose":
            self._add_fixed_card(player_index, "Enthralled")
        elif relic_class == "JewelryBox":
            self._add_fixed_card(player_index, "Apotheosis")
        elif relic_class == "Storybook":
            self._add_fixed_card(player_index, "BrightestFlame")
        elif relic_class == "TanxsWhistle":
            self._add_fixed_card(player_index, "Whistle")
        elif relic_class == "NeowsTorment":
            self._add_fixed_card(player_index, "NeowsFury")
        elif relic_class == "DowsingRod":
            self._add_fixed_card(player_index, "Dowsing")
        elif relic_class == "NeowsSacrifice":
            ops = self._require_card_ops()
            ops.procure_potion(player_index, "POTION.AMBERGRIS")
            self._add_fixed_card(player_index, "Guilty")
        elif relic_class == "NeowsTalisman":
            ops = self._require_card_ops()
            strike = None
            defend = None
            for card in reversed(player.deck):
                card_meta = self._card_meta(card)
                if card_meta.rarity != "Basic":
                    continue
                if strike is None and "Strike" in card_meta.tags:
                    strike = card
                if defend is None and "Defend" in card_meta.tags:
                    defend = card
                if strike is not None and defend is not None:
                    break
            for card in (strike, defend):
                if card is not None:
                    ops.upgrade_card(card)
        elif relic_class == "FragrantMushroom":
            ops = self._require_card_ops()
            ops.lose_hp(player_index, 15)
            if player.current_hp > 0:
                ops.upgrade_random_cards(
                    player_index,
                    self.run.run_rng("niche"),
                    2,
                    stable=True,
                )
        elif relic_class == "WarPaint":
            ops = self._require_card_ops()
            ops.upgrade_random_cards(
                player_index,
                self.run.run_rng("niche"),
                2,
                card_type="Skill",
                stable=True,
            )
        elif relic_class == "Whetstone":
            ops = self._require_card_ops()
            ops.upgrade_random_cards(
                player_index,
                self.run.run_rng("niche"),
                2,
                card_type="Attack",
                stable=True,
            )
        elif relic_class == "PaelsHorn":
            for _ in range(2):
                self._add_fixed_card(player_index, "Relax")
        elif relic_class == "SereTalon":
            ops = self._require_card_ops()
            ops.lose_max_hp(player_index, 9)
            for _ in range(3):
                self._add_fixed_card(player_index, "Wish")
        elif relic_class in {"BeltBuckle", "FakeSneckoEye", "SneckoEye"}:
            # Out-of-combat pickup: these AfterObtained handlers only apply a
            # combat power when a combat is already in progress.
            return
        else:  # pragma: no cover - support table and dispatch must agree
            raise UnsupportedHookError(
                f"{relic_class}.AfterObtained is not implemented"
            )

    def _after_modifying_rewards(
        self, modified: Iterable[_Listener]
    ) -> None:
        for listener in modified:
            if listener.kind == "relic" and listener.short_id == (
                "WongosMysteryTicket"
            ):
                listener.obj.props["GaveRelic"] = True

    def before_combat_reward_offered(
        self, player_index: int, rewards: list[RewardSpec]
    ) -> None:
        self._check_relics("BeforeCombatRewardOffered", [player_index])
        self._check_cards("BeforeCombatRewardOffered", [player_index])
        self._check_modifiers("BeforeCombatRewardOffered")
        player = self.run.player(player_index)
        if not any(isinstance(r, CardRewardSpec) for r in rewards):
            return
        candy = self._relic(player, "LastingCandy")
        if candy is not None:
            candy.props["CombatRewardsSeen"] = (
                int(candy.props.get("CombatRewardsSeen", 0)) + 1
            )

    # ------------------------------------------------------------------
    # Gold
    # ------------------------------------------------------------------
    def modify_gold_gained(
        self, player_index: int, amount: int | Decimal
    ) -> Decimal:
        self._check_relics("ModifyGoldGained", [player_index])
        self._check_cards("ModifyGoldGained", [player_index])
        self._check_modifiers("ModifyGoldGained")
        result = Decimal(amount)
        player = self.run.player(player_index)
        for relic in player.relics:
            meta = self._relic_meta(relic.short_id)
            relic_class = meta.class_name
            if "ModifyGoldGained" not in meta.overrides:
                continue
            if relic_class == "BowlerHat":
                result *= Decimal("1.25")
            elif relic_class == "Ectoplasm":
                result = Decimal(0)
        return result

    def after_gold_gained(self, player_index: int) -> None:
        self._check_relics("AfterGoldGained", [player_index])
        self._check_cards("AfterGoldGained", [player_index])
        self._check_modifiers("AfterGoldGained")
        player = self.run.player(player_index)
        for relic in player.relics:
            meta = self._relic_meta(relic.short_id)
            relic_class = meta.class_name
            if "AfterGoldGained" not in meta.overrides:
                continue
            if relic_class == "DragonFruit":
                player.max_hp += 1
                player.current_hp = min(player.max_hp, player.current_hp + 1)

    def gain_gold(self, player_index: int, amount: int | Decimal) -> int:
        """Equivalent to PlayerCmd.GainGold, including hook-modified amount."""
        final = self.modify_gold_gained(player_index, amount)
        if not final > 0:
            return 0
        player = self.run.player(player_index)
        gained = int(final)
        player.gold += gained
        self.after_gold_gained(player_index)
        return gained

    def after_item_purchased(
        self, player_index: int, gold_spent: int
    ) -> None:
        self._check_relics("AfterItemPurchased", [player_index])
        self._check_cards("AfterItemPurchased", [player_index])
        self._check_modifiers("AfterItemPurchased")
        player = self.run.player(player_index)
        for relic in player.relics:
            meta = self._relic_meta(relic.short_id)
            relic_class = meta.class_name
            if "AfterItemPurchased" not in meta.overrides:
                continue
            if relic_class == "MawBank":
                if gold_spent > 0 and not relic.props.get(
                    "HasItemBeenBought", False
                ):
                    relic.props["HasItemBeenBought"] = True

    # ------------------------------------------------------------------
    # Merchant
    # ------------------------------------------------------------------
    def modify_merchant_price(
        self, player_index: int, original_price: int
    ) -> int:
        self._check_relics("ModifyMerchantPrice", [player_index])
        self._check_cards("ModifyMerchantPrice", [player_index])
        self._check_modifiers("ModifyMerchantPrice")
        # MerchantEntry.Cost only calls the hook while the current room is a
        # MerchantRoom.  A caller constructing shop prices should have the run
        # view in a shop; if another room is explicitly set, preserve the
        # original value.
        if (
            self.run.current_room_type is not None
            and self.run.current_room_type != "shop"
        ):
            return int(original_price)
        player = self.run.player(player_index)
        price = Decimal(original_price)
        for relic in player.relics:
            meta = self._relic_meta(relic.short_id)
            relic_class = meta.class_name
            if "ModifyMerchantPrice" not in meta.overrides:
                continue
            if relic_class == "MembershipCard":
                if player.is_local:
                    price = price * Decimal("50") / Decimal("100")
            elif relic_class == "TheCourier":
                price = price * (Decimal(1) - Decimal("20") / Decimal("100"))
        return int(price)

    def should_refill_merchant_entry(self, player_index: int) -> bool:
        self._check_relics("ShouldRefillMerchantEntry", [player_index])
        self._check_cards("ShouldRefillMerchantEntry", [player_index])
        self._check_modifiers("ShouldRefillMerchantEntry")
        player = self.run.player(player_index)
        for relic in player.relics:
            meta = self._relic_meta(relic.short_id)
            if "ShouldRefillMerchantEntry" in meta.overrides:
                if meta.class_name == "TheCourier":
                    return True
        return False

    def modify_merchant_card_creation_results(
        self, player_index: int, cards: list[CardOption]
    ) -> list[CardOption]:
        self._check_relics(
            "ModifyMerchantCardCreationResults", [player_index]
        )
        self._check_cards(
            "ModifyMerchantCardCreationResults", [player_index]
        )
        self._check_modifiers("ModifyMerchantCardCreationResults")
        player = self.run.player(player_index)
        for relic in player.relics:
            meta = self._relic_meta(relic.short_id)
            relic_class = meta.class_name
            if "ModifyMerchantCardCreationResults" not in meta.overrides:
                continue
            if relic_class in {"FrozenEgg", "MoltenEgg", "ToxicEgg"}:
                card_type = {
                    "FrozenEgg": "Power",
                    "MoltenEgg": "Attack",
                    "ToxicEgg": "Skill",
                }[relic_class]
                cards[:] = [
                    self._upgrade_option(o)
                    if o.card.type == card_type
                    else o
                    for o in cards
                ]
            elif relic_class == "FresnelLens":
                cards[:] = [
                    CardOption(
                        o.card, o.upgraded, ("ENCHANTMENT.NIMBLE", 2)
                    )
                    if self._can_enchant_nimble(o)
                    else o
                    for o in cards
                ]
        return cards

    def should_allow_merchant_card_removal(
        self, player_index: int
    ) -> bool:
        self._check_relics(
            "ShouldAllowMerchantCardRemoval", [player_index]
        )
        self._check_cards(
            "ShouldAllowMerchantCardRemoval", [player_index]
        )
        self._check_modifiers("ShouldAllowMerchantCardRemoval")
        # Hook.ShouldAllowMerchantCardRemoval returns false if any listener
        # returns false.  The only override is the Hoarder modifier.
        for modifier in self.run.modifiers:
            meta = self._modifier_meta(modifier.rsplit(".", 1)[-1])
            if meta.class_name == "Hoarder":
                return False
        return True

    def validate_merchant_card_stock_hooks(
        self, player_index: int
    ) -> None:
        """Fail before stock RNG use if a merchant-card phase is unsupported."""
        for hook in (
            "ModifyMerchantCardPool",
            "ModifyMerchantCardRarity",
            "ModifyMerchantCardCreationResults",
            "ModifyMerchantPrice",
        ):
            self._check_relics(hook, [player_index])
            self._check_cards(hook, [player_index])
            self._check_modifiers(hook)

    # ------------------------------------------------------------------
    # Potions and treasure
    # ------------------------------------------------------------------
    def should_force_potion_reward(
        self, player_index: int, room_type: str
    ) -> bool:
        self._check_relics("ShouldForcePotionReward", [player_index])
        self._check_cards("ShouldForcePotionReward", [player_index])
        self._check_modifiers("ShouldForcePotionReward")
        player = self.run.player(player_index)
        if room_type not in ("monster", "elite", "boss"):
            return False
        for relic in player.relics:
            meta = self._relic_meta(relic.short_id)
            if "ShouldForcePotionReward" in meta.overrides:
                if meta.class_name == "WhiteBeastStatue":
                    return True
        return False

    def should_procure_potion(
        self, player_index: int, potion_id: str | None = None
    ) -> bool:
        self._check_relics("ShouldProcurePotion", [player_index])
        self._check_cards("ShouldProcurePotion", [player_index])
        self._check_modifiers("ShouldProcurePotion")
        player = self.run.player(player_index)
        for relic in player.relics:
            meta = self._relic_meta(relic.short_id)
            if "ShouldProcurePotion" in meta.overrides:
                if meta.class_name == "Sozu":
                    return False
        return True

    def should_generate_treasure(self, player_index: int) -> bool:
        self._check_relics("ShouldGenerateTreasure", [player_index])
        self._check_cards("ShouldGenerateTreasure", [player_index])
        self._check_modifiers("ShouldGenerateTreasure")
        player = self.run.player(player_index)
        for relic in player.relics:
            meta = self._relic_meta(relic.short_id)
            if "ShouldGenerateTreasure" in meta.overrides:
                if meta.class_name == "SilverCrucible":
                    return (
                        int(
                            relic.props.get("TreasureRoomsEntered", 0)
                        )
                        > 1
                    )
        return True

    # ------------------------------------------------------------------
    # Map / event selection
    # ------------------------------------------------------------------
    def modify_unknown_map_point_room_types(
        self, room_types: Iterable[str]
    ) -> set[str]:
        self._check_relics(
            "ModifyUnknownMapPointRoomTypes", None
        )
        self._check_cards(
            "ModifyUnknownMapPointRoomTypes", None
        )
        self._check_modifiers("ModifyUnknownMapPointRoomTypes")
        result = set(room_types)
        for listener in self._run_listeners():
            if listener.kind == "card":
                if listener.short_id == "LANTERN_KEY":
                    if self.run.current_act_index == 2:
                        result = {"event"}
            elif listener.kind == "relic":
                relic: RelicInstance = listener.obj
                if listener.short_id == "GoldenCompass":
                    if int(relic.props.get("GoldenPathAct", -1)) == (
                        self.run.current_act_index
                    ):
                        result = {"event"}
                elif listener.short_id == "JuzuBracelet":
                    result.discard("monster")
        return result

    def modify_odds_increase_for_unrolled_room_type(
        self, room_type: str, odds_increase: float
    ) -> float:
        self._check_relics(
            "ModifyOddsIncreaseForUnrolledRoomType", None
        )
        self._check_cards(
            "ModifyOddsIncreaseForUnrolledRoomType", None
        )
        self._check_modifiers(
            "ModifyOddsIncreaseForUnrolledRoomType"
        )
        if room_type == "treasure":
            for modifier in self.run.modifiers:
                if (
                    self._modifier_meta(
                        modifier.rsplit(".", 1)[-1]
                    ).class_name
                    == "DeadlyEvents"
                ):
                    odds_increase = f32(odds_increase * f32(2.0))
        return odds_increase

    def modify_next_event(self, event_id: str) -> str:
        self._check_relics("ModifyNextEvent", None)
        self._check_cards("ModifyNextEvent", None)
        self._check_modifiers("ModifyNextEvent")
        for listener in self._run_listeners():
            if listener.kind == "card" and listener.short_id == "LANTERN_KEY":
                if self.run.current_act_index == 2:
                    return "EVENT.WAR_HISTORIAN_REPY"
        return event_id
