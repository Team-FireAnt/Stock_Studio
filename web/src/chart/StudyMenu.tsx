import { useRef, useState } from 'react';
import { Button, ChipButton, Icon, IconButton, NumberField, Popover } from '../ui';
import { LINE_COLORS, newStudy, STUDIES, type ColorName, type Study, type StudyKind, type StudyParam } from './studies';
import s from './StudyMenu.module.css';

const KINDS = Object.keys(STUDIES) as StudyKind[];
const COLOR_LABEL: Record<ColorName, string> = {
  red: '빨강', blue: '파랑', green: '초록', orange: '주황', yellow: '노랑', purple: '보라', pink: '분홍', teal: '청록', gray: '회색',
};

/** 지표를 켜고 끄고, 봉 수와 색을 바꾸는 버튼. 켜 둔 목록은 useStudies 로 기억한다. */
export function StudyMenu({ studies, onChange }: { studies: Study[]; onChange: (next: Study[]) => void }) {
  const change = (next: Study) => onChange(studies.map((x) => (x.id === next.id ? next : x)));
  const free = KINDS.filter((kind) => STUDIES[kind].many || !studies.some((x) => x.kind === kind));
  const title = useRef<HTMLHeadingElement>(null);
  const stay = () => title.current?.focus({ preventScroll: true }); // 누른 버튼이 사라져서 초점을 잃는다
  return (
    <Popover label="지표" className={s.panel} trigger={(props) => <Button {...props} size="s" icon="chart">지표</Button>}>
      {studies.length > 0 && (
        <ul className={s.list}>
          {studies.map((study) => (
            <Row
              key={study.id} study={study} onChange={change}
              onRemove={() => {
                onChange(studies.filter((x) => x !== study));
                stay();
              }}
            />
          ))}
        </ul>
      )}
      <h3 ref={title} tabIndex={-1} className={s.title}>지표 더하기</h3>
      <div className={s.add}>
        {free.map((kind) => (
          <ChipButton
            key={kind} icon="plus" data-tip={STUDIES[kind].about}
            onClick={() => {
              onChange([...studies, newStudy(kind, {}, undefined, studies)]);
              if (!STUDIES[kind].many) stay();
            }}
          >
            {STUDIES[kind].label}
          </ChipButton>
        ))}
      </div>
    </Popover>
  );
}

function Row({ study, onChange, onRemove }: { study: Study; onChange: (next: Study) => void; onRemove: () => void }) {
  const [picking, setPicking] = useState(false);
  const { label, params } = STUDIES[study.kind];
  const set = (key: string) => (value: number) => onChange({ ...study, params: { ...study.params, [key]: value } });
  const only = params.length === 1 ? params[0]! : null; // 하나뿐인 값은 봉 수라서 이름 옆에 바로 둔다
  return (
    <li className={s.row}>
      <button
        type="button" className={s.color} aria-label={`${label} 색 바꾸기`} aria-expanded={picking} data-tip="색 바꾸기"
        onClick={() => setPicking(!picking)}
      >
        <i style={{ background: `var(--c-${study.color})` }} />
      </button>
      <span className={s.name}>{label}</span>
      {only && <Param info={only} label={`${label} ${only.label}`} inline value={study.params[only.key]!} onChange={set(only.key)} />}
      <IconButton icon="close" size="s" className={s.remove} label={`${label} 끄기`} onClick={onRemove} />
      {picking && (
        <div className={s.colors} role="group" aria-label={`${label} 색`}>
          {LINE_COLORS.map((color) => (
            <button
              key={color} type="button" className={s.color} aria-label={COLOR_LABEL[color]} aria-pressed={color === study.color}
              onClick={() => {
                onChange({ ...study, color });
                setPicking(false);
              }}
            >
              <i style={{ background: `var(--c-${color})` }}>{color === study.color && <Icon name="check" size={14} />}</i>
            </button>
          ))}
        </div>
      )}
      {!only && params.length > 0 && (
        <div className={s.params}>
          {params.map((p) => <Param key={p.key} info={p} label={p.label} value={study.params[p.key]!} onChange={set(p.key)} />)}
        </div>
      )}
    </li>
  );
}

interface ParamProps {
  info: StudyParam;
  label: string;
  /** 이름을 감추고 숫자 뒤에 "봉" 을 붙인다 */
  inline?: boolean;
  value: number;
  onChange: (value: number) => void;
}

/** 지우고 다시 치는 동안에는 차트를 바꾸지 않고, 쓸 수 있는 값이 되었을 때만 알린다. */
function Param({ info: { min, max, step = 1 }, label, inline = false, value, onChange }: ParamProps) {
  const [typed, setTyped] = useState<number | null>(value);
  return (
    <NumberField
      label={label} hideLabel={inline} unit={inline ? '봉' : ''} className={inline ? s.inline : undefined}
      size="s" min={min} max={max} step={step} digits={step < 1 ? 1 : 0} value={typed}
      onChange={(next) => {
        setTyped(next);
        if (next !== null && next >= min && next <= max && next !== value) onChange(next);
      }}
      onBlur={() => typed === null && setTyped(value)}
    />
  );
}
