import type { ApiState } from '../../api/client';
import type { Theme } from '../../api/types';
import { useHas } from '../../state/status';
import { Change, Empty, Loaded, Panel, Skeleton } from '../../ui';
import { useInside, useSteady } from './steady';
import styles from './Themes.module.css';

interface ThemesProps {
  themes: ApiState<Theme[]>;
  /** 아래 표를 거르고 있는 테마 */
  chosen: string | undefined;
  /** 고른 것을 다시 누르면 undefined */
  onChoose: (name: string | undefined) => void;
}

/** 그날의 테마. 많이 오른 것부터 있고, 하나를 고르면 아래 표에 그 테마의 종목만 남는다 */
export function Themes({ themes, chosen, onChoose }: ThemesProps) {
  return (
    <Panel flush title="테마" sub="평균 등락률과 오른 종목 수" className={styles.panel}>
      <Loaded from={themes} skeleton={<Bones />}>
        {(list) => (
          list.length === 0
            ? <Empty title="등락률을 알 수 있는 테마가 없어요" />
            : <List list={list} chosen={chosen} onChoose={onChoose} />
        )}
      </Loaded>
    </Panel>
  );
}

const nameOf = (theme: Theme) => theme.name;
/** 이만큼뿐이면 한 줄에 놓는다 */
const FEW = 3;

function List({ list, chosen, onChoose }: { list: Theme[] } & Pick<ThemesProps, 'chosen' | 'onChoose'>) {
  const [held, inside] = useInside();
  const shown = useSteady(list, nameOf, held);
  return (
    <ul {...inside} className={styles.themes} data-few={shown.length <= FEW || undefined}>
      {shown.map(({ name, note, change_pct, up, total }) => (
        <li key={name}>
          <button
            type="button" aria-pressed={name === chosen} data-tip={`${name}\n${note}`}
            onClick={() => onChoose(name === chosen ? undefined : name)}
          >
            <span className={styles.name}>{name}</span>
            <Change pct={change_pct} className={styles.change} />
            <span className={styles.count}><span className="sr-only">오른 종목 </span>{up}/{total}</span>
          </button>
        </li>
      ))}
    </ul>
  );
}

/** 1분봉 파일에는 몇 종목만 들어 있어서 테마도 한 줄뿐일 때가 많다 */
function Bones() {
  const many = useHas('trades');
  return (
    <div className={styles.themes} data-few={!many || undefined}>
      {Array.from({ length: many ? 10 : FEW }, (_, i) => <Skeleton key={i} height={20} className={styles.bone} />)}
    </div>
  );
}
