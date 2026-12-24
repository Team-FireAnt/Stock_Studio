"""가상머신 없이: 명령 파일(.albc)을 그 전략만을 위한 C 코드로 바꾼다. 결과를 C 컴파일러로 빌드하면 기계어가 된다."""
from pathlib import Path

NAMES = {"CROSSES_ABOVE": "CROSS_UP", "CROSSES_BELOW": "CROSS_DOWN"}


def generate(module):
    lines = module.splitlines()
    body = lines[1:lines.index("OUTPUTS")]
    out = [f'#include "{(Path(__file__).parent / "c" / "runtime.h").as_posix()}"']
    for i, line in enumerate(body):
        op, *a = line.split()
        op = NAMES.get(op, op)
        x, y = (f"n{a[0]}()" if a else "", f"n{a[1]}()" if len(a) > 1 else "")
        if op in ("NUM", "FLAG"):
            value = f"num({a[0]}LL)" if op == "NUM" else f"boolean({int(a[0] == 'true')})"
        elif op == "TEXT":
            value = f"nodes[{i}].k"
        elif op == "FIELD":
            value = f"field(nodes[{i}].a)"
        elif op == "NEG":
            value = f"({{ V a = {x}; a.t == MISSING ? a : num(rounded(-(i128)a.v, 1)); }})"
        elif op == "NOT":
            value = f"({{ V a = {x}; a.t == MISSING ? a : boolean(!a.v); }})"
        elif op == "LAG":
            value = f"prior({a[0]}, {a[1]})" if a[1] != "0" else x
        elif op in ("SMA", "HIGHEST", "LOWEST"):
            value = f"roll({i}, {x}, {op})"
        elif op.startswith("CROSS"):
            value = f"({{ V a = {x}, b = {y}; cross({op} == CROSS_UP, a, b, prior({a[0]}, 1), prior({a[1]}, 1)); }})"
        elif op in ("AND", "OR"):
            value = f"({{ V a = {x}; is(a, {op} == OR) ? a : logic({op}, a, {y}); }})"
        else:
            value = f"({{ V a = {x}, b = {y}; both({op}, a, b); }})"
        out.append(f"static V n{i}(void) {{ if (stamp[{i}] != now) {{ cache[{i}] = {value}; stamp[{i}] = now; }} return cache[{i}]; }}")
    out.append("static V (*const table[])(void) = {" + ", ".join(f"n{i}" for i in range(len(body))) + "};")
    out.append("static V eval(int i) { return table[i](); }")
    return "\n".join(out) + "\n"
