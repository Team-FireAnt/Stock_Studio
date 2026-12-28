import { useEffect, useRef, useState, type ReactNode } from 'react';
import { Navigate, useLocation, useNavigate, useParams, useSearchParams } from 'react-router';
import { api } from '../api/client';
import type { StockDetail, Strategy, StrategyExample } from '../api/types';
import { useFocusMain } from '../parts/useFocusMain';
import { useStore } from '../state/store';
import { create, strategies } from '../state/strategies';
import { toastError } from '../state/toast';
import { Button, ButtonLink, Empty, ErrorBox, IconButton, Page, Popover, Segmented, Skeleton } from '../ui';
import { ActDialog, type Act } from './strategies/ActDialog';
import { examples, starter } from './strategies/examples';
import { modeOf, setLayout, useLayout, useSize, type Tab } from './strategies/layout';
import { Opened } from './strategies/Opened';
import { Side } from './strategies/Side';
import { blank, copy, fileOf, lastOpened, openedFile, saveAsNew, untouched, useStrategies } from './strategies/strategies';
import styles from './strategies/Strategies.module.css';
import { StrategyList } from './strategies/StrategyList';
import { useAction } from './strategies/useAction';

const TABS: readonly { value: Tab; label: string }[] = [
  { value: 'list', label: '내 전략' },
  { value: 'strategy', label: '전략' },
  { value: 'chat', label: 'AI 대화' },
];

/** 전략: 말로 쓴 생각이 코드가 되고, 코드가 차트 위에 보인다. 켜면 같은 자리에서 실행 상황을 본다 */
export default function Strategies() {
  const { id: number, view, run } = useParams();
  const id = Number(number ?? NaN);
  const live = view === 'live';
  const { pathname } = useLocation();
  const [params] = useSearchParams();
  const wanted = params.get('new');
  const navigate = useNavigate();
  const focusMain = useFocusMain();
  const list = useStrategies();
  const rows = list.data;
  const box = useRef<HTMLDivElement>(null);
  const { width } = useSize(box);
  const mode = modeOf(width);
  const narrow = mode === 'narrow';
  const showList = useLayout('list');
  const [act, setAct] = useState<Act | null>(null);
  const starting = useStarter(rows ? wanted : null);

  // 좁은 화면에서 보는 칸. 다른 전략이나 실행 상황으로 옮기면 언제나 그것부터 보인다
  const [seen, setSeen] = useState<{ at: string; tab: Tab } | null>(null);
  const tab = seen?.at === pathname ? seen.tab : 'strategy';
  function setTab(next: Tab) {
    const at = next === 'chat' && live ? `/strategies/${id}` : pathname; // 대화는 만들기에 있다
    setSeen({ at, tab: next });
    if (at !== pathname) navigate(at);
  }

  const row = rows?.find((s) => s.id === id);
  const kept = row ? fileOf(row) : openedFile(id);
  const file = row || kept?.dirty ? kept : undefined; // 다른 곳에서 지웠어도 저장하지 못한 코드는 살릴 수 있다
  const gone = useGone(id, rows !== undefined && row === undefined);
  useEffect(() => {
    if (row) lastOpened.set(row.id);
  }, [row?.id]);

  // 번호가 없으면 마지막으로 열었던 전략으로 간다
  const last = useStore(lastOpened);
  const fallback = rows?.find((s) => s.id === last) ?? rows?.[0];
  useEffect(() => {
    if (Number.isNaN(id) && !wanted && fallback) navigate(`/strategies/${fallback.id}`, { replace: true });
  }, [id, wanted, fallback?.id, navigate]);
  const open = (made: Strategy) => navigate(`/strategies/${made.id}`);
  const making = useAction();
  const first = examples.use().data?.[0];
  /** 새 전략을 만들어 연다. 두 번 눌러도 하나만 만든다 */
  function make(job: () => Promise<Strategy>) {
    if (!making.busy) void making.run(() => job().then(open, toastError));
  }
  const start = (example?: StrategyExample) => make(() => (example ? create(example.name, example.source) : blank()));

  const mine = (onPick: () => void) => (
    <StrategyList
      from={list} current={row?.id ?? null} onNew={start} onAct={setAct}
      onCopy={(from) => make(() => copy(from))} onPick={onPick}
    />
  );
  const opener = mode === 'wide' ? (
    <IconButton
      icon="list" size="s" label={showList ? '내 전략 접기' : '내 전략 펴기'} pressed={showList}
      onClick={() => setLayout({ list: !showList })}
    />
  ) : mode === 'mid' && (
    <Popover
      label="내 전략" className={styles.popover}
      trigger={(p) => <Button {...p} size="s" icon="list">내 전략</Button>}
    >
      {(close) => mine(() => {
        close();
        focusMain(); // 누른 줄이 목록과 함께 사라진다
      })}
    </Popover>
  );

  if (view && !live) return <Navigate to={`/strategies/${number}`} replace />;
  return (
    <Page title="전략" fill hideTitle>
      <div ref={box} className={styles.board} data-mode={mode}>
        {narrow && <Segmented label="보는 칸" wide value={tab} onChange={setTab} options={TABS} className={styles.tabs} />}
        {mode !== 'mid' && (
          <Side of="listW" label="내 전략" narrow={narrow} shown={narrow ? tab === 'list' : showList}>
            {mine(() => setTab('strategy'))}
          </Side>
        )}
        {wanted && rows ? (
          <Center>
            {starting.error ? (
              <>
                <ErrorBox error={starting.error} onRetry={starting.again} />
                <ButtonLink to="/strategies" kind="quiet">내 전략으로 가기</ButtonLink>
              </>
            ) : (
              BONE
            )}
          </Center>
        ) : file || (gone && live) ? (
          <Opened
            key={file?.key ?? id} {...{ id, file, row, live, width, mode, tab }} run={Number(run) || undefined}
            onTab={setTab} list={opener} onRename={() => row && setAct({ kind: 'rename', row })}
            onKeepAsNew={(name) => file && make(() => saveAsNew(file, name))}
          />
        ) : !rows || (!Number.isNaN(id) && !gone) ? (
          <Center>
            {!rows && list.error ? <ErrorBox error={list.error} onRetry={list.reload} /> : BONE}
          </Center>
        ) : rows.length === 0 ? (
          <Center>
            <Empty
              icon="book" title="첫 전략을 만들어 보세요" text="빈 전략에서 말로 부탁하거나, 예제를 열어 숫자를 바꿔 볼 수 있어요."
              action={
                <>
                  <Button kind="primary" disabled={making.busy} onClick={() => start()}>빈 전략으로 시작</Button>
                  {first && <Button disabled={making.busy} onClick={() => start(first)}>예제로 시작</Button>}
                </>
              }
            />
          </Center>
        ) : !Number.isNaN(id) && (
          <Center>
            <Empty
              icon="document" title="없는 전략이에요" text="이미 지웠을 수 있어요."
              action={<ButtonLink to="/strategies">내 전략으로 가기</ButtonLink>}
            />
          </Center>
        )}
      </div>
      <ActDialog
        act={act} onClose={() => setAct(null)}
        onRemoved={(gone) => {
          if (gone === id) navigate('/strategies', { replace: true });
          focusMain();
        }}
      />
    </Page>
  );
}

const BONE = <Skeleton width={240} height={24} />;

const Center = ({ children }: { children: ReactNode }) => (
  <section className={styles.panel}>
    <div className={styles.center}>{children}</div>
  </section>
);

/** 목록에 없는 번호면 한 번 더 읽어 본다. 다른 화면이 방금 만든 전략일 수 있다. 그래도 없으면 true */
function useGone(id: number, missing: boolean): boolean {
  const [checked, setChecked] = useState<number | null>(null);
  useEffect(() => {
    if (!missing || Number.isNaN(id)) return;
    let here = true;
    void strategies.reload().then(() => here && setChecked(id));
    return () => void (here = false);
  }, [id, missing]);
  return missing && checked === id;
}

/** 만들고 있는 첫 전략. 개발 중에 화면이 두 번 그려져도 하나만 만든다 */
const starters = new Map<string, Promise<Strategy>>();

const starterOf = (symbol: string): Promise<Strategy> =>
  api.get<StockDetail>(`/stocks/${encodeURIComponent(symbol)}`)
    .then(({ name }) => untouched(name) ?? create(`${name} 전략`, starter(name)));

/**
 * ?new=blank 로 열면 빈 전략을, ?new=종목코드 로 열면 그 종목의 작은 전략을 만들어 그리로 간다.
 * 전에 만들고 고치지 않은 것이 있으면 그것을 연다.
 */
function useStarter(wanted: string | null) {
  const navigate = useNavigate();
  const { error, run } = useAction();
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (!wanted) return;
    let here = true;
    void run(async () => {
      let job = starters.get(wanted);
      if (!job) {
        job = wanted === 'blank' ? blank() : starterOf(wanted);
        starters.set(wanted, job);
        void job.catch(() => {}).finally(() => starters.delete(wanted));
      }
      const made = await job;
      if (here) navigate(`/strategies/${made.id}`, { replace: true });
    });
    return () => void (here = false);
  }, [wanted, attempt, navigate]);
  return { error, again: () => setAttempt((n) => n + 1) };
}
