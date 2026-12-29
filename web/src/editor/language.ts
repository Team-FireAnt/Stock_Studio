import { StreamLanguage, type StringStream } from '@codemirror/language';
import { Tag } from '@lezer/highlight';

/**
 * Alchemy 코드에 색을 입히는 작은 토크나이저. 문법을 검사하지는 않는다. 그 일은 시세 서버의 컴파일러가 한다.
 * 낱말은 언어 팀의 컴파일러(alchemy/vm/src/compiler)가 아는 것을 따른다.
 */

/** 낱말의 종류. 색은 CodeEditor.module.css 가 정한다 */
export const kinds = {
  keyword: Tag.define(), // on, if, and, guard …
  field: Tag.define(), // close, volume, leader, .suppliers …
  call: Tag.define(), // sma(…), candle(…)
  action: Tag.define(), // buy(…), plot(…), panel(…)
  defined: Tag.define(), // trigger = … 처럼 이름을 만드는 자리
  param: Tag.define(), // guard 안의 stop_loss
  atom: Tag.define(), // true, false
  number: Tag.define(),
  unit: Tag.define(), // 원 주 만 억 % m
  string: Tag.define(),
  comment: Tag.define(),
  invalid: Tag.define(), // 10shares, 3KRW 처럼 없는 단위
};
type Kind = keyof typeof kinds;

const names = (text: string) => new Set(text.split(' '));
const RESERVED = names('on signal and or not if guard');
const FIELDS = names(
  'open high low close volume traded_value bar_open_time bar_close_time prev_day_close reference_price ' +
    'change_from_prev_close_pct day_open day_high day_low day_volume day_traded_value stock leader position market',
);
const ACTIONS = names('buy sell plot marker hline panel');

const NAME = /^[\p{XID_Start}_]\p{XID_Continue}*/u;
const NUMBER = /^(?:0|[1-9]\d*)(?:\.\d+)?/;
/** 숫자 바로 뒤에 붙는 단위. 10주, 80000원, 1억, 100만원, 3%, 1m */
const UNIT = /^(?:(?:천만|천|만|억)[원주]?|[원주]|%|m)(?![\p{XID_Continue}])/u;

/** 바로 앞 낱말. start 는 문장의 첫머리, value 는 값 하나가 끝난 자리다 */
type Before = 'start' | 'value' | 'number' | 'dot' | 'on' | 'signal' | 'other';
interface State {
  before: Before;
  /** 아직 닫지 않은 괄호들. "{(" */
  open: string;
  /** guard { … } 안인지 */
  guard: boolean;
  /** 이 코드가 만든 이름. 언어가 아는 이름과 같아도 변수로 본다 */
  mine: string[];
}

/** 다음 낱말을 위해 자리를 적어 두고 종류를 그대로 돌려준다 */
type Is = (kind: Kind | null, before: Before) => Kind | null;

function token(stream: StringStream, state: State): Kind | null {
  // 소괄호와 대괄호 안의 줄바꿈은 공백이고, 밖의 줄바꿈은 문장을 끝낸다
  if (stream.sol() && !/[([]$/.test(state.open)) state.before = 'start';
  const is: Is = (kind, before) => {
    state.before = before;
    return kind;
  };
  if (stream.eatSpace()) return is(null, state.before === 'number' ? 'value' : state.before);
  if (stream.match('//')) {
    stream.skipToEnd();
    return 'comment';
  }
  if (stream.match(/^"(?:[^"\\]|\\.)*"?/)) return is('string', 'value');
  if (state.before === 'number') {
    if (stream.match(UNIT)) return is('unit', 'value');
    if (stream.match(/^[\p{XID_Continue}%]+/u)) return is('invalid', 'value');
  }
  if (stream.match(NUMBER)) return is('number', 'number');
  const name = stream.match(NAME);
  if (name) return word((name as RegExpMatchArray)[0], stream, state, is);
  return symbol(stream.next()!, state);
}

function word(name: string, stream: StringStream, state: State, is: Is): Kind | null {
  const { before } = state;
  const next = (pattern: RegExp) => stream.match(pattern, false) !== null;
  const defines = next(/^\s*=(?!=)/);
  const calls = next(/^\s*\(/);

  if (before === 'dot') return is('field', 'value');
  if (name === 'true' || name === 'false') return is('atom', 'value');
  if (state.guard && defines) return is('param', 'value'); // stop_loss
  if (RESERVED.has(name)) {
    if (name === 'guard') state.guard = true;
    return is('keyword', name === 'on' || name === 'signal' ? name : 'other');
  }
  if (before === 'on') return is('call', 'value'); // candle
  if (before === 'signal' || (before === 'start' && defines)) {
    state.mine.push(name);
    return is('defined', 'value');
  }
  if (calls) return is(ACTIONS.has(name) ? 'action' : 'call', 'value');
  return is(FIELDS.has(name) && !state.mine.includes(name) ? 'field' : null, 'value');
}

function symbol(ch: string, state: State): null {
  if ('([{'.includes(ch)) {
    state.open += ch;
    state.before = ch === '{' ? 'start' : 'other';
  } else if (ch === '}') {
    state.guard = false;
    // 문장을 닫는 } 는 아직 안 닫은 소괄호도 끝낸다. 괄호를 쓰는 동안 아랫줄의 색까지 바뀌지 않게 한다
    state.open = state.open.slice(0, Math.max(0, state.open.lastIndexOf('{')));
    state.before = 'other';
  } else if (ch === ')' || ch === ']') {
    state.open = state.open.replace(/[([]$/, '');
    state.before = 'value';
  } else {
    state.before = ch === '.' ? 'dot' : 'other';
  }
  return null;
}

export const alchemy = StreamLanguage.define<State>({
  name: 'alchemy',
  startState: () => ({ before: 'start', open: '', guard: false, mine: [] }),
  token,
  tokenTable: kinds,
  indent: (state, after, cx) => Math.max(0, state.open.length - (/^[)\]}]/.test(after) ? 1 : 0)) * cx.unit,
  languageData: {
    commentTokens: { line: '//' },
    closeBrackets: { brackets: ['(', '[', '{', '"'] },
    indentOnInput: /^\s*[)\]}]$/,
  },
});
