import { Navigate, useParams } from 'react-router';
import { Page } from '../ui';
import { runPath } from './runs/path';
import { RunGate } from './runs/RunGate';

/**
 * 실행 하나의 바뀌지 않는 주소. 알림과 보유 종목이 이 주소로 가리킨다. 어느 전략의 것인지 알아내어 그 전략의 실행 상황으로
 * 옮긴다. 번호가 없으면 전략을 켜고 끄는 전략 화면으로 간다.
 */
export default function Runs() {
  const { id } = useParams();
  if (id === undefined) return <Navigate to="/strategies" replace />;
  return (
    <Page title="실행" hideTitle fill>
      <RunGate id={Number(id)} back={{ to: '/strategies', label: '전략으로 가기' }}>
        {({ view }) => <Navigate to={runPath(view.run)} replace />}
      </RunGate>
    </Page>
  );
}
