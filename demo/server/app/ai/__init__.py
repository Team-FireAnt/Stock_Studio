"""AI 기능: 한국어를 Alchemy 코드로 옮기고, 종목 질문에 저장된 사실로 답한다.

**새 한국어 표현을 알아듣게 하려면 phrasebook.py 의 표에 한 줄을 더한다.** 종목의 줄임말은 market/universe.py 의 ALIASES 에 있다.

말이 코드가 되는 길 (열쇠 없이 규칙으로 옮길 때):

1. pieces 가 문장을 phrasebook 의 표대로 조각낸다. 종목 이름은 names, 숫자와 단위는 amounts 가 읽는다.
2. reader 가 조각을 차례로 읽어 조건(conditions)과 바라는 일(orders, wishes)로 묶는다.
3. writer 가 바라는 일을 하나씩 코드에 쓴다. 사는 것은 buying, 파는 것은 selling, 차트와 알림은 drawing, 고치고 빼는 것은 editing 이다.
   코드에서 고칠 곳은 spots 가 찾고, 글자를 바꾸는 일은 code 가 한다. 못 쓰면 그 일만 없던 것으로 하고 까닭을 답에 적는다.
4. questions 가 더 정해야 할 것을 묻고, omitted 가 말했는데 코드에 없는 것을 찾고, rules 가 답을 만든다.

열쇠가 있으면 claude 가 요청을 보내고 drafter(코드)와 teller(질문)가 쓴다. ask 와 facts 는 종목 질문의 답을 만든다.
api 는 service 만 부른다.
"""
