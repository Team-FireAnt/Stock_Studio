import { useParams } from 'react-router';
import { Page } from '../../../ui';
import { NewReplay } from './NewReplay';
import { Player } from './Player';

/** 하루 재생. 지난 하루를 시간 순서대로 다시 보면서 전략이 언제 무엇을 판단하는지 본다. 번호가 없으면 새로 시작하는 화면이다 */
export default function Replays() {
  const { run } = useParams();
  if (run === undefined) return <NewReplay />;
  return (
    <Page title="하루 재생" hideTitle fill>
      <Player key={run} id={Number(run)} />
    </Page>
  );
}
