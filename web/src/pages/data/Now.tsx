import type { Pipeline } from '../../api/types';
import { duration, hms, mdhm, num } from '../../format';
import { useLink, useNow, useStatus, type Link } from '../../state/status';
import { Panel, Skeleton, Stat } from '../../ui';
import styles from './Now.module.css';

export interface NowProps {
  poll?: Pipeline['poll'];
  clients?: number;
}

/** 지금 시세가 들어오고 있는지. 고른 날과 상관없이 이 순간의 모습이다 */
export function Now({ poll, clients }: NowProps) {
  const link = useLink();
  const status = useStatus();
  const now = useNow();
  if (!status) return <Panel><Skeleton height={72} /></Panel>;
  const files = status.mode === 'sample';
  const { last_recv, lag_s } = status.feed;
  const since = last_recv === null ? null : Math.max(0, Math.round(now - last_recv));
  const { title, text } = (files && OF_FILES[link]) || SAYS[link];
  return (
    <Panel>
      <div className={styles.now}>
        <div className={styles.state} data-link={link}>
          <i aria-hidden />
          <div role="status">
            <strong>{title}</strong>
            <p>{text}</p>
          </div>
        </div>
        <div className={styles.stats}>
          <Stat label={files ? '마지막 봉이 끝난 때' : '마지막으로 받은 체결'} sub={since === null ? undefined : `${duration(since)} 전`}>
            {since !== null && since > 86_400 ? mdhm(last_recv) : hms(last_recv)}
          </Stat>
          {files ? <Stat label="시세가 있는 종목">{`${num(status.symbols)}종목`}</Stat> : (
            <>
              <Stat
                label="거래소에서 이 서버까지" help="거래소가 적은 체결 시각부터 이 서버가 읽을 때까지예요. 거래소 시각이 초 단위라 실제보다 최대 1초 길게 나와요."
              >
                {lag_s === null ? '–' : `${lag_s.toFixed(1)}초`}
              </Stat>
              <Stat
                label="새 체결을 한 번 읽는 데" sub={poll?.ms_p99 != null ? `느린 1%는 ${num(poll.ms_p99)}ms 넘게` : undefined}
                help={poll && `최근 ${num(poll.count)}번의 중간값이에요. 이 서버가 저장소에서 새 체결을 꺼내는 시간이에요.`}
              >
                {poll?.ms_p50 != null ? `${num(poll.ms_p50)}ms` : '–'}
              </Stat>
            </>
          )}
          <Stat label="이 서버에 연결된 화면">{clients === undefined ? '–' : `${num(clients)}개`}</Stat>
        </div>
      </div>
    </Panel>
  );
}

interface Say {
  title: string;
  text: string;
}
const SAYS: Record<Link, Say> = {
  live: { title: '시세가 들어오고 있어요', text: '정규장에서 30초 넘게 새 체결이 없으면 끊긴 것으로 봐요.' },
  stale: { title: '시세가 끊겼어요', text: '모의투자는 새로 사지 않고 기다려요. 수집기가 켜져 있는지 확인해 주세요.' },
  closed: { title: '지금은 장이 닫혀 있어요', text: '새 체결이 없는 것이 맞아요.' },
  ended: { title: '파일의 시세를 끝까지 보여 줬어요', text: '장이 열려 있을 때처럼 다시 보려면 서버를 ./run.sh live 로 켜 주세요.' },
  lost: { title: '서버와 연결이 끊겼어요', text: '서버가 켜져 있는지 확인해 주세요. 아래는 마지막으로 읽은 값이에요.' },
  wait: { title: '서버에 연결하고 있어요', text: '잠시만 기다려 주세요.' },
};
/** 1분봉 파일을 읽을 때 달라지는 말 */
const OF_FILES: Partial<Record<Link, Say>> = {
  live: { title: '지난 시세를 다시 보여 주고 있어요', text: '시계가 그 시각을 지날 때마다 파일의 1분봉을 하나씩 더해요.' },
  closed: { title: '지금은 거래가 없는 시간이에요', text: '파일에 이 시간의 봉이 없는 것이 맞아요.' },
};
