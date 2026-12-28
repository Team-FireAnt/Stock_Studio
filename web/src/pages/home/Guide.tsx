import { Link } from 'react-router';
import { createSavedStore, useStore } from '../../state/store';
import { IconButton } from '../../ui';
import styles from './Guide.module.css';

/** 처음 온 사람에게만 보인다. 한 번 닫으면 이 브라우저에서는 다시 나오지 않는다 */
const wanted = createSavedStore('stock-studio.home.guide', true, (v): v is boolean => typeof v === 'boolean');

const STEPS = [
  { to: '/strategies', name: '전략 만들기', text: '사고팔 조건을 정해요' },
  { to: '/backtests', name: '백테스트', text: '지난 시세에서 돌려 봐요' },
  { to: '/strategies', name: '전략 켜기', text: '가짜 돈으로 사고팔아 봐요' },
];

/** 시장을 보고, 전략을 만들고, 지난 시세로 확인하고, 모의투자로 켜 보는 네 단계 */
export function Guide() {
  if (!useStore(wanted)) return null;
  return (
    <nav aria-label="처음 쓰는 순서" className={styles.guide}>
      <ol>
        <li aria-current="step" className={styles.step}>
          <i aria-hidden>1</i>
          <span><b>시장 보기</b><small>많이 움직인 종목을 봐요</small></span>
        </li>
        {STEPS.map(({ to, name, text }, i) => (
          <li key={name}>
            <Link to={to} className={styles.step}>
              <i aria-hidden>{i + 2}</i>
              <span><b>{name}</b><small>{text}</small></span>
            </Link>
          </li>
        ))}
      </ol>
      <IconButton icon="close" label="안내 그만 보기" size="s" onClick={() => wanted.set(false)} />
    </nav>
  );
}
