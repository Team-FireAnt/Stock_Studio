import { useApi } from '../../api/client';
import type { StockDetail, Theme } from '../../api/types';
import { risenIn } from '../../parts/themes';
import { Button, Change, cx, Loaded, Popover, SkeletonRows, StockLink, Table, Td } from '../../ui';
import styles from './Themes.module.css';

export interface ThemesProps {
  themes: StockDetail['themes'];
  /** 보고 있는 종목. 목록에서 이 줄을 눈에 띄게 한다 */
  symbol: string;
  className?: string;
}

/** 이 종목이 속한 테마. 누르면 같은 테마의 종목이 오늘 어떻게 움직였는지 보여 준다 */
export function Themes({ themes, symbol, className }: ThemesProps) {
  if (themes.length === 0) return null;
  return (
    <div className={cx(styles.themes, className)}>
      {themes.map((theme) => (
        <Popover
          key={theme.name} label={`${theme.name} 테마`} className={styles.panel}
          trigger={(props) => (
            <Button {...props} size="s" className={styles.theme}>
              {theme.name}
              <Change pct={theme.change_pct} />
            </Button>
          )}
        >
          {(close) => <Members name={theme.name} symbol={symbol} close={close} />}
        </Popover>
      ))}
    </div>
  );
}

function Members({ name, symbol, close }: { name: string; symbol: string; close: () => void }) {
  const theme = useApi<Theme>(`/themes/${encodeURIComponent(name)}`, { every: 10_000 }); // 위의 머리말과 어긋나지 않게
  return (
    <Loaded from={theme} skeleton={<Table label={name} dense><tbody><SkeletonRows rows={6} cols={2} /></tbody></Table>}>
      {({ note, up, total, members }) => (
        <>
          <h3 className={styles.title}>{name}</h3>
          <p className={styles.note}>{`${note}. ${risenIn({ up, total })}`}</p>
          <Table label={`${name} 종목`} dense className={styles.members}>
            <tbody>
              {members.map((m) => (
                <tr key={m.symbol} data-here={m.symbol === symbol || undefined}>
                  <Td onClick={close}><StockLink stock={m} mark={24} /></Td>
                  <Td num><Change pct={m.change_pct} /></Td>
                </tr>
              ))}
            </tbody>
          </Table>
        </>
      )}
    </Loaded>
  );
}
