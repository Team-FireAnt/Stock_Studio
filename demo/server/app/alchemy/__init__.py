"""Alchemy: 전략과 차트를 적는 작은 언어. 문법은 docs/alchemy.md 에 있다.

- `compile(source, env)`: 소스 → 오류, 검사 결과, 조건 카드, 실행할 프로그램
- `VM(program).step(…)`: 봉 하나를 넣으면 주문 의도와 그림이 나온다
- `chart_only(source, env)`: 매매 규칙과 내 보유를 보는 그림을 뺀 소스
- `dictionary()`: 자동완성과 설명에 쓰는 낱말
- `compile_out(result, universe)`: 화면으로 보낼 JSON 모양

코드를 고치는 쪽은 `compiler.parse(source)` 로 `nodes` 의 구문 트리를 얻고, `span` 자리만 바꾼 편집을 `source.apply_edits` 로
적용한다. 그러면 주석과 띄어쓰기가 그대로 남는다.

처음 읽을 때는 compiler.py 부터 보고, 아래 순서로 따라가면 된다.

- 읽기: lexer(토큰) → layout(줄바꿈과 괄호) → parser(문장)와 formulas(식). 둘은 cursor 로 토큰을 넘긴다. 결과는 nodes 다.
- 검사: checker(문장 순서대로) → expressions(이름과 타입), operators(연산), functions(내장 함수), stocks(종목과 묶음), orders(주문과
  청산), charts(신호와 그림). arguments 는 넣은 값을 인자에 맞추고, guesses 는 잘못 적은 것의 뜻을 짐작한다. 결과는 values 의 Plan 이다.
- 풀어 쓰기: nouns(값)와 phrases(조건)로 한국어를 만들어 cards(조건 카드)와 watch(신호등)를 쓴다.
- 실행: codegen 이 bytecode 의 Program 을 만들고 vm 이 돌린다. indicators 는 지표, tape 는 봉 이력, fixed 는 고정소수점이고, listing 은
  만든 명령을 사람이 읽게 적는다.
- 고치기와 내보내기: source(글자의 위치와 편집), trim(문장 지우기), share(차트 공유), output(화면으로 보낼 JSON).
- 함께 쓰는 것: words(낱말 사전), units(타입), report(오류 모으기), korean(조사와 숫자 읽기).
"""
from .compiler import compile
from .output import compile_out
from .share import chart_only
from .vm import VM
from .words import dictionary

__all__ = ["VM", "chart_only", "compile", "compile_out", "dictionary"]
