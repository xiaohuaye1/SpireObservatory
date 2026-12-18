"""Reusable Slay the Spire 2 reverse-engineering and simulation primitives.

This is deliberately a small library, not a full game bot.  It covers saved
RNG streams, card pools, reward/shop primitives, potion/relic identity
factories, map enumeration, extracted relic/event/potion metadata, non-combat
relic hooks, combat reward generation, out-of-combat claims, event
eligibility/queue resolution and the first executable event handlers.
"""
from .rng import Rng, RngState, f32
from .save import SaveFile, PlayerState, ActState, load_save, default_save_path
from .cards import Card, CardDatabase
from .pools import CardPools
from .runview import RunView
from .encounters import EncounterQueue, encounter_rewards, gold_proportion
from .routes import RoutePredictor, predict_route_cards
from .relics import RelicDatabase
from .modifiers import ModifierDatabase
from .eventdb import EventDatabase
from .event_conditions import EventEligibility
from .event_runtime import (
    EventChoice,
    EventOutcome,
    EventRuntime,
    UnsupportedEventError,
)
from .hooks import HookEngine
from .cardfactory import CardFactory
from .potions import PotionDatabase
from .potionfactory import PotionFactory
from .relicfactory import RelicFactory
from .rewardengine import (
    CombatRewardBuilder,
    GeneratedCombatRewards,
    UnsupportedRewardContextError,
)
from .shopengine import ShopInventoryBuilder
from .shop_session import (
    PurchaseResult,
    ShopSession,
    ShopSessionStock,
)
from .runops import (
    CardAddResult,
    PotionProcurement,
    RunOperations,
)
from .shops import (
    ShopCardOffer,
    ShopCardRemovalOffer,
    ShopPotionOffer,
    ShopRelicOffer,
    ShopStock,
)
from .rewardspec import (
    CardRemovalRewardSpec,
    CardRewardSpec,
    GoldRewardSpec,
    PotionRewardSpec,
    RelicRewardSpec,
    SpecialCardRewardSpec,
    RewardSpec,
)

__all__ = [
    "Rng",
    "RngState",
    "f32",
    "SaveFile",
    "PlayerState",
    "ActState",
    "load_save",
    "default_save_path",
    "Card",
    "CardDatabase",
    "CardPools",
    "RunView",
    "EncounterQueue",
    "encounter_rewards",
    "gold_proportion",
    "RoutePredictor",
    "predict_route_cards",
    "RelicDatabase",
    "ModifierDatabase",
    "EventDatabase",
    "EventEligibility",
    "EventRuntime",
    "EventChoice",
    "EventOutcome",
    "UnsupportedEventError",
    "HookEngine",
    "CardFactory",
    "PotionDatabase",
    "PotionFactory",
    "RelicFactory",
    "CombatRewardBuilder",
    "GeneratedCombatRewards",
    "UnsupportedRewardContextError",
    "CardRewardSpec",
    "CardRemovalRewardSpec",
    "SpecialCardRewardSpec",
    "GoldRewardSpec",
    "PotionRewardSpec",
    "RelicRewardSpec",
    "RewardSpec",
    "ShopInventoryBuilder",
    "ShopSession",
    "ShopSessionStock",
    "PurchaseResult",
    "ShopStock",
    "ShopCardOffer",
    "ShopRelicOffer",
    "ShopPotionOffer",
    "ShopCardRemovalOffer",
    "RunOperations",
    "CardAddResult",
    "PotionProcurement",
]

__version__ = "0.1.0"
