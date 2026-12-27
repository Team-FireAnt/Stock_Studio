import { useStatus } from '../../state/status';
import { Chip, Panel } from '../../ui';
import styles from './Slack.module.css';

/** 슬랙에도 알림을 보내고 있는지, 아니면 어떻게 잇는지 */
export function Slack() {
  const on = useStatus()?.slack;
  return (
    <Panel title="슬랙" actions={on !== undefined && <Chip tone={on ? 'on' : undefined}>{on ? '연결됨' : '연결 안 됨'}</Chip>}>
      {on ? (
        <p>여기에 쌓이는 알림을 슬랙으로도 보내고 있어요.</p>
      ) : (
        <>
          <p>연결하면 여기에 쌓이는 알림을 슬랙으로도 받아요.</p>
          <ol className={styles.steps}>
            <li>슬랙에서 알림을 받을 채널의 Incoming Webhook 주소를 만들어요.</li>
            <li>
              <code>demo/.env</code> 파일에 주소를 적어요.
              <pre tabIndex={0} aria-label="적을 줄">SLACK_WEBHOOK_URL=주소</pre>
            </li>
            <li>서버를 껐다가 다시 켜요.</li>
          </ol>
          <p className={styles.secret}>주소를 아는 사람은 누구나 그 채널에 글을 쓸 수 있어요. 다른 곳에 올리지 마세요.</p>
        </>
      )}
    </Panel>
  );
}
