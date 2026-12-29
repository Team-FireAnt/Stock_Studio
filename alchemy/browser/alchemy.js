// 브라우저에서 Alchemy 전략을 검사하고 지난 봉에 돌린다. 쓰는 법: ../spec/browser.md

/**
 * VM 파일을 읽는다. 한 번만 부르고 돌려받은 것을 계속 쓴다.
 * @param {string | URL} address alchemy.wasm의 주소
 */
export async function loadAlchemy(address) {
  const response = await fetch(address);
  if (!response.ok) throw new Error(`alchemy.wasm을 받지 못했습니다: ${response.status}`);
  return createAlchemy(await response.arrayBuffer());
}

/** @param {BufferSource} bytes alchemy.wasm의 내용 */
export async function createAlchemy(bytes) {
  const module = await WebAssembly.compile(bytes);
  return {
    /** @param {string} source 전략 코드 */
    check: (source) => call(module, 'check', source),
    run: (request) => call(module, 'run', JSON.stringify(request)),
  };
}

// 웹어셈블리의 메모리는 한 번 늘면 줄지 않는다. 부를 때마다 새로 켜서 쓴 메모리를 모두 돌려준다.
async function call(module, name, text) {
  const { exports } = await WebAssembly.instantiate(module);
  const input = new TextEncoder().encode(text);
  const address = exports.allocate(input.length) >>> 0;
  new Uint8Array(exports.memory.buffer, address, input.length).set(input);
  const answer = BigInt.asUintN(64, exports[name](address, input.length));
  // 답을 만드는 동안 메모리가 늘면 전에 만든 buffer는 쓸 수 없어서 다시 읽는다.
  const output = new Uint8Array(exports.memory.buffer, Number(answer >> 32n), Number(answer & 0xffffffffn));
  return JSON.parse(new TextDecoder().decode(output));
}
