// Alchemy 컴파일러와 VM을 브라우저에서 부른다. 만드는 법은 ../build.sh, 부르는 법은 alchemy.d.ts에 있다.
// 오래 걸릴 수 있으니 Worker에서 부른다.

const encoder = new TextEncoder();
const decoder = new TextDecoder();

/** wasm 파일의 바이트나 미리 컴파일한 모듈로 VM을 띄운다. */
export async function loadAlchemy(wasm) {
  const module = wasm instanceof WebAssembly.Module ? wasm : await WebAssembly.compile(wasm);
  let vm = (await WebAssembly.instantiate(module, {})).exports;
  /** 이어받는 계산의 번호와, 그 계산에 넣은 기준 종목의 마지막 시각. */
  const sessions = new Map();

  function call(name, text, session) {
    try {
      const bytes = encoder.encode(text);
      const place = vm.reserve(bytes.length);
      new Uint8Array(vm.memory.buffer, place, bytes.length).set(bytes);
      const opened = session === undefined ? vm[name](bytes.length) : vm[name](session, bytes.length);
      const [json, jsonLength, values, valueCount] = new Uint32Array(vm.memory.buffer, vm.answer(), 4);
      const result = JSON.parse(decoder.decode(new Uint8Array(vm.memory.buffer, json, jsonLength)));
      return { opened, result, values: new Float64Array(vm.memory.buffer, values, valueCount) };
    } catch (error) {
      // 메모리가 모자라면 VM이 멈춘다. 멈춘 VM은 다시 쓸 수 없어 새로 만든다. 이어받던 계산은 사라진다.
      vm = new WebAssembly.Instance(module, {}).exports;
      sessions.clear();
      throw new Error("계산하다가 멈췄습니다. 봉을 줄여 다시 해 보세요.", { cause: error });
    }
  }

  /** 선마다 자기 배열을 갖는다. Worker가 복사하지 않고 화면으로 넘길 수 있다. */
  function evaluated({ result, values }) {
    const count = result.plots.length ? values.length / result.plots.length : 0;
    result.plots.forEach((plot, index) => {
      plot.values = values.slice(index * count, (index + 1) * count);
    });
    return result;
  }

  function resume(name, session, bars) {
    // 0은 시작하지 못한 계산이다. 그때 이미 까닭을 알렸다.
    if (session !== 0 && !sessions.has(session)) {
      throw new Error("이어받던 계산이 없습니다. open으로 다시 시작하세요.");
    }
    const [stock, leader] = bars;
    const known = sessions.get(session);
    const sent = leader ? [stock, dropKnown(leader, known)] : [stock];
    const answer = evaluated(call(name, JSON.stringify(sent), session));
    if (name === "push" && leader) sessions.set(session, lastTime(leader) ?? known);
    return answer;
  }

  return {
    check: (source) => call("check", source).result,
    run: (request) => call("run", JSON.stringify(request)).result,
    evaluate: (request) => evaluated(call("evaluate", JSON.stringify(request))),
    open(request) {
      const answer = call("open", JSON.stringify(request));
      if (answer.opened !== 0) sessions.set(answer.opened, lastTime(request.bars[1]));
      return { session: answer.opened, result: evaluated(answer) };
    },
    push: (session, bars) => resume("push", session, bars),
    peek: (session, bars) => resume("peek", session, bars),
    close(session) {
      if (sessions.delete(session)) vm.close(session);
    },
  };
}

function lastTime(bars) {
  const row = bars?.rows.at(-1);
  return row && row[bars.columns.indexOf("t")];
}

/** 화면은 기준 종목의 앞쪽 봉까지 틱마다 다시 준다. 이미 넣은 봉은 VM에 보내지 않는다. */
function dropKnown(bars, known) {
  if (known === undefined) return bars;
  const place = bars.columns.indexOf("t");
  let first = bars.rows.length;
  while (first > 0 && bars.rows[first - 1][place] >= known) first -= 1;
  return first === 0 ? bars : { ...bars, rows: bars.rows.slice(first) };
}
