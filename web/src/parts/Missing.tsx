import { Empty } from '../ui';

/** 시세 서버가 주지 않는 것의 자리에 적는 말 */
export const NOT_GIVEN = '시세 서버가 아직 주지 않아요.';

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
export const Missing = ({ what, text = NOT_GIVEN, className }: MissingProps) => (
  <Empty title={`${what} 데이터가 없어요`} text={text} className={className} />
);
