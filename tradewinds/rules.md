# Trade Winds: rules for the captain

You command one merchant ship for **150 days**. Your goal is the highest **net worth** on day 150.
You trade 5 goods (spice, cloth, sugar, rum, timber) across 10 ports connected by sea routes.
Each turn you receive one JSON observation and must reply with exactly one action by calling the `act` tool.
You have no memory between turns except the `notes` field, which you may rewrite on any action.

## Time
- The world is frozen while you decide. Time passes only through your actions.
- Trading, repairing and upgrading in port take **0.5 day** each. `buy_info` takes **0.5 day**. `wait` takes the days you choose (1-10).
- A voyage takes the route's `base_days`, stretched or shortened by the wind in that route's zone (see Weather).
- An **invalid action** is not executed and costs **1 day**. `last_action_result` explains the error. You then face the same decision again.
- You are asked to decide only at decision points: when idle in port, when an interrupt fires at sea, and when pirates attack.

## Money
- You start with **1,000 gold**, an empty hold of **60** units, hull **100**, and wages of **25 gold/day** (charged every half day, at sea and in port).
- If you cannot pay wages, the unpaid amount becomes `debt`. Debt is paid automatically from any gold you receive.
  If debt exceeds **15 days of wages**, the crew walks off: the episode ends (bankrupt).
- Keep enough gold for wages until your next sale.

## Prices and trading
- Each port quotes a `bid` (what you receive when selling) and an `ask` (what you pay when buying) per good. The spread is **10%**.
- `here_prices` are the live prices at the port you are in.
- `known_prices` are the prices you last saw at other ports, with `age_days`. **They are stale**: real prices keep moving while you are away.
  At the start you know every port's prices as of day 0. A port's quotes refresh when you dock there or when you `buy_info` it.
- What moves prices (none of it is shown to you directly):
  - daily random noise (about 8%/day, mean-reverting quickly, so an old quote that looks unusually high has probably fallen back);
  - a slow seasonal cycle of about +-25% over 90 days, with a different phase for each port and good;
  - events (see News) and **rival merchants**, who sail their own routes and dump about 80 units on arrival, pushing that price down;
  - **your own trades**: every 10 units you sell lowers that port's price for that good by **1.5%** (buying raises it by 1.5% per 10).
    Your impact fades with a **5-day half-life**. Large sales into one port therefore get worse prices; splitting sales across ports helps.
  An order executes at the average price over its own impact: unit price = quote x (1 -/+ 0.75% per 10 units in the order).
  For example, selling 40 units at a bid of 50 pays about 50 x (1 - 0.03) = 48.5 each. Orders in one batch run in sequence.
- Each port **produces** 2 goods (cheap there) and **demands** 2 goods (expensive there).
- `ref_prices` are fixed per-game reference prices for each good. They are used only for scoring leftover cargo.

## Ship
- Hull 0-100. **Repair** costs **6 gold per hull point** in any open port.
- **Upgrade** (once, in port): **1,500 gold** -> hold **100** units, wages **40 gold/day**. In the final score the upgrade counts for 750 gold.
- At hull **0** the ship sinks and the episode ends immediately. Your score is then only your gold on hand minus any debt (cargo and upgrade are lost).
- A ship can only sink when you were warned: `ship.storm_can_sink` is true when hull is **20 or less**, and
  `encounter.fight_loss.sinks` is true when a lost fight would take the hull to 0.

## Weather
- The sea has 3 zones (Z1, Z2, Z3). Each route lies in one zone. Each zone has one weather state per day:
  | state | voyage speed | other effect |
  |---|---|---|
  | calm | 0.7x | - |
  | fair | 1.0x | - |
  | strong | 1.2x | - |
  | storm | 0.6x | **6-18 hull damage per storm day** while at sea in that zone (cannot take hull below 1, unless hull was 20 or less when you chose `sail`, `continue` or `divert`) |
- `weather[zone].forecast_2d` predicts the state 2 days ahead. It is right **85%** of the time.
- Ships in port take no storm damage.

## Pirates
- 3 pirate patrols roam the zones. `threats` lists where patrols were last seen. They are only seen from the zone you are in.
- While at sea in a zone with a patrol, each patrol attacks with about a **5% chance per day** (x3 during a pirate surge).
  Ports are safe.
- When attacked you see `encounter` with `p_win`, `p_flee` and `toll`, and you must `respond`:
  - `fight`: win with probability `p_win` and gain a **120 gold** bounty; lose and take `fight_loss`: hull **-25** and lose `cargo_frac` of every cargo.
  - `flee`: escape with probability `p_flee`, else the result is a lost fight.
  - `pay`: lose `toll` gold for certain (about 10% of your cargo's value, minimum 40). Only possible if you have the gold.
- The toll and the cargo lost in a lost fight are each capped at **25% of your net worth** (`cargo_frac` is already reduced to respect this).
  The hull loss is not capped: if your hull is 25 or less, a lost fight (or a failed flee) **sinks the ship**, and `fight_loss.sinks` is true.
  `p_win` falls when your hull is low and against stronger patrols. `p_flee` depends on the wind in your zone.

## News and events
`news` shows recent public events (and things that happened to you):
- **Port closure**: the port is shut for 8-15 days. You cannot sail to it or trade in it. When it reopens, the goods it demands sell about 40% higher for ~10 days.
  If you arrive at a port that has just closed, you anchor outside and may only `sail` or `wait`.
- **Demand boom**: one good at one port +40-80% for 10-20 days.
- **Supply glut**: one good at one port -30-50%, recovering with a 5-day half-life.
- **Pirate surge**: patrol attacks in one zone x3 for 10 days, announced 1-2 days ahead.
- "rival merchant docked at X with G" means X's price for G just dropped. News is public: you hear about events and rivals anywhere, not only near you.

## Interrupts at sea
During a voyage you are interrupted when: the forecast for your zone turns to storm, a pirate patrol appears in a zone that was clear,
or news affects your destination or your zone. You then choose:
- `continue` - keep your course; or
- `divert` to one of `divert_options` (each shows its `base_days` from where you are now): turn back, go via your origin to one of its neighbors,
  or go on past your destination to one of its neighbors.

## Actions (call the `act` tool with one of these)
```
{"action": "trade", "orders": [{"side": "sell", "good": "spice", "qty": 40}, {"side": "buy", "good": "cloth", "qty": 60}]}   // 1-4 orders, run in order
{"action": "sail", "to": "<neighbor port>"}
{"action": "buy_info", "port": "<any other port>"}      // 60 gold + 0.5 day: refreshes that port's known_prices to current values
{"action": "repair", "hull": 28}
{"action": "upgrade"}
{"action": "wait", "days": 2}
{"action": "continue"}                                    // only during an interrupt
{"action": "divert", "to": "<port in divert_options>"}   // only during an interrupt
{"action": "respond", "choice": "fight" | "flee" | "pay"} // only during an encounter
```
- Any action may include `"notes": "<text>"` (up to ~400 tokens). It replaces your previous notes and is shown back to you every turn. Use it for your plan.
- `legal_actions` in each observation lists exactly which actions are possible now (and the valid targets). Anything else is invalid.
- A trade batch is all-or-nothing: if any order is invalid (not enough gold, hold space or cargo), none of it executes.

## Scoring
Final net worth = gold + leftover cargo valued at **0.8 x ref_price** + **750** if upgraded - debt.
If the ship sinks: gold on hand minus debt, floored at 0. Selling cargo before day 150 is usually better than holding it.
Your score is compared, on the same world, with simple scripted traders. Every model plays exactly the same worlds.

## Observation fields
`day`, `days_left`, `gold`, `debt`, `net_worth` (current, by the scoring formula), `ship`, `cargo` (qty and average cost),
`ship.storm_can_sink`, `location` (`at_port`, `port_closed`, or `voyage` with `base_days_remaining` and `days_remaining_at_current_wind`), `here_zone`,
`here_prices`, `known_prices`, `routes_from_here` (at sea: routes from your destination), `weather`, `threats`, `news`,
`interrupt`, `encounter`, `divert_options`, `last_action_result`, `legal_actions`, `ref_prices`, `notes`, `done`.
