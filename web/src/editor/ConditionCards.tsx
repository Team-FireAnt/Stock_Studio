import { useEffect, useId, useMemo, useRef, useState } from 'react';
import type { CompileOut } from '../api/types';
import { useHas } from '../state/status';
import { Button, cx, Empty, ErrorBox, Icon, Skeleton } from '../ui';
import { showInColumn } from '../ui/scroll';
import { cardsNow, cardText, isBlank, SECTIONS, sentence, suggestions, withInner, type CardNow } from './cards';
import { Condition, type LightNow } from './Condition';
import styles from './ConditionCards.module.css';
import { applyEdits } from './edits';
import { Problems } from './Problems';
import type { Compiled } from './useCompile';

export interface ConditionCardsProps {
  /** useCompile 의 결과. 아직 없으면 null */
  result: (CompileOut & Partial<Compiled>) | null;
  /** 지금 코드 */
  source: string;
  /** 없으면 보기만 한다 */
  onChange?: (source: string) => void;
  /** 조건마다 지금 맞는지. 실행하는 중이나 디버거에서 준다 */
  lights?: readonly LightNow[];
  /** 말로 더하기. 권하는 문장을 누르면 그 문장을 준다 */
  onAsk?: (sentence: string) => void;
  /** 가리키고 있는 카드의 줄. 벗어나면 null */
  onHoverLine?: (line: number | null) => void;
  /** 코드의 그 줄로 가기 */
  onLine?: (line: number) => void;
  /** 코드에서 커서가 있는 줄. 그 줄의 카드를 함께 표시한다 */
  activeLine?: number | null;
  /** 대화로 방금 새로 생기거나 달라진 카드. newCards 의 결과다 */
  changedCards?: readonly string[];
  /** 컴파일을 부탁하지 못한 까닭과 다시 시도 */
  error?: string | null;
  retry?: () => void;
}

/** 전략의 조건을 한국어 문장으로 보여 주고, 값을 눌러 그 자리에서 고친다. 고치는 것은 언제나 코드의 글자다 */
export function ConditionCards({
  result, source, onChange, lights, onAsk, onHoverLine, onLine, activeLine, changedCards, error, retry,
}: ConditionCardsProps) {
  const [removed, setRemoved] = useState<Removed | null>(null);
  const undo = removed?.after === source ? removed : null;
  const restored = removed?.before === source ? removed.gone.at(-1)!.key : null;
  const now = useMemo(() => {
    const gone = undo && undo.before === result?.source ? undo.gone.map((c) => c.card) : undefined;
    return result && cardsNow(result, source, gone);
  }, [result, source, undo]);

  // 바뀐 카드가 목록 아래에 있으면 바뀐 줄도 모른다. 표시가 새로 붙을 때 한 번만 옮긴다
  const list = useRef<HTMLDivElement>(null);
  const isChanged = (c: CardNow) => !!changedCards?.includes(cardText(c.card, c.parts));
  const firstChanged = now?.cards.find(isChanged)?.key;
  useEffect(() => {
    if (firstChanged === undefined) return;
    const cards = [...list.current!.querySelectorAll('[data-changed]')];
    // 마지막 것부터 맞추면 여러 개가 함께 보이고, 다 들어가지 않으면 첫 번째가 남는다
    for (const card of [cards.at(-1), cards[0]]) if (card) showInColumn(card);
  }, [firstChanged, changedCards]);

  if (!result || !now) return error ? <ErrorBox error={error} onRetry={retry} /> : <Loading />;

  // 고칠 자리는 컴파일한 코드를 기준으로 하므로, 지금 코드의 결과가 왔을 때만 지우거나 고친다
  const settled = (result.source ?? source) === source;
  const problems = isBlank(source) ? [] : now.rest;
  const broken = problems.find((d) => d.severity === 'error');
  // 새로 만든 전략에도 "차트에 띄운 종목" 카드는 있다
  const blank = !undo && !problems.length && (isBlank(source) || !now.cards.length);
  const buys = now.cards.filter((c) => c.card.section === 'buy').length;

  /** 조건의 지금 상태. 아직 받지 못한 조건은 값 없음으로 보여 준다 */
  function lightOf({ card: { watch } }: CardNow): LightNow | undefined {
    if (!lights || watch === null) return undefined;
    return lights.find((l) => l.id === watch) ?? { id: watch, state: null, value: '', members: [] };
  }

  function remove(item: CardNow, peers: CardNow[]) {
    const after = applyEdits(source, item.card.remove);
    setRemoved({ before: source, after, gone: withInner(peers, item), below: peers.length - 1 - peers.indexOf(item) });
    onHoverLine?.(null);
    onChange?.(after);
  }

  return (
    <div ref={list} className={cx(styles.cards, !settled && styles.waiting)}>
      {error && (
        <div role="alert" className={cx(styles.notice, styles.failed)}>
          <p className={styles.noticeTitle}>{error}</p>
          {!settled && <p>아래는 마지막으로 읽은 조건이에요. 그 뒤에 새로 쓴 조건은 아직 없어요.</p>}
          {retry && <Button size="s" icon="refresh" onClick={retry}>다시 시도</Button>}
        </div>
      )}
      {problems.length > 0 && (
        <div className={styles.notice}>
          {broken && (
            <p className={styles.noticeTitle}>
              코드 {broken.span.line}번째 줄을 고쳐 주세요. {now.cards.length ? '그때까지는 읽을 수 있는 카드만 보여 드려요.' : '그래야 카드로 보여 드릴 수 있어요.'}
            </p>
          )}
          <Problems {...{ problems, source, onChange, settled, onLine }} />
        </div>
      )}
      {SECTIONS.map(({ id, title }) => {
        const cards = now.cards.filter((c) => c.card.section === id);
        const rows = cards.map((c) => (
          <Condition
            key={c.key} item={c} {...{ source, settled, onChange, onHoverLine, onLine }}
            light={lightOf(c)} active={!!activeLine && isOn(c, activeLine)} changed={isChanged(c)}
            restored={c.key === restored} onRemove={() => remove(c, cards)}
          />
        ));
        if (undo?.gone[0]!.card.section === id) {
          const at = Math.max(0, rows.length - undo.below);
          rows.splice(at, 0, <Undo key="undo" gone={undo.gone} onUndo={() => onChange?.(undo.before)} />);
        }
        return rows.length > 0 && (
          <section key={id} aria-label={title} className={styles.section}>
            <h3 className={styles.title}>
              {title} {id === 'when' && buys === 1 && <span>모두 맞으면 사요</span>}
            </h3>
            <ul className={styles.list}>{rows}</ul>
          </section>
        );
      })}
      {blank && (
        <Empty
          icon="cards" title="아직 조건이 없어요"
          text={onAsk ? '아래 문장처럼 말로 부탁하거나, 코드를 직접 써 보세요.' : '코드를 쓰면 여기에 문장으로 보여 드려요.'}
        />
      )}
      {onAsk && <Ask source={source} onAsk={onAsk} />}
    </div>
  );
}

/** 카드가 코드의 그 줄에 걸쳐 있는지 */
const isOn = ({ from, to }: CardNow, line: number) => from <= line && line <= to;

interface Removed {
  /** 지우기 전과 지운 뒤의 코드. 그 뒤로 코드가 또 바뀌면 되돌리기를 거둔다 */
  before: string;
  after: string;
  /** 지운 카드. 그 안에 든 조건이 있으면 앞에 함께 있다 */
  gone: CardNow[];
  /** 같은 묶음에서 지운 카드 아래에 있던 카드의 수. 되돌리기를 그 자리에 둔다 */
  below: number;
}

/** 지운 카드가 있던 자리에 남는 되돌리기. 지우기 버튼에 있던 초점을 이어받는다 */
function Undo({ gone, onUndo }: { gone: readonly CardNow[]; onUndo: () => void }) {
  const id = useId();
  return (
    <li className={styles.undo}>
      <span id={id}>
        <span className="sr-only">지운 조건: </span>
        {gone.map((c) => <del key={c.key}>{sentence(c.parts)}</del>)}
      </span>
      <Button size="s" icon="undo" autoFocus aria-describedby={id} onClick={onUndo}>
        되돌리기
      </Button>
    </li>
  );
}

function Ask({ source, onAsk }: { source: string; onAsk: (sentence: string) => void }) {
  const ideas = suggestions(source, useHas('index'));
  if (!ideas.length) return null;
  return (
    <section aria-label="말로 더하기" className={styles.section}>
      <h3 className={styles.title}>말로 더하기</h3>
      <ul className={styles.ideas}>
        {ideas.map((text) => (
          <li key={text}>
            <button type="button" onClick={() => onAsk(text)}>
              <Icon name="plus" size={18} />
              {text}
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}

function Loading() {
  return (
    <div className={styles.cards} aria-busy>
      {[2, 3, 1].map((count, i) => (
        <div key={i} className={styles.section}>
          <Skeleton width={64} height={18} />
          {Array.from({ length: count }, (_, k) => (
            <Skeleton key={k} height={52} className={styles.bone} />
          ))}
        </div>
      ))}
    </div>
  );
}
