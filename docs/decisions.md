## 결정사항 기록

팀원이 "결정:", "결정 기록해줘", "이걸로 정했어"처럼 정한 내용을 짧게 말하면, 아래 형식으로 정리해서 GitHub 이슈로 만들고 팀 보드에 올린다.

- 저장소: `Team-FireAnt/Stock_Studio`
- 보드: https://github.com/orgs/Team-FireAnt/projects/1 (이름 `Stock Studio`)

### 순서

1. 결정이 여러 개면 나눈다. 결정 하나에 이슈 하나.
2. **정한 내용**이나 **이유**가 빠졌으면 한 번만, 한 메시지로 묻는다. 나머지는 묻지 않는다.
3. 제목과 본문을 쓴다. 말하지 않은 후보, 이유, 수치, 결과는 지어내지 않고 `아직 없음`이라고 쓴다.
4. 제목의 핵심 단어로 열린 이슈와 닫힌 이슈를 검색한다. 같은 결정이 있으면 새로 만들지 말고 알려 준다. 예전 결정을 바꾸는 것이면 새 이슈를 만들고 본문 맨 위에 `#번호 결정을 바꿈`이라고 쓴다.
5. 비밀번호, API 키, 계좌번호, 서버 주소는 빼고 올린다. **이 저장소의 이슈는 누구나 볼 수 있다.**
6. 이슈를 만들어 보드에 넣고 칸을 채운다. 올려도 되는지 다시 묻지 않는다.
7. 마지막에 이슈 제목과 링크를 알려 준다. 실패한 단계가 있으면 숨기지 말고 말한다.

버튼 색처럼 혼자 정하고 쉽게 바꿀 수 있는 것은 올리지 않아도 된다고 알려 주고, 그래도 원하면 올린다.

### 제목

`[결정] 대상: 정한 내용`

- 제목만 읽어도 무엇을 어떻게 하기로 했는지 알 수 있어야 한다.
- 대상은 한두 단어(차트, 빠진 틱, 손절 규칙). `[결정]`을 빼고 30자 안팎으로 쓴다.
- "논의", "관련", "방식 결정"처럼 결론이 안 보이는 말은 쓰지 않는다.
- 팀 이름은 보드의 Area 칸에 있으니 제목에 넣지 않는다.

| 나쁜 제목 | 좋은 제목 |
|---|---|
| 차트 구현 방식 결정 | [결정] 차트: 라이브러리 없이 캔버스에 직접 그리기 |
| 틱 데이터 관련 논의 | [결정] 빠진 틱: 채우지 않고 빈칸으로 두기 |
| 손절 | [결정] 손절 규칙: 없으면 전략 실행 막기 |

### 본문

항목의 이름과 순서를 바꾸거나 빼지 않는다. 쉬운 말로 짧게 쓴다.

```md
## 결정
한 문장

## 왜 정해야 했나
어떤 문제가 있었나

## 후보
- A: 장점 / 단점
- B: 장점 / 단점

## 고른 이유와 포기한 것

## 영향받는 팀
- [ ] 시세·그래프
- [ ] 언어
- [ ] 화면

바뀌는 것: (데이터 모양, 문법, 화면 등)

## 확인 방법과 결과
무엇을 재거나 돌려 볼지, 결과는 어땠는지

## 다시 볼 조건
```

영향받는 팀의 체크는 그 팀이 **확인했다**는 뜻이다. 새로 만들 때는 영향받는 팀만 남기고 체크는 비워 둔다. 영향받는 팀이 없으면 목록 대신 `없음`이라고 쓴다.

### 보드 칸

| 칸 | 값 |
|---|---|
| Option | `결정` |
| Area | 결정한 팀 기준. 시세·그래프 → `Backend`, 언어 → `Alchemy`, 화면 → `Frontend` |
| Status | 다른 팀의 확인이 필요하면 `In review`, 아니면 `Done` |

새 이슈는 보드의 `Todo`에 자동으로 들어간다. `Todo`는 투두 자리이므로, 결정은 만든 뒤 Status를 꼭 `In review`나 `Done`으로 바꾼다. 할 일은 결정이 아니라 `docs/todos.md`의 형식으로 올린다.

`Done`으로 넣은 결정은 이슈도 닫는다. `In review`인 결정은 영향받는 팀이 모두 댓글로 확인한 뒤 체크하고, `Done`으로 바꾸고 닫는다.

### 올리는 방법

`gh`를 쓴다. 본문은 UTF-8 임시 파일로 저장해 `--body-file`로 넘기고, 올린 뒤 그 파일은 지운다.

```bash
gh issue list -R Team-FireAnt/Stock_Studio --state all --search "핵심 단어"
gh issue create -R Team-FireAnt/Stock_Studio --title "제목" --body-file 본문파일
gh project item-add 1 --owner Team-FireAnt --url 이슈주소 --format json     # 카드 id
gh project view 1 --owner Team-FireAnt --format json                        # 보드 id
gh project field-list 1 --owner Team-FireAnt --format json                  # 칸 id, 선택지 id
gh project item-edit --id 카드id --project-id 보드id --field-id 칸id --single-select-option-id 선택지id   # Option, Area, Status 한 번씩
gh issue close 이슈번호 -R Team-FireAnt/Stock_Studio                        # Done일 때만
```

`gh`가 없고 GitHub MCP에 보드 도구(`projects_write`)가 있으면 그것으로 같은 일을 한다. 둘 다 안 되면 정리한 제목과 본문을 보여 주고, 아래 준비가 필요하다고 알려 준다.

### 처음 한 번 준비 (팀원마다)

1. [GitHub CLI](https://cli.github.com)를 설치한다.
2. 터미널에서 `gh auth login`으로 로그인한다.
3. `gh auth refresh -s project`로 보드 권한을 더한다.
