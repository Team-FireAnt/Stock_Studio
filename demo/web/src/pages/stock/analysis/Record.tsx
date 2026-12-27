import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router';
import { useApi } from '../../../api/client';
import type { EdgeHistory, GraphNode } from '../../../api/types';
import { duration, md, hm, pct } from '../../../format';
import { Unopened } from '../../../parts/Missing';
import { useUnopened } from '../../../state/status';
import {
  Button, Change, Empty, ErrorBox, Help, IconButton, NumberField, SkeletonRows, Stat, Table, Td, Th,
} from '../../../ui';
import { makeStrategy } from './make';
import styles from './Record.module.css';
import { FIRST_RULE, RULE_LIMIT, sameRule, validRule, type Rule } from './view';
import { recordLine } from './words';

export interface RecordProps {
  leader: GraphNode;
  follower: GraphNode;
  rule: Rule;
  onRule: (rule: Rule) => void;
  /** 앞 종목과 뒤 종목을 바꿔 본다 */
  onSwap: () => void;
}

/** 앞 종목이 급히 오른 날마다 뒤 종목이 이어서 올랐는지 센 기록. 있었던 일만 보여 준다 */
export function Record({ leader, follower, rule, onRule, onSwap }: RecordProps) {
  const unopened = useUnopened();
  if (unopened) return <Unopened />;
  const silent = [leader, follower].find((n) => n.change_pct === null);
  if (silent)
    return (
      <Empty title={`${silent.name}의 시세가 없어요`} text="두 종목의 시세가 모두 있어야 함께 움직인 기록을 셀 수 있어요." />
    );
  return (
    <>
      <header className={styles.head}>
        <h3>{leader.name}<span>급히 오른 뒤의</span>{follower.name}</h3>
        <Button size="s" kind="quiet" onClick={onSwap}>앞뒤 바꾸기</Button>
      </header>
      <Rules rule={rule} onRule={onRule} />
      <Counted key={`${leader.id} ${follower.id}`} {...{ leader, follower, rule }} />
    </>
  );
}

/** 숫자를 치는 동안 한 자마다 다시 세지 않게 기다리는 시간(ms) */
const WAIT = 400;

function Rules({ rule, onRule }: Pick<RecordProps, 'rule' | 'onRule'>) {
  const [draft, setDraft] = useState<{ [K in keyof Rule]: number | null }>(rule);
  const tell = useRef(onRule);
  useEffect(() => {
    tell.current = onRule;
  });
  useEffect(() => {
    const { leader_pct, follow_pct, within_min } = draft;
    if (leader_pct === null || follow_pct === null || within_min === null) return;
    const next = { leader_pct, follow_pct, within_min };
    if (!validRule(next) || sameRule(next, rule)) return;
    const timer = setTimeout(() => tell.current(next), WAIT);
    return () => clearTimeout(timer);
  }, [draft, rule]);
  const field = (key: keyof Rule, label: string, unit: string) => (
    <NumberField
      label={label} size="s" unit={unit} value={draft[key]} onChange={(v) => setDraft((was) => ({ ...was, [key]: v }))}
      digits={key === 'within_min' ? 0 : 1} {...(key === 'within_min' ? RULE_LIMIT.minutes : RULE_LIMIT.pct)}
    />
  );
  return (
    <fieldset className={styles.rules}>
      <legend className="sr-only">세는 규칙</legend>
      {field('leader_pct', '앞 종목', '% 이상')}
      {field('follow_pct', '뒤 종목', '% 이상')}
      {field('within_min', '지켜본 시간', '분 안')}
      <IconButton
        icon="undo" size="s" label="처음 규칙으로" blocked={sameRule(draft, FIRST_RULE)}
        onClick={() => setDraft(FIRST_RULE)}
      />
    </fieldset>
  );
}

/** 처음에 보여 주는 줄 수 */
const FEW = 8;

function Counted({ leader, follower, rule }: Pick<RecordProps, 'leader' | 'follower' | 'rule'>) {
  const { leader_pct, follow_pct, within_min } = rule;
  const asked = `leader_pct=${leader_pct}&follow_pct=${follow_pct}&within_min=${within_min}`;
  const read = useApi<EdgeHistory>(`/graph/${leader.id}/history/${follower.id}?${asked}`);
  // 규칙을 바꾸면 새로 세는 동안 앞의 기록을 흐리게 둔다
  const [last, setLast] = useState<EdgeHistory>();
  if (read.data && read.data !== last) setLast(read.data);
  const history = read.data ?? last;
  if (read.error) return <ErrorBox error={read.error} onRetry={read.reload} />;
  if (!history) return <Bones />;
  return (
    <div className={styles.counted} aria-busy={!read.data}>
      <p className={styles.line} aria-live="polite">
        {recordLine(history)} <span>과거 기록이에요.</span>
      </p>
      {history.events > 0 && <Numbers history={history} />}
      {history.events > 0 && <Days history={history} />}
      <p className={styles.note}>{history.note}</p>
      <Make {...{ leader, follower, rule }} />
    </div>
  );
}

const Numbers = ({ history: { events, followed, median_delay_s } }: { history: EdgeHistory }) => (
  <div className={styles.numbers}>
    <Stat label="앞 종목이 오른 날">{events}번</Stat>
    <Stat label="뒤따라 오른 날">{followed}번</Stat>
    <Stat label="걸린 시간" help="뒤따라 오른 날들의 걸린 시간을 짧은 것부터 줄 세웠을 때 가운데 값이에요.">
      {duration(median_delay_s)}
    </Stat>
  </div>
);

function Days({ history }: { history: EdgeHistory }) {
  const { from, to, rows, rule } = history;
  const [all, setAll] = useState(false);
  return (
    <>
      <Table label={`${from.name} 급히 오른 날의 ${to.name}`} dense className={styles.days}>
        <thead>
          <tr>
            <Th>날짜</Th>
            <Th num><Help text={`${from.name} 전날보다 오른 폭`} plain>앞 종목</Help></Th>
            <Th num><Help text={`그 뒤 ${rule.within_min}분 안에 ${to.name} 가장 많이 오른 폭`} plain>뒤 종목</Help></Th>
            <Th num>걸린 시간</Th>
            <Th num><Help text="그날 종가의 시장 등락률" plain>시장</Help></Th>
          </tr>
        </thead>
        <tbody>
          {(all ? rows : rows.slice(0, FEW)).map((r) => (
            <tr key={r.day}>
              <Td>{md(r.t)} <small>{hm(r.t)}</small></Td>
              <Td num><Change pct={r.leader_pct} digits={1} /></Td>
              <Td num>
                {r.followed ? <Change pct={r.best_pct} digits={1} />
                  : <span className={styles.missed}>{pct(r.best_pct, 1)}</span>}
              </Td>
              <Td num>{r.followed ? duration(r.delay_s) : <span className={styles.missed}>못 미침</span>}</Td>
              <Td num>{r.market_pct === null ? <small>장중</small> : <Change pct={r.market_pct} digits={1} />}</Td>
            </tr>
          ))}
        </tbody>
      </Table>
      {rows.length > FEW && (
        <Button size="s" kind="quiet" className={styles.more} onClick={() => setAll(!all)}>
          {all ? '접기' : `${rows.length - FEW}일 더 보기`}
        </Button>
      )}
    </>
  );
}

/** 센 규칙 그대로 사고파는 전략을 만들어 연다 */
function Make({ leader, follower, rule }: Pick<RecordProps, 'leader' | 'follower' | 'rule'>) {
  const navigate = useNavigate();
  const [state, setState] = useState<{ busy: boolean; error: string | null }>({ busy: false, error: null });
  async function make() {
    setState({ busy: true, error: null });
    try {
      const made = await makeStrategy(leader, follower, rule);
      navigate(`/strategies/${made.id}`);
    } catch (e) {
      setState({ busy: false, error: e instanceof Error ? e.message : String(e) });
    }
  }
  return (
    <div className={styles.make}>
      {state.error && <p role="alert">{state.error}</p>}
      <Button kind="primary" wide busy={state.busy} onClick={make}>이 관계로 전략 만들기</Button>
    </div>
  );
}

const Bones = () => (
  <div role="status" aria-label="기록을 세고 있어요">
    <Table label="기록" dense aria-hidden><tbody><SkeletonRows rows={FEW} cols={5} /></tbody></Table>
  </div>
);
