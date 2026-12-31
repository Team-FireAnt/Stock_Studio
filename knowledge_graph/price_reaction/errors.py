"""공시 뒤 주가를 셀 때 나는 에러."""


class PriceError(Exception):
    """필요한 데이터가 없거나 모양이 다르다."""
