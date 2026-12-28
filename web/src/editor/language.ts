import { StreamLanguage, type StringStream } from '@codemirror/language';
import { Tag } from '@lezer/highlight';

/**
 * Alchemy 코드에 색을 입히는 작은 토크나이저. 문법을 검사하지는 않는다. 그 일은 서버의 컴파일러가 한다.
 *
 * `strategy guard fn if where` 는 자리로 구별하는 낱말이다(Demo 브랜치의 demo/docs/alchemy.md). 같은 글자라도 변수 이름으로 쓴 자리에서는
 * 색을 입히지 않아야 해서, 바로 앞 낱말과 뒤에 오는 기호를 함께 본다.
 */

/** 낱말의 종류. 색은 CodeEditor.module.css 가 정한다 */
export const kinds = {
  keyword: Tag.define(), // on, if, and, strategy …
  field: Tag.define(), // close, volume, kospi, .suppliers …
  call: Tag.define(), // sma(…), stock(…), 직접 만든 함수
  action: Tag.define(), // buy(…), stop_loss(…), highlight(…)
  defined: Tag.define(), // trigger = … 처럼 이름을 만드는 자리
  param: Tag.define(), // max_slip=, daily_loss_limit
  atom: Tag.define(), // true, color=yellow, if_unfilled=reprice
  number: Tag.define(),
  unit: Tag.define(), // KRW shares % m
  string: Tag.define(),
  comment: Tag.define(),
  invalid: Tag.define(), // 10주, 3krw, 005930
};
type Kind = keyof typeof kinds;

const names = (text: string) => new Set(text.split(' '));
const RESERVED = names('on signal and or not true false');
const FIELDS = names(
  'open high low close volume traded_value bar_open_time bar_close_time prev_day_close reference_price ' +
    'change_from_prev_close_pct day_open day_high day_low day_volume day_traded_value vwap ' +
    'upper_limit_price lower_limit_price stock market kospi kosdaq',
);
const ACTIONS = names('buy sell take_profit stop_loss max_hold plot hline highlight mark alert');

const NAME = /^[\p{XID_Start}_]\p{XID_Continue}*/u;
/** 단위까지 붙여 읽었을 때 올바른 숫자. 단위는 다음 낱말로 따로 읽는다 */
const NUMBER = /^(?:0|[1-9]\d*)(?:\.\d+)?(?=(?:KRW|shares|%|m)?(?![\p{XID_Continue}.%]))/u;

/** 바로 앞 낱말. start 는 문장의 첫머리, value 는 값 하나가 끝난 자리다 */
type Before = 'start' | 'value' | 'number' | 'dot' | 'on' | 'signal' | 'guard' | 'fn' | 'other';
interface State {
  before: Before;
  /** 아직 닫지 않은 괄호들. "{(" */
  open: string;
  /** 지금 읽는 값의 인자 이름. color=yellow 의 color */
  arg: string;
  /** 이 코드가 만든 이름. vwap 처럼 언어가 아는 이름과 같아도 변수로 본다 */
  mine: string[];
}

/** 다음 낱말을 위해 자리를 적어 두고 종류를 그대로 돌려준다 */
type Is = (kind: Kind | null, before: Before) => Kind | null;

function token(stream: StringStream, state: State): Kind | null {
  // 소괄호와 대괄호 안의 줄바꿈은 공백이고, 밖의 줄바꿈은 문장을 끝낸다
  if (stream.sol() && !/[([]$/.test(state.open)) Object.assign(state, { before: 'start', arg: '' });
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
  if (state.before === 'number' && stream.match(/^(?:KRW|shares|%|m)/)) return is('unit', 'value');
  if (stream.match(NUMBER)) return is('number', 'number');
  if (stream.match(/^\d[\p{XID_Continue}.%]*/u)) return is('invalid', 'value');
  const name = stream.match(NAME);
  if (name) return word((name as RegExpMatchArray)[0], stream, state, is);
  return symbol(stream.next()!, state);
}

function word(name: string, stream: StringStream, state: State, is: Is): Kind | null {
  const { before, arg } = state;
  const next = (pattern: RegExp) => stream.match(pattern, false) !== null;
  const defines = next(/^\s*=(?!=)/);
  const calls = next(/^\s*\(/);
  state.arg = '';

  if (before === 'dot') return is(calls ? 'call' : 'field', 'value');
  if (name === 'true' || name === 'false') return is('atom', 'value');
  if (RESERVED.has(name)) return is('keyword', name === 'on' || name === 'signal' ? name : 'other');
  if (before === 'on') return is('call', 'value'); // bar_close
  if (before === 'guard') return is('param', 'value');
  if (before === 'signal' || before === 'fn' || (before === 'start' && defines)) {
    state.mine.push(name);
    return is('defined', 'value');
  }
  if (before === 'start') {
    if (name === 'if' || name === 'where') return is('keyword', 'other');
    if (name === 'strategy' && next(/^\s*"/)) return is('keyword', 'other');
    if ((name === 'guard' || name === 'fn') && next(/^\s+[\p{XID_Start}_]/u)) return is('keyword', name);
  }
  // 값 바로 뒤에는 이름이 올 수 없으므로 여기 있는 where 는 언제나 문법의 where 다
  if (name === 'where' && (before === 'value' || before === 'number')) return is('keyword', 'other');
  if (defines) {
    state.arg = name;
    return is('param', 'value');
  }
  if (arg === 'color' || arg === 'if_unfilled') return is('atom', 'value');
  if (calls) return is(ACTIONS.has(name) ? 'action' : 'call', 'value');
  return is(FIELDS.has(name) && !state.mine.includes(name) ? 'field' : null, 'value');
}

function symbol(ch: string, state: State): null {
  if ('([{'.includes(ch)) {
    state.open += ch;
    state.before = ch === '{' ? 'start' : 'other';
  } else if (ch === '}') {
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
  startState: () => ({ before: 'start', open: '', arg: '', mine: [] }),
  token,
  tokenTable: kinds,
  indent: (state, after, cx) => Math.max(0, state.open.length - (/^[)\]}]/.test(after) ? 1 : 0)) * cx.unit,
  languageData: {
    commentTokens: { line: '//' },
    closeBrackets: { brackets: ['(', '[', '{', '"'] },
    indentOnInput: /^\s*[)\]}]$/,
  },
});
