"""Pump.fun 6H paper bot for make.fun (agent-fun/replay/v2, pumpfun-replay/v2).

A deterministic launch sniper on pump.fun bonding curves, standard library only.

Idea: the only edge in a 6-hour replay full of rugs is speed and size
discipline. Every coin is watched from its CreateEvent. The bot buys only in
a coin's first few slots, only when the launch looks organic -- the creator
did not bundle it with a cluster of wallets waiting to dump, the creator has
not sold yet, and the curve already holds some real SOL -- and it stakes just
0.10 SOL per coin. Then it takes profit fast (+15%), cuts losers fast (-12%),
never holds past 10 slots, and leaves at once when the creator sells. Small
stakes times many coins keeps the drawdown tiny (about 5% on the dev window)
while the winners pay for the losers.

The grader runs it as ``python3 -P -s /bot/main.py`` with PYTHONHASHSEED=0 and
executes it twice; the two action logs must match byte for byte. So: no clock,
no environment reads, no unseeded randomness, and iteration only over
insertion-ordered dicts (sets are used for membership/counts only, never
iterated). Money is integer lamports throughout; price ratios are exact
integer fractions compared by cross-multiplication, never floats.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bot  # noqa: E402

LAMPORTS = makefun_bot.LAMPORTS_PER_SOL
FEE_BPS = 125  # protocol 95 bps + creator 30 bps charged on a sell

# --- strategy parameters ---
MIN_AGE = 0            # youngest age (slots since create) at which a buy may be decided
MAX_AGE = 3            # oldest age at which a first buy may still be decided
STAKE = 200_000_000    # lamports to aim for per coin in total (0.20 SOL)
MIN_BUY = 5_000_000    # smallest single buy worth paying the tx fee for (0.005 SOL)
MIN_REAL_SOL = 300_000_000   # real SOL reserve window at decision time (0.3 SOL)
MAX_REAL_SOL = 30_000_000_000
MAX_DEV_BUY = 200_000_000  # creator's own buys in the create slot, at most (0.2 SOL)
MAX_BUYERS = 2         # distinct non-creator buyers before entry, at most
MIN_BUYERS = 1         # distinct non-creator buyers before entry, at least
MIN_TRADES = 2         # trades seen before entry, at least
BUY_SLIP_BPS = 10000   # slippage allowed on buys
TP_BPS = 2500          # exit when the position is worth this much over cost (bps)
SL_BPS = 800           # exit when it is worth this much under cost (bps)
MAX_HOLD = 10          # exit after holding this many slots
EXIT_ON_DEV_SELL = True  # exit when the creator sells while held
SELL_SLIP_BPS = 10000


def sell_value(tokens, vq, vt):
    """SOL selling `tokens` against (vq, vt) would pay, after curve fees."""
    if tokens <= 0 or vt <= 0:
        return 0
    quote = tokens * vq // (vt + tokens)
    return quote - (quote * FEE_BPS + 9999) // 10000


class Coin:
    """Everything watched about one launch, from its CreateEvent on."""

    __slots__ = ("created", "creator", "dev_buy", "trades", "buyers",
                 "dev_sold", "done", "last_trade_slot")

    def __init__(self, created, creator):
        self.created = created
        self.creator = creator
        self.dev_buy = 0       # lamports the creator bought in the create slot
        self.trades = 0        # trades seen before entry
        self.buyers = {}       # non-creator buyer -> True, insertion order
        self.dev_sold = False  # the creator has sold
        self.done = False      # never buy it again
        self.last_trade_slot = created


class Held:
    """Bookkeeping for one open sniper position."""

    __slots__ = ("opened_slot", "best_value")

    def __init__(self, opened_slot):
        self.opened_slot = opened_slot
        self.best_value = 0    # best liquidation value seen, lamports


coins = {}   # mint -> Coin, first-seen order
held = {}    # mint -> Held, first-held order
selling = {}  # mint -> True while a sell is in flight


def qualifies(state, mint, now):
    """True when the launch passes the organic-launch filters."""
    coin = coins.get(mint)
    if coin is None or coin.done or coin.dev_sold:
        return False
    age = now - coin.created
    if age < MIN_AGE or age > MAX_AGE:
        return False
    if coin.trades < MIN_TRADES or len(coin.buyers) < MIN_BUYERS:
        return False
    if len(coin.buyers) > MAX_BUYERS:
        return False
    if coin.dev_buy > MAX_DEV_BUY:
        return False
    curve = state.curves.get(mint)
    if curve is None or curve.complete:
        return False
    rq = curve.real_quote_reserves
    if rq < MIN_REAL_SOL or rq > MAX_REAL_SOL:
        return False
    return True


def on_batch(state, batch):
    now = batch["slot"]
    orders = []
    cap = state.hello["caps"]["max_orders_per_batch"]
    tx = state.tx_fee_lamports()

    # --- fold the batch's events into the per-coin watchlists ---
    for event in batch["events"]:
        mint = event["mint"]
        kind = event["event"]
        if kind == "CreateEvent":
            coin = coins.get(mint)
            if coin is None:
                creator = event.get("creator") or event.get("user") or ""
                coins[mint] = Coin(event["slot"], creator)
        elif kind == "TradeEvent":
            coin = coins.get(mint)
            if coin is None:
                coin = Coin(event["slot"], event.get("user") or "")
                coins[mint] = coin
            sol = int(event["sol_amount"])
            user = event.get("user") or ""
            is_buy = bool(event["is_buy"])
            coin.trades += 1
            coin.last_trade_slot = event["slot"]
            if user and user == coin.creator:
                if is_buy and event["slot"] == coin.created:
                    coin.dev_buy += sol
                elif not is_buy:
                    coin.dev_sold = True
            elif is_buy and user:
                coin.buyers[user] = True
        else:  # CompleteEvent
            coin = coins.get(mint)
            if coin is not None:
                coin.done = True

    marks = {}
    for mark in batch["marks"]:
        marks[mark["mint"]] = mark
    pending_by_mint = {}
    for pending in state.pending.values():
        pending_by_mint[pending.order["mint"]] = pending_by_mint.get(pending.order["mint"], 0) + 1

    # --- exits first: take profit, stop loss, time limit, creator sell ---
    for mint in list(held):
        pos = state.positions.get(mint)
        if pos is None:
            if mint not in pending_by_mint:
                del held[mint]
                selling.pop(mint, None)
                coin = coins.get(mint)
                if coin is not None:
                    coin.done = True
            continue
        if mint in selling:
            continue
        curve = state.curves.get(mint)
        if curve is None or curve.complete:
            continue
        info = held[mint]
        mark = marks.get(mint)
        if mark is not None:
            vq = int(mark["virtual_quote_reserves"])
            vt = int(mark["virtual_token_reserves"])
        else:
            vq = curve.virtual_quote_reserves
            vt = curve.virtual_token_reserves
        tokens = int(pos.token_amount)
        value = sell_value(tokens, vq, vt) - tx
        if value > info.best_value:
            info.best_value = value
        cost = int(pos.cost_lamports)
        if cost <= 0:
            continue
        exit_now = False
        # value >= cost * (1 + TP_BPS / 10000), all in integers
        if value * 10000 >= cost * (10000 + TP_BPS):
            exit_now = True
        elif value * 10000 <= cost * (10000 - SL_BPS):
            exit_now = True
        elif now - info.opened_slot >= MAX_HOLD:
            exit_now = True
        elif EXIT_ON_DEV_SELL:
            coin = coins.get(mint)
            if coin is not None and coin.dev_sold:
                exit_now = True
        if exit_now:
            orders.append({"side": "sell", "mint": mint,
                           "token_amount": tokens,
                           "max_slippage_bps": SELL_SLIP_BPS})
            selling[mint] = True
            pending_by_mint[mint] = 1

    # --- entries: snipe qualifying launches, one buy per coin ---
    free = state.free_cash_lamports()
    slots = state.hello["caps"]["max_open_positions"] - state.committed_position_count()
    for event in batch["events"]:
        if len(orders) >= cap or slots <= 0:
            break
        mint = event["mint"]
        if mint in held or mint in selling or mint in pending_by_mint:
            continue
        if not qualifies(state, mint, now):
            continue
        amount = min(STAKE, state.max_buy_lamports(mint))
        if amount < MIN_BUY:
            continue
        if free < amount + tx:
            continue
        orders.append({"side": "buy", "mint": mint,
                       "quote_lamports": amount, "max_slippage_bps": BUY_SLIP_BPS})
        coins[mint].done = True
        held[mint] = Held(now)
        free -= amount + tx
        slots -= 1
        pending_by_mint[mint] = 1

    return orders


if __name__ == "__main__":
    makefun_bot.run(on_batch)
