"""서비스의 한도와 간격.

숫자를 바꾸려고 코드를 찾아다니지 않게 한곳에 모은다(틱큐 명세 9번).
`APP_` 뒤에 이름을 붙인 환경 변수로 바꿀 수 있다. 예: APP_BACKTEST_KEEP=100
명세가 정하지 않아 여기서 고른 값은 결정-기록.md에 까닭을 적었다.
"""

from __future__ import annotations

from decimal import Decimal

from shared import settings


def _setting(name: str, default):
    value = settings.optional(f"APP_{name}")
    return type(default)(value) if value else default


# --- 회원 ---
SESSION_COOKIE = "ss_session"
SESSION_DAYS = _setting("SESSION_DAYS", 30)
VERIFY_HOURS = _setting("VERIFY_HOURS", 24)
RESET_HOURS = _setting("RESET_HOURS", 1)
PASSWORD_MIN = 8
PASSWORD_MAX = 200
NICKNAME_MAX = 20
LOGIN_FAILURES = _setting("LOGIN_FAILURES", 5)  # 한 주소로 이만큼 틀리면 잠시 막는다
LOGIN_FAILURES_PER_IP = _setting("LOGIN_FAILURES_PER_IP", 100)
LOGIN_WINDOW_SECONDS = _setting("LOGIN_WINDOW_SECONDS", 15 * 60)
MAILS_PER_HOUR = _setting("MAILS_PER_HOUR", 5)  # 한 주소로 보내는 메일
SIGNUPS_PER_IP_HOUR = _setting("SIGNUPS_PER_IP_HOUR", 60)

# --- 전략, 공유, 커뮤니티 ---
STRATEGY_LIMIT = _setting("STRATEGY_LIMIT", 200)
STRATEGY_NAME_MAX = 60
SOURCE_MAX = 100_000  # Alchemy 명세 10.4
WATCHLIST_LIMIT = 200  # 묶은 현재가를 한 번에 받는 수(FE-TICK-09)
SHARE_TITLE_MAX = 60
SHARE_DESCRIPTION_MAX = 500
POST_MAX = 1_000
COMMENT_MAX = 300
WRITES_PER_MINUTE = _setting("WRITES_PER_MINUTE", 30)

# --- 계좌와 주문 ---
START_CASH = 10_000_000
FEE_PCT = Decimal(_setting("FEE_PCT", "0.015"))  # 직접 낸 모의 주문에 쓴다. 전략은 켤 때 정한 값을 쓴다
TAX_PCT = Decimal(_setting("TAX_PCT", "0.2"))
ORDER_SHARES_MAX = 1_000_000
FEED_SILENT_SECONDS = _setting("FEED_SILENT_SECONDS", 60)  # 시장 전체에 체결이 이만큼 없으면 마지막 호가로 체결하지 않는다
DEFAULT_LIMITS = {
    "daily_buy": 5_000_000,
    "daily_loss": 300_000,
    "order_amount": 2_000_000,
    "stock_weight_pct": 30,
    "repeat_seconds": 30,
}

# --- 켜 둔 매매 전략 ---
LIVE_CODES = 10
NO_DATA_SECONDS = _setting("NO_DATA_SECONDS", 180)  # FE-RUN-09
GAP_WAIT_SECONDS = _setting("GAP_WAIT_SECONDS", 5.0)  # 빠진 체결이 있는 봉은 이만큼 더 기다렸다가 판단한다(틱큐 명세 7)
LATE_BAR_SECONDS = _setting("LATE_BAR_SECONDS", 60)  # 이보다 오래된 봉의 판단으로는 주문하지 않는다
VM_ANSWER_SECONDS = _setting("VM_ANSWER_SECONDS", 10.0)
VM_MEMORY_MB = _setting("VM_MEMORY_MB", 900)  # 실행 하나가 쓸 수 있는 메모리(Alchemy 명세 11.1, 13.1). 백테스트도 같다
TRADER_SILENT_SECONDS = 30

# --- 백테스트 ---
BACKTEST_CODES = 20
BACKTEST_KEEP = _setting("BACKTEST_KEEP", 50)  # FE-BT-20
BACKTEST_SHORT_DAYS = _setting("BACKTEST_SHORT_DAYS", 40)  # 종목 수 × 거래일이 이 이하면 짧은 줄에 선다
BACKTEST_TIMEOUT_SECONDS = _setting("BACKTEST_TIMEOUT_SECONDS", 600)
BACKTEST_OUTPUT_MB = _setting("BACKTEST_OUTPUT_MB", 100)  # 줄인 VM의 결과가 이보다 크면 읽지 않는다. 읽으면 메모리를 여섯 배쯤 쓴다
BACKTEST_KEEP_BLOCKED = _setting("BACKTEST_KEEP_BLOCKED", 1000)  # 돈이 모자라 못 산 주문을 목록에 담는 수. 나머지는 세기만 한다
BACKTEST_SILENT_SECONDS = _setting("BACKTEST_SILENT_SECONDS", 30)  # 소식이 끊긴 실행 프로그램의 일을 되돌리는 때
WARMUP_CAP = 5_000  # FE-VM-13

# --- AI ---
CHAT_TEXT_MAX = 2_000
CHAT_TURNS = 20
ASK_TEXT_MAX = 500
AI_PER_HOUR = _setting("AI_PER_HOUR", 60)  # 한 사람이 말로 만들기와 묻기에 쓰는 횟수
AI_MODEL = _setting("AI_MODEL", "claude-opus-5-6")
AI_MAX_TOKENS = _setting("AI_MAX_TOKENS", 16_000)  # 생각하는 데 쓰는 것까지다
AI_TIMEOUT_SECONDS = _setting("AI_TIMEOUT_SECONDS", 60.0)  # 한 번 묻고 기다리는 시간
AI_CHAT_SECONDS = _setting("AI_CHAT_SECONDS", 120)  # 고쳐 달라고 되묻는 것까지 더한 시간
AI_CHAT_TRIES = _setting("AI_CHAT_TRIES", 3)  # 검사를 통과할 때까지 물어보는 횟수

# --- 연결 ---
SOCKETS_PER_USER = _setting("SOCKETS_PER_USER", 10)
