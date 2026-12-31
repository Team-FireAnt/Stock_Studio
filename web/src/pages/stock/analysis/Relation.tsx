import type { ReactNode } from 'react';
import { useApi } from '../../../api/client';
import type { GraphContract, GraphEdge, GraphKeyword, GraphNode, Theme } from '../../../api/types';
import { longDay, num } from '../../../format';
import { Missing } from '../../../parts/Missing';
import { risenIn } from '../../../parts/themes';
import { useIndices } from '../../../state/indices';
import { useHas } from '../../../state/status';
import { Change, Chip, Icon, Loaded, Panel, Skeleton, SkeletonRows, StockLink, Table, Td } from '../../../ui';
import { canOpen } from '../news';
import { Moved } from './Moved';
import { contractsBetween, keywordsBetween, pairWith } from './coMoves';
import { Moves } from './Moves';
import { tiesWith, type Parts, type Tie } from './parts';
import styles from './Relation.module.css';
import { noteOf, titleOf } from './words';

export interface RelationProps {
  parts: Parts;
  node: GraphNode;
  changeOf: (node: GraphNode) => number | null;
}

/** 고른 관계 하나: 무엇으로 이어졌고, 어디서 언제 확인했고, 과거에 어떻게 움직였는지 */
export function Relation(props: RelationProps) {
  const Body = { stock: Stock, theme: ThemeBody, market: MarketBody, event: EventBody }[props.node.kind];
  return (
    <Panel flush aria-label={`선택한 관계: ${titleOf(props.node)}`} className={styles.panel}>
      <Body key={props.node.id} {...props} />
    </Panel>
  );
}

const Head = ({ node, change, children }: { node: GraphNode; change?: number | null; children?: ReactNode }) => (
  <header className={styles.head}>
    {node.symbol && node.kind === 'stock' ? (
      <StockLink stock={{ symbol: node.symbol, name: node.name }} mark={36} />
    ) : (
      <h2>{titleOf(node)}</h2>
    )}
    {change !== undefined && <Moved change={change} />}
    {children}
  </header>
);

// ---- 종목 --------------------------------------------------------------------

function Stock({ parts, node, changeOf }: RelationProps) {
  const ties = tiesWith(parts, node.id);
  const keywords = keywordsBetween(parts.keywords, parts.center.id, node.id);
  const contracts = contractsBetween(parts.contracts, parts.center.id, node.id);
  return (
    <>
      <Head node={node} change={changeOf(node)} />
      <ul className={styles.ties}>
        {ties.map((tie) => <TieItem key={tie.edge.id} tie={tie} parts={parts} />)}
        {keywords.length > 0 && (
          <li className={styles.keywords} aria-label="공시에 적힌 키워드">
            {keywords.map((name) => <Chip key={name}>{name}</Chip>)}
          </li>
        )}
      </ul>
      {contracts.length > 0 && <Contracts parts={parts} contracts={contracts} />}
      <Moves center={parts.center} other={node} moves={parts.moves} pair={pairWith({ center: parts.center.id, moves: parts.moves }, node.id)} />
    </>
  );
}

function TieItem({ tie: { edge, theme }, parts }: { tie: Tie; parts: Parts }) {
  const nameOf = (id: string) => parts.nodes.find((n) => n.id === id)!.name;
  if (theme) {
    return (
      <li>
        <p>둘 다 <b>{theme.name}</b> 테마에 있어요. {nameOf(edge.from)}: {edge.label}</p>
        <Proof edge={edge} />
      </li>
    );
  }
  const body = (
    <>
      <p>
        {nameOf(edge.from)}
        <Icon name="arrow-right" size={14} label="에서" className={styles.arrow} />
        {nameOf(edge.to)}{' '}
        <b>{edge.label}</b> 납품
      </p>
      <Proof edge={edge} plain />
    </>
  );
  // 아래의 계약과 같은 카드다. 통째로 누르면 이 관계를 알린 공시가 새 창에 열린다
  return (
    <li className={styles.contract}>
      {canOpen(edge.link) ? (
        <a href={edge.link} target="_blank" rel="noreferrer" aria-label={`${nameOf(edge.from)}에서 ${nameOf(edge.to)}, ${edge.label} 납품. ${edge.source || '출처'}를 새 창에서 열기`}>
          {body}
        </a>
      ) : <div>{body}</div>}
    </li>
  );
}

/** 어디서 언제 확인했는지. 확인하지 않은 관계는 그렇다고 먼저 말한다. plain 이면 출처를 링크 없이 적는다(카드가 통째로 링크일 때) */
function Proof({ edge: { source, link, checked, since, verified, kind }, plain }: { edge: GraphEdge; plain?: boolean }) {
  const known = [since && `${since}부터 알려진 관계`, verified && checked && `${checked} 확인`].filter(Boolean);
  return (
    <div className={styles.proof}>
      {!verified && kind !== 'event' && (
        <p className={styles.open}><Icon name="info" size={14} /> 아직 사람이 확인하지 않은 관계예요</p>
      )}
      {source && (plain ? <p>출처 {source}</p> : <p>출처 <Out link={link}>{source}</Out></p>)}
      {kind !== 'event' && known.length > 0 && <p>{known.join(' · ')}</p>}
    </div>
  );
}

const Out = ({ link, children }: { link: string; children: string }) =>
  canOpen(link) ? (
    <a href={link} target="_blank" rel="noreferrer">
      {children}
      <Icon name="external" size={13} label="새 창에서 열기" />
    </a>
  ) : children;

// ---- 테마, 시장, 공시와 뉴스 --------------------------------------------------------

const THEME_EVERY = 10_000; // 구성 종목의 등락률을 다시 읽는 간격(ms). 그림의 등락률과 어긋나지 않게 한다

function ThemeBody({ parts, node, changeOf }: RelationProps) {
  const theme = useApi<Theme>(`/themes/${encodeURIComponent(node.name)}`, { every: THEME_EVERY });
  const own = parts.edges.find((e) => e.from === parts.center.id && e.to === node.id);
  const bones = <Table label={node.name} dense><tbody><SkeletonRows rows={7} cols={2} /></tbody></Table>;
  return (
    <>
      <Head node={node} change={changeOf(node)} />
      {own && (
        <ul className={styles.ties}>
          <li>
            <p>{parts.center.name}: <b>{own.label}</b></p>
            <Proof edge={own} />
          </li>
        </ul>
      )}
      <Loaded from={theme} skeleton={bones}>
        {({ note, up, total, members }) => (
          <>
            <p className={styles.about}>{`${note}. ${risenIn({ up, total })}`}</p>
            <Table label={`${node.name} 테마 종목`} dense>
              <tbody>
                {members.map((m) => (
                  <tr key={m.symbol}>
                    <Td><StockLink stock={m} mark={24} /></Td>
                    <Td num><Moved change={m.change_pct} /></Td>
                  </tr>
                ))}
              </tbody>
            </Table>
          </>
        )}
      </Loaded>
    </>
  );
}

function MarketBody({ parts, node, changeOf }: RelationProps) {
  const market = useIndices().data?.items.find((i) => node.id === `market:${i.market}`);
  const own = changeOf(parts.center);
  const known = useHas('index');
  const from = known ? ' 지수는 수집한 종목으로 계산했고 공식 지수가 아니에요.' : '';
  return (
    <>
      <Head node={node} change={known ? changeOf(node) : undefined} />
      <p className={styles.about}>{`${parts.center.name}의 상장 시장이에요.${from}`}</p>
      {market ? (
        <dl className={styles.facts}>
          <div><dt>{parts.center.name}</dt><dd><Change pct={own} /></dd></div>
          <div><dt>{node.name}</dt><dd><Change pct={market.change_pct} /></dd></div>
          <div><dt>오른 종목</dt><dd>{num(market.up)}종목</dd></div>
          <div><dt>그대로인 종목</dt><dd>{num(market.flat)}종목</dd></div>
          <div><dt>내린 종목</dt><dd>{num(market.down)}종목</dd></div>
        </dl>
      ) : known ? <div className={styles.about}><Skeleton height={160} /></div> : <Missing what="지수" />}
    </>
  );
}

function EventBody({ parts, node }: RelationProps) {
  const edge = parts.edges.find((e) => e.from === node.id);
  const stock = parts.nodes.find((n) => n.id === edge?.to);
  return (
    <>
      <Head node={node} />
      <ul className={styles.ties}>
        <li>
          <p>{noteOf(parts, node)}{node.t === null && ' · 나온 시각을 몰라요'}</p>
          {edge && <Proof edge={edge} />}
          {edge?.since && <p className={styles.proof}>{longDay(edge.since)}</p>}
        </li>
      </ul>
      {stock?.symbol && (
        <div className={styles.about}><StockLink stock={{ symbol: stock.symbol, name: stock.name }} mark={24} /></div>
      )}
      <p className={styles.about}>같은 날 있었던 일이에요. 주가와 관계가 있는지는 알 수 없어요.</p>
    </>
  );
}

/** 두 회사 사이에 살아 있는 계약 전부(#88). 위의 선에는 가장 최근 것 하나만 적혀 있다 */
function Contracts({ parts, contracts }: { parts: Parts; contracts: GraphContract[] }) {
  return (
    <section className={styles.contracts} aria-label="살아 있는 계약">
      <h3>살아 있는 계약 {contracts.length}건</h3>
      <ul>{contracts.map((c) => <ContractItem key={`${c.from} ${c.to} ${c.link} ${c.since}`} parts={parts} contract={c} />)}</ul>
    </section>
  );
}

function ContractItem({ parts, contract: c }: { parts: Parts; contract: GraphContract }) {
  const nameOf = (id: string) => parts.nodes.find((n) => n.id === id)?.name ?? id;
  const body = (
    <>
      <p>
        {nameOf(c.from)}
        <Icon name="arrow-right" size={14} label="에서" className={styles.arrow} />
        {nameOf(c.to)}{' '}
        <b>{c.content ?? '내용이 공시에 적혀 있지 않아요'}</b>
      </p>
      <p className={styles.proof}>{c.since}부터 알려짐</p>
    </>
  );
  // 계약 한 건을 통째로 누르면 공시 원문이 새 창에 열린다. 열 수 없는 주소면 글로만 둔다
  return (
    <li className={styles.contract}>
      {canOpen(c.link) ? (
        <a href={c.link} target="_blank" rel="noreferrer" aria-label={`${nameOf(c.from)}에서 ${nameOf(c.to)}, ${c.content ?? '내용 없음'}, ${c.since}부터 알려짐. 공시 원문을 새 창에서 열기`}>
          {body}
        </a>
      ) : <div>{body}</div>}
    </li>
  );
}

/** 고른 키워드 하나: 공시에 그 말이 적힌 계약들. 최근에 알려진 것부터다 */
export function WordPanel({ parts, word }: { parts: Parts; word: GraphKeyword }) {
  return (
    <Panel flush aria-label={`선택한 키워드: ${word.name}`} className={styles.panel}>
      <header className={styles.head}><h2>{word.name}</h2></header>
      <p className={styles.about}>공시에 이 내용이 적힌 계약이에요. 같은 분야라는 뜻이고, 같은 물건이라는 뜻은 아니에요.</p>
      <ul className={`${styles.ties} ${styles.cards}`}>
        {word.contracts.map((c) => <ContractItem key={`${c.from} ${c.to} ${c.link} ${c.since}`} parts={parts} contract={c} />)}
      </ul>
    </Panel>
  );
}

export const RelationBones = () => (
  <Panel flush aria-label="선택한 관계" className={styles.panel}>
    <div className={styles.bones}>
      <Skeleton width={160} height={36} />
      <Skeleton height={60} />
      <Skeleton height={48} />
      <Skeleton height={300} />
    </div>
  </Panel>
);
