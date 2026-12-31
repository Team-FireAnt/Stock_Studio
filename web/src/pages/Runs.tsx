import { Navigate, useNavigate, useParams } from 'react-router';
import { kindWord, type LiveKind } from '../api/liveStrategy';
import { live, useLive, type LiveEntry } from '../state/liveStrategies';
import { ButtonLink, Empty, ErrorBox, Page, Panel, Tabs } from '../ui';
import { LiveScreen } from './runs/LiveScreen';
import { ScreenBones } from './runs/Screen';
import styles from './strategies/Live.module.css';

const isKind = (v: string | undefined): v is LiveKind => v === 'trade' || v === 'chart';

/** 누가 켠 것인지 모르면 이름도 모른다 */
const nameOf = (entry: LiveEntry) => entry.owner?.name ?? '다른 곳에서 켠 전략';

/**
 * 시세 서버에 켜 둔 전략 모두(#115). 매매 전략 하나와 차트 전략 하나까지 있고, /runs/trade 와 /runs/chart 로 골라 본다.
 * 서버에는 로그인이 없어서 다른 브라우저에서 켠 것도 여기에 보인다.
 */
export default function Runs() {
  const { id } = useParams();
  const navigate = useNavigate();
  const board = useLive();
  const entries = board.entries;
  const shown = entries?.find((e) => e.kind === id) ?? entries?.[0];
  if (id !== undefined && !isKind(id)) return <Navigate to="/runs" replace />; // 예전 주소의 번호는 가리키는 것이 없다
  return (
    <Page title="실행 상황" hideTitle fill>
      <div className={styles.live}>
        {!entries ? (
          board.error ? <Panel><ErrorBox error={board.error} onRetry={live.restore} /></Panel> : <ScreenBones />
        ) : !shown ? (
          <Panel>
            <Empty
              icon="play" title="켜 둔 전략이 없어요" text="전략 화면의 실행 상황에서 종목과 금액을 적고 켤 수 있어요."
              action={<ButtonLink to="/strategies" kind="primary">전략으로 가기</ButtonLink>}
            />
          </Panel>
        ) : (
          <>
            {entries.length > 1 && (
              <Tabs
                label="볼 전략" className={styles.pick} value={shown.kind} onChange={(kind) => navigate(`/runs/${kind}`, { replace: true })}
                tabs={entries.map((e) => ({ value: e.kind, label: `${kindWord(e.kind)} · ${nameOf(e)}` }))}
              />
            )}
            <LiveScreen
              key={shown.id} entry={shown} title={nameOf(shown)}
              actions={shown.owner && <ButtonLink size="s" to={`/strategies/${shown.owner.id}/live`}>전략에서 보기</ButtonLink>}
            />
          </>
        )}
      </div>
    </Page>
  );
}
