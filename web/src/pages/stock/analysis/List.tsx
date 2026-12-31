import type { GraphNode } from '../../../api/types';
import { useDayName } from '../../../state/day';
import styles from './List.module.css';
import { wordId } from './coMoves';
import type { OrbitProps } from './Orbit';
import { Moved } from './Moved';
import type { Parts } from './parts';
import { noteOf, titleOf, unchecked } from './words';

/** 그림과 같은 사실을 글로 적은 목록. 좁은 화면에서는 그림 대신 이것이 나온다 */
export function List({ parts, changeOf, picked, onPick }: Pick<OrbitProps, 'parts' | 'changeOf' | 'picked' | 'onPick'>) {
  const { short } = useDayName();
  return (
    <div className={styles.list}>
      {groupsOf(parts, short).map(({ title, nodes }) => (
        <section key={title} aria-label={title}>
          <h3>{title}</h3>
          <ul>
            {nodes.map((n) => {
              const change = changeOf(n);
              return (
                <li key={n.id}>
                  <button type="button" aria-pressed={n.id === picked} onClick={() => onPick(n.id)}>
                    <span className={styles.name}>
                      {titleOf(n)}
                      <small>
                        {noteOf(parts, n)}
                        {unchecked(parts, n) && ' · 사람이 확인하지 않음'}
                      </small>
                    </span>
                    {n.kind !== 'event' && <Moved change={change} />}
                  </button>
                </li>
              );
            })}
          </ul>
        </section>
      ))}
      {parts.keywords.length > 0 && (
        <section aria-label="공시에 적힌 내용">
          <h3>공시에 적힌 내용</h3>
          <ul>
            {parts.keywords.map(({ name, contracts }) => (
              <li key={name}>
                <button type="button" aria-pressed={wordId(name) === picked} onClick={() => onPick(wordId(name))}>
                  <span className={styles.name}>{name}<small>계약 {contracts.length}건</small></span>
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

function groupsOf(
  { center, suppliers, customers, peers, themes, markets, events }: Parts, day: string,
): { title: string; nodes: GraphNode[] }[] {
  const others = [...events].flatMap(([about, nodes]) => (about === center.id ? [] : nodes));
  return [
    suppliers, customers, ...peers,
    { title: '테마', nodes: themes },
    { title: `${day}의 공시와 뉴스`, nodes: events.get(center.id) ?? [] },
    { title: '이어진 종목의 공시', nodes: others },
    { title: '시장', nodes: markets },
  ].filter((g) => g.nodes.length > 0);
}
