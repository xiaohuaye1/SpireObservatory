"""Bounded, branch-isolated exploration of a saved act, with optional replay."""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from functools import lru_cache
from itertools import groupby
from typing import Any

from .cardcreation import CardCreationOptions
from .cards import CardDatabase
from .encounters import COMBAT_ROOMS, describe_encounter, encounter_rewards, encounter_table
from .event_conditions import EventEligibility
from .event_effects import EventPlan, InvalidAction
from .event_queue import mark_event_room_completed, pull_next_event
from .event_runtime import EventRuntime
from .eventdb import EventDatabase
from .hooks import HookEngine
from .mapgen import UNKNOWN_ORDER, MapNode, UnknownOdds, resolve_path
from .pools import CardPools
from .potions import PotionDatabase
from .relics import RelicDatabase
from .rewardengine import CombatRewardBuilder
from .rewards import CardOption, treasure_gold
from .rewardspec import (CardRemovalRewardSpec, CardRewardSpec, GoldRewardSpec,
                         PotionRewardSpec, RelicRewardSpec, SpecialCardRewardSpec)
from .route_events import event_choices, special_rewards
from .route_map import remaining_map
from .runview import CardInstance, RunView
from .save import SaveFile
from .shopengine import ShopInventoryBuilder

# Limits apply to automatic event combinations. A single route can always be replayed.
MAX_VARIANTS = 48
MAX_TOTAL_VARIANTS = 2304


@dataclass
class _Tables:
    cards: CardDatabase = field(default_factory=CardDatabase.load)
    pools: CardPools = field(default_factory=CardPools)
    relics: RelicDatabase = field(default_factory=RelicDatabase.load)
    potions: PotionDatabase = field(default_factory=PotionDatabase.load)
    events: EventDatabase = field(default_factory=EventDatabase.load)


@lru_cache(maxsize=1)
def _tables():
    return _Tables()


@dataclass
class _Branch:
    run: RunView
    odds: UnknownOdds
    previous: str
    estimated: bool = False
    final_boss_row: int | None = None


def _indices(values, size, limit):
    if (not isinstance(values, list) or len(values) > limit
            or any(type(v) is not int or not 0 <= v < size for v in values)
            or len(set(values)) != len(values)):
        raise InvalidAction("可选的奖励已经变化，请重新选择。")
    return values


def _item(model, **extra):
    return dict(id=model.id, title=model.title, **extra)


class _Room:
    """Operate on just one branch. All durable state belongs to the branch."""
    def __init__(self, branch, tables, step, action):
        self.branch = branch
        self.run = run = branch.run
        self.db = tables
        self.step = step
        self.action = action
        self.player = run.local_player
        self.i = self.player.index
        self.hooks = HookEngine(run, relic_db=tables.relics, card_db=tables.cards)
        self.hooks.pickup_actions = action.get("pickups", {})
        if not isinstance(self.hooks.pickup_actions, dict):
            raise InvalidAction("遗物操作格式无效。")
        self.options = dict(pools=tables.pools, relic_db=tables.relics,
                            potion_db=tables.potions, hooks=self.hooks)
        self.builder = CombatRewardBuilder(run, tables.cards, **self.options)

    def card(self, option, **extra):
        card = option.card
        return dict(id=card.id, title=self.db.cards.title(card), type=card.type,
                    rarity=card.rarity, upgraded=option.upgraded,
                    enchantment=option.enchantment, **extra)

    def rewards(self, rewards, *, gorge=False):
        removals = 0
        for reward in rewards:
            if isinstance(reward, GoldRewardSpec):
                self.builder.claim_gold(reward)
            elif isinstance(reward, PotionRewardSpec):
                self.step["potions"].append(_item(self.db.potions.get(reward.potion_id)))
            elif isinstance(reward, RelicRewardSpec):
                self.step["relics"].append(_item(self.db.relics.get(reward.relic_id)))
            elif isinstance(reward, CardRemovalRewardSpec):
                removals += 1
            elif isinstance(reward, SpecialCardRewardSpec):
                card = reward.card
                enchantment = (card.enchantment_id, card.enchantment_amount) if card.enchantment_id else None
                option = CardOption(self.db.cards.get(card.id), card.upgraded, enchantment)
                group = str(len(self.step["groups"]))
                display = self.card(option)
                self.step["groups"].append([display])
                if _indices(self.action.get("picks", {}).get(group, []), 1, 1):
                    self.builder.ops.add_card_to_deck(self.i, card)
                    display["picked"] = True
            elif isinstance(reward, CardRewardSpec) and reward.cards:
                group = str(len(self.step["groups"]))
                self.step["groups"].append([self.card(o) for o in reward.cards])
                required = 2 if gorge else int(self.step.get("requiredPick", 0))
                required = self.step.get("pickCounts", {}).get(group, required)
                limit = self.step.get("pickLimit", required or 1)
                if "bundle" in self.step:
                    bundle = self.step["bundle"]
                    if type(bundle) is not int or bundle not in (0, 1):
                        raise InvalidAction("请选择其中一组牌。")
                    limit = len(reward.cards)
                    picks = list(range(limit)) if int(group) == bundle else []
                else:
                    picks = self.action.get("picks", {}).get(group, list(range(required)))
                picks = _indices(picks, len(reward.cards), limit)
                if required and len(picks) != required:
                    raise InvalidAction(f"此事件必须选择 {required} 张牌。")
                for index in picks:
                    self.builder.claim_card(reward, index)
                    self.step["groups"][-1][index]["picked"] = True
        if self.step["room"] == "pickup":
            offers = self.step["potions"]
            for i in _indices(self.action.get("potions", []), len(offers), len(offers)):
                result = self.builder.ops.procure_potion(self.i, offers[i]["id"])
                if not result.success:
                    raise InvalidAction("药水栏已满或该药水无法领取。")
                offers[i]["picked"] = True
        self.claim_relics()
        if removals:
            plan = EventPlan(self)
            for card in plan.choose_targets(plan.eligible("remove"), removals, "remove", "移除", optional=True):
                self.builder.ops.remove_card_from_deck(self.i, card)

    def claim_relics(self):
        offers = self.step["relics"]
        limit = 1 if self.step["room"] == "treasure" else len(offers)
        for i in _indices(self.action.get("relics", []), len(offers), limit):
            self.builder.ops.obtain_relic(self.i, offers[i]["id"])
            offers[i]["picked"] = True

    def shop(self):
        shop = ShopInventoryBuilder(self.run, self.db.cards, **self.options)
        session = shop.generate_session(self.i)
        actions = {"colored": session.purchase_colored, "colorless": session.purchase_colorless,
                   "relic": session.purchase_relic, "potion": session.purchase_potion}
        buys = self.action.get("buys", [])
        if not isinstance(buys, list) or len(buys) > 24:
            raise InvalidAction("单次推演每间商店最多购买 24 次。")
        self.step["bought"] = []
        for code in buys:
            kind, slot = code.split("/")
            idx = int(slot)
            stock = session.stock
            if kind not in actions or not 0 <= idx < 5:
                raise InvalidAction("商品位置无效。")
            offer = getattr(stock, {"relic": "relic_offers", "potion": "potion_offers"}.get(kind, kind))[idx]
            start = len(self.hooks.pickups)
            result = actions[kind](idx)
            for pickup in self.hooks.pickups[start:]:
                pickup["purchase"] = len(self.step["bought"])
            if not result.success:
                raise InvalidAction({"not_enough_gold": "金币不足。", "out_of_stock": "商品已售出。",
                                     "potion_too_full": "药水栏已满。"}.get(result.reason, "无法购买该商品。"))
            title = (self.db.cards.title(offer.card) if kind in ("colored", "colorless")
                     else getattr(offer, kind).title)
            self.step["bought"].append(title)
        stock = session.stock
        for kind in ("colored", "colorless"):
            self.step["groups"].append([
                self.card(o, price=o.price, sale=o.on_sale, buy=f"{kind}/{i}")
                for i, o in enumerate(getattr(stock, kind)) if o
            ])
        for kind in ("relic", "potion"):
            self.step[kind + "s"] = [
                _item(getattr(o, kind), price=o.price, buy=f"{kind}/{i}")
                for i, o in enumerate(getattr(stock, kind + "_offers")) if o
            ]
        if stock.card_removal and not stock.card_removal.used:
            self.step["removal"] = stock.card_removal.price

    def treasure(self):
        # Silver Crucible's gate tests the counter *after* entering this room.
        available = []
        for p in self.run.players:
            crucible = p.relic("SILVER_CRUCIBLE")
            if crucible:
                crucible.set_prop("TreasureRoomsEntered", int(crucible.prop("TreasureRoomsEntered", 0)) + 1)
            if self.hooks.should_generate_treasure(p.index):
                available.append(p.index)
        if self.i in available:
            gold = treasure_gold(self.player.rewards_rng, self.run.ascension)
            self.builder.ops.gain_gold(self.i, gold)
        if "treasure_room_relics" in self.run.run_rngs and self.run.shared_relic_grab_bag:
            for index in available:
                relic = self.builder.relic_factory.pull_treasure_relic(index)
                self.step["relics"].append(_item(relic))
            self.claim_relics()
        elif available:
            self.step["note"] = "缺少共享遗物袋或宝箱随机状态，仅推演金币。"

    def runtime(self, event):
        if event.entry in EventRuntime.supported_entries():
            return EventRuntime(self.run, event.id, self.i, operations=self.builder.ops,
                                event_db=self.db.events, potion_db=self.db.potions,
                                relic_db=self.db.relics)
        return None

    def estimate(self, reason):
        offset = self.action.get("offset", 0)
        if type(offset) is not int or not 0 <= offset <= 256:
            raise InvalidAction("额外随机抽取次数须为 0 到 256 的整数。")
        self.player.rewards_rng.skip(offset)
        self.step.update(offset=offset, warning=reason + f" 额外奖励随机调用按 {offset} 次推演。")
        self.branch.estimated = True

    def event(self, event, key):
        step, player = self.step, self.player
        old_deck, old_relics = len(player.deck), {id(r) for r in player.relics}
        if key is None:
            self.estimate("无法确定可用选项，暂按其他状态不变推演。")
        else:
            step["choice"] = key
            runtime = self.runtime(event)
            if runtime:
                outcome = runtime.choose(key)
                self.rewards(outcome.pending_rewards)
            elif event.entry in ("ROOM_FULL_OF_CHEESE", "COLORFUL_PHILOSOPHERS"):
                rewards = special_rewards(self.builder, event, key)
                if key == "GORGE":
                    step["note"] = "默认选前两张。点击新牌即可替换最早选择的牌。"
                self.rewards(rewards, gorge=key == "GORGE")
            else:
                EventPlan(self, event).apply(key)
        if not step["groups"]:
            step["added"] = [self.db.cards.title(c.id) for c in player.deck[old_deck:]]
        step["obtained"] = [self.db.relics.get(r.id).title for r in player.relics if id(r) not in old_relics]
        # PullAncient bypasses the random event pool, but RunManager still
        # calls RoomSet.MarkVisited(Event) for the opening room.
        if not step.get("stop") and not step.get("runEnded"):
            mark_event_room_completed(self.run)

    def return_stored_card(self):
        # Pael's Tooth returns one card before the reward roll, using Rewards.
        stored = self.player.relic_prop("PAELS_TOOTH", "SerializableCards", [])
        if not stored:
            return
        selected = self.player.rewards_rng.next_item(stored)
        stored.remove(selected)
        card = selected if isinstance(selected, CardInstance) else CardInstance.from_raw(selected)
        self.builder.ops.upgrade_card(card)
        result = self.builder.ops.add_card_to_deck(self.i, card).card
        self.step["added"] = [self.db.cards.title(result.id) + ("+" if result.upgraded else "")]

    def saved_extras(self, saved):
        extras = saved.get("extra_rewards") or {}
        for reward in extras.get(str(self.player.net_id), []):
            kind = reward["reward_type"]
            if kind == "gold":
                yield GoldRewardSpec(self.i, amount=reward["gold_amount"],
                                     was_gold_stolen_back=reward.get("was_gold_stolen_back", False))
            elif kind == "potion":
                yield PotionRewardSpec(self.i)
            elif kind == "relic":
                relic_id = reward.get("predetermined_model_id")
                yield RelicRewardSpec(self.i, relic_id if relic_id and relic_id != "NONE.NONE" else None)
            elif kind == "card":
                count = reward["option_count"]
                if type(count) is not int or count <= 0:
                    raise ValueError("存档中的额外奖励选牌数量无效。")
                yield CardRewardSpec(self.i, CardCreationOptions.from_saved_reward(reward), count)
            elif kind == "special_card":
                yield SpecialCardRewardSpec(self.i, CardInstance.from_raw(reward["special_card"]))
            elif kind == "remove_card":
                yield CardRemovalRewardSpec(self.i)
            else:
                raise ValueError(f"暂未支持存档中的额外奖励类型 {kind}。")

    def combat_rewards(self):
        step, queue = self.step, self.run.encounters
        room = step["room"]
        saved, queue.current = queue.current, None
        # The room and encounter counters in a victory save already include
        # this fight. Never roll its question mark or AfterCombatEnd twice.
        if saved is not None:
            encounter_id = saved.get("encounter_id")
            step["savedCombat"] = True
        else:
            encounter_id = queue.take(room)
            self.return_stored_card()
        describe_encounter(step, self.run, encounter_id, saved)
        meta = encounter_table().get(encounter_id)
        if meta is None:
            self.branch.estimated = True
            step["note"] = "缺少遭遇数据，按房间默认金币范围推演。"
        if saved and saved.get("parent_event_id") and saved.get("should_resume_parent_event", True):
            step.update(incomplete=True, stop="该战斗还有未完成的事件选项，已停止该分支。")
            return
        escape = self.action.get("escape")
        try:
            bounds, ratio, give = encounter_rewards(encounter_id, room, self.run.ascension,
                                                     saved=saved, escape=escape)
        except ValueError as exc:
            if escape is not None:
                raise InvalidAction(str(exc)) from exc
            raise
        step.update(goldRange=list(bounds), goldProportion=ratio)
        if escape is not None:
            step["escape"] = escape
        extras = list(self.saved_extras(saved)) if saved and give else []
        result = self.builder.generate(self.i, room, gold_range=bounds, gold_proportion=ratio,
                                       should_give_rewards=give, extra_rewards=extras)
        gold = result.by_type(GoldRewardSpec)
        step["goldBounds"] = [sum(g.min_amount for g in gold), sum(g.max_amount for g in gold)]
        self.rewards(result.rewards)
        if result.final_boss and not result.rewards:
            step["note"] = "终幕首领没有常规战斗奖励。"
            if step["row"] == self.branch.final_boss_row:
                victory = self.db.events.get("TheArchitect")
                EventPlan(self, victory).apply("PROCEED")
                step["endingEventId"] = victory.id
                step["note"] = "终幕首领没有常规战斗奖励。若获胜，" + step["note"]

    def apply(self, event, key):
        player, step = self.player, self.step
        before, hp, maximum = player.gold, player.current_hp, player.max_hp
        if event is not None:
            self.event(event, key)
            step.update(hpDelta=player.current_hp-hp, maxHpDelta=player.max_hp-maximum)
        elif step["room"] in COMBAT_ROOMS:
            self.combat_rewards()
        elif step["room"] == "shop":
            self.shop()
        elif step["room"] == "treasure":
            self.treasure()
        elif step["room"] == "rest_site":
            step["note"] = "不消耗奖励随机数，未模拟休息或锻造。"
        self.attach_pickups()
        step.update(gold=player.gold, goldDelta=player.gold - before, hp=player.current_hp,
                    end=player.rewards_rng.counter, shopEnd=player.shops_rng.counter,
                    estimated=self.branch.estimated)
        if player.current_hp <= 0:
            step["stop"] = "该选择使生命值归零，停止推演。"

    def attach_pickups(self):
        if self.hooks.pickups:
            self.step["pickups"] = self.hooks.pickups
            for pickup in self.hooks.pickups:
                if pickup.get("stop"):
                    self.step["stop"] = pickup["stop"]
                if pickup.get("estimated"):
                    self.branch.estimated = True


class RoutePredictor:
    """Walk common prefixes once, fork before each different map/event choice."""

    def __init__(self, save: SaveFile, player_index=0, *, position="auto"):
        if type(player_index) is not int or not 0 <= player_index < len(save.players):
            raise ValueError("没有找到该玩家，请检查存档。")
        self.save = save
        self.map = remaining_map(save, position)
        self.tables = _tables()
        self.player = player_index
        run = RunView.from_save(save, local_player_index=player_index)
        if not self.map.pending:
            run.encounters.current = None
        if "unknown_map_point" not in run.run_rngs:
            raise ValueError("缺少问号房的随机状态。")
        if any(not p.character for p in run.players):
            raise ValueError("存档含未支持的角色。")
        values = {k: save.run_odds[f"unknown_map_point_{k}_odds_value"] for k in UNKNOWN_ORDER
                  if f"unknown_map_point_{k}_odds_value" in save.run_odds}
        if len(values) != len(UNKNOWN_ORDER):
            self.map.notes.append("问号房概率缺失，缺少的项使用基础值。")
        if run.local_player.number_of_runs == 0:
            self.map.notes.append("新手教程可能改变房间和奖励，教程专属规则尚未实现。")
        self.initial = _Branch(run, UnknownOdds(values), self.map.previous, bool(self.map.notes))
        if save.act().map_data.get("second_boss") or not run.encounters.second_boss:
            self.initial.final_boss_row = self.map.graph.last_boss[1]

    def predict(self, route: int | None = None, *, actions: dict | None = None) -> dict[str, Any]:
        """Return indexed steps for all paths, or replay one zero-based route.

        A replay with actions (even {}) selects just one alternative per event.
        Without actions all supported initial event options fork independently.
        """
        paths = self.map.paths
        if route is not None and (type(route) is not int or not 0 <= route < len(paths)):
            raise ValueError("路线编号无效。")
        if actions is not None and (route is None or not isinstance(actions, dict)):
            raise ValueError("请为试算指定一条路线。")
        indices = list(range(len(paths))) if route is None else [route]
        routes = {i: dict(index=i, path=[[n.col, n.row, n.raw_type] for n in paths[i]],
                          variants=[], limited=False) for i in indices}
        steps = []
        limit = min(MAX_VARIANTS, MAX_TOTAL_VARIANTS // max(1, len(indices)))

        def record(ids, prefix):
            for i in ids:
                routes[i]["variants"].append(prefix)

        def descend(ids, depth, branch, prefix, budget):
            continuing = []
            for i in ids:
                if depth >= len(paths[i]):
                    record([i], prefix)
                else:
                    continuing.append(i)
            groups = [list(g) for _, g in groupby(continuing, key=lambda i: paths[i][depth].coord)]
            for j, group in enumerate(groups):
                sub = branch if j == len(groups) - 1 else copy.deepcopy(branch)
                node = paths[group[0]][depth]
                action = (actions or {}).get(str(node.row), {})
                for result, state, allowance, limited in self._advance(
                    sub, node, action, budget, actions is not None
                ):
                    if limited:
                        for i in group:
                            routes[i]["limited"] = True
                    seq = prefix + [len(steps)]
                    steps.append(result)
                    if result.get("stop") or result.get("runEnded"):
                        record(group, seq)
                    else:
                        descend(group, depth + 1, state, seq, allowance)

        descend(indices, 0, copy.deepcopy(self.initial), [], limit)
        run = self.initial.run
        return dict(
            seed=run.seed_string, act=self.save.act().act_id, actIndex=run.current_act_index,
            ascension=run.ascension, current=self.map.current, pending=self.map.pending,
            map=self.map.display,
            player=self.player, totalFloor=run.total_floor, notes=self.map.notes,
            players=[dict(character=p.character, hp=p.current_hp, maxHp=p.max_hp, gold=p.gold,
                          deck=len(p.deck), relics=len(p.relics), rewards=p.rewards_rng.counter,
                          shops=p.shops_rng.counter) for p in run.players],
            steps=steps, routes=list(routes.values()), limit=limit,
        )

    def _advance(self, branch, node: MapNode, action, budget, replay):
        run = branch.run
        player = run.local_player
        if not run.encounters.current:
            run.total_floor += 1
        base = dict(row=node.row, col=node.col, raw=node.raw_type, room=node.raw_type,
                    floor=run.total_floor, start=player.rewards_rng.counter,
                    shopStart=player.shops_rng.counter, estimated=branch.estimated,
                    groups=[], potions=[], relics=[])
        event = None
        choices = {}
        try:
            room = _Room(branch, self.tables, base, action)
            if run.encounters.current:
                base["room"] = branch.previous = run.current_room_type = run.encounters.current["room_type"]
            elif node.raw_type == "ancient":
                event = self.tables.events.get(self.save.act().raw["rooms"]["ancient_id"])
                if not event.is_ancient:
                    raise ValueError("幕起点的古代事件无效。")
                base["room"] = branch.previous = run.current_room_type = "event"
            else:
                resolved, branch.odds = resolve_path(
                    self.map.graph, [node], run.run_rng("unknown_map_point"), branch.odds,
                    previous_room=branch.previous, hook_engine=room.hooks,
                )
                base["room"] = branch.previous = run.current_room_type = resolved[0].room
                if base["room"] == "event":
                    event = pull_next_event(
                        run, self.tables.events,
                        EventEligibility(run, self.tables.cards, self.tables.relics), room.hooks,
                    )
            if event is not None:
                base.update(event=event.title, eventId=event.id)
                choices = event_choices(run, event, room.runtime(event))
                if not choices:
                    choices = EventPlan(room, event).choices
                base["choices"] = choices
        except InvalidAction:
            raise
        except (RuntimeError, KeyError, ValueError) as exc:
            base["stop"] = f"房间规则无法解析，已停止该分支。{exc}"
            yield base, branch, budget, False
            return
        keys = list(choices) or [None]
        if replay:
            choice = action.get("choice")
            if (event and (event.is_ancient or event.entry == "ENDLESS_CONVEYOR")
                    and choice is not None and choice not in choices):
                raise InvalidAction("本次事件的可用选项已变化，请重新选择。")
            # Older clients could select PROCEED even when trades were available.
            # Falling back to the first option would exchange a relic without consent.
            if (event is not None and event.entry == "RELIC_TRADER"
                    and choice is not None and choice not in choices):
                raise InvalidAction("遗物交换商的选项已变化，请重新选择。")
            keys = [choice if choice in choices else keys[0]]
        limited = len(keys) > budget
        keys = keys[:budget]
        quotient, remainder = divmod(budget, len(keys))
        for j, key in enumerate(keys):
            state = branch if j == len(keys) - 1 else copy.deepcopy(branch)
            step = copy.deepcopy(base)
            try:
                _Room(state, self.tables, step, action).apply(event, key)
            except InvalidAction:
                raise
            except (RuntimeError, KeyError, ValueError) as exc:
                if replay and any(action.get(k) for k in ("picks", "relics", "buys")):
                    raise InvalidAction(f"本次操作无法推演。{exc}") from exc
                step["stop"] = f"暂未覆盖此规则，已停止该分支。{exc}"
            yield step, state, quotient + int(j < remainder), limited


def predict_route_cards(save: SaveFile, route: int | None = None, *, player_index=0,
                        position="auto", actions=None):
    """Predict a zero-based remaining path or all paths from the supplied save."""
    return RoutePredictor(save, player_index, position=position).predict(route, actions=actions)
