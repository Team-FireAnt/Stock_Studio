import type { Pipeline, Status } from '../../api/types';
import { hm, num, short } from '../../format';
import { useStatus } from '../../state/status';
import { Panel, StockLink, Table, Td, Th } from '../../ui';
import styles from './Files.module.css';
import { bytes, holesIn } from './quality';

/** 1분봉 파일을 읽을 때의 기록: 종목마다 무엇이 얼마나 담겨 있고, 무엇이 없는지 */
export function Files({ data: { day, days, files, bars } }: { data: Pipeline }) {
  return (
    <>
      <Panel title="종목마다 담긴 1분봉" sub="지금까지 끝난 봉만 세요" flush>
        <Table dense label="종목마다 담긴 1분봉" className={styles.bars}>
          <thead>
            <tr>
              <Th>종목</Th><Th num>장 시작 전</Th><Th num>정규장</Th><Th num>장 마감 뒤</Th>
              <Th num>처음~마지막</Th><Th num>봉이 없는 시간</Th><Th num>거래량</Th><Th num>거래대금</Th>
            </tr>
          </thead>
          <tbody>
            {bars.map((row) => {
              const holes = holesIn(row, day);
              return (
                <tr key={row.symbol}>
                  <Td><StockLink stock={row} mark={0} /></Td>
                  <Td num>{num(row.pre)}개</Td>
                  <Td num>{num(row.regular)}개</Td>
                  <Td num>{num(row.after)}개</Td>
                  <Td num>{hm(row.first)}~{hm(row.last + 60)}</Td>
                  <Td num>{holes.length ? holes.map((h) => `${hm(h.from)}~${hm(h.to)}`).join(', ') : '없음'}</Td>
                  <Td num>{num(row.volume)}주</Td>
                  <Td num>{short(row.value)}원</Td>
                </tr>
              );
            })}
          </tbody>
        </Table>
        <p className={styles.note}>
          08:50~09:00, 15:20~15:30, 15:31~15:40에는 원래 거래가 없어서, 봉이 없는 시간으로 세지 않아요. 거래량과 거래대금은 장 시작 전과
          마감 뒤까지 더한 값이고, 다른 화면은 정규장만 세요.
        </p>
      </Panel>
      <div className={styles.columns}>
        <Absent days={days.length} />
        <Panel title="읽은 파일" flush>
          <Table dense label="읽은 파일">
            <thead><tr><Th>파일</Th><Th num>1분봉</Th><Th num>크기</Th></tr></thead>
            <tbody>
              {files.map((f) => (
                <tr key={f.name}><Td className={styles.file}>{f.name}</Td><Td num>{num(f.bars)}개</Td><Td num>{bytes(f.bytes)}</Td></tr>
              ))}
            </tbody>
          </Table>
          <p className={styles.note}>
            이름에 candles가 들어간 같은 모양의 .jsonl 파일을 이 폴더에 더 넣고 서버를 다시 켜면 함께 읽어요.
          </p>
        </Panel>
      </div>
    </>
  );
}

const PARTS: Record<keyof Status['has'], { name: string; so: string }> = {
  book: { name: '호가', so: '호가창의 잔량. 가격과 현재가, 고가, 저가는 그대로 보여요' },
  trades: { name: '체결 하나하나', so: '체결강도, 가격대별 거래량, 큰 체결, 틱 차트' },
  index: { name: '코스피와 코스닥', so: '홈의 시장 흐름, 차트의 지수 비교. 지수를 보는 전략은 사지 않아요' },
  news: { name: '뉴스', so: '종목의 뉴스와 함께 있던 일' },
  filings: { name: '공시와 재무', so: '종목의 공시, 재무제표, 배당' },
};

/** 파일에 없어서 비어 있는 것. 까닭을 한곳에 모아 둔다 */
function Absent({ days }: { days: number }) {
  const has = useStatus()?.has;
  const parts = (Object.keys(PARTS) as (keyof Status['has'])[]).filter((key) => has?.[key] === false).map((key) => PARTS[key]);
  if (days === 1) parts.push({ name: '앞선 거래일', so: '평소와 견준 거래량, 거래량 급증 순위' });
  if (parts.length === 0) return null;
  return (
    <Panel title="파일에 없는 것" sub="지어내지 않고 비워 둬요" flush>
      <Table dense label="파일에 없는 것">
        <thead><tr><Th>없는 것</Th><Th>그래서 볼 수 없는 것</Th></tr></thead>
        <tbody>
          {parts.map(({ name, so }) => <tr key={name}><Td className={styles.name}>{name}</Td><Td className={styles.so}>{so}</Td></tr>)}
        </tbody>
      </Table>
    </Panel>
  );
}
