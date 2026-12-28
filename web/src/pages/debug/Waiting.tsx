import { Desk, Panel, Skeleton, useDesk } from '../../ui';
import { DEBUG } from './desk';
import s from './Waiting.module.css';

const bone = <Panel><Skeleton height="100%" className={s.bone} /></Panel>;

/** 서버가 그날을 다시 돌리는 동안의 자리. 길면 몇 초가 걸리므로 무엇을 기다리는지도 말한다 */
export const Waiting = () => (
  <>
    <Panel className={s.top}>
      <p role="status">그날의 시세로 전략을 처음부터 다시 돌리고 있어요.</p>
      <Skeleton height={72} />
    </Panel>
    <Desk desk={useDesk(DEBUG)} still panels={{ charts: bone, lights: bone, book: bone, ticks: bone, more: bone }} />
  </>
);
