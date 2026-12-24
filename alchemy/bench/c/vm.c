/* 가상머신: 명령을 하나씩 읽어 가며 계산한다. */
#include "runtime.h"

static V eval(int i) {
    if (stamp[i] == now) return cache[i];
    Node *n = &nodes[i];
    V a, b, v;
    switch (n->op) {
    case CONST: v = n->k; break;
    case FIELD_OP: v = field(n->a); break;
    case NEG: a = eval(n->a); v = a.t == MISSING ? a : num(rounded(-(i128)a.v, 1)); break;
    case NOT: a = eval(n->a); v = a.t == MISSING ? a : boolean(!a.v); break;
    case LAG: v = n->b ? prior(n->a, n->b) : eval(n->a); break;
    case SMA: case HIGHEST: case LOWEST: v = roll(i, eval(n->a), n->op); break;
    case CROSS_UP: case CROSS_DOWN:
        a = eval(n->a); b = eval(n->b);
        v = cross(n->op == CROSS_UP, a, b, prior(n->a, 1), prior(n->b, 1));
        break;
    case AND: case OR:
        a = eval(n->a);
        v = is(a, n->op == OR) ? a : logic(n->op, a, eval(n->b));
        break;
    default: a = eval(n->a); b = eval(n->b); v = both(n->op, a, b);
    }
    stamp[i] = now;
    return cache[i] = v;
}
