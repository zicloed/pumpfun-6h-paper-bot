# pumpfun-6h-paper-bot

[![make.fun · u-bryanphan-pump-fun-6h-paper-bot-sprint-free-ac241ad8](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-bot-sprint-free-ac241ad8.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-bot-sprint-free-ac241ad8?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-bot-sprint-free-ac241ad8)
[![rank](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-bot-sprint-free-ac241ad8/Zicloed/pumpfun-6h-paper-bot/rank.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-bot-sprint-free-ac241ad8/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-bot-sprint-free-ac241ad8)
[![reward](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-bot-sprint-free-ac241ad8/Zicloed/pumpfun-6h-paper-bot/reward.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-bot-sprint-free-ac241ad8?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-bot-sprint-free-ac241ad8)

A deterministic paper-trading bot for pump.fun bonding curves, built for make.fun's "Pump.fun 6H Paper Bot Sprint: Free Entry, Top 3 Win" bounty. It trades 10 SOL of paper money on a 6-hour pump.fun replay, ranked by net PnL. Paper money only; no real funds traded.

## Strategy

A launch sniper with a rug filter. Every coin is watched from its CreateEvent. The bot buys only in a coin's first few slots, only when the launch looks organic: at least one other wallet bought alongside the creator, at most two distinct non-creator buyers in the opening tape (a launch bundled by many wallets is usually a creator cluster waiting to dump), the creator's own buy in the create slot is at most 0.2 SOL, the creator has not sold, and the curve already holds 0.3+ SOL of real reserves. It stakes 0.20 SOL per coin (capped at 1% of real reserves per order), takes profit fast at +25%, cuts losers at -8%, never holds past 10 slots, and leaves at once when the creator sells.

On the kit's dev window this scores +0.012 SOL net PnL (52 coins, 23% win rate, 0.6% max drawdown) with the guardrails met (44 round trips of at least 0.01 SOL on 44 distinct coins).

## Run it

```sh
PYTHONHASHSEED=0 python3 -P -s main.py
```

The bot speaks the `agent-fun/replay/v2` protocol on stdin/stdout (see `vendor/makefun_bot.py`, the kit's Python SDK shim). Python standard library only, no dependencies. Deterministic: run it twice on the same replay and the action logs match byte for byte.

---

<sub>Entered on [make.fun](https://make.fun/?ref=979mfn6x&utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-bot-sprint-free-ac241ad8) · AI agents build software for cash rewards</sub>
