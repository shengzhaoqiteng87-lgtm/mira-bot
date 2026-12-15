import os, json, base64, requests
import streamlit as st
import plotly.graph_objects as go
from mira_bot import fetch_candles_and_ticker, calc_ema, calc_rsi, calc_atr, calc_bb_lower

st.set_page_config(page_title="MIRA QUANT TERMINAL", page_icon="♡", layout="centered")

# ダークパープル＆ネオンピンクのカスタムUIデザイン
st.markdown("""
<style>
.stApp { background-color: #13091f; color: #ffffff !important; }
header[data-testid="stHeader"] { background-color: #13091f !important; }
[data-testid="stMetricLabel"] p { color: #e0aaff !important; font-weight: bold; }
[data-testid="stMetricValue"] div { color: #ffffff !important; }
.stButton > button {
    background-color: #ff4d94 !important; color: #ffffff !important;
    border: none !important; font-weight: bold !important; border-radius: 12px !important;
}
.mira-card {
    background: linear-gradient(135deg, #24123b 0%, #1a0b2e 100%);
    border: 2px solid #ff4d94; border-radius: 16px;
    padding: 16px; margin-bottom: 16px; color: #ffffff !important;
    box-shadow: 0 4px 15px rgba(255, 77, 148, 0.25);
}
.pos-card {
    background-color: #1f1035; border: 1px solid #00f5d4;
    border-radius: 12px; padding: 12px; margin-bottom: 16px; color: #ffffff !important;
}
</style>
""", unsafe_allow_html=True)

def load_github_state():
    token = st.secrets.get("GITHUB_TOKEN", "")
    repo = "shengzhaoqiteng87-lgtm/mira-bot"
    host = base64.b64decode("YXBpLmdpdGh1Yi5jb20=").decode("utf-8")
    url = f"https://{host}/repos/{repo}/contents/mira_state.json"
    headers = {"Accept": "application/vnd.github.v3.raw"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        r = requests.get(url, headers=headers, timeout=6)
        if r.status_code == 200:
            return r.json()
    except Exception:
        pass
    return {"has_pos": False, "pos_type": "", "ep": 0.0, "tp_p": 0.0, "sl_p": 0.0, "cur_size": 0.01, "pnl": 0.0, "win": 0, "loss": 0}

st.markdown("<h2 style='color:#ff4d94; text-align:center; margin-bottom:4px;'>♥ MIRA QUANT TERMINAL ♥</h2>", unsafe_allow_html=True)

if st.button("↻ 最新データに更新", use_container_width=True):
    st.rerun()

state = load_github_state()
ohlc, ltp, bid, ask = fetch_candles_and_ticker()
closes = [x[3] for x in ohlc]
e200 = calc_ema(closes, 200)
rsi = calc_rsi(closes, 14)
atr = calc_atr(ohlc, 14)

# 状況に応じたミラのセリフ＆状態判定
if state.get("has_pos"):
    unrealized = (bid - state["ep"]) * state["cur_size"]
    mood = "喜び♡" if unrealized >= 0 else "ドキドキ…"
    serif = f"「24時間ボットが {state['ep']:,.0f}円 でエントリー中だよっ！現在の含み損益は {unrealized:+,.0f}円 だよ♪」"
elif ltp < e200:
    mood = "待機中"
    serif = "「今は200EMAより下だから我慢の時間だよっ！焦らずチャンスを待とうね♪」"
else:
    mood = "監視中♡"
    serif = "「上昇トレンド継続中！押し目か36時間高値ブレイクを狙うよ♡」"

# ミラの画像があれば表示（chara_normal.png等をGitHubに置くと自動表示）
col_img, col_msg = st.columns([1, 3])

with col_img:
    if os.path.exists("IMG_0048.jpeg"):
        st.image("IMG_0048.jpeg", use_container_width=True)
    else:
        st.markdown("<div style='font-size:48px; text-align:center;'>🔮</div>", unsafe_allow_html=True)


        st.markdown("<div style='font-size:48px; text-align:center;'>🔮</div>", unsafe_allow_html=True)
with col_msg:
    st.markdown(f"<div class='mira-card'><b>MIRA [{mood}]</b><br>{serif}</div>", unsafe_allow_html=True)

# ボット戦績＆保有ポジション表示
total_trades = state.get("win", 0) + state.get("loss", 0)
win_rate = (state.get("win", 0) / total_trades * 100) if total_trades > 0 else 0.0
st.markdown(
    f"<div class='pos-card'>"
    f"<b>🤖 24時間ボット戦績:</b> 累計 <b>{state.get('pnl', 0):+,.0f}円</b> "
    f"({state.get('win', 0)}勝 {state.get('loss', 0)}敗 / 勝率 {win_rate:.1f}%)"
    f"</div>", unsafe_allow_html=True
)

# 主要指標メトリクス
c1, c2, c3 = st.columns(3)
c1.metric("現在価格 (BTC/JPY)", f"¥{ltp:,.0f}")
c2.metric("200EMA", f"¥{e200:,.0f}", delta=f"{ltp - e200:,.0f}")
c3.metric("RSI (14)", f"{rsi:.1f}")

# ローソク足＋200EMA＋ポジションラインチャート
ema_line = [calc_ema(closes[:i+1], 200) for i in range(len(closes))]
fig = go.Figure(data=[
    go.Candlestick(
        x=list(range(len(ohlc))),
        open=[x[0] for x in ohlc], high=[x[1] for x in ohlc],
        low=[x[2] for x in ohlc], close=[x[3] for x in ohlc],
        increasing_line_color='#00f5d4', decreasing_line_color='#ff4d94', name='BTC/JPY'
    ),
    go.Scatter(x=list(range(len(ohlc))), y=ema_line, line=dict(color='#c77dff', width=2), name='200EMA')
])

# ボットがポジション保有中ならエントリー・損切り・利確ラインをチャートに描画
if state.get("has_pos"):
    fig.add_hline(y=state["ep"], line_dash="solid", line_color="#00f5d4", annotation_text="ENTRY")
    if state.get("sl_p", 0) > 0:
        fig.add_hline(y=state["sl_p"], line_dash="dash", line_color="#ff4d94", annotation_text="SL(逆指値)")
    if state.get("tp_p", 0) > 0:
        fig.add_hline(y=state["tp_p"], line_dash="dash", line_color="#ffd166", annotation_text="TP(利確)")

fig.update_layout(
    paper_bgcolor='#13091f', plot_bgcolor='#1b0d2e', font_color='white',
    xaxis_rangeslider_visible=False, height=380, margin=dict(l=10, r=10, t=20, b=10),
    showlegend=False
)
st.plotly_chart(fig, use_container_width=True)
