import { useMemo, useState } from 'react';
import type { GraphEdge, GraphNode } from '../../../api/types';
import { cx } from '../../../ui';
import { layout, nameSize, type Layout } from './layout';
import styles from './Map.module.css';
import { Moved } from './Moved';
import { near, nodeOf, type Parts } from './parts';
import { textWidth } from './textWidth';
import { aboutOf } from './words';

export interface MapProps {
  parts: Parts;
  changeOf: (node: GraphNode) => number | null;
  /** 고른 점의 id */
  picked: string | undefined;
  onPick: (id: string) => void;
  /** 그림이 들어갈 자리 */
  width: number;
  height: number;
}

/**
 * 관계를 그린 그림. 선은 SVG 이고 점은 버튼이다. 어느 선이든 한쪽 끝의 점을 고르는 것과 같아서,
 * 선은 마우스로만 누르고 글자판과 화면 낭독기는 점만 지나간다.
 */
export function Map({ parts, changeOf, picked, onPick, width, height }: MapProps) {
  const drawn = useMemo(() => layout(parts, width, height, textWidth), [parts, width, height]);
  const [pointed, setPointed] = useState<string | null>(null);
  const lit = useMemo(() => near(parts, pointed ?? picked ?? parts.center.id), [parts, pointed, picked]);
  const point = (id: string) => ({ onPointerEnter: () => setPointed(id), onPointerLeave: () => setPointed(null) });

  const style = { width: drawn.width, height: drawn.height, zoom: drawn.zoom, '--name': `${nameSize(drawn.zoom)}px` };
  return (
    <div className={styles.map} data-pointing={pointed !== null || undefined} style={style}>
      <Lines drawn={drawn} lit={lit} point={point} onPick={(edge) => onPick(nodeOf(edge, parts.center.id))} />
      {drawn.headings.map(({ text, x, y, w, h }) => (
        <h3 key={text} className={styles.heading} style={{ left: x, top: y, width: w, height: h }}>{text}</h3>
      ))}
      {parts.nodes.map((n) => {
        const { x, y, w, h } = drawn.boxes.get(n.id)!;
        const about = n === parts.center ? '' : aboutOf(parts, n);
        const body = <Body node={n} about={about} change={changeOf(n)} low={drawn.low && n !== parts.center} />;
        const style = { left: x, top: y, width: w, height: h };
        const box = { className: cx(styles.node, lit.has(n.id) && styles.lit), style };
        if (n === parts.center) return <div key={n.id} {...box} data-center="">{body}</div>;
        return (
          <button
            key={n.id} type="button" {...box} {...point(n.id)} aria-pressed={n.id === picked} title={`${n.name}\n${about}`}
            onFocus={(e) => e.currentTarget.matches(':focus-visible') && setPointed(n.id)}
            onBlur={() => setPointed(null)} onClick={() => onPick(n.id)}
          >
            {body}
          </button>
        );
      })}
    </div>
  );
}

interface BodyProps {
  node: GraphNode;
  about: string;
  change: number | null;
  /** 등락률을 아랫줄에 적는다 */
  low: boolean;
}
function Body({ node, about, change, low }: BodyProps) {
  const moved = node.kind !== 'event' && <Moved change={change} />;
  return (
    <>
      <span className={styles.row}>
        <strong data-title={node.kind === 'event' || undefined}>{node.name}</strong>
        {!low && moved}
      </span>
      {low ? (
        <span className={styles.row}><small className="ellipsis">{about}</small>{moved}</span>
      ) : about && <small className="ellipsis">{about}</small>}
    </>
  );
}

interface LinesProps {
  drawn: Layout;
  lit: ReadonlySet<string>;
  point: (id: string) => object;
  onPick: (edge: GraphEdge) => void;
}
const Lines = ({ drawn, lit, point, onPick }: LinesProps) => (
  <svg aria-hidden className={styles.lines} width={drawn.width} height={drawn.height}>
    {/* 짚은 선을 맨 위에 그린다 */}
    {drawn.lines.toSorted((a, b) => Number(lit.has(a.edge.id)) - Number(lit.has(b.edge.id))).map(({ edge, path, head }) => (
      <g
        key={edge.id} className={cx(styles.edge, lit.has(edge.id) && styles.lit)} data-kind={edge.kind}
        data-open={!edge.verified || undefined} {...point(edge.id)} onClick={() => onPick(edge)}
      >
        <path d={path} className={styles.touch} />
        <path d={path} className={styles.line} />
        {head && <path d={head} className={styles.head} />}
      </g>
    ))}
  </svg>
);

const KINDS: { kind: GraphEdge['kind']; name: string }[] = [
  { kind: 'supplies', name: '납품' }, { kind: 'theme', name: '테마' },
  { kind: 'event', name: '공시·뉴스' }, { kind: 'market', name: '시장' },
];

/** 그림에 나온 선의 뜻만 적는다 */
export function Key({ edges }: { edges: readonly GraphEdge[] }) {
  const shown = KINDS.filter(({ kind }) => edges.some((e) => e.kind === kind));
  return (
    <ul aria-label="선의 뜻" className={styles.key}>
      {shown.map(({ kind, name }) => <Sample key={kind} kind={kind} name={name} />)}
      {edges.some((e) => !e.verified) && <Sample name="사람이 확인하지 않음" open />}
    </ul>
  );
}
const Sample = ({ kind, name, open }: { kind?: GraphEdge['kind']; name: string; open?: boolean }) => (
  <li>
    <svg aria-hidden width="26" height="10" className={styles.edge} data-kind={kind} data-open={open}>
      <path d={kind === 'supplies' ? 'M0 5H19' : 'M0 5H26'} className={styles.line} />
      {kind === 'supplies' && <path d="M26 5l-7 -4v8z" className={styles.head} />}
    </svg>
    {name}
  </li>
);
