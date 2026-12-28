import { ButtonLink, Empty } from '../ui';

/** 수집 DB 에는 다 있으므로, 무엇인가 없다면 1분봉 파일을 읽는 중이다 */
export const ONLY_BARS = '지금 읽는 파일에는 1분봉만 들어 있어요.';

export interface MissingProps {
  /** 무엇이 없는지. "호가", "뉴스" */
  what: string;
  /** 그래서 무엇을 보여 줄 수 없는지 한 문장 */
  text?: string;
  className?: string;
}

/** 저장된 첫날의 첫 봉이 끝나기 전이라 셀 시세가 없는 자리. 09:00 전에도, 열리고 난 첫 1분에도 맞는 말이어야 한다 */
export const Unopened = ({ className }: Pick<MissingProps, 'className'>) => (
  <Empty title="아직 정규장의 시세가 없어요" text="첫 1분봉이 끝나는 09:01부터 여기에 나와요." className={className} />
);

/** 지금 읽는 시세에 들어 있지 않은 것의 자리. 지어내지 않고 없다고 적는다 */
export const Missing = ({ what, text = ONLY_BARS, className }: MissingProps) => (
  <Empty
    title={`${what} 데이터가 없어요`} text={text} className={className}
    action={<ButtonLink kind="quiet" size="s" to="/data">무엇이 들어 있는지 보기</ButtonLink>}
  />
);
