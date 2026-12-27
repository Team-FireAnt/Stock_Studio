import { useEffect, useMemo, useRef, useState } from 'react';
import { flushSync } from 'react-dom';
import { useSearchParams } from 'react-router';
import { useApi } from '../../api/client';
import type { Graph } from '../../api/types';
import { hm } from '../../format';
import { useStock } from '../../state/stock';
import { IconButton, Loaded, Panel, Segmented, Skeleton } from '../../ui';
import { Ask } from './analysis/Ask';
import { Facts } from './analysis/Facts';
import { MIN_WIDTH } from './analysis/layout';
import { List } from './analysis/List';
import { Key, Map } from './analysis/Map';
import { drawable, firstPick, partsOf, type Parts } from './analysis/parts';
import { Relation, RelationBones } from './analysis/Relation';
import { useChanges } from './analysis/useChanges';
import { useSize } from './analysis/useSize';
import { readView, writeView, type View } from './analysis/view';
import styles from './Analysis.module.css';

/** 분석 탭: 이 종목과 이어진 것들의 그림, 고른 관계의 과거 기록, 오늘의 사실과 물어보기 */
export default function Analysis({ symbol }: { symbol: string }) {
  const graph = useApi<Graph>(`/graph/${symbol}`);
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
  const node = parts && (parts.nodes.find((n) => n.id === view.see && n !== parts.center) ?? firstPick(parts));
  // 그림에서 뺀 종목을 골랐을 때만 그림이 바뀐다. 다른 것을 고를 때는 자리를 다시 정하지 않는다
  const unfolded = graph.data?.folded.find((id) => id === node?.id);
  const drawn = useMemo(() => graph.data && partsOf(drawable(graph.data, unfolded)), [graph.data, unfolded]);
  function pick(id: string) {
    show({ see: id, swap: false });
    setAsked((n) => n + 1);
  }

  return (
    <div className={styles.board}>
      <Loaded from={graph} skeleton={<><GraphBones /><RelationBones /></>}>
        {({ at, note }) => parts && drawn && (
          <>
            <GraphPanel {...{ parts, drawn, changeOf, at, note }} picked={node?.id} onPick={pick} onReload={graph.reload} />
            <div ref={relation} className={styles.relation}>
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

interface GraphPanelProps extends Pick<Graph, 'at' | 'note'> {
  /** 모든 관계. 목록에 나온다 */
  parts: Parts;
  /** 그 가운데 그림에 그릴 것 */
  drawn: Parts;
  changeOf: ReturnType<typeof useChanges>;
  picked: string | undefined;
  onPick: (id: string) => void;
  onReload: () => void;
}

function GraphPanel({ parts, drawn, changeOf, at, note, picked, onPick, onReload }: GraphPanelProps) {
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
        {size && (map ? <Map parts={drawn} {...shown} {...size} /> : <List parts={parts} {...shown} />)}
      </div>
      <footer className={styles.foot}>
        {map && <Key edges={drawn.edges} />}
        {map && inMap !== partners && (
          <p>
            납품 관계가 있는 {partners}곳 가운데 {inMap}곳만 그렸어요.{' '}
            <button type="button" className={styles.all} onClick={showAll}>모두 보기</button>
          </p>
        )}
        <p>{note}</p>
      </footer>
    </Panel>
  );
}

const GraphBones = () => (
  <Panel title="지식 그래프" className={styles.graph}>
    <Skeleton height="100%" className={styles.bone} />
  </Panel>
);
