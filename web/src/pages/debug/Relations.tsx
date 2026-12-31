import type { ReactNode } from 'react';
import { Link } from 'react-router';
import type { Graph, GraphEdge, GraphNode } from '../../api/types';
import { hm, mdhm, NONE } from '../../format';
import { Missing } from '../../parts/Missing';
import { NOTES } from '../../state/relations';
import { Change, Chip, cx, Empty, ErrorBox, Skeleton } from '../../ui';
import type { Paused } from './usePaused';
import s from './Relations.module.css';

/** 그때까지 알려져 있던 회사 관계, 테마, 공시. 값도 모두 그 시각의 것이다 */
export function Relations({ from: { data, fresh, error, reload } }: { from: Paused<Graph> }) {
  if (error) return <ErrorBox error={error} onRetry={reload} />;
  if (!data) {
    return <div className={s.list} aria-busy>{[0, 1, 2].map((n) => <Skeleton key={n} height={20} />)}</div>;
  }
  const nodes = new Map(data.nodes.map((n) => [n.id, n]));
  const near = data.edges.filter((e) => e.from === data.center || e.to === data.center);
  const others = (kind: GraphEdge['kind']) =>
    near.filter((e) => e.kind === kind).flatMap((edge) => {
      const node = nodes.get(edge.from === data.center ? edge.to : edge.from);
      return node ? [{ edge, node }] : [];
    });
  // 사건은 거래하는 회사의 것까지 본다. 누구의 일인지 이름을 붙인다
  const events = data.edges.filter((e) => e.kind === 'event').flatMap((edge) => {
    const node = nodes.get(edge.from);
    return node ? [{ node, owner: nodes.get(edge.to)?.name }] : [];
  });
  // 찾아봤는데 없는 것과, 모르는 종목이거나 데이터가 시작되기 전이라 모르는 것은 다르다
  if (data.note === NOTES.unknown) return <Missing what="관계" text="이 종목은 관계 데이터에 없거나, 이때는 관계 데이터가 시작되기 전이에요." />;
  if (near.length === 0) return <Empty title="그때까지 알려진 관계가 없어요" />;
  return (
    <div className={cx(s.list, !fresh && s.stale)} aria-busy={!fresh}>
      <p className={s.when}>
        {hm(data.at)}까지 알려진 관계와 사건만 보여요. 관계가 있다고 주가가 함께 움직인다는 뜻은 아니에요.
      </p>
      <dl>
        {others('supplies').map(({ edge, node }) => (
          <Row key={edge.id} name={edge.from === data.center ? '납품하는 곳' : '납품받는 곳'} node={node}>
            {edge.label} <Source edge={edge} />
          </Row>
        ))}
        {others('theme').map(({ edge, node }) => (
          <Row key={edge.id} name="테마" node={node}>
            {edge.label} <Source edge={edge} />
          </Row>
        ))}
        {others('market').map(({ edge, node }) => <Row key={edge.id} name="시장" node={node} />)}
        {events.map(({ node, owner }) => (
          <div key={node.id}>
            <dt>{node.id.startsWith('news') ? '뉴스' : '공시'}</dt>
            <dd>
              <time>{node.t === null ? '시각 모름' : mdhm(node.t)}</time>{' '}
              {node.link ? <a href={node.link} target="_blank" rel="noreferrer">{node.name}</a> : node.name}
              {owner && <small> {owner}</small>}
            </dd>
          </div>
        ))}
      </dl>
      <p className={s.when}>{data.note}</p>
    </div>
  );
}

function Row({ name, node, children }: { name: string; node: GraphNode; children?: ReactNode }) {
  return (
    <div>
      <dt>{name}</dt>
      <dd>
        {node.symbol ? <Link to={`/stock/${node.symbol}`}>{node.name}</Link> : <b>{node.name}</b>}{' '}
        {node.change_pct === null ? <span>{NONE}</span> : <Change pct={node.change_pct} />} <small>{children}</small>
      </dd>
    </div>
  );
}

const Source = ({ edge: { link, source, verified } }: { edge: GraphEdge }) => (
  <>
    {!verified && <Chip tone="warn">확인 전</Chip>}{' '}
    {link ? <a href={link} target="_blank" rel="noreferrer">{source}</a> : source}
  </>
);
