import { useState } from 'react';
import type { Account } from '../../api/types';
import { signedWon, won } from '../../format';
import { reloadAccount, useAccount } from '../../state/account';
import { openSearch } from '../../state/search';
import {
  Button, ButtonLink, Change, dirClass, Empty, Loaded, Panel, Price, Skeleton, SkeletonRows, Stat, Table,
} from '../../ui';
import { splitGain } from './holdings';
import { HoldingTable } from './HoldingTable';
import styles from './HoldingsTab.module.css';
import { ResetDialog } from './ResetDialog';
import { SellDialog } from './SellDialog';
import { Shares } from './Shares';

/** 모의 계좌의 지금 모습: 금액, 보유 종목, 비중 */
export function HoldingsTab() {
  return (
    <Loaded from={{ ...useAccount(), reload: reloadAccount }} skeleton={<Bones />}>
      {(account) => <Holdings account={account} />}
    </Loaded>
  );
}

function Holdings({ account }: { account: Account }) {
  const [resetting, setResetting] = useState(false);
  const [selling, setSelling] = useState<string | null>(null);
  const some = account.positions.length > 0;
  return (
    <>
      <Panel
        title="모의 계좌"
        actions={<Button size="s" kind="quiet" onClick={() => setResetting(true)}>계좌 처음으로</Button>}
      >
        <Summary account={account} />
      </Panel>
      <div className={styles.columns} data-alone={!some || undefined}>
        <Panel title="보유 종목" flush>
          {some ? (
            <HoldingTable positions={account.positions} onSell={setSelling} />
          ) : (
            <Empty
              icon="wallet" title="아직 가진 주식이 없어요" className={styles.empty}
              text="종목을 찾아 사 보거나, 전략을 모의투자로 켜 보세요."
              action={
                <div className={styles.starts}>
                  <Button onClick={openSearch}>종목 찾기</Button>
                  <ButtonLink to="/strategies">전략 켜러 가기</ButtonLink>
                </div>
              }
            />
          )}
        </Panel>
        {some && <Shares account={account} />}
      </div>
      <SellDialog account={account} symbol={selling} onClose={() => setSelling(null)} />
      <ResetDialog account={account} open={resetting} onClose={() => setResetting(false)} />
    </>
  );
}

function Summary({ account: a }: { account: Account }) {
  const { held, sold } = splitGain(a);
  return (
    <div className={styles.summary}>
      <div>
        <p className={styles.label}>총 평가 금액</p>
        <p className={styles.total}>
          <Price value={a.equity} unit />
        </p>
        <p className={styles.gain}>
          <Change pct={a.pnl_pct} amount={a.pnl} />
          <span>{won(a.initial)}으로 시작했어요</span>
        </p>
      </div>
      <div className={styles.stats}>
        <Stat label="오늘 손익">
          <Change pct={a.day_pnl_pct} amount={a.day_pnl} />
        </Stat>
        <Stat label="평가 손익" help="지금 가격에 모두 팔았을 때의 손익이에요. 수수료와 세금을 뺀 값이에요.">
          <Gain value={held} />
        </Stat>
        <Stat label="확정 손익" help="이미 판 주식에서 얻거나 잃은 돈이에요.">
          <Gain value={sold} />
        </Stat>
        <Stat label="주식">{won(a.value)}</Stat>
        <Stat label="현금">{won(a.cash)}</Stat>
      </div>
    </div>
  );
}

const Gain = ({ value }: { value: number }) => <span className={dirClass(value)}>{signedWon(value)}</span>;

function Bones() {
  return (
    <>
      <Panel title="모의 계좌">
        <Skeleton height={100} />
      </Panel>
      <Panel title="보유 종목" flush>
        <Table label="보유 종목을 읽고 있어요">
          <tbody>
            <SkeletonRows rows={5} cols={6} />
          </tbody>
        </Table>
      </Panel>
    </>
  );
}
