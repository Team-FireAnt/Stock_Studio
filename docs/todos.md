## 투두 기록

팀의 할 일은 GitHub 이슈로 만들어 팀 보드의 `Todo`에 넣는다. 무엇을 할지 볼 때도 이 보드를 기준으로 한다.

- 저장소: `Team-FireAnt/Stock_Studio`
- 팀별 투두: https://github.com/orgs/Team-FireAnt/projects/1/views/6 (`Todo`와 `막힘`만 보인다. 결정은 안 보인다)
- 전체 보드: https://github.com/orgs/Team-FireAnt/projects/1

### 투두 보기

"오늘 할 일 뭐야", "우리 팀 뭐 남았어"라고 물으면 기억으로 답하지 말고 지금 보드를 읽는다.

```bash
gh issue list -R Team-FireAnt/Stock_Studio --assignee @me        # 내 이슈
gh issue view 이슈번호 -R Team-FireAnt/Stock_Studio               # 할 일과 끝나는 기준
gh project item-list 1 --owner Team-FireAnt --limit 200 --format json \
  --jq '.items[] | select(.status == "Todo" or .status == "막힘") | select(.title | startswith("[결정]") | not) | [.area, .status, .title] | @tsv'   # 팀별 투두
```

### 새 투두 올리기

1. 말한 사람의 일만 올린다. 다른 팀원의 투두를 대신 만들거나 고치지 않는다.
2. 할 일이나 "되면 끝"을 알 수 없으면 한 번만, 한 메시지로 묻는다. 말하지 않은 날짜, 할 일, 수치는 지어내지 않는다.
3. 열린 이슈를 검색한다. 같은 투두가 있으면 새로 만들지 말고 알려 준다.
4. 비밀번호, API 키, 계좌번호, 서버 주소는 뺀다. **이 저장소의 이슈는 누구나 볼 수 있다.**
5. 아래 형식으로 이슈를 만든다. 담당자는 말한 사람만 넣는다.
6. 보드 칸을 채운다. **Area가 비면 팀 줄이 아니라 `No Area`에 뜬다.**
7. 이슈 제목과 링크를 알려 준다. 실패한 단계가 있으면 숨기지 말고 말한다.

### 제목

`[날짜 요일] 대상: 할 일`. 날짜가 정해지지 않았으면 `대상: 할 일`로 쓴다.

예: `[12/25 금] 지식 그래프: 모든 종목의 공시에서 관계 뽑고 확인하기`

### 본문

투두는 결정이 아니다. `docs/decisions.md`의 형식(후보, 고른 이유 등)을 쓰지 않고 아래 두 항목만 쓴다.

```md
## 오늘 할 일
- [ ] 끝났는지 확인할 수 있게 한 줄에 하나씩

## 되면 끝
무엇이 보이거나 어떤 숫자가 나오면 끝인지 한두 문장
```

"되면 끝"은 다른 사람이 봐도 끝났는지 알 수 있게 쓴다. 나쁜 예: `관계 추출 완료`. 좋은 예: `하이닉스 공급사에 한미반도체가 나오고, 30건을 확인한 결과가 숫자로 있다.`

### 보드 칸

| 칸 | 값 |
|---|---|
| Status | `Todo` (이슈를 만들면 자동으로 들어간다) |
| Area | 화면 → `Frontend`, 시세·그래프 → `Backend`, 언어 → `Alchemy`. 다 같이 하는 일은 비워 둔다 |
| Option | `작업`, 고장을 고치는 일이면 `버그` |
| Target date | 끝낼 날짜를 말했을 때만 |

### 상태 바꾸기

| 팀원이 하는 말 | Status |
|---|---|
| 시작했어 | `In progress` |
| 막혔어 | `막힘`. 무엇 때문에 막혔는지 이슈에 댓글로 쓴다. 이유를 모르면 묻는다 |
| 팀원이 빨리 봐야 해 | `긴급확인필요`. 누가 무엇을 봐야 하는지 이슈에 댓글로 쓴다 |
| 나중에 다시 보자 | `나중에 확인`. 제목은 `[나중에 확인] 대상: 볼 것`으로 쓰고, 언제 다시 볼지 이슈에 적는다 |
| 끝났어 | `Done`. 이슈는 자동으로 닫힌다 |

- "끝났어"라고 하면 먼저 이슈의 "되면 끝"과 비교한다. 안 맞거나 남은 체크 항목이 있으면 보여 주고 확인한 뒤 바꾼다.
- `긴급확인필요`는 팀원이 급하다고 말했을 때만 쓴다.
- `나중에 확인`은 아직 정하지 않았고 조건이 생기면 다시 볼 것에 쓴다. 결정도 투두도 아니다. 팀별 투두에는 안 보인다.
- `In review`는 결정이 다른 팀의 확인을 기다릴 때 쓴다. 투두에는 쓰지 않는다.

### 올리는 방법

`gh`를 쓴다. 본문은 UTF-8 임시 파일로 저장해 `--body-file`로 넘기고, 올린 뒤 그 파일은 지운다. 처음 쓰는 사람은 `docs/decisions.md`의 "처음 한 번 준비"를 먼저 한다.

```bash
gh issue list -R Team-FireAnt/Stock_Studio --search "핵심 단어"
gh issue create -R Team-FireAnt/Stock_Studio --title "제목" --body-file 본문파일 --assignee @me
gh project item-add 1 --owner Team-FireAnt --url 이슈주소 --format json     # 카드 id
gh project view 1 --owner Team-FireAnt --format json                        # 보드 id
gh project field-list 1 --owner Team-FireAnt --format json                  # 칸 id, 선택지 id
gh project item-edit --id 카드id --project-id 보드id --field-id 칸id --single-select-option-id 선택지id   # Area, Option, Status 한 번씩
```

칸 id와 선택지 id는 외워 쓰지 말고 매번 `field-list`로 읽는다. Target date가 `gh`로 안 들어가면 이슈 링크를 주고 보드에서 직접 넣어 달라고 말한다. `gh`가 없거나 권한이 없으면 정리한 제목과 본문을 보여 준다.
