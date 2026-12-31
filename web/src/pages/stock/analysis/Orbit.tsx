import { useMemo, useState, type KeyboardEvent } from 'react';
import type { GraphNode } from '../../../api/types';
import { wordId } from './coMoves';
import { centerLabel, nameY, orbitOf } from './ring';
import styles from './Orbit.module.css';
import type { Parts } from './parts';

export interface OrbitProps {
  parts: Parts;
  changeOf: (node: GraphNode) => number | null;
  /** 고른 회사나 키워드의 id */
  picked: string | undefined;
  onPick: (id: string) => void;
  /** 회사를 누르면 그 회사를 가운데에 둔 그래프로 바꾼다 */
  onOpen: (node: GraphNode) => void;
  /** 그림이 들어갈 자리 */
  width: number;
  height: number;
}

/** 글자 한 줄이 놓이는 상자의 폭. 이 안에서 가운데로 맞춘다 */
const LABEL = 200;
/** 가장 낮은 그림의 높이. 자리가 이보다 낮으면 칸 안에서 스크롤한다 */
const MIN_HEIGHT = 420;

/**
 * 관계를 그린 그림. 가운데 회사의 둘레에 납품으로 이어진 회사를 놓고, 공시에 적힌 말을 작은 원으로 잇는다.
 * 회사 동그라미의 크기는 하루 등락률이 가운데 회사와 비슷했던 정도다.
 * 선을 누르면 옆 칸에 그 두 회사의 관계와 살아 있는 계약이 나오고, 회사를 누르면 그 회사를 가운데에 둔 그래프로 바뀌고, 작은 원에 마우스를 올리면 키워드가 보이고 누르면 그 계약들이 나온다.
 */
export function Orbit({ parts, picked, onPick, onOpen, width, height }: OrbitProps) {
  const drawn = useMemo(() => orbitOf(parts, width, Math.max(MIN_HEIGHT, height)), [parts, width, height]);
  const [shown, setShown] = useState<string | null>(null);
  const pressed = (act: () => void) => ({
    tabIndex: 0, onClick: act,
    onKeyDown: (e: KeyboardEvent) => {
      if (e.key !== 'Enter' && e.key !== ' ') return;
      e.preventDefault();
      act();
    },
  });
  const named = drawn.words.find((w) => w.name === shown);
  const inside = centerLabel(parts.center.name, drawn.center.r);
  // 글자는 SVG 안에 그리지 않고 그 위에 일반 글자로 올린다. SVG 의 글자는 브라우저에 따라 번져 보인다
  const label = (x: number, top: number) => ({ left: x - LABEL / 2, top, width: LABEL });
  return (
    <div className={styles.orbit} style={{ width: drawn.width, height: drawn.height }}>
    <svg width={drawn.width} height={drawn.height} role="group" aria-label="관계 그래프">
      <g aria-hidden>
        {drawn.words.flatMap((w) => w.of.map((p) => (
          <line key={`${w.name} ${p.node.id}`} className={styles.thread} data-on={w.name === shown || undefined} x1={w.x} y1={w.y} x2={p.x} y2={p.y} />
        )))}
      </g>
      {drawn.arrows.map(({ id, partner: p, line: [x1, y1, x2, y2], head }) => {
        const [from, to] = p.sells ? [p.node.name, parts.center.name] : [parts.center.name, p.node.name];
        return (
          <g
            key={id} className={styles.arrow} role="button" aria-pressed={p.node.id === picked}
            aria-label={`${from}에서 ${to}로 가는 납품 선. 두 회사의 관계와 살아 있는 계약 보기`}
            {...pressed(() => onPick(p.node.id))}
          >
            <line className={styles.reach} {...{ x1, y1, x2, y2 }} />
            <line {...{ x1, y1, x2, y2 }} />
            <polygon points={head} />
          </g>
        );
      })}
      {drawn.words.map((w) => (
        <circle
          key={w.name} className={styles.word} cx={w.x} cy={w.y} r={w.r}
          role="button" aria-label={`${w.name}, 공시에 적힌 내용`} aria-pressed={wordId(w.name) === picked}
          {...pressed(() => onPick(wordId(w.name)))}
          onPointerEnter={() => setShown(w.name)} onPointerLeave={() => setShown(null)}
          onFocus={() => setShown(w.name)} onBlur={() => setShown(null)}
        />
      ))}
      <circle className={styles.center} cx={drawn.center.x} cy={drawn.center.y} r={drawn.center.r} />
      {drawn.partners.map((p) => (
        <g
          key={p.node.id} className={styles.company} role="button"
          aria-label={`${p.node.name}, ${p.sells ? '납품하는 회사' : '납품받는 회사'}. 이 회사의 지식 그래프 보기`}
          {...pressed(() => onOpen(p.node))}
        >
          <circle className={styles.shape} cx={p.x} cy={p.y} r={p.r} data-unknown={p.score === null || undefined} />
        </g>
      ))}
    </svg>
      <span
        aria-hidden className={styles.centerName}
        style={{ left: drawn.center.x - inside.side / 2, top: drawn.center.y - drawn.center.r, width: inside.side, height: drawn.center.r * 2, fontSize: inside.font }}
      >
        {parts.center.name}
      </span>
      {drawn.partners.map((p) => (
        <span key={p.node.id} aria-hidden className={styles.name} style={label(p.x, nameY(p) - 14)} onClick={() => onOpen(p.node)}>
          <b>{p.node.name}</b>
        </span>
      ))}
      {named && (
        <span aria-hidden className={styles.tip} style={label(Math.min(drawn.width - LABEL / 2, Math.max(LABEL / 2, named.x)), named.y - named.r - 32 < 4 ? named.y + named.r + 8 : named.y - named.r - 32)}>
          <b>{named.name}</b>
        </span>
      )}
    </div>
  );
}

/** 그림의 모양이 뜻하는 것 */
export const Key = () => (
  <ul aria-label="그림의 뜻" className={styles.key}>
    <li>동그라미가 클수록 하루 등락률이 가운데 회사와 비슷했음</li>
    <li>점선 동그라미: 아직 모름</li>
    <li>화살표: 납품하는 방향. 누르면 두 회사의 계약이 나와요</li>
    <li>작은 원: 공시에 적힌 납품 내용. 마우스를 올리면 보여요</li>
    <li>회사를 누르면 그 회사의 지식 그래프로 바뀌어요</li>
  </ul>
);
