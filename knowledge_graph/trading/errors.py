"""거래 기간 프로그램이 스스로 일으키는 에러."""


class TradingError(Exception):
    """입력이 약속한 모양과 다를 때 일으킨다."""
