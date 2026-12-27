"""수집한 OpenDART 자료를 종목 화면의 기업 정보로 정리한다. 항목 이름은 OpenDART 개발가이드의 응답 필드 그대로다."""
from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

Row = dict[str, Any]

_COMPANY = (("corp_name", "회사 이름"), ("ceo_nm", "대표"), ("est_dt", "설립일"), ("acc_mt", "결산월"), ("induty_code", "업종 코드"),
            ("adres", "주소"), ("hm_url", "홈페이지"))
# 보고서 코드 → (이름, 한 해 안의 순서). 사업보고서가 그해의 마지막 보고서다
_REPORTS = {"11013": ("1분기보고서", 1), "11012": ("반기보고서", 2), "11014": ("3분기보고서", 3), "11011": ("사업보고서", 4)}


def build(symbol: str, company: Sequence[Row], accounts: Sequence[Row], dividends: Sequence[Row], *,
          of: Row | None = None, collects: bool = True) -> Row:
    """types.ts 의 Profile. 세 목록은 store.dart_details 가 준 company, fnlttSinglAcnt, alotMatter 다.

    collects 는 이런 자료를 모으는 저장소인지다. 아니면 기다려도 생기지 않으므로 다르게 말한다.
    """
    out = {
        "symbol": symbol, "of": of,
        "company": _company(company[0]["data"]) if company else [],
        "financials": [
            {"period": _period(r), "statement": d.get("sj_nm", ""), "account": d.get("account_nm", ""),
             "amount": _won(d.get("thstrm_amount")), "before": _won(d.get("frmtrm_amount")), "rcept_no": r["rcept_no"]}
            for r in _latest(accounts, prefer="연결재무제표") if (d := r["data"])],
        "dividends": [
            {"period": _period(r), "item": " · ".join(filter(None, (d.get("se"), d.get("stock_knd")))),
             "value": d["thstrm"]}
            for r in _latest(dividends) if (d := r["data"]) and d.get("thstrm", "-") not in ("", "-")],
    }
    names = {"company": "기업 정보", "financials": "재무제표", "dividends": "배당"}
    missing = [name for key, name in names.items() if not out[key]]
    if not missing:
        note = ""
    elif collects:
        note = f"{', '.join(missing)} 자료는 아직 수집하지 않았어요."
    else:
        note = f"지금 읽는 파일에는 1분봉만 있고 {', '.join(missing)} 자료는 없어요."
    return out | {"note": note}


def _company(data: Row) -> list[Row]:
    out = []
    for key, label in _COMPANY:
        value = str(data.get(key) or "").strip()
        if not value:
            continue
        row = {"label": label, "value": value}
        if key == "est_dt" and re.fullmatch(r"\d{8}", value):
            row["value"] = f"{value[:4]}-{value[4:6]}-{value[6:]}"
        elif key == "acc_mt":
            row["value"] = f"{int(value)}월" if value.isdigit() else value
        elif key == "hm_url":  # 대부분 www. 로 시작하고 http 는 빠져 있다
            row["link"] = value if re.match(r"https?://", value, re.IGNORECASE) else f"http://{value}"
        out.append(row)
    return out


def _latest(rows: Sequence[Row], prefer: str = "") -> list[Row]:
    """최근 보고서부터. 같은 기간의 보고서가 정정되어 여러 건이면 마지막 것만 쓴다.

    prefer 로 시작하는 재무제표(연결)가 있는 보고서에서는 그것만 고른다. 없으면 별도재무제표를 쓴다.
    """
    reports: dict[tuple[int, str], dict[str, list[Row]]] = {}
    for r in rows:
        reports.setdefault((r["bsns_year"], r["reprt_code"]), {}).setdefault(r["rcept_no"], []).append(r)
    out = []
    for key in sorted(reports, key=lambda k: (k[0], _REPORTS.get(k[1], ("", 0))[1]), reverse=True):
        last = reports[key][max(reports[key])]
        chosen = [r for r in last if prefer and r["data"].get("fs_nm", "").startswith(prefer)]
        out += sorted(chosen or last, key=lambda r: _order(r["data"]))
    return out


def _order(data: Row) -> tuple[int, str, str]:
    """재무제표에는 줄 번호(ord)가 있고, 배당 표에는 없어서 항목 이름으로 늘어놓는다."""
    return int(data.get("ord") or 0), data.get("se", ""), data.get("stock_knd", "")


def _period(row: Row) -> str:
    name, _ = _REPORTS.get(row["reprt_code"], ("", 0))
    return f"{row['bsns_year']}년 {name}".strip()


def _won(text: str | None) -> int | None:
    """"1,234" 나 "-1,234" 를 숫자로. 빈칸과 "-" 는 모르는 값이다."""
    digits = (text or "").replace(",", "").strip()
    return int(digits) if re.fullmatch(r"-?\d+", digits) else None
