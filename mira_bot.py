import os, json, time, base64, requests
from collections import deque

STATE_FILE = "mira_state.json"
WEBHOOK_URL = os.environ.get("DISCORD_WEBHOOK_URL", "")
RISK_PCT = 2.0  # 許容リスク(%)
MAX_SP = 4000   # 最大許容スプレッド(円)

def load_state():
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {
        "has_pos": False, "pos_type": "", "ep": 0.0,
        "tp_p": 0.0, "sl_p": 0.0, "highest_p": 0.0,
        "cur_size": 0.01, "pnl": 0.0, "win": 0, "loss": 0
    }

def save_state(state):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)

def send_discord(msg):
    print(msg)
    if WEBHOOK_URL:
        try:
            requests.post(WEBHOOK_URL, json={"content": msg}, timeout=10)
        except Exception as e:
            print("Discord送信エラー:", e)

def calc_ema(prices, period):
    if len(prices) < period:
        return sum(prices) / len(prices) if prices else 0.0
    k = 2.0 / (period + 1)
    ema = sum(prices[:period]) / period
    for p in prices[period:]:
        ema = p * k + ema * (1 - k)
    return ema

def calc_rsi(prices, period=14):
    if len(prices) < period + 1:
        return 50.0
    gains, losses = [], []
    for i in range(-period, 0):
        diff = prices[i] - prices[i - 1]
        gains.append(max(diff, 0.0))
        losses.append(max(-diff, 0.0))
    avg_g = sum(gains) / period
    avg_l = sum(losses) / period
    if avg_l == 0:
        return 100.0
    rs = avg_g / avg_l
    return 100.0 - (100.0 / (1.0 + rs))

def calc_atr(ohlc, period=14):
    if len(ohlc) < period + 1:
        return 0.0
    trs = []
    for i in range(-period, 0):
        h, l, prev_c = ohlc[i][1], ohlc[i][2], ohlc[i - 1][3]
        trs.append(max(h - l, abs(h - prev_c), abs(l - prev_c)))
    return sum(trs) / period

def calc_bb_lower(prices, period=20, mult=2.0):
    if len(prices) < period:
        return 0.0
    sub = prices[-period:]
    sma = sum(sub) / period
    var = sum((x - sma) ** 2 for x in sub) / period
    return sma - mult * (var ** 0.5)

def fetch_candles_and_ticker():
    host = base64.b64decode("cHVibGljLmJpdGJhbmsuY2M=").decode("utf-8")
    headers = {"User-Agent": "Mozilla/5.0"}

    # 過去1時間足を取得（今日と昨日の日別データから直近230本を結合）
    ohlc = []
    now_ts = int(time.time())
    for day_offset in range(12, -1, -1):
        day_str = time.strftime("%Y%m%d", time.gmtime(now_ts - day_offset * 86400))
        url = f"https://{host}/btc_jpy/candlestick/1hour/{day_str}"
        try:
            r = requests.get(url, headers=headers, timeout=8)
            if r.status_code == 200:
                candles = r.json().get("data", {}).get("candlestick", [])
                if candles:
                    for c in candles[0].get("ohlcv", []):
                        ohlc.append([float(c[0]), float(c[1]), float(c[2]), float(c[3])])
        except Exception:
            pass

    # 最新ティッカー取得
    r = requests.get(f"https://{host}/btc_jpy/ticker", headers=headers, timeout=8)
    r.raise_for_status()
    d = r.json().get("data", {})
    ltp = float(d["last"])
    bid = float(d["buy"])
    ask = float(d["sell"])
    return ohlc[-240:], ltp, bid, ask

def judge_and_trade():
    state = load_state()
    ohlc, ltp, bid, ask = fetch_candles_and_ticker()
    sp = ask - bid

    if len(ohlc) < 200:
        print(f"データ不足 ({len(ohlc)}本)")
        return

    closes = [x[3] for x in ohlc]
    e200 = calc_ema(closes, 200)
    rsi = calc_rsi(closes, 14)
    atr = calc_atr(ohlc, 14)
    bb_low = calc_bb_lower(closes, 20, 2.0)
    h36 = max(x[1] for x in ohlc[-37:-1]) if len(ohlc) >= 37 else max(x[1] for x in ohlc[:-1])

    last_bar = ohlc[-1]
    bar_high, bar_low = last_bar[1], last_bar[2]

    # 1. ポジション保有中の決済・トレーリング判定
    if state["has_pos"]:
        ep = state["ep"]
        tp_p = state["tp_p"]
        sl_p = state["sl_p"]
        highest_p = max(state["highest_p"], bar_high, bid)
        pt = state["pos_type"]
        sz = state["cur_size"]

        # 損切り判定
        if bid <= sl_p or bar_low <= sl_p:
            exit_p = min(bid, sl_p)
            profit = (exit_p - ep) * sz
            state["pnl"] += profit
            if profit >= 0: state["win"] += 1
            else: state["loss"] += 1
            state["has_pos"] = False
            save_state(state)
            send_discord(f"▼ **【決済(SL/逆指値)】** {exit_p:,.0f}円\n損益: **{profit:+,.0f}円** (累計: {state['pnl']:+,.0f}円 / {state['win']}勝{state['loss']}敗)")
            return

        # 押し目(DIP)の利確判定
        if pt == "DIP" and (bid >= tp_p or bar_high >= tp_p):
            exit_p = max(bid, tp_p)
            profit = (exit_p - ep) * sz
            state["pnl"] += profit
            state["win"] += 1
            state["has_pos"] = False
            save_state(state)
            send_discord(f"✨ **【利確成功(TP)】** {exit_p:,.0f}円\n損益: **{profit:+,.0f}円** (累計: {state['pnl']:+,.0f}円 / {state['win']}勝{state['loss']}敗)")
            return

        # ブレイク(BREAK)のトレーリングストップ更新
        if pt == "BREAK" and highest_p > state["highest_p"]:
            new_sl = max(sl_p, highest_p - atr * 2.0)
            state["highest_p"] = highest_p
            if new_sl > sl_p:
                state["sl_p"] = new_sl
                save_state(state)
                send_discord(f"↑ **【高値更新・逆指値引き上げ】**\n現在値: {bid:,.0f}円 / 新逆指値: {new_sl:,.0f}円")
                return

        save_state(state)
        print(f"保有継続中({pt}): 現在 {bid:,.0f}円 / 含み損益 {(bid - ep)*sz:+,.0f}円")
        return

    # 2. ノーポジション時の新規エントリー判定
    if sp > MAX_SP:
        print(f"スプレッド拡大のため見送り (SP:{sp:,.0f}円)")
        return

    if ltp < e200:
                send_discord(f"♡ミラ監視テスト中だよっ！200EMA下で待機中！(現在:{ltp:,.0f} / 200EMA:{e200:,.0f} / RSI:{rsi:.1f})")

        return

    # ロット計算（資金100万円想定・リスク%基準の簡易計算）
    sl_dist = max(atr * 1.5, 10000.0)
    opt_size = round(max(0.01, (1000000 * (RISK_PCT / 100.0)) / sl_dist), 3)

    # パターンA: 上昇トレンド中の押し目買い (DIP)
    if ltp <= bb_low and rsi <= 35.0:
        sl_p = ask - atr * 1.5
        tp_p = ask + atr * 2.5
        state.update({
            "has_pos": True, "pos_type": "DIP", "ep": ask,
            "tp_p": tp_p, "sl_p": sl_p, "highest_p": ask, "cur_size": opt_size
        })
        save_state(state)
        send_discord(
            f"♡ **ミラの買いサイン【押し目買い】** ♡\n"
            f"エントリー: **{ask:,.0f}円** ({opt_size}BTC)\n"
            f"利確目標: {tp_p:,.0f}円 / 損切ライン: {sl_p:,.0f}円\n"
            f"(200EMA:{e200:,.0f} / RSI:{rsi:.1f} / BB下限:{bb_low:,.0f})"
        )
        return

    # パターンB: 36時間高値ブレイク追尾 (BREAK)
    if ltp > h36 and rsi < 75.0:
        sl_p = ask - atr * 2.0
        state.update({
            "has_pos": True, "pos_type": "BREAK", "ep": ask,
            "tp_p": 0.0, "sl_p": sl_p, "highest_p": ask, "cur_size": opt_size
        })
        save_state(state)
        send_discord(
            f"♡ **ミラの買いサイン【36h高値ブレイク】** ♡\n"
            f"エントリー: **{ask:,.0f}円** ({opt_size}BTC)\n"
            f"利確: 上限なし(追尾) / 逆指値: {sl_p:,.0f}円\n"
            f"(36h高値:{h36:,.0f} / RSI:{rsi:.1f})"
        )
        return

        send_discord(f"♡ミラ監視テスト中だよっ！\n現在価格: **{ltp:,.0f}円** (200EMA:{e200:,.0f} / RSI:{rsi:.1f})")


if __name__ == "__main__":
    judge_and_trade()
