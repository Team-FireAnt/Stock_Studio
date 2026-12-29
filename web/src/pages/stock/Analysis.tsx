import { useEffect, useMemo, useRef, useState } from 'react';
import { flushSync } from 'react-dom';
import { useSearchParams } from 'react-router';
import type { Graph } from '../../api/types';
import { hm } from '../../format';
import { useRelations } from '../../state/relations';
import { useStock } from '../../state/stock';
import { IconButton, Loaded, Panel, Segmented, Skeleton } from '../../ui';
import { Ask } from './analysis/Ask';
import { Facts } from './analysis/Facts';
import { wordId } from './analysis/coMoves';
import { List } from './analysis/List';
import { MIN_WIDTH } from './analysis/ring';
import { Key, Orbit } from './analysis/Orbit';
import { drawable, firstPick, partsOf, type Parts } from './analysis/parts';
import { Relation, RelationBones, WordPanel } from './analysis/Relation';
import { useChanges } from './analysis/useChanges';
import { useSize } from './analysis/useSize';
import { firstTrail, here, moved, opened, type Trail } from './analysis/trail';
import { readView, writeView, type View } from './analysis/view';
import styles from './Analysis.module.css';

/** 분석 탭: 이 종목과 이어진 것들의 그림, 고른 관계의 과거 기록, 오늘의 사실과 물어보기 */
export default function Analysis({ symbol }: { symbol: string }) {
  // 그림의 회사를 누르면 종목 화면은 그대로 두고 지식 그래프의 가운데만 바꾼다. 지나온 가운데를 기억해 앞뒤로 오간다.
  // 주소에 적지 않으므로 탭을 떠났다가 돌아오면 이 종목의 그래프부터 다시 보인다
  const [walked, setWalked] = useState<Trail>(() => firstTrail(symbol));
  const trail = walked.home === symbol ? walked : firstTrail(symbol);
  const graph = useRelations(here(trail));
  const stock = useStock(symbol).data;
  const [params, setParams] = useSearchParams();
  const view = readView(params);
  const show = (next: Partial<View>) =>
    setParams(writeView({ ...view, ...next }), { replace: true, preventScrollReset: true });
  const changeOf = useChanges(graph.data, stock);
  const relation = useRef<HTMLDivElement>(null);
  const [asked, setAsked] = useState(0);
  // 한 줄로 쌓인 화면에서는 고른 관계가 목록 아래에 있다
  useEffect(() => {
    const box = relation.current;
    if (asked && box && box.getBoundingClientRect().top > innerHeight * 0.6) box.scrollIntoView({ behavior: 'smooth' });
  }, [asked]);

  const parts = useMemo(() => graph.data && partsOf(graph.data), [graph.data]); // 가격이 바뀔 때마다 자리를 다시 정하지 않는다
  // 고른 것이 공시에 적힌 키워드면 회사 대신 그 키워드의 계약을 보여 준다
  const word = parts?.keywords.find((k) => wordId(k.name) === view.see);
  const node = parts && !word ? parts.nodes.find((n) => n.id === view.see && n !== parts.center) ?? firstPick(parts) : undefined;
  // 그림에서 뺀 종목을 골랐을 때만 그림이 바뀐다. 다른 것을 고를 때는 자리를 다시 정하지 않는다
  const unfolded = graph.data?.folded.find((id) => id === node?.id);
  const drawn = useMemo(() => graph.data && partsOf(drawable(graph.data, unfolded)), [graph.data, unfolded]);
  // 가운데를 옮기면 떠나온 회사를 골라 두어 두 회사의 관계가 이어서 보인다
  function walk(next: Trail) {
    setWalked(next);
    show({ see: here(trail), swap: false });
  }
  function pick(id: string) {
    show({ see: id, swap: false });
    setAsked((n) => n + 1);
  }

  return (
    <div className={styles.board}>
      <nav className={styles.walk} aria-label="지나온 지식 그래프">
        <IconButton icon="chevron-left" size="s" label="앞에 본 지식 그래프" disabled={trail.at === 0} onClick={() => walk(moved(trail, -1))} />
        <IconButton icon="chevron-right" size="s" label="다음에 본 지식 그래프" disabled={trail.at === trail.seen.length - 1} onClick={() => walk(moved(trail, 1))} />
      </nav>
      <Loaded from={graph} skeleton={<><GraphBones /><RelationBones /></>}>
        {({ at, note }) => parts && drawn && (
          <>
            <GraphPanel {...{ parts, drawn, changeOf, at, note }} picked={word ? wordId(word.name) : node?.id} onPick={pick} onOpen={(to) => walk(opened(trail, to.id))} onReload={graph.reload} />
            <div ref={relation} className={styles.relation}>
              {word && <WordPanel parts={parts} word={word} />}
              {node && <Relation {...{ parts, node, changeOf, view }} onView={show} />}
            </div>
          </>
        )}
      </Loaded>
      <div className={styles.side}>
        <Facts stock={stock} />
        <Ask
          key={symbol} symbol={symbol} name={stock?.name ?? '이 종목'}
          other={node?.kind === 'stock' ? node.name : undefined}
        />
      </div>
    </div>
  );
}

/** 서버가 #88 의 keywords, co_movement 칸을 주지 않을 때 그림 아래에 적는 말 */
const NO_DETAILS = '시세 서버가 공시의 키워드와 함께 움직인 기록을 주지 않아서 납품 관계만 그렸어요. 동그라미가 모두 점선인 것은 그래서예요.';

interface GraphPanelProps extends Pick<Graph, 'at' | 'note'> {
  /** 모든 관계. 목록에 나온다 */
  parts: Parts;
  /** 그 가운데 그림에 그릴 것 */
  drawn: Parts;
  changeOf: ReturnType<typeof useChanges>;
  picked: string | undefined;
  onPick: (id: string) => void;
  onOpen: (node: Graph['nodes'][number]) => void;
  onReload: () => void;
}

function GraphPanel({ parts, drawn, changeOf, at, note, picked, onPick, onOpen, onReload }: GraphPanelProps) {
  const [box, size] = useSize<HTMLDivElement>();
  const [wanted, setWanted] = useState<'map' | 'list'>('map');
  const room = size !== null && size.width >= MIN_WIDTH;
  const map = room && wanted === 'map';
  const shown = { changeOf, picked, onPick };
  /** 누른 버튼이 그림과 함께 사라지므로, 초점을 목록의 첫 줄로 옮긴다 */
  function showAll() {
    flushSync(() => setWanted('list'));
    box.current?.querySelector('button')?.focus();
  }
  const [partners, inMap] = [parts, drawn].map((p) => p.suppliers.nodes.length + p.customers.nodes.length);
  return (
    <Panel
      title="지식 그래프" sub={`${hm(at)}까지 알려진 관계`} className={styles.graph}
      actions={
        <>
          <IconButton icon="refresh" size="s" label="관계 다시 읽기" onClick={onReload} />
          {room && (
            <Segmented
              label="보는 모양" size="s" value={wanted} onChange={setWanted}
              options={[{ value: 'map', label: '그림' }, { value: 'list', label: '목록' }]}
            />
          )}
        </>
      }
    >
      <div ref={box} className={styles.canvas}>
        {size && (map ? <Orbit parts={drawn} {...shown} onOpen={onOpen} {...size} /> : <List parts={parts} {...shown} />)}
      </div>
      <footer className={styles.foot}>
        {map && <Key />}
        {map && inMap !== partners && (
          <p>
            납품 관계가 있는 {partners}곳 가운데 {inMap}곳만 그렸어요.{' '}
            <button type="button" className={styles.all} onClick={showAll}>모두 보기</button>
          </p>
        )}
        <p>{note}</p>
        {parts.moves === undefined && parts.edges.length > 0 && <p>{NO_DETAILS}</p>}
      </footer>
    </Panel>
  );
}

const GraphBones = () => (
  <Panel title="지식 그래프" className={styles.graph}>
    <Skeleton height="100%" className={styles.bone} />
  </Panel>
);
