"""종목 마스터: 종목코드 → 이름, 시장, 시가총액, 기준가, 상장 주수.

ClickHouse 테이블에는 종목 이름표가 없다. 그래서 수집기와 같은 공개 종목 마스터(한국투자증권이 인증 없이 공개하는 파일)를 쓴다.
저장소에는 2026-12-23 자 파일에서 뽑은 universe.json 을 넣어 두었고, 수집 데이터를 볼 때는 시작할 때 그날 파일을 새로 받아 본다.
받지 못하면 넣어 둔 것을 쓴다. 넣어 둔 것에는 기준가가 없다. 실제 가격은 공개 저장소에 올리지 않기로 했고, 그날이 지나면 쓰지도 않는다.

다시 만들기: python -m app.market.universe <kospi_code.mst.zip 과 kosdaq_code.mst.zip 이 있는 폴더> <기준일>
"""
from __future__ import annotations

import io
import json
import sys
import zipfile
from dataclasses import dataclass
from datetime import date, datetime
from itertools import accumulate
from pathlib import Path

BUNDLED = Path(__file__).resolve().parents[2] / "data" / "universe.json"
BASE_URL = "https://new.real.download.dws.co.kr/common/master"

# 주식 시장 종목만: 주권, 외국주권, 예탁증서, 리츠, 인프라펀드, 투자회사 (ETF·ETN 제외). 수집기의 수집 대상과 같다.
STOCK_GROUPS = ("ST", "FS", "DR", "RT", "IF", "MF")

_KOSPI = [2, 1, 4, 4, 4] + [1] * 26 + [9, 5, 5, 1, 1, 1, 2, 1, 1, 1, 2, 2, 2, 3, 1, 3, 12, 12, 8, 15, 21, 2, 7,
          1, 1, 1, 1, 1, 9, 9, 9, 5, 9, 8, 9, 3, 1, 1, 1]
_KOSDAQ = [2, 1, 4, 4, 4] + [1] * 21 + [9, 5, 5, 1, 1, 1, 2, 1, 1, 1, 2, 2, 2, 3, 1, 3, 12, 12, 8, 15, 21, 2, 7,
           1, 1, 1, 1, 9, 9, 9, 5, 9, 8, 9, 3, 1, 1, 1]
# (시장, 파일, 필드 폭, 그룹, 스팩, 거래정지, 시가총액, 기준가, 상장 주수) - 숫자는 필드 번호. 상장일은 상장 주수 바로 앞에 있다
_LAYOUTS = (
    ("KOSPI", "kospi_code.mst", _KOSPI, 0, 19, 34, 65, 31, 50),
    ("KOSDAQ", "kosdaq_code.mst", _KOSDAQ, 0, 14, 29, 59, 26, 45),
)


@dataclass(frozen=True, slots=True)
class Stock:
    symbol: str
    name: str
    market: str  # KOSPI / KOSDAQ
    group: str
    market_cap: int  # 원
    base_price: int  # 마스터 기준일의 기준가(원). 넣어 둔 목록에는 없어서 0 이다
    shares: int  # 상장 주수
    halted: bool
    spac: bool
    listed: date | None = None  # 상장일. 다른 시장에서 옮겨 왔으면 옮겨 온 날이다

    @property
    def is_common(self) -> bool:
        """지수에 들어가는 보통주. 우선주는 종목코드 끝자리가 0 이 아니다."""
        return self.group == "ST" and self.symbol.endswith("0") and not self.spac


class Universe:
    def __init__(self, stocks: list[Stock], as_of: date):
        self.as_of = as_of
        self.by_symbol = {s.symbol: s for s in stocks}
        self.by_name = {s.name: s for s in stocks}

    def __contains__(self, symbol: str) -> bool:
        return symbol in self.by_symbol

    def get(self, symbol: str) -> Stock | None:
        return self.by_symbol.get(symbol)

    def name(self, symbol: str) -> str:
        s = self.by_symbol.get(symbol)
        return s.name if s else symbol

    def company(self, symbol: str) -> str:
        """이 회사의 공시와 기업 정보가 저장된 종목코드. 우선주면 보통주의 코드이고, 나머지는 자기 코드다."""
        common = symbol[:5] + "0"
        return common if self.by_symbol[symbol].group == "ST" and common in self.by_symbol else symbol

    def find(self, text: str) -> Stock | None:
        """종목코드나 정확한 종목명으로 찾는다. 별칭도 본다."""
        key = text.strip()
        return self.by_symbol.get(key) or self.by_name.get(key) or self.by_name.get(ALIASES.get(key.replace(" ", ""), ""))


# 사람들이 흔히 부르는 이름 → 마스터의 종목명
ALIASES = {
    "하이닉스": "SK하이닉스", "에스케이하이닉스": "SK하이닉스", "삼전": "삼성전자", "네이버": "NAVER", "현대자동차": "현대차",
    "엘지에너지솔루션": "LG에너지솔루션", "엔솔": "LG에너지솔루션", "포스코홀딩스": "POSCO홀딩스", "한미": "한미반도체",
    "케이비금융": "KB금융", "엘지전자": "LG전자", "엘지화학": "LG화학", "에스케이스퀘어": "SK스퀘어",
    "두산에너빌": "두산에너빌리티", "두에빌": "두산에너빌리티", "한화에어로": "한화에어로스페이스", "한에어": "한화에어로스페이스",
    "삼바": "삼성바이오로직스", "삼성바이오": "삼성바이오로직스", "아이에스시": "ISC", "카뱅": "카카오뱅크", "카페이": "카카오페이",
    "현차": "현대차", "기아차": "기아", "엘전": "LG전자", "엘화": "LG화학", "엘엔솔": "LG에너지솔루션", "셀트": "셀트리온",
    "포홀": "POSCO홀딩스", "이수페타": "이수페타시스", "에코비엠": "에코프로비엠", "하닉": "SK하이닉스",
    "LG엔솔": "LG에너지솔루션", "엘지엔솔": "LG에너지솔루션", "두산에너": "두산에너빌리티", "포스코퓨처": "포스코퓨처엠",
    "모비스": "현대모비스", "삼전우": "삼성전자우", "삼성에스디아이": "삼성SDI", "엔씨소프트": "NC", "하이브이": "하이브",
    "SKT": "SK텔레콤", "한전": "한국전력", "기아자동차": "기아", "케이티앤지": "KT&G",
}


def parse_master(data: bytes, layout) -> list[Stock]:
    market, _, widths, group, spac, halted, cap, base, shares = layout
    tail_len = sum(widths)
    offsets = [0, *accumulate(widths)]
    out: list[Stock] = []
    for line in data.splitlines():
        if len(line) <= tail_len + 21:
            continue
        head, tail = line[:-tail_len], line[-tail_len:]

        def field(i: int) -> str:
            return tail[offsets[i] : offsets[i + 1]].decode("ascii", "replace").strip()

        def number(i: int) -> int:
            v = field(i)
            return int(v) if v.isdigit() else 0

        if field(group) not in STOCK_GROUPS:
            continue
        base_price, thousand_shares, cap_uk = number(base), number(shares), number(cap)
        if cap_uk == 0:  # 상장 첫날에는 시가총액이 비어 있다
            cap_uk = base_price * thousand_shares // 100_000
        out.append(Stock(
            symbol=head[0:9].decode("ascii", "replace").strip(),
            name=head[21:].decode("cp949", "replace").strip(),
            market=market, group=field(group), market_cap=cap_uk * 100_000_000, base_price=base_price,
            shares=thousand_shares * 1_000, halted=field(halted) == "Y", spac=field(spac) == "Y",
            listed=_date(field(shares - 1)),
        ))
    return out


def _date(text: str) -> date | None:
    try:
        return datetime.strptime(text, "%Y%m%d").date()
    except ValueError:
        return None


def _read_zip(blob: bytes, filename: str) -> bytes:
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        return z.read(filename)


def load_bundled() -> Universe:
    raw = json.loads(BUNDLED.read_text(encoding="utf-8"))
    stocks = [Stock(s, n, m, g, cap * 100_000_000, 0, sh * 1_000, bool(h), bool(sp), _date(listed))
              for s, n, m, g, cap, sh, h, sp, listed in raw["stocks"]]
    return Universe(stocks, date.fromisoformat(raw["as_of"]))


async def download(today: date) -> Universe:
    """오늘 자 마스터를 받는다. 실패하면 예외를 낸다(부르는 쪽이 넣어 둔 것을 쓴다)."""
    import httpx

    stocks: list[Stock] = []
    async with httpx.AsyncClient(timeout=20, follow_redirects=True) as http:
        for layout in _LAYOUTS:
            r = await http.get(f"{BASE_URL}/{layout[1]}.zip")
            r.raise_for_status()
            stocks += parse_master(_read_zip(r.content, layout[1]), layout)
    if len(stocks) < 2_000:
        raise ValueError(f"종목 마스터가 이상하다: {len(stocks)}개")
    return Universe(stocks, today)


def _bundle(folder: Path, as_of: str) -> None:
    stocks: list[Stock] = []
    for layout in _LAYOUTS:
        stocks += parse_master(_read_zip((folder / f"{layout[1]}.zip").read_bytes(), layout[1]), layout)
    rows = [[s.symbol, s.name, s.market, s.group, s.market_cap // 100_000_000, s.shares // 1_000,
             int(s.halted), int(s.spac), f"{s.listed:%Y%m%d}" if s.listed else ""] for s in stocks]
    BUNDLED.parent.mkdir(parents=True, exist_ok=True)
    body = ",\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in rows)
    BUNDLED.write_text(
        '{"as_of":"%s","columns":["종목코드","종목명","시장","그룹","시가총액(억원)","상장주수(천주)","거래정지","스팩","상장일"],\n"stocks":[\n%s\n]}\n'
        % (as_of, body), encoding="utf-8")
    print(f"{len(rows)}개 종목을 {BUNDLED} 에 저장")


if __name__ == "__main__":
    _bundle(Path(sys.argv[1]), sys.argv[2])
