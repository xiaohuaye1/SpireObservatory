# 尖塔观星台 · Slay the Spire 2 本地路线预测

## 启动与使用

Windows 上双击 [启动观星台.cmd](启动观星台.cmd)，保留启动窗口。也可在本目录运行
`python -X utf8 app.py --open`。需要 Python 3.11 或更新版本，无第三方依赖。
默认网址为 [http://127.0.0.1:8765/](http://127.0.0.1:8765/)，端口占用时看启动窗口。
按 Ctrl+C 关闭服务。界面用原生 JavaScript、CSS、SVG 和 Canvas 实现。

1. 首页下方选择 **单人存档** 或 **多人存档**，多人局可选玩家。首次优先最近保存的对局，之后记住所选模式。选择“路线预测”或“按牌找路”进入，底部导航可切换页面。默认端口下可直达 [路线页](http://127.0.0.1:8765/#routes) 和 [搜卡页](http://127.0.0.1:8765/#search)。
2. 在地图上从下往上选必经点，使用左右箭头或路线下拉框切换。再次点击取消选点。地图保留本幕原图，蓝青色为已走路径，双环为当前位置，只有后续可达节点可以选择。`map.trail` 用于显示历史，不参与路线重放。
3. “事件分支”列出楼层、事件和选项。“色彩哲学家”的颜色对应角色牌池，例如红色对应铁甲战士。“按牌找路”支持中文名、卡牌 ID、来源、稀有度和升级状态。悬停或用键盘聚焦搜索结果，地图以白色行号和白圈标出该路线所有匹配位置。点击结果跳到首次出现的楼层并保留高亮，地图下方可清除。切换路线、分支、试算或刷新存档时会清除标记。
4. 点击卡牌或遗物试算领取，在商店点商品试算购买。修改早期选择会清理后续手动操作，避免拿错槽位。切换路线、切换玩家或存档刷新会重置试算。右上方下载按钮可导出该路线的文本牌表。
5. 界面统一使用自动定位。设置中可以更换存档目录，目录改变后清空当前试算并重新同步。

### 界面与动效

本地 `web/water.js` 用 WebGL 渲染流动背景，不支持 WebGL 时使用 Canvas 2D。首页标题使用静态渐变文字。只有全部路线及分支的下一间都是同类战斗且牌表相同时，才会轮换显示下一战的可选牌。设置可切换“天蓝流光”和“深海夜色”，界面也响应系统的减少动态效果选项。

### 只读同步

[sts2/live_save.py](sts2/live_save.py) 从 `%APPDATA%\SlayTheSpire2\steam` 检查数字账号目录。仅有一个账号时默认定位到其 `profile1\saves`，否则由用户粘贴目录。前端通过本地存储保存路径。每次轮询、预测与试算都使用当前选定的目录。
程序仅以 `rb` 读取 `current_run.save` 或 `current_run_mp.save`，忽略备份、历史和配置。
前端每 3 秒检查文件状态，文件变化后重新读取，缺失时等待。读取前后版本不一致会重试。
预测服务只监听 127.0.0.1。`POST /api/saves` 和 `POST /api/predict` 可接收 `directory`，只允许读取两个固定文件名。接口不接受上传内容，页面不接收存档原文。
试算只更新内存。游戏存档没有写入、改名或删除入口。

### 怎样看预测范围

- 本幕地图的每条可达路线从保存的随机状态开始，按房间顺序解析问号、奖励、商店、宝箱和事件。
  自动推演默认只领取金币，跳过可选卡牌、药水和遗物，商店不买，休息处不操作。“大快朵颐”默认选前两张。
- 自动模式会恢复战后存档中待结算的当前遭遇和金币比例。未来战斗默认无人逃跑。在普通战斗下展开 **试算逃跑**，填写含增援的敌人总数与逃跑数，胖地精遭遇可选择逃跑与偷金状态。应用后会清空本层及后续试算，重新计算金币、事件资格、商店预算和牌表。
- 领取或购买遗物后，在遗物下方试算选牌、移除、变化、复制、附魔或领取药水。例如星系仪提供五组牌，每组最多选一张。选项只作用于当前路线的内存副本。
- 事件表中 **66/68** 个事件已接入路线推演，涵盖全部有效条目，包括 54 个 `EventPlan`、10 个 `EventRuntime` 初始页执行器和“色彩哲学家”“满屋芝士”两个专用处理器。此计数包含部分实现。
- 本幕开场尚未结算时，起点显示存档指定的古代事件。开场已有历史或预结算记录时，直接使用存档中的牌组和随机状态，避免重复发牌。可在“事件分支”中切换遗物，展开目标列表更换升级、变化或移除的对象。
- 欧洛巴斯的玻璃眼珠提供 5 组牌，每组 3 张，可分别选一张或跳过。海玻璃提供 15 张可多选的牌。涅奥的卷轴盒按整组领取。固定入牌会显示在牌表和按牌搜索中。
- 无尽传送带按“取到第几份后离开”列出分支，也可选择观察主厨。每五份固定出现海洋混混沙拉，金色异鱼不扣费并给 75 金。自动试算默认放弃可选药水。
- 进入事件战斗的分支会标为 **未完成**，地图高亮和牌表停在战前，其他分支照常推演。水晶球小游戏等未模拟的结果会从该层起标 **推测**，默认额外奖励随机调用 0 次。可以手动校正次数或隐藏推测。未支持的 Hook 会停止对应分支。
- 最多处理 1024 条剩余路线，自动事件组合每条最多 **48** 个、全图合计最多 **2304** 个。实际单条预算取 48 与 2304 除以本次路线数向下取整后的较小值。
  达到上限时有提示，可点具体事件选择其他分支。不会自动穷举每次取牌、购物和战斗行为的所有排列。
- 未模拟战斗失血、重掷、部分房间和遗物效果、队友操作与投票。共享宝箱按当前共享袋给出候选，未完全覆盖资格裁剪。未生成的下一幕无法预测。实际游戏更新、选择或队友行为都可能导致偏差。

### Python 入口

```python
from sts2 import load_save, predict_route_cards

save = load_save("data/saves/current_run_mp.save")  # 只用于示例
report = predict_route_cards(save, player_index=0)
first = report["routes"][0]["variants"][0]
for i in first:
    step = report["steps"][i]
    print(step["row"], step["room"], step["estimated"],
          [[c["title"] for c in group] for group in step["groups"]])

# 路线、玩家、组和槽位从 0 编号，actions 的键是本幕地图层号
custom = predict_route_cards(save, route=0, actions={
    "1": {"picks": {"0": [1]}},
    "2": {"choice": "Regent"},
    "9": {"buys": ["colored/0"]},
})
```

`sts2/route_map.py` 处理剩余路径，`sts2/routes.py` 负责逐房推演和分支复制，
`sts2/event_effects.py` 和 `sts2/ancients.py` 提供 54 个事件计划，`sts2/route_events.py` 处理两个专用选牌事件，`app.py` 提供本地接口，`web/` 是前端。
`GET /api/saves` 查询版本，`POST /api/predict` 接受 `{"mode":"multi","player":0}`
或 `{"mode":"single"}`。指定 `route`、`actions` 和当前 `version` 时只试算一条路径。
HTTP 服务不需要游戏进程、联网或加载 DLL。

## 状态总览

| 能力 | 状态 | 主要入口 |
|---|---|---|
| 读取存档，恢复玩家、牌组、遗物、药水、地图、RNG 状态 | 已实现 | `load_save`、`RunView.from_save` |
| RNG 状态重放、计数器、浮点舍入、XXH64 随机种子 | 已实现 | `sts2.rng`、`sts2.hashing` |
| 卡牌/遗物/事件/药水元数据与牌池 | 已实现 | `CardDatabase`、`RelicDatabase`、`EventDatabase`、`PotionDatabase`、`CardPools` |
| 已保存地图的路径枚举和未知房解析 | 已实现 | `MapGraph.enumerate_paths`、`mapgen.resolve_*` |
| 单房间战斗奖励生成（金/药水/牌/精英遗物） | 已实现 | `CombatRewardBuilder.generate` |
| 单房间商店初始库存生成 | 已实现 | `ShopInventoryBuilder.generate` |
| 商店购买、卡牌移除、The Courier 补货 | 已实现 | `ShopSession` |
| 事件数据库、事件资格、当前幕事件队列 | 已实现 | `EventDatabase`、`EventEligibility`、`pull_next_event` |
| 事件选项效果 | 66/68 个已接入，含部分实现 | `EventPlan`、`EventRuntime`、`route_events` |
| 遭遇队列与金币 | 89 个有效遭遇，按存档或手动指定的逃跑情况结算 | `EncounterQueue`、`RoutePredictor` |
| 遗物 `AfterObtained` | 84/84 个领取入口，含部分效果 | `HookEngine`、`RunOperations`、`PickupPlan` |
| 路线级逐步牌表 | 已接入，受事件、战斗与遗物覆盖限制 | `predict_route_cards` |
| 本幕剩余路线裁剪 | 已实现，不生成未来地图 | `remaining_map` |
| 战斗过程、卡牌效果、敌人 AI | **未实现** | 无 |

## 快速开始

要求 Python 3.11+，没有第三方依赖。

```powershell
# 在仓库根目录运行
python -m unittest discover -s tests -t . -v

python examples/preview_next_fight.py
python examples/simulate_first_shop.py
python examples/enumerate_map_paths.py --limit 1
```

使用自己的存档时：

```powershell
python examples/preview_next_fight.py --save data/saves/current_run_mp.save
```

仓库自带的 `data/saves/current_run_mp.save` 是测试夹具。实盘预测时应显式传入当前存档。
`STS2_SAVE_PATH` 可覆盖默认存档路径，`STS2_DATA_DIR` 可覆盖数据目录。

## 接口一览

底层接口如下，建议从 `sts2` 顶层导入常用类；`mapgen`、`event_queue`、`event_conditions` 等直接从子模块导入。

| 接口 | 作用 |
|---|---|
| `sts2.load_save(path=None) -> SaveFile` | 读取存档；默认使用 `STS2_SAVE_PATH` 或仓库夹具 |
| `RunView.from_save(save, *, local_player_index=0) -> RunView` | 可深拷贝的运行视图，供模拟、Hook 和事件使用 |
| `CardDatabase.load()` / `CardPools()` | 读取卡牌元数据、角色/无色/辅助牌池 |
| `sts2.mapgen.MapGraph(map_data)` | 读取已保存地图；`.enumerate_paths()` 返回起点到 Boss 的路径 |
| `sts2.mapgen.resolve_path(...)` / `resolve_all_paths(...)` | 用未知房 RNG/概率解析路径 |
| `sts2.CombatRewardBuilder` | `.generate(player, room_type)` 生成单个战斗奖励集；`.claim_gold/card/potion/relic` 处理领取 |
| `sts2.ShopInventoryBuilder` | `.generate(player)` 生成初始商店库存；`.generate_session(player)` 生成可交易的商店会话 |
| `sts2.ShopSession` | `.stock`、`.purchase_colored/colorless/relic/potion(...)`、`.purchase_card_removal(card)` |
| `sts2.EventDatabase` | 读取 68 个事件、页面描述、选项和幕归属 |
| `sts2.EventEligibility` | 执行全部 36 个自定义 `IsAllowed` 条件 |
| `sts2.event_queue.pull_next_event(...)` / `mark_event_room_completed(...)` | 事件队列选取和推进 |
| `sts2.EventRuntime` | 执行已实现事件的初始页，返回选项文本和结果 |
| `sts2.RunOperations` | 非战斗状态变更：加牌/移除牌、强化、药水获取、遗物获取、金币/生命 |
| `sts2.HookEngine` | 非战斗遗物/修正 Hook 分发；不支持的 Hook 会抛错 |

错误类型：

- `UnsupportedHookError`：当前遗物/修正实现了未建模的 Hook 阶段。
- `HookContextError`：Hook 需要的状态不完整。
- `UnsupportedEventError`：事件或事件选项没有执行器。
- `UnsupportedEventConditionError`：出现了未实现的事件 `IsAllowed` 条件。
- `UnsupportedRewardContextError`：奖励上下文（例如新手教程）无法建模。
- `EventQueueError`：事件队列或事件表不一致。

## 调用示例

下面所有写操作都会**原地修改**传入的 `RunView`、RNG 和玩家状态。分支搜索时请先
`copy.deepcopy(run)`，不要共用同一个视图。

### 1. 打开存档

```python
import copy

from sts2 import CardDatabase, CardPools, RunView, load_save

save = load_save("data/saves/current_run_mp.save")
cards = CardDatabase.load()
pools = CardPools()
run = RunView.from_save(save)

branch = copy.deepcopy(run)
print(branch.player(0).character, branch.player(0).current_hp)
```

### 2. 枚举与解析地图路径

`MapGraph` 只处理存档里已经生成的地图，返回从起点到首领的完整路径。需要按当前位置裁剪时用 `sts2.route_map.remaining_map(save)`。

```python
from sts2 import HookEngine
from sts2.mapgen import MapGraph, UnknownOdds, resolve_all_paths

graph = MapGraph(save.act().map_data)
paths = graph.enumerate_paths()

raw = save.run_odds
odds = UnknownOdds({
    "monster": raw["unknown_map_point_monster_odds_value"],
    "elite": raw["unknown_map_point_elite_odds_value"],
    "treasure": raw["unknown_map_point_treasure_odds_value"],
    "shop": raw["unknown_map_point_shop_odds_value"],
})
resolved_paths = resolve_all_paths(
    graph,
    save.unknown_map_point_rng,
    odds,
    hook_engine=HookEngine(run),
)
for resolved in resolved_paths:
    print([node.room for node in resolved])
```

### 3. 生成单个战斗房间的牌表

这是**单房间**能力：它从当前 `RunView` 的 RNG 状态开始，生成一个房间的奖励链。
它不会自动处理该房间之前的路线节点。

```python
from sts2 import CardRewardSpec, CombatRewardBuilder

builder = CombatRewardBuilder(branch, cards, pools=pools)
result = builder.generate(0, "monster")  # "monster" / "elite" / "boss"

for reward in result.rewards:
    if isinstance(reward, CardRewardSpec) and reward.cards:
        print([
            cards.title(option.card) + ("+" if option.upgraded else "")
            for option in reward.cards
        ])
```

`generate` 的可选参数包括 `gold_range`、`gold_proportion`、`extra_rewards` 和
`should_give_rewards`。普通怪的默认金币范围和自定义 `gold_range` 都会乘以 `gold_proportion`，
先将乘积舍入到 float32，再按最接近的整数取整，恰好在中点时取偶数。比例为 0 时跳过普通怪金币奖励。
精英和首领不按此比例缩减金币。`CombatRewardBuilder` 不做遭遇选择，也不计算战斗过程。

`RoutePredictor` 按本幕普通、精英和首领队列取遭遇。问号房先解析类型，再消耗对应队列。
`pre_finished_room` 中已结算的战斗使用存档的 `encounter_id`、`reward_proportion`
和所选玩家的 `extra_rewards`。可恢复金币、药水、遗物、选牌、指定卡牌和删牌。
若需返回原事件或遇到未知的额外奖励，该分支会停止。底层 Python 接口保留 `position="after"` 供调试，界面始终使用自动定位。

```python
from sts2 import RoutePredictor

# 在样例的第一条路线中，假设首战一共出现 14 个敌人，其中 3 个逃跑。
result = RoutePredictor(save).predict(0, actions={"1": {"escape": {"spawned": 14, "escaped": 3}}})
fight = result["steps"][0]
print(fight["encounterId"], fight["goldRange"], fight["goldProportion"], fight["goldBounds"])
```

`goldRange` 是缩放前的遭遇区间，`goldBounds` 合计本次金币奖励区间，`goldDelta` 是本层实际余额变化。
胖地精遭遇使用 `{"escape": {"fatGremlinEscaped": true, "goldStolen": false}}`。
它逃跑时未偷金则剩一半，已偷金则没有常规金币。普通怪金币比例为零时会跳过金币随机抽取，之后的牌可能改变。

### 4. 生成商店牌表并模拟购买

```python
from sts2 import ShopInventoryBuilder

shop_run = copy.deepcopy(run)
shop = ShopInventoryBuilder(shop_run, cards, pools=pools)
session = shop.generate_session(0)

for i, offer in enumerate(session.stock.colored):
    if offer is not None:
        print(i, cards.title(offer.card), offer.price, offer.on_sale)

result = session.purchase_colored(0)
print(result.success, result.reason, result.gold_spent)
```

- `session.stock.colored` / `colorless` / `relic_offers` / `potion_offers` 是固定长度
  的槽位快照，已售出的槽位为 `None`。
- 购买方法的索引是**初始槽位号**：彩色牌 0–4、无色牌 0–1、遗物 0–2、药水 0–2。
- `purchase_card_removal(card)` 需要调用方先传入要移除的 `CardInstance`；本库不提供
  商店移除选牌 UI。
- 不支持 `AfterObtained` 的商店遗物会在扣钱前抛出 `UnsupportedHookError`。
- 购买历史（`BoughtRelics` 等）和 `SpoilsMap.BeforeCardRemoved` 的地图任务移除尚未建模。

### 5. 选择事件并执行初始页

```python
from sts2 import (
    EventDatabase,
    EventEligibility,
    EventRuntime,
    RelicDatabase,
    UnsupportedEventError,
)
from sts2.event_queue import pull_next_event

events = EventDatabase.load()
eligibility = EventEligibility(run, cards, RelicDatabase.load())
event = pull_next_event(run, events, eligibility)

try:
    runtime = EventRuntime(
        run, event.id, cards=cards, event_db=events
    )
    print([(choice.key, choice.title) for choice in runtime.choices])
    outcome = runtime.choose(runtime.choices[0].key)
    print(outcome.pending_rewards)
except UnsupportedEventError as exc:
    print("该事件还未实现:", exc)
```

`EventRuntime` 单独调用时支持 10 个初始页，药水奖励通过 `outcome.pending_rewards` 返回。
要连同另外 54 个事件计划和 2 个路线专用事件一起推演，请使用 `predict_route_cards`。
未结算的幕起点使用 `actions["0"]`。例如欧洛巴斯提供玻璃眼珠时，传入
`{"0": {"choice": "GLASS_EYE", "picks": {"0": [1], "4": [0]}}}`
即可领取第一组的第二张和第五组的第一张。无尽传送带可选 `OBSERVE_CHEF` 或 `GRAB_1`、`GRAB_2` 等，具体以该层返回的 `choices` 为准。

### 6. 领取奖励

```python
from sts2 import CardRewardSpec

card_reward = next(
    reward for reward in result.rewards
    if isinstance(reward, CardRewardSpec)
)
added = builder.claim_card(card_reward, 0)  # 调用方负责选择选项 0
```

`claim_gold`、`claim_card`、`claim_potion`、`claim_relic` 都只执行领取本身，**不负责
把奖励从屏幕列表中移除**。`claim_relic` 遇到未实现 `AfterObtained` 的遗物会抛错。

## 已实现内容

- 精确的 xoshiro256**/SplitMix64 RNG、调用计数、浮点舍入、XXH64 哈希和多种随机种子推导。
- 存档解析：玩家状态、牌组/遗物/药水、RNG、赔率、解锁状态、当前幕地图和事件队列状态。
- 卡牌池与解锁/epoch/多人模式过滤；596 张卡牌元数据。
- 299 件遗物、68 个事件（含 9 个古代事件）、17 个修正、65 瓶药水的数据表。
- 单房间战斗奖励：金币、药水掉落及身份、卡牌奖励、精英遗物、`ModifyRewards` 额外奖励、
  `BeforeCombatRewardOffered`、最终 Boss 空初始奖励列表。
- 卡片奖励生成：稀有度/赔率/强化随机、各类卡牌 Hook（蛋、Fresnel Lens、Lasting Candy
  等）。
- 奖励领取的离线部分包括金币、卡牌、药水和遗物，其中包含卡片
  加牌 Hook（BingBong、Hoarder、Book of Five Rings、Darkstone Periapt、Lucky Fysh 等）。
- 84 个 `AfterObtained` 入口包含 31 个直接处理器、45 个复用的古代遗物处理器及 8 个新处理器。商店、战斗奖励、宝箱和事件均可触发。`RunOperations.pickups` 保存交互结果。
  单层的 `pickups` 操作按返回的 `key` 指定，例如 `{"pickups":{"0:ORRERY":{"picks":{"0":[0],"4":[1]}}}}`。组号与牌号从 0 开始。`targets` 传目标牌的索引列表，`potions` 传领取的药水索引列表。未指定时跳过可选奖励，必选目标默认取前几个可用项。
- 地图：已保存地图路径枚举、未知房解析、未知房概率和 `ModifyUnknownMapPointRoomTypes`。
- 商店：初始库存生成；购买卡/遗物/药水；卡牌移除；The Courier 补货；Maw Bank
  `AfterItemPurchased`；Membership Card/The Courier 实时价格；购买后刷新商店牌面。
- 事件表含 68 个事件。已实现 36 个自定义 `IsAllowed`、当前幕队列指针、跳过规则和事件 RNG 种子推导。
  `EventPlan` 处理 54 个事件，支持部分多阶段选择、牌组目标、随机奖励和特殊库存。另有 10 个初始页执行器，分别为
  `Bugslayer`、`ByrdonisNest`、`DrowningBeacon`、`HungryForMushrooms`、`LostWisp`、
  `PotionCourier`、`SunkenTreasury`、`TheLegendsWereTrue`、`ThisOrThat`、`UnrestSite`。
- Colorful Philosophers、Glass Eye、Gorge 等已核对的卡牌生成 helper 已单独实现；
  路线层已接入色彩哲学家、玻璃眼珠和满屋芝士的选择与领牌。
- 路线回归测试逐条核对选项组合、随机数衔接和手动重放。事件专项测试覆盖所有 54 个事件计划。

## 未实现 / 已知边界

- **路线级核心**：仅推演存档中已保存的地图与已建模的选择，详见上文。
- **未来 Act 地图**：不生成后续 Act 地图；当前只使用存档中的已保存地图。
- **事件范围**　仅两个废弃条目没有执行器。黄金罗盘会重建地图，该分支在领取时停止，等待游戏保存新地图。玩具箱的蜡制遗物融化、部分复杂连锁领取和小游戏奖励仍有局限。
  `DenseVegetation` 的休息选项会先结算回血。该选项、`BattlewornDummy` 的三个难度等进入战斗的选项
  只推演到战前，不模拟战斗失血和胜利奖励。部分选牌操作默认选取牌组中靠前的可用目标。
  遗物交换商、玩偶室等规则见 [勘误与推演边界](docs/CORRECTIONS.md#8-route-assembly-and-known-limits)。
- **宝库和遭遇**仍有部分限制。宝箱已接入金币与共享遗物候选，多人投票未实现。遭遇数据缺失时按房间默认范围推测。未来敌人逃跑、战斗内生成的额外奖励无法从开战前的存档直接得知。
- **战斗**：不模拟卡牌、能量、敌人意图/回合、战斗内 Hook 和药水使用效果。
- **卡牌操作**：没有完整的事件选牌、奖励界面重掷、多选 Hook、商店移除选牌 UI；
  直接移除/强化等只在具体 API 覆盖的范围内可用。
- **遗物领取**包含部分实现，例如黄金罗盘需要等待游戏保存新地图。部分房间、战斗、药水使用和待领取奖励之间的联动尚未模拟。调用未支持的钩子时会抛出 `UnsupportedHookError`。
- **商店和地图细节**：购买历史、`SpoilsMap.BeforeCardRemoved` 的地图任务移除、
  遗物袋逐件 `IsAllowed` 裁剪、多人回退队列和新局遗物袋刷新未实现。
- **多人**：本库按本地玩家视角运行，未实现多人共享选择/同步的完整语义。
- **其他**：新手教程规则、更多 Ascension 分支、事件选择历史等未覆盖。

## 模块和文件作用

### 根目录

| 文件 | 作用 |
|---|---|
| `README.md` | 本说明：状态、接口、调用示例和文件清单 |
| `pyproject.toml` | 打包配置；包名 `sts2-solver`，Python >=3.11，无第三方依赖 |
| `.gitignore` | 缓存、构建产物忽略规则 |

### `sts2/` Python 包

| 文件 | 作用 |
|---|---|
| `sts2/__init__.py` | 顶层导出常用类和错误类型；`__all__` 列出公开 API |
| `sts2/rng.py` | 游戏精确 RNG（`Rng`、`RngState`、`f32`）、抽取值、计数器、回退 |
| `sts2/save.py` | 存档读取：`SaveFile`、`PlayerState`、`ActState`、RNG/赔率/解锁/地图字段 |
| `sts2/hashing.py` | `StringHelper.GetDeterministicHashCode` 的 XXH64 实现 |
| `sts2/data.py` | 数据目录/默认存档路径定位，支持 `STS2_DATA_DIR`、`STS2_SAVE_PATH` |
| `sts2/runview.py` | 可克隆的运行视图：`RunView`、`PlayerView`、卡牌/遗物/药水/修正实例、事件随机种子 |
| `sts2/cards.py` | 卡牌元数据与本地化标题（`CardDatabase`） |
| `sts2/pools.py` | 角色/无色/辅助牌池、epoch 和多人模式过滤 |
| `sts2/modelrules.py` | 关键词、可移除性、可变化性、附魔、遗物可交易性等规则判断 |
| `sts2/cardcreation.py` | `CardCreationOptions` 及房间/稀有度/标志构造 |
| `sts2/cardfactory.py` | Hook 感知的卡牌奖励生成，包括 Lasting Candy 的嵌套生成 |
| `sts2/rewards.py` | 底层奖励 RNG 规则、旧版单房间模拟、奖励概率/金币/宝藏房金币原语 |
| `sts2/rewardspec.py` | Hook 引擎使用的奖励描述：金币/卡牌/药水/遗物 |
| `sts2/relics.py`、`sts2/modifiers.py` | 遗物/修正定义和 Hook 覆盖清单 |
| `sts2/relicfactory.py` | 遗物袋稀有度抽取、前后端取出和共享袋移除 |
| `sts2/potions.py`、`sts2/potionfactory.py` | 药水元数据/池/epoch 与随机生成 |
| `sts2/hooks.py` | 非战斗 `HookEngine`：奖励列表、加牌、遗物获取、商店、事件、金币等 |
| `sts2/rewardengine.py` | 单个战斗的完整奖励集生成与金币/卡/药水/遗物领取 |
| `sts2/runops.py`、`sts2/pickups.py` | 非战斗状态变更、遗物领取、附带奖励和牌组选择 |
| `sts2/encounters.py`、`data/encounters.json`、`data/monster_names.json` | 本幕遭遇队列、开场敌人、金币范围和逃跑比例。用 `python tools/extract_encounters.py <反编译源码根目录> <localization_zhs_monsters.json>` 更新表格。第二个参数为从 `localization/zhs/monsters.json` 导出的文件，省略时保留现有中文名称 |
| `sts2/mapgen.py` | 已保存地图路径枚举、未知房 RNG/概率解析 |
| `sts2/shops.py` | 商店卡牌/价格数据结构、卡牌库存和价格计算 |
| `sts2/shopengine.py` | 完整初始商店库存（牌、遗物、药水、移牌）及会话生成 |
| `sts2/shop_session.py` | 可交易商店：购买、移牌、补货、实时价格、购买后商店刷新 |
| `sts2/eventdb.py` | 68 个事件、页面描述、选项、幕归属、共享池信息和 `EventDefinition` |
| `sts2/event_conditions.py` | 36 个自定义 `EventModel.IsAllowed` 的可执行实现 |
| `sts2/event_queue.py` | 事件队列指针、跳过已访问/不合法事件、`ModifyNextEvent` |
| `sts2/event_runtime.py` | 10 个事件的初始页执行器、事件 RNG `CalculateVars` 和药水待领奖励 |
| `sts2/event_effects.py` | 事件选项、目标筛选、状态变化、无尽传送带与建筑师结局 |
| `sts2/ancients.py` | 8 个古代事件的候选生成、领取效果和多组选牌 |
| `sts2/route_events.py`、`sts2/route_map.py`、`sts2/routes.py` | 专用选牌事件、当前幕裁剪、分支枚举和手动重放 |
| `sts2/events.py` | 已核对的事件卡牌生成 helper（Colorful Philosophers、Glass Eye、Gorge 等） |

### 目录

| 路径 | 作用 |
|---|---|
| `data/` | 提取出的 JSON/TSV 数据、牌池、epoch、本地化、存档夹具 |
| `examples/` | 可运行的 CLI 示例（单房间/路径/历史回放），不是完整求解器 |
| `tests/` | 回归测试；固定在 `data/saves/current_run_mp.save` 夹具上 |
| `tools/` | 从游戏 DLL 和反编译源码重建数据表的脚本 |
| `docs/` | 架构、Hook/事件覆盖、RNG/规则勘误 |
| `reverse_engineering/` | 逆向证据、IL dump、元数据索引、本地化处理工具和笔记 |

`reverse_engineering/` 下：`dumper/`（C# 元数据和 IL dump 工具）、
`reflection/`（游戏程序集反射 helper）、`pck/`（Godot PCK 本地化提取）、
`il_dumps/`（分类 IL 证据）、`metadata/`（元数据索引）、`notes/`（按子系统整理的规则笔记）。

### 数据文件

| 文件 | 内容 |
|---|---|
| `data/cardinfo.tsv` | 596 张卡牌的 id、稀有度、类型、标签、关键词、可移除性、升级等级等 |
| `data/relicinfo.json` | 299 件遗物的 id、类名、稀有度、基础价格、标题/描述、Hook 覆盖和保存属性 |
| `data/eventinfo.json` | 68 个事件（9 个古代）、页面描述/选项、幕归属、共享池顺序、`IsAllowed` 标记 |
| `data/modifierinfo.json` | 17 个修正的定义和覆盖清单 |
| `data/potioninfo.json` | 65 瓶药水的稀有度、标题/描述、角色/共享池和 epoch 门槛 |
| `data/pools/`、`data/epochs/` | 角色/无色/特殊牌池与 epoch 过滤表 |
| `data/localization/` | 卡牌、事件、遗物、药水等本地化 JSON |
| `data/saves/current_run_mp.save` | 脱敏测试样例，玩家编号为 1 和 2，已清空时间戳和地图涂画 |

### 示例脚本

| 文件 | 作用 |
|---|---|
| `examples/preview_next_fight.py` | 用当前 RNG 预测下一场普通战斗的卡牌奖励（底层 API 示例） |
| `examples/simulate_first_shop.py` | 模拟一场普通战斗后接商店牌表的示例 |
| `examples/enumerate_map_paths.py` | 枚举地图路径并解析未知房 |
| `examples/replay_glasseye_history.py` | 回放历史 RNG 抽取，佐证存档 RNG 回退；不用于预测未来 |

### 测试

| 文件 | 覆盖 |
|---|---|
| `test_rng.py`、`test_metadata_rng.py` | RNG、哈希、元数据表 |
| `test_pools.py`、`test_map.py` | 牌池与地图路径 |
| `test_rewards.py`、`test_cardfactory.py`、`test_rewardengine.py`、`test_claims.py` | 底层奖励、卡片工厂、奖励集、领取/加牌 Hook |
| `test_factories.py` | 药水/遗物工厂 |
| `test_hooks.py`、`test_shop_hooks.py`、`test_shop.py`、`test_shopengine.py`、`test_shop_session.py` | Hook、商店库存与购买 |
| `test_routes.py`、`test_live_save.py` | 当前位置、事件分支、路线试算、只读与版本变化 |
| `test_event_effects.py` | 54 个事件计划的可用选项、执行结果、随机数计数和覆盖清单 |
| `test_event_selection.py`、`test_events.py`、`test_event_runtime.py` | 事件资格/队列、已验证事件 helper、事件执行 |

## 数据生成与逆向证据

- `tools/extract_game_data.py`：基于游戏 DLL 和反射 helper 重建卡牌、牌池、epoch 数据。
- `tools/extract_model_metadata.py`：基于 ilspycmd 反编译树和本地化文件重建遗物/事件/
  修正/药水数据。
- `tools/index_il_dumps.py`：刷新 IL dump 索引。
- `reverse_engineering/` 保存选取的 IL 证据、元数据索引和规则笔记；反编译源码本身
  **不在本仓库中**。
- 游戏 DLL 路径、ilspycmd 和辅助 helper 的配置见 `tools/README.md`。

## 测试

```powershell
python -m unittest discover -s tests -t . -v
```

当前共有 **267** 项测试。测试使用项目样例与临时目录，不改动游戏目录。

### 发布前的隐私检查

提交源码前请运行 `python -B -m unittest tests.test_privacy`。测试会检查样例中的玩家编号与历史记录，以及项目文件中的账号和本机路径。不要用个人存档覆盖样例。测试截图、WebView2 用户数据和编译缓存均不随源码分发。

`python -B desktop/build.py` 在替换发布 ZIP 前检查包内文件及嵌套 ZIP，`python -B desktop/verify.py` 会再次检查，并用临时样例验证单人和多人读取。构建需要本机准备 `artifacts/windows/webview2.nupkg`，对应的 WebView2 SDK 版本和校验值见 `desktop/build.py`。

参考样例 `data/saves/current_run_mp.save` 的 P1 有 63 条路线和 1098 个事件分支。
结果表保存 4810 个步骤，共用的路线前缀只存一次。该样例没有截断、停止或标为推测的步骤。
这些数字用于复现本次验证，其他存档或其他玩家的结果会不同。
更多实现细节和勘误见：

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- [docs/HOOKS_EVENTS.md](docs/HOOKS_EVENTS.md)
- [docs/CORRECTIONS.md](docs/CORRECTIONS.md)
- [data/README.md](data/README.md)
- [tools/README.md](tools/README.md)
