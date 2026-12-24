/* 성능 비교용 실행 부품. 가상머신(vm.c)과 기계어 방식(gen_native.py)이 함께 쓴다.
   vm/src/engine.rs와 같은 계산을 한다. */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef __int128 i128;
#define SCALE 1000000
enum { MISSING, NUM, BOOL, TEXT };
typedef struct { int64_t v; uint8_t t; } V;
static const V NONE = {0, MISSING};

static void fail(const char *m) { fflush(stdout); fprintf(stderr, "%s\n", m); exit(1); }
static void *zalloc(size_t n, size_t size) { void *p = calloc(n ? n : 1, size); if (!p) fail("메모리 부족"); return p; }
static inline V num(int64_t v) { return (V){v, NUM}; }
static inline V boolean(int v) { return (V){v != 0, BOOL}; }

static inline int64_t rounded(i128 n, i128 d) {
    if (d == 0) fail("E_ZERO");
    int neg = (n < 0) != (d < 0);
    if (n < 0) n = -n;
    if (d < 0) d = -d;
    i128 q, r;
    if (n <= INT64_MAX && d <= INT64_MAX) { q = (int64_t)n / (int64_t)d; r = (int64_t)n % (int64_t)d; }
    else { q = n / d; r = n % d; }
    if (r * 2 > d || (r * 2 == d && (q & 1))) q++;
    if (neg) q = -q;
    if (q > INT64_MAX || q < INT64_MIN) fail("E_RANGE");
    return (int64_t)q;
}

enum { F_OPEN, F_CLOSE = 3, F_PREV = 4, F_TICKER = 13, F_EXCHANGE, F_MARKET, F_OPEN_TIME, F_TIME,
       F_CHANGE, F_SHARES, F_RETURN, F_ENTRY, FIELD_COUNT };
static const char *FIELD[FIELD_COUNT] = {
    "open", "high", "low", "close", "prev_day_close", "reference_price", "day_open", "day_high", "day_low",
    "volume", "day_volume", "traded_value", "day_traded_value", "stock.ticker", "stock.exchange", "market.name",
    "bar_open_time", "bar_close_time", "change_from_prev_close_pct", "position.shares", "position.return_pct",
    "position.avg_entry_price"};

enum { CONST, FIELD_OP, NEG, NOT, LAG, SMA, HIGHEST, LOWEST, CROSS_UP, CROSS_DOWN,
       ADD, SUB, MUL, DIV, EQ, NE, LT, LE, GT, GE, AND, OR, OP_COUNT };
static const char *OPS[OP_COUNT] = {"", "FIELD", "NEG", "NOT", "LAG", "SMA", "HIGHEST", "LOWEST", "CROSSES_ABOVE",
    "CROSSES_BELOW", "ADD", "SUB", "MUL", "DIV", "EQ", "NE", "LT", "LE", "GT", "GE", "AND", "OR"};
enum { O_EVAL, O_SIGNAL, O_PLOT, O_BUY, O_SELL };

typedef struct { int op, a, b; V k; } Node;
typedef struct { int op, node; int64_t shares; char *name; } Output;
typedef struct { V *items; int size, len, head, missing; i128 sum; } Ring;

static Node *nodes; static int node_count;
static Output *outputs; static int output_count;
static Ring *history, *windows;
static int *state, state_count;
static int64_t stop_loss;
static V bar[FIELD_COUNT];
static V *cache; static uint32_t *stamp, now;
static char **texts; static int text_count;
static int64_t held, entry, pending; /* pending > 0 매수, < 0 매도 */

static V eval(int i);

static int64_t intern(const char *s) {
    for (int i = 0; i < text_count; i++) if (!strcmp(texts[i], s)) return i;
    texts = realloc(texts, sizeof *texts * (text_count + 1));
    texts[text_count] = strdup(s);
    return text_count++;
}

/* 최근 값이 1. 없으면 값없음 */
static inline V prior(int i, int lag) {
    Ring *r = &history[i];
    if (r->len < lag) return NONE;
    int k = r->head - lag;
    return r->items[k < 0 ? k + r->size : k];
}
static inline void remember(Ring *r, V v) {
    r->items[r->head] = v;
    if (++r->head == r->size) r->head = 0;
    if (r->len < r->size) r->len++;
}
static inline V roll(int i, V v, int op) {
    Ring *r = &windows[i];
    if (r->len == r->size) { V old = r->items[r->head]; if (old.t == NUM) r->sum -= old.v; else r->missing--; }
    if (v.t == NUM) r->sum += v.v; else r->missing++;
    remember(r, v);
    if (r->len < r->size || r->missing) return NONE;
    if (op == SMA) return num(rounded(r->sum, r->size));
    int64_t best = r->items[0].v;
    for (int k = 1; k < r->size; k++) {
        int64_t x = r->items[k].v;
        if (op == HIGHEST ? x > best : x < best) best = x;
    }
    return num(best);
}
static inline V cross(int up, V a, V b, V x, V y) {
    if (a.t != NUM || b.t != NUM || x.t != NUM || y.t != NUM) return NONE;
    return boolean(up ? x.v <= y.v && a.v > b.v : x.v >= y.v && a.v < b.v);
}
static inline V both(int op, V a, V b) {
    if (a.t == MISSING || b.t == MISSING) return NONE;
    switch (op) {
    case ADD: return num(rounded((i128)a.v + b.v, 1));
    case SUB: return num(rounded((i128)a.v - b.v, 1));
    case MUL: return num(rounded((i128)a.v * b.v, SCALE));
    case DIV: return num(rounded((i128)a.v * SCALE, b.v));
    case EQ: return boolean(a.v == b.v);
    case NE: return boolean(a.v != b.v);
    case LT: return boolean(a.v < b.v);
    case LE: return boolean(a.v <= b.v);
    case GT: return boolean(a.v > b.v);
    default: return boolean(a.v >= b.v);
    }
}
static inline int is(V v, int truth) { return v.t == BOOL && v.v == truth; }
static inline V logic(int op, V a, V b) { /* a로 이미 정해진 경우는 부르기 전에 끝낸다 */
    if (is(b, op == OR)) return b;
    return a.t == MISSING || b.t == MISSING ? NONE : boolean(op == AND);
}
static inline V profit(void) {
    if (!held || entry <= 0 || bar[F_CLOSE].t != NUM) return NONE;
    return num(rounded(((i128)bar[F_CLOSE].v - entry) * SCALE, entry));
}
static inline V field(int f) {
    switch (f) {
    case F_SHARES: return num(held * SCALE);
    case F_ENTRY: return held ? num(entry) : NONE;
    case F_RETURN: return profit();
    case F_CHANGE:
        if (bar[F_CLOSE].t != NUM || bar[F_PREV].t != NUM || bar[F_PREV].v <= 0) return NONE;
        return num(rounded(((i128)bar[F_CLOSE].v - bar[F_PREV].v) * SCALE, bar[F_PREV].v));
    default: return bar[f];
    }
}

static const char *show(V v) {
    static char out[4][48]; static int turn;
    char *s = out[turn++ & 3];
    if (v.t == MISSING) return "null";
    if (v.t == BOOL) return v.v ? "true" : "false";
    if (v.t == TEXT) return texts[v.v];
    i128 m = v.v < 0 ? -(i128)v.v : v.v;
    int n = sprintf(s, "%s%lld", v.v < 0 ? "-" : "", (long long)(m / SCALE));
    if (m % SCALE) {
        n += sprintf(s + n, ".%06d", (int)(m % SCALE));
        while (s[n - 1] == '0') s[--n] = 0;
    }
    return s;
}

static void queue(int64_t shares, const char *why, long row, long long time) { /* 양수 매수, 음수 매도 */
    if (pending || (shares > 0) == (held > 0)) return;
    if (shares < 0 && -shares > held) shares = -held;
    pending = shares;
    printf("%ld\t%lld\tintent\t%s\t%lld\t%s\n", row, time, shares > 0 ? "buy" : "sell",
           (long long)llabs(shares), why);
}

static void step(long row, long long time) {
    now++;
    int64_t order = pending; pending = 0;
    if (order && bar[F_OPEN].t == NUM) {
        int64_t price = bar[F_OPEN].v;
        if (order > 0 && !held) {
            entry = price; held = order;
            printf("%ld\t%lld\tfill\tbuy\t%lld\t%s\n", row, time, (long long)order, show(num(price)));
        } else if (order < 0 && held) {
            int64_t n = -order < held ? -order : held;
            int64_t pnl = rounded(((i128)price - entry) * n, 1);
            held -= n;
            printf("%ld\t%lld\tfill\tsell\t%lld\t%s\t%s\n", row, time, (long long)n, show(num(price)), show(num(pnl)));
        }
    }
    for (int i = 0; i < state_count; i++) eval(state[i]);
    V pct = stop_loss ? profit() : NONE;
    int stop = pct.t == NUM && pct.v <= -stop_loss;
    if (stop) queue(-held, "stop_loss", row, time);
    for (int i = 0; i < output_count; i++) {
        Output *o = &outputs[i];
        if (o->op >= O_BUY && stop) continue;
        V v = eval(o->node);
        if (o->op == O_PLOT) printf("%ld\t%lld\tplot\t%s\t%s\n", row, time, o->name, show(v));
        else if (o->op == O_SIGNAL && is(v, 1)) printf("%ld\t%lld\tsignal\t%s\n", row, time, o->name);
        else if (o->op >= O_BUY && is(v, 1)) queue(o->op == O_BUY ? o->shares : -o->shares, "strategy", row, time);
    }
    for (int i = 0; i < node_count; i++) if (history[i].size) eval(i);
    for (int i = 0; i < node_count; i++) if (history[i].size) remember(&history[i], cache[i]);
}

static char *unhex(const char *s) {
    size_t n = strlen(s + 1) / 2;
    char *out = zalloc(n + 1, 1);
    for (size_t i = 0; i < n; i++) { unsigned b; sscanf(s + 1 + i * 2, "%2x", &b); out[i] = (char)b; }
    return out;
}
static void keep(int i, int lag) { if (lag > history[i].size) history[i].size = lag; }

static void load(const char *path) {
    FILE *f = fopen(path, "r");
    if (!f) fail("모듈을 열 수 없습니다.");
    static char line[1 << 16];
    int lines = 0, minutes, after = 0; long long guard;
    while (fgets(line, sizeof line, f)) lines++;
    rewind(f);
    nodes = zalloc(lines, sizeof *nodes); outputs = zalloc(lines, sizeof *outputs);
    history = zalloc(lines, sizeof *history); windows = zalloc(lines, sizeof *windows);
    state = zalloc(lines, sizeof *state); cache = zalloc(lines, sizeof *cache); stamp = zalloc(lines, sizeof *stamp);
    if (!fgets(line, sizeof line, f) || sscanf(line, "ALCHEMY 1 %d %lld", &minutes, &guard) != 2) fail("모듈 형식 오류");
    stop_loss = guard;
    while (fgets(line, sizeof line, f)) {
        char *op = strtok(line, " \n"), *a = strtok(NULL, " \n"), *b = strtok(NULL, " \n");
        if (!op) continue;
        if (!strcmp(op, "OUTPUTS")) { after = 1; continue; }
        if (after) {
            Output *o = &outputs[output_count++];
            if (!strcmp(op, "EVAL")) *o = (Output){O_EVAL, atoi(a), 0, NULL};
            else if (!strcmp(op, "SIGNAL")) *o = (Output){O_SIGNAL, atoi(b), 0, unhex(a)};
            else if (!strcmp(op, "PLOT")) *o = (Output){O_PLOT, atoi(b), 0, unhex(a)};
            else *o = (Output){!strcmp(op, "BUY") ? O_BUY : O_SELL, atoi(a), atoll(b), NULL};
            continue;
        }
        int i = node_count++;
        Node *n = &nodes[i];
        if (!strcmp(op, "NUM")) n->k = num(atoll(a));
        else if (!strcmp(op, "FLAG")) n->k = boolean(!strcmp(a, "true"));
        else if (!strcmp(op, "TEXT")) n->k = (V){intern(unhex(a)), TEXT};
        else {
            for (n->op = 1; strcmp(OPS[n->op], op); ) if (++n->op == OP_COUNT) fail("알 수 없는 명령");
            if (n->op == FIELD_OP) { while (strcmp(FIELD[n->a], a)) if (++n->a == FIELD_COUNT) fail("알 수 없는 필드"); continue; }
            n->a = atoi(a); n->b = b ? atoi(b) : 0;
            if (n->op == LAG) keep(n->a, n->b);
            if (n->op == CROSS_UP || n->op == CROSS_DOWN) { keep(n->a, 1); keep(n->b, 1); }
            if (n->op >= SMA && n->op <= CROSS_DOWN) state[state_count++] = i;
            if (n->op >= SMA && n->op <= LOWEST) { windows[i].size = n->b; windows[i].items = zalloc(n->b, sizeof(V)); }
        }
    }
    fclose(f);
    for (int i = 0; i < node_count; i++) if (history[i].size) history[i].items = zalloc(history[i].size, sizeof(V));
}

static int64_t fixed(const char *s) {
    int neg = *s == '-', digits = 0; int64_t v = 0;
    for (s += neg; *s && *s != '.'; s++) v = v * 10 + (*s - '0');
    if (*s == '.') s++;
    for (; *s && digits < 6; s++, digits++) v = v * 10 + (*s - '0');
    for (; digits < 6; digits++) v *= 10;
    return neg ? -v : v;
}

int main(int argc, char **argv) {
    if (argc != 3) fail("사용법: <모듈.albc> <봉.tsv>");
    load(argv[1]);
    FILE *f = fopen(argv[2], "r");
    if (!f) fail("봉 파일을 열 수 없습니다.");
    setvbuf(stdout, NULL, _IOLBF, 1 << 16); /* 러스트 println!처럼 한 줄마다 내보낸다 */
    static char line[1 << 16];
    int columns[64], count = 0; long row = 0;
    if (!fgets(line, sizeof line, f)) fail("머리글이 없습니다.");
    line[strcspn(line, "\r\n")] = 0;
    for (char *c = strtok(line, "\t"); c; c = strtok(NULL, "\t")) {
        int k = 0;
        while (k < FIELD_COUNT && strcmp(FIELD[k], c)) k++;
        columns[count++] = k;
    }
    while (fgets(line, sizeof line, f)) {
        line[strcspn(line, "\r\n")] = 0;
        char *cell = line;
        for (int c = 0; c < count; c++) {
            char *tab = strchr(cell, '\t');
            if (tab) *tab = 0;
            int k = columns[c];
            if (k < FIELD_COUNT)
                bar[k] = !*cell ? NONE : k >= F_TICKER && k <= F_MARKET ? (V){intern(cell), TEXT}
                       : k == F_TIME || k == F_OPEN_TIME ? num(atoll(cell)) : num(fixed(cell));
            cell = tab ? tab + 1 : cell + strlen(cell);
        }
        step(++row, bar[F_TIME].v);
    }
    return 0;
}
