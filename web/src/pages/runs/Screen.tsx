import { cx, Panel, Skeleton } from '../../ui';
import styles from './Screen.module.css';

/** 처음 읽는 동안. 다 읽은 화면과 같은 자리에 같은 상자를 둔다 */
export const ScreenBones = () => (
  <>
    <Panel className={styles.headBones}><Skeleton height="100%" /></Panel>
    <div className={cx(styles.grid, styles.bones)} aria-busy>
      <Panel><Skeleton height="100%" /></Panel>
      <div className={styles.side}>
        <Panel className={styles.lights}><Skeleton height={320} /></Panel>
        <Panel><Skeleton height="100%" /></Panel>
      </div>
      <Panel><Skeleton height="100%" /></Panel>
    </div>
  </>
);
