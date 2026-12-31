import { cx } from '../ui';
import type { Light } from './lamps';
import styles from './StrategyLamp.module.css';

/** 등의 동그라미. 색만으로는 알 수 없는 사람이 있으므로 옆에 언제나 낱말을 함께 둔다 */
export const Bulb = ({ look }: Pick<Light, 'look'>) => <span aria-hidden className={cx(styles.bulb, styles[look])} />;
