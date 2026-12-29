import { won } from '../../format';
import { Icon, Meter, Popover } from '../../ui';
import type { Room } from './order';
import styles from './Limits.module.css';

const NAMES: Partial<Record<Room['id'], string>> = {
  loss: '오늘 잃은 금액', order: '주문 한 건', day: '오늘 산 금액', weight: '이 종목에 넣은 금액',
};

/** 거래 헌법의 한도를 얼마나 썼는지. 넘는 주문은 서버가 막는다 */
export function Limits({ rooms }: { rooms: Room[] }) {
  return (
    <Popover
      label="거래 헌법의 남은 한도" align="end" className={styles.panel}
      trigger={(props) => (
        <button type="button" {...props} className={styles.open}>
          거래 헌법
          <Icon name="info" size={14} />
        </button>
      )}
    >
      <h3 className={styles.title}>거래 헌법의 남은 한도</h3>
      <p className={styles.note}>내가 정해 둔 한도를 넘는 매수 주문은 막혀요. 팔 때는 막지 않아요.</p>
      <div className={styles.rooms}>
        {rooms.map(({ id, limit, used = 0 }) =>
          limit === undefined ? null : id === 'order' ? (
            <p key={id} className={styles.each}><span>{NAMES[id]}</span><strong>{`${won(limit)}까지`}</strong></p>
          ) : (
            <Meter
              key={id} label={NAMES[id]!} value={used} max={limit} tone={used >= limit ? 'bad' : undefined}
              text={`${won(used)} / ${won(limit)}`}
            />
          ),
        )}
      </div>
    </Popover>
  );
}
