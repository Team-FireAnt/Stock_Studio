import type { Ref } from 'react';
import { useNavigate } from 'react-router';
import type { Strategy } from '../../api/types';
import { CodeEditor, type CodeEditorHandle } from '../../editor/CodeEditor';
import { CompileReport } from '../../editor/CompileReport';
import { ConditionCards } from '../../editor/ConditionCards';
import { isBlank } from '../../editor/cards';
import { ListingView } from '../../editor/ListingView';
import type { CompileState } from '../../editor/useCompile';
import { useFocusMain } from '../../parts/useFocusMain';
import { useStore } from '../../state/store';
import { useRunOf } from '../../state/strategies';
import { livePath, switchOn, switchOnAgain, useSwitching } from '../../state/switching';
import { toast, toastError } from '../../state/toast';
import { Button, ButtonLink, IconButton, Popover, Segmented } from '../../ui';
import type { StrategyFile } from './file';
import { setLayout, useLayout, type View } from './layout';
import styles from './Rules.module.css';
import type { Change } from './talk';

const VIEWS: readonly { value: View; label: string }[] = [
  { value: 'cards', label: '조건 카드' },
  { value: 'code', label: '코드' },
  { value: 'both', label: '둘 다' },
];

export interface RulesProps {
  file: StrategyFile;
  /** 목록에서 지워졌으면 없다 */
  row: Strategy | undefined;
  source: string;
  compile: CompileState;
  editor: Ref<CodeEditorHandle>;
  /** AI 가 방금 바꾼 것 */
  changed: Change | undefined;
  /** 카드와 코드에 표시할 줄. 서로 다른 쪽이나 차트의 이름표에서 가리키는 줄이다 */
  cardLine: number | null;
  codeLine: number | null;
  /** 카드에서 가리키는 줄과, 코드에서 커서가 있는 줄 */
  onCardLine: (line: number | null) => void;
  onCodeLine: (line: number | null) => void;
  onLine: (line: number) => void;
  onAsk: (sentence: string) => void;
}

/** 전략의 규칙: 문장으로 된 카드와 코드. 어느 쪽을 고쳐도 같은 코드가 바뀐다 */
export function Rules({
  file, row, source, compile, editor, changed, cardLine, codeLine, onCardLine, onCodeLine, onLine, onAsk,
}: RulesProps) {
  const view = useLayout('view');
  const { result, error, retry } = compile;
  const edit = (next: string) => file.edit(next);
  const type = (next: string) => file.edit(next, true);

  /** 검사 결과가 한 줄로 끝나지 않는지 */
  const long = !isBlank(source) && result !== null
    && (result.diagnostics.length > 0 || result.checks.some((c) => c.ok === false));

  return (
    <div className={styles.rules} data-view={view} data-long={long || undefined}>
      <header className={styles.head}>
        <Segmented label="보는 방법" size="s" value={view} onChange={(next) => setLayout({ view: next })} options={VIEWS} />
        <div className={styles.tools}>
          <Popover
            label="실행 명령" align="end" className={styles.listing}
            trigger={(p) => <Button {...p} size="s" kind="quiet">실행 명령 보기</Button>}
          >
            <p>코드를 컴퓨터가 차례로 실행할 명령으로 바꾼 것이에요. 바이트코드라고 불러요.</p>
            <ListingView result={result} />
          </Popover>
          <IconButton
            icon="copy" size="s" label="코드 복사"
            onClick={() => navigator.clipboard.writeText(source).then(() => toast('코드를 복사했어요'), toastError)}
          />
        </div>
      </header>
      <div className={styles.cards} hidden={view === 'code'}>
        <ConditionCards
          result={result} source={source} onChange={edit} error={error} retry={retry} changedCards={changed?.cards}
          onAsk={onAsk} onHoverLine={onCardLine} onLine={onLine} activeLine={cardLine}
        />
      </div>
      {/* 카드만 볼 때도 떠 있어야 카드로 고친 것이 편집기의 되돌리기 기록에 남는다 */}
      <div className={styles.code} hidden={view === 'cards'}>
        <CodeEditor
          ref={editor} source={source} onChange={type} result={result} changedLines={changed?.lines}
          cursorLine={codeLine} onCursorLine={onCodeLine} onSave={file.save}
        />
      </div>
      <div className={styles.report}>
        {/* 카드가 보일 때는 서버에 묻지 못한 까닭을 카드가 알린다 */}
        <CompileReport
          result={result} source={source} onChange={edit} onLine={onLine}
          error={view === 'code' ? error : null} retry={retry}
        />
      </div>
      <Next
        {...{ file, row }} why={whyNot(source, compile)}
        chartOnly={!result?.symbols.some((s) => s.role === 'trade')}
      />
    </div>
  );
}

/** 지금 코드를 돌릴 수 없는 까닭. 돌릴 수 있으면 null */
function whyNot(source: string, { result, error }: CompileState): string | null {
  if (isBlank(source)) return '조건을 적으면 돌려 볼 수 있어요.';
  if (error) return '서버에 다시 연결되면 돌려 볼 수 있어요.';
  if (!result) return '코드를 검사하고 있어요.'; // 고치는 동안에는 앞의 결과대로 두어 버튼이 깜빡이지 않는다
  return result.ok ? null : '오류를 고치면 돌려 볼 수 있어요.';
}

interface NextProps {
  file: StrategyFile;
  row: Strategy | undefined;
  why: string | null;
  chartOnly: boolean;
}
/** 전략으로 할 수 있는 다음 일. 할 수 없으면 막고 까닭을 적는다 */
function Next({ file, row, why: wrong, chartOnly }: NextProps) {
  const { theirs, error } = useStore(file.state);
  const on = useRunOf(file.id) !== undefined;
  const busy = useSwitching(file.id) !== undefined;
  const navigate = useNavigate();
  const focusMain = useFocusMain();
  // 다음 화면은 서버에 저장된 코드로 돈다. 저장이 막혀 있으면 여기 보이는 것과 다른 코드가 돌게 된다
  const why = wrong ?? (theirs !== null ? '어느 코드를 남길지 고르면 돌려 볼 수 있어요.' : error ? '코드를 저장하면 돌려 볼 수 있어요.' : null);
  const old = on && row?.run_outdated === true;
  const notes = [
    on && (old ? '고치기 전 코드로 돌고 있어요.' : '지금 코드로 돌고 있어요.'),
    why ?? (chartOnly && '매매 규칙이 없어서 백테스트는 못 해요.'),
  ].filter(Boolean);

  const go = (label: string, to: string, blocked = false) =>
    why !== null || blocked ? (
      <Button size="s" disabled>{label}</Button>
    ) : (
      <ButtonLink size="s" to={to} onClick={() => void file.save()}>{label}</ButtonLink>
    );
  async function start(row: Strategy) {
    if (await switchOn(row)) navigate(livePath(row.id));
  }
  return (
    <div className={styles.next} data-actions>
      <p>{notes.join(' ') || '모의 계좌로 사고팔아요. 설정한 가격에 체결되지 않을 수 있어요.'}</p>
      <div className={styles.buttons}>
        {go('백테스트', `/backtests?strategy=${file.id}`, chartOnly)}
        {go('하루 재생', `/backtests/replay?strategy=${file.id}`)}
        {old ? (
          <Button
            size="s" kind="primary" busy={busy} disabled={why !== null}
            onClick={() => void switchOnAgain(row).then((run) => run && focusMain())} // 켜고 나면 이 버튼이 사라진다
          >
            고친 코드로 다시 켜기
          </Button>
        ) : on ? (
          <ButtonLink size="s" kind="primary" to={livePath(file.id)}>실행 상황 보기</ButtonLink>
        ) : (
          <Button size="s" kind="primary" busy={busy} disabled={!row || why !== null} onClick={() => row && void start(row)}>
            모의투자로 켜기
          </Button>
        )}
      </div>
    </div>
  );
}
