import { useEffect } from 'react';
import { useLocation, useNavigate, useRouteError } from 'react-router';
import { onReconnect, useLiveState } from '../api/live';
import { openSearch } from '../state/search';
import { useTitle } from '../state/title';
import { Button, ButtonLink, Empty, Page, Skeleton } from '../ui';
import styles from './Fallback.module.css';
import { FileError, forgetFailures } from './lazyFile';

/** 화면 파일을 받는 동안 */
export function PageBones() {
  return (
    <div role="status" aria-label="화면을 여는 중" className={styles.bones}>
      <Skeleton width={180} height={32} />
      <Skeleton height={220} className={styles.block} />
      <Skeleton height={320} className={styles.block} />
    </div>
  );
}

/** 화면을 열지 못했을 때. 상단 메뉴는 살아 있어서 다른 화면으로 갈 수 있다 */
export function PageError() {
  const error = useRouteError();
  useEffect(forgetFailures, [error]);
  return error instanceof FileError ? <Unreceived error={error} /> : <Broken error={error} />;
}

/** 화면 파일을 받지 못했을 때. 끊겨 있었으면 이어지는 대로 한 번 다시 받고, 그래도 안 되면 사람이 누르게 한다 */
function Unreceived({ error }: { error: FileError }) {
  const lost = useLiveState() !== 'open';
  const here = useLocation();
  const navigate = useNavigate();
  // 같은 주소로 다시 가면 라우터가 오류를 지우고 화면을 새로 그린다
  useEffect(() => onReconnect(() => void navigate(here, { replace: true, state: here.state })), [navigate, here]);
  if (lost) {
    return (
      <div role="alert" className={styles.center}>
        <Empty icon="warning" title="서버에 연결하지 못했어요" text="연결되면 이 화면을 다시 열어요." />
      </div>
    );
  }
  return (
    <div role="alert" className={styles.center}>
      <Empty
        icon="warning" title="이 화면의 파일을 받지 못했어요" text="다시 시도하면 새로 받아요."
        action={
          <div className={styles.actions}>
            {/* 받지 못한 파일을 브라우저가 기억하기도 해서 화면 전체를 새로 연다 */}
            <Button kind="primary" icon="refresh" onClick={() => location.reload()}>다시 시도</Button>
            <ButtonLink to="/">홈으로</ButtonLink>
          </div>
        }
      />
      <Details error={error} />
    </div>
  );
}

function Broken({ error }: { error: unknown }) {
  return (
    <div role="alert" className={styles.center}>
      <Empty
        icon="warning" title="이 화면을 그리다가 문제가 생겼어요" text="새로 고치면 대부분 풀려요. 저장한 전략과 기록은 그대로 있어요."
        action={
          <div className={styles.actions}>
            <Button kind="primary" icon="refresh" onClick={() => location.reload()}>
              새로 고치기
            </Button>
            <ButtonLink to="/">홈으로</ButtonLink>
          </div>
        }
      />
      <Details error={error} />
    </div>
  );
}

const Details = ({ error }: { error: unknown }) => (
  <details className={styles.details}>
    <summary>오류 내용</summary>
    <code>{error instanceof Error ? error.message : String(error)}</code>
  </details>
);

export function NotFound() {
  useTitle('없는 화면');
  return (
    <Page title="없는 화면" hideTitle>
      <Empty
        icon="search" title="이 주소에는 화면이 없어요" text="주소를 잘못 쳤거나, 지운 전략이나 기록일 수 있어요." className={styles.center}
        action={
          <div className={styles.actions}>
            <ButtonLink to="/" kind="primary">
              홈으로
            </ButtonLink>
            <Button icon="search" onClick={openSearch}>
              종목 찾기
            </Button>
          </div>
        }
      />
    </Page>
  );
}
