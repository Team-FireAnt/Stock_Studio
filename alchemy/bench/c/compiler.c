/* 성능 비교용 C 컴파일러. alchemy/compiler의 파이썬 코드를 그대로 옮겼다.
   다른 점: 한글 등 ASCII가 아닌 글자는 모두 이름에 쓸 수 있는 글자로 보고, NFC 정규화는 하지 않는다. */
#include <pthread.h>
#include <setjmp.h>
#include <stdarg.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

typedef __int128 i128;
#define SCALE 1000000

typedef enum {
    T_EOF, T_NL, T_NAME, T_NUMBER, T_STRING, T_ON, T_SIGNAL, T_AND, T_OR, T_NOT, T_TRUE, T_FALSE, T_IF, T_GUARD,
    T_LP, T_RP, T_LB, T_RB, T_LC, T_RC, T_DOT, T_COMMA, T_ASSIGN, T_ADD, T_SUB, T_MUL, T_DIV, T_LT, T_GT,
    T_GE, T_LE, T_EQ, T_NE
} Kind;
typedef struct { Kind kind; const char *s; int n, line, column; } Token;

typedef enum { E_LITERAL, E_NAME, E_HISTORY, E_CALL, E_NEG, E_NOT, E_BINARY } Form;
typedef struct Expr { Form form; Token token; struct Expr **args; int count; const char *name; int n; } Expr;
typedef enum { S_IF, S_CALL, S_BIND, S_SIGNAL } StatementKind;
typedef struct Statement { StatementKind kind; Token token; Expr *value; struct Statement *body, *next; } Statement;

typedef enum { NUMBER, RATIO, PRICE, MONEY, QUANTITY, KRW, BOOL, STRING, TIMESTAMP, DURATION } Type;
typedef struct { int index; Type type; int series, known; i128 fixed; } Value;
typedef struct Name { const char *s; int n, bound; Value value; struct Name *next; } Name;
typedef struct Block { struct Block *next; size_t used, size; _Alignas(16) char data[]; } Block;
typedef struct { char *s; size_t n, size; } Text;

typedef struct {
    const char *p; int line, column;      /* 렉서 */
    Token open[256]; int depth;
    Token current;                        /* 파서 */
    Text nodes, outputs; int count;       /* 코드 생성 */
    Name *names; int has_guard; i128 guard;
    Block *memory; jmp_buf stop; char error[256];
} C;

/* ---- 메모리: 컴파일하는 동안 모아 두었다가 끝나면 한 번에 비운다 ---- */
static void *take_memory(C *c, size_t n) {
    n = (n + 15) & ~(size_t)15;
    if (!c->memory || c->memory->used + n > c->memory->size) {
        size_t size = n > 65536 ? n : 65536;
        Block *b = malloc(sizeof *b + size);
        if (!b) abort();
        *b = (Block){.next = c->memory, .used = 0, .size = size};
        c->memory = b;
    }
    void *out = c->memory->data + c->memory->used;
    c->memory->used += n;
    return memset(out, 0, n);
}
static void put(Text *t, const char *format, ...) {
    va_list a, b;
    va_start(a, format);
    va_copy(b, a);
    int n = vsnprintf(NULL, 0, format, a);
    if (t->n + n + 1 > t->size) { t->size = (t->n + n + 1) * 2 + 256; t->s = realloc(t->s, t->size); if (!t->s) abort(); }
    vsnprintf(t->s + t->n, n + 1, format, b);
    t->n += n;
    va_end(a);
    va_end(b);
}
static _Noreturn void fail(C *c, Token t, const char *code, const char *message) {
    snprintf(c->error, sizeof c->error, "%d:%d %s %s", t.line, t.column, code, message);
    longjmp(c->stop, 1);
}

/* ---- 렉서 ---- */
static int digit(char c) { return c >= '0' && c <= '9'; }
static int letter(char c) { return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || c == '_' || (c & 0x80); }
static int starts(const char *p, const char *s) { return !strncmp(p, s, strlen(s)); }
static int same(Token t, const char *s) { return t.n == (int)strlen(s) && !memcmp(t.s, s, t.n); }
static int width(const char *s, int n) { int w = 0; for (int i = 0; i < n; i++) w += (s[i] & 0xC0) != 0x80; return w; }
static Kind closing(Kind k) { return k == T_LP ? T_RP : k == T_LB ? T_RB : T_RC; }

static const char *number_end(const char *p) {
    if (*p++ != '0') while (digit(*p)) p++;
    if (*p == '.' && digit(p[1])) { p += 2; while (digit(*p)) p++; }
    static const char *units[] = {"KRW", "shares", "%", "m"}, *scales[] = {"천만", "천", "만", "억"};
    for (int i = 0; i < 4; i++) if (starts(p, units[i])) return p + strlen(units[i]);
    for (int i = 0; i < 4; i++) if (starts(p, scales[i])) { p += strlen(scales[i]); break; }
    if (starts(p, "원") || starts(p, "주")) p += strlen("원");
    return p;
}

static Token lex(C *c) {
    static const struct { const char *s; Kind k; } words[] = {{"on", T_ON}, {"signal", T_SIGNAL}, {"and", T_AND},
        {"or", T_OR}, {"not", T_NOT}, {"true", T_TRUE}, {"false", T_FALSE}, {"if", T_IF}, {"guard", T_GUARD}};
    for (;;) {
        const char *p = c->p, *end = p + 1;
        Token t = {T_EOF, p, 0, c->line, c->column};
        if (!*p) {
            if (c->depth) fail(c, c->open[c->depth - 1], "E_DELIMITER", "닫는 기호가 필요합니다.");
            return t;
        }
        if (*p == ' ' || *p == '\t') { c->column++; c->p++; continue; }
        if (p[0] == '/' && p[1] == '/') { while (*c->p && *c->p != '\n') c->p++; continue; }
        if (*p == '\n') {
            int inside = 0;
            for (int i = 0; i < c->depth; i++) inside |= c->open[i].kind != T_LC;
            c->line++; c->column = 1; c->p++;
            if (inside) continue;
            t.kind = T_NL; t.n = 1;
            return t;
        }
        if (*p == '"') {
            while (*end != '"') {
                if (*end == '\\' && (end[1] == '"' || end[1] == '\\')) end += 2;
                else if (!*end || *end == '\\' || *end == '\n' || *end == '\r')
                    fail(c, t, "E_LITERAL", "문자열 또는 이스케이프가 올바르지 않습니다.");
                else end++;
            }
            end++;
            t.kind = T_STRING;
        } else if (digit(*p)) {
            end = number_end(p);
            if (letter(*end) || digit(*end) || *end == '.' || *end == '%')
                fail(c, t, "E_LITERAL", "숫자 또는 단위 표기가 올바르지 않습니다.");
            t.kind = T_NUMBER;
        } else if (letter(*p)) {
            while (letter(*end) || digit(*end)) end++;
            t.kind = T_NAME;
            t.n = (int)(end - p);
            for (int i = 0; i < 9; i++) if (same(t, words[i].s)) t.kind = words[i].k;
        } else {
            static const char symbols[] = "()[]{}.,=+-*/<>";
            const char *found = strchr(symbols, *p);
            if (p[1] == '=' && strchr("><=!", *p)) {
                end++;
                t.kind = *p == '>' ? T_GE : *p == '<' ? T_LE : *p == '=' ? T_EQ : T_NE;
            } else if (found) t.kind = T_LP + (Kind)(found - symbols);
            else fail(c, t, "E_LEX", "알 수 없는 문자");
        }
        t.n = (int)(end - p);
        if (t.kind == T_LP || t.kind == T_LB || t.kind == T_LC) {
            if (c->depth == 256) fail(c, t, "E_DELIMITER", "괄호가 너무 깊습니다.");
            c->open[c->depth++] = t;
        }
        if (t.kind == T_RP || t.kind == T_RB || t.kind == T_RC) {
            if (!c->depth || closing(c->open[c->depth - 1].kind) != t.kind)
                fail(c, t, "E_DELIMITER", "닫는 기호가 맞지 않습니다.");
            c->depth--;
        }
        c->column += width(p, t.n);
        c->p = end;
        return t;
    }
}

/* ---- 파서 ---- */
static Expr *expression(C *c, int minimum);

static Token advance(C *c) { Token t = c->current; if (t.kind != T_EOF) c->current = lex(c); return t; }
static Token take(C *c, Kind k) { if (c->current.kind != k) fail(c, c->current, "E_SYNTAX", "문법이 올바르지 않습니다."); return advance(c); }
static int accept(C *c, Kind k) { if (c->current.kind != k) return 0; advance(c); return 1; }
static void lines(C *c) { while (accept(c, T_NL)) {} }

static Expr *expr(C *c, Form form, Token t, int count, Expr *a, Expr *b) {
    Expr *e = take_memory(c, sizeof *e);
    *e = (Expr){.form = form, .token = t, .count = count};
    if (count) { e->args = take_memory(c, 2 * sizeof(Expr *)); e->args[0] = a; e->args[1] = b; }
    return e;
}
static Expr *call(C *c, Token t) {
    Expr *e = expr(c, E_CALL, t, 0, NULL, NULL);
    int size = 0;
    take(c, T_LP);
    if (c->current.kind != T_RP) do {
        if (e->count == size) {
            Expr **more = take_memory(c, (size = size * 2 + 2) * sizeof *more);
            if (e->count) memcpy(more, e->args, e->count * sizeof *more);
            e->args = more;
        }
        e->args[e->count++] = expression(c, 1);
    } while (accept(c, T_COMMA));
    take(c, T_RP);
    return e;
}
static Expr *primary(C *c, Token t) {
    Expr *e;
    if (t.kind == T_LP) { e = expression(c, 1); take(c, T_RP); }
    else if (t.kind == T_NUMBER || t.kind == T_STRING || t.kind == T_TRUE || t.kind == T_FALSE) e = expr(c, E_LITERAL, t, 0, NULL, NULL);
    else if (t.kind == T_NAME && c->current.kind == T_LP) e = call(c, t);
    else if (t.kind == T_NAME) {
        e = expr(c, E_NAME, t, 0, NULL, NULL);
        e->name = t.s; e->n = t.n;
        while (accept(c, T_DOT)) {
            Token part = take(c, T_NAME);
            char *joined = take_memory(c, e->n + part.n + 2);
            memcpy(joined, e->name, e->n); joined[e->n] = '.'; memcpy(joined + e->n + 1, part.s, part.n);
            e->name = joined; e->n += part.n + 1;
        }
    } else fail(c, t, "E_SYNTAX", "수식이 필요합니다.");
    while (c->current.kind == T_LB) {
        Token bracket = advance(c);
        Expr *offset = expression(c, 1);
        take(c, T_RB);
        e = expr(c, E_HISTORY, bracket, 2, e, offset);
    }
    return e;
}
static int priority(Kind k) {
    switch (k) {
    case T_OR: return 1;
    case T_AND: return 2;
    case T_EQ: case T_NE: case T_LT: case T_GT: case T_LE: case T_GE: return 4;
    case T_ADD: case T_SUB: return 5;
    case T_MUL: case T_DIV: return 6;
    default: return 0;
    }
}
static Expr *expression(C *c, int minimum) {
    Token t = advance(c);
    Expr *left;
    if (t.kind == T_SUB) left = expr(c, E_NEG, t, 1, expression(c, 7), NULL);
    else if (t.kind == T_NOT) {
        if (minimum > 3) fail(c, t, "E_SYNTAX", "not 표현식을 괄호로 묶으세요.");
        left = expr(c, E_NOT, t, 1, expression(c, 3), NULL);
    } else left = primary(c, t);
    int compared = 0;
    while (priority(c->current.kind) >= minimum) {
        Token op = advance(c);
        int level = priority(op.kind);
        if (level == 4 && compared) fail(c, op, "E_SYNTAX", "비교를 and로 연결하세요.");
        left = expr(c, E_BINARY, op, 2, left, expression(c, level + 1));
        compared = level == 4;
    }
    return left;
}
static Statement *block(C *c) {
    Statement *first = NULL, **last = &first;
    take(c, T_LC);
    lines(c);
    while (c->current.kind != T_RC) {
        Statement *s = *last = take_memory(c, sizeof *s);
        last = &s->next;
        if (c->current.kind == T_IF) {
            s->kind = S_IF; s->token = advance(c); s->value = expression(c, 1); s->body = block(c);
        } else {
            int signal = accept(c, T_SIGNAL);
            s->token = take(c, T_NAME);
            if (!signal && c->current.kind == T_LP) { s->kind = S_CALL; s->value = call(c, s->token); }
            else { take(c, T_ASSIGN); s->kind = signal ? S_SIGNAL : S_BIND; s->value = expression(c, 1); }
        }
        if (c->current.kind != T_RC) { take(c, T_NL); lines(c); }
    }
    take(c, T_RC);
    return first;
}

/* ---- 검사와 코드 생성 ---- */
static const char *TYPE_NAME[] = {"number", "ratio", "price", "money", "quantity", "krw", "bool", "string", "timestamp", "duration"};
static int numeric(Type t) { return t <= KRW; }
static int sized(Type t) { return t >= PRICE && t <= KRW; }
static int fits(i128 v) { return v >= INT64_MIN && v <= INT64_MAX; }
static int equal(const char *s, int n, const char *text) { return n == (int)strlen(text) && !memcmp(s, text, n); }

static int field(const char *s, int n) {
    static const struct { const char *s; Type t; } fields[] = {
        {"close", PRICE}, {"open", PRICE}, {"high", PRICE}, {"low", PRICE}, {"volume", QUANTITY}, {"traded_value", MONEY},
        {"prev_day_close", PRICE}, {"change_from_prev_close_pct", RATIO}, {"reference_price", PRICE}, {"day_open", PRICE},
        {"day_high", PRICE}, {"day_low", PRICE}, {"day_volume", QUANTITY}, {"day_traded_value", MONEY},
        {"position.shares", QUANTITY}, {"position.avg_entry_price", PRICE}, {"position.return_pct", RATIO},
        {"stock.ticker", STRING}, {"stock.exchange", STRING}, {"market.name", STRING},
        {"bar_open_time", TIMESTAMP}, {"bar_close_time", TIMESTAMP}};
    for (size_t i = 0; i < sizeof fields / sizeof *fields; i++) if (equal(s, n, fields[i].s)) return fields[i].t;
    return -1;
}
static int window(Token t) { return same(t, "sma") || same(t, "highest") || same(t, "lowest"); }
static int crosses(Token t) { return same(t, "crosses_above") || same(t, "crosses_below"); }
static int reserved(Token t) {
    static const char *names[] = {"stock", "market", "position", "bar_close", "candle", "stop_loss", "plot", "plot_marker", "buy", "sell"};
    for (int i = 0; i < 10; i++) if (same(t, names[i])) return 1;
    return field(t.s, t.n) >= 0 || window(t) || crosses(t);
}
static Name *find(C *c, const char *s, int n) {
    for (Name *x = c->names; x; x = x->next) if (x->n == n && !memcmp(x->s, s, n)) return x;
    return NULL;
}
static void hex(Text *t, const char *s, int n) {
    char out[513];
    while (n > 0) {
        int k = n < 256 ? n : 256;
        for (int i = 0; i < k; i++) { out[i * 2] = "0123456789abcdef"[(unsigned char)s[i] >> 4]; out[i * 2 + 1] = "0123456789abcdef"[s[i] & 15]; }
        out[k * 2] = 0;
        put(t, "%s", out);
        s += k; n -= k;
    }
}
static Value number(C *c, Token t) {
    i128 digits = 0, divisor = 1, multiplier = 1;
    int i = 0, whole = 0, fraction = 0, dot = 0;
    for (; i < t.n && (digit(t.s[i]) || t.s[i] == '.'); i++) {
        if (t.s[i] == '.') { dot = 1; continue; }
        if (dot) fraction++; else whole++;
        if (whole <= 18 && fraction <= 15) { digits = digits * 10 + (t.s[i] - '0'); if (dot) divisor *= 10; }
    }
    Token u = {T_NAME, t.s + i, t.n - i, 0, 0};
    Type type = !u.n ? NUMBER : same(u, "m") ? DURATION : same(u, "%") ? RATIO : same(u, "shares") ? QUANTITY : KRW;
    if (dot && (type == DURATION || type == QUANTITY)) fail(c, t, "E_LITERAL", "분과 주 수량은 정수여야 합니다.");
    if (type == RATIO) divisor *= 100;
    int shares = u.n >= 3 && !memcmp(u.s + u.n - 3, "주", 3);
    if (shares) type = QUANTITY;
    if (starts(u.s, "천만")) multiplier = 10000000;
    else if (starts(u.s, "천")) multiplier = 1000;
    else if (starts(u.s, "만")) multiplier = 10000;
    else if (starts(u.s, "억")) multiplier = 100000000;
    if (!u.n) multiplier = 1;
    const char *range = "소수 6자리 또는 수치 범위를 초과했습니다.";
    if (whole > 18 || fraction > 15) fail(c, t, "E_LITERAL", range);
    if (shares && digits * multiplier % divisor) fail(c, t, "E_LITERAL", "주 수량은 정수여야 합니다.");
    i128 scaled = digits * multiplier * SCALE;
    if (scaled % divisor || !fits(scaled / divisor)) fail(c, t, "E_LITERAL", range);
    return (Value){.type = type, .known = 1, .fixed = scaled / divisor};
}
static Value node(C *c, Type type, int series) { return (Value){.index = c->count++, .type = type, .series = series}; }

static int integer(C *c, Value v, Token t, int minimum, const char *code) {
    if (v.type != NUMBER || !v.known || v.fixed % SCALE || v.fixed / SCALE < minimum || v.fixed / SCALE > 65535)
        fail(c, t, code, "0~65535 범위의 정수 상수가 필요합니다.");
    return (int)(v.fixed / SCALE);
}
static Type binary_type(C *c, Kind op, Type a, Type b, Token t) {
    if (a == KRW && (b == PRICE || b == MONEY)) a = b;
    if (b == KRW && (a == PRICE || a == MONEY)) b = a;
    switch (op) {
    case T_AND: case T_OR: if (a == BOOL && b == BOOL) return BOOL; break;
    case T_EQ: case T_NE: case T_LT: case T_LE: case T_GT: case T_GE:
        if ((a == NUMBER && b == RATIO) || (a == RATIO && b == NUMBER)) return BOOL;
        if (a == b && (numeric(a) || a == TIMESTAMP || op == T_EQ || op == T_NE)) return BOOL;
        break;
    case T_ADD: case T_SUB: if (a == b && numeric(a)) return a; break;
    case T_MUL:
        if (a == NUMBER && numeric(b)) return b;
        if (b == NUMBER && numeric(a)) return a;
        if ((a == PRICE && b == QUANTITY) || (a == QUANTITY && b == PRICE)) return MONEY;
        if (a == RATIO && sized(b)) return b;
        if (b == RATIO && sized(a)) return a;
        break;
    default:
        if (b == NUMBER && numeric(a)) return a;
        if (a == b && sized(a)) return RATIO;
        if (a == MONEY && b == QUANTITY) return PRICE;
    }
    char message[96];
    snprintf(message, sizeof message, "%s, %s: 호환되지 않는 타입입니다.", TYPE_NAME[a], TYPE_NAME[b]);
    fail(c, t, "E_UNIT", message);
}
static i128 half_even(i128 n, i128 d) {
    int neg = n < 0;
    if (neg) n = -n;
    i128 q = n / d, r = n % d;
    if (r * 2 > d || (r * 2 == d && (q & 1))) q++;
    return neg ? -q : q;
}

static Value value(C *c, Expr *e) {
    Token t = e->token;
    if (e->form == E_LITERAL) {
        if (t.kind == T_NUMBER) {
            Value v = number(c, t);
            v.index = c->count++;
            put(&c->nodes, "NUM %lld\n", (long long)v.fixed);
            return v;
        }
        if (t.kind == T_STRING) {
            char *s = take_memory(c, t.n);
            int n = 0;
            for (int i = 1; i < t.n - 1; i++) { if (t.s[i] == '\\') i++; s[n++] = t.s[i]; }
            put(&c->nodes, "TEXT x"); hex(&c->nodes, s, n); put(&c->nodes, "\n");
            return node(c, STRING, 0);
        }
        put(&c->nodes, "FLAG %s\n", t.kind == T_TRUE ? "true" : "false");
        return node(c, BOOL, 0);
    }
    if (e->form == E_NAME) {
        Name *x = find(c, e->name, e->n);
        if (x && x->bound) return x->value;
        int type = field(e->name, e->n);
        if (type < 0) fail(c, t, "E_NAME", "정의되지 않은 변수");
        put(&c->nodes, "FIELD %.*s\n", e->n, e->name);
        return node(c, (Type)type, 1);
    }
    if (e->form == E_CALL) {
        if (!window(t) && !crosses(t)) fail(c, t, "E_NAME", "지원하지 않는 값 반환 함수");
        if (e->count != 2) fail(c, t, "E_ARITY", "인자 두 개가 필요합니다.");
        Value a = value(c, e->args[0]), b = value(c, e->args[1]);
        if (window(t)) {
            int size = integer(c, b, t, 1, b.type == NUMBER ? "E_WINDOW" : "E_UNIT");
            if (!a.series || (a.type != PRICE && a.type != QUANTITY)) fail(c, t, "E_TYPE", "가격 또는 거래량 시계열이 필요합니다.");
            put(&c->nodes, "%s %d %d\n", same(t, "sma") ? "SMA" : same(t, "highest") ? "HIGHEST" : "LOWEST", a.index, size);
            return node(c, a.type, 1);
        }
        if (!a.series || !b.series || a.type != b.type || !numeric(a.type)) fail(c, t, "E_UNIT", "단위가 같은 두 수치 시계열이 필요합니다.");
        put(&c->nodes, "CROSSES_%s %d %d\n", same(t, "crosses_above") ? "ABOVE" : "BELOW", a.index, b.index);
        return node(c, BOOL, 1);
    }
    Value a = value(c, e->args[0]);
    if (e->form == E_NEG) {
        if (!numeric(a.type)) fail(c, t, "E_TYPE", "단항 연산자의 인자 타입이 맞지 않습니다.");
        put(&c->nodes, "NEG %d\n", a.index);
        Value v = node(c, a.type, a.series);
        v.known = a.known; v.fixed = -a.fixed;
        return v;
    }
    if (e->form == E_NOT) {
        if (a.type != BOOL) fail(c, t, "E_TYPE", "단항 연산자의 인자 타입이 맞지 않습니다.");
        put(&c->nodes, "NOT %d\n", a.index);
        return node(c, BOOL, a.series);
    }
    Value b = value(c, e->args[1]);
    if (e->form == E_HISTORY) {
        int lag = integer(c, b, t, 0, "E_HISTORY");
        if (!a.series) fail(c, t, "E_HISTORY", "시계열만 이력을 참조할 수 있습니다.");
        put(&c->nodes, "LAG %d %d\n", a.index, lag);
        return node(c, a.type, 1);
    }
    Type type = binary_type(c, t.kind, a.type, b.type, t);
    if (t.kind == T_DIV && b.known && !b.fixed) fail(c, t, "E_ZERO", "0으로 나눌 수 없습니다.");
    i128 fixed = 0;
    int known = a.known && b.known && (t.kind == T_ADD || t.kind == T_SUB || t.kind == T_MUL);
    if (known) {
        fixed = t.kind == T_ADD ? a.fixed + b.fixed : t.kind == T_SUB ? a.fixed - b.fixed : half_even(a.fixed * b.fixed, SCALE);
        if (!fits(fixed)) fail(c, t, "E_RANGE", "상수 연산의 범위를 초과했습니다.");
    }
    static const char *codes[] = {[T_AND] = "AND", [T_OR] = "OR", [T_ADD] = "ADD", [T_SUB] = "SUB", [T_MUL] = "MUL",
        [T_DIV] = "DIV", [T_LT] = "LT", [T_GT] = "GT", [T_GE] = "GE", [T_LE] = "LE", [T_EQ] = "EQ", [T_NE] = "NE"};
    put(&c->nodes, "%s %d %d\n", codes[t.kind], a.index, b.index);
    Value v = node(c, type, a.series || b.series);
    v.known = known; v.fixed = fixed;
    return v;
}
static void action(C *c, Token t, Expr *e, int condition) {
    int buy = same(t, "buy");
    if (same(t, "plot") && condition < 0 && e->count == 1) {
        Expr *arg = e->args[0];
        Value v = value(c, arg);
        if (!numeric(v.type) || !v.series) fail(c, t, "E_TYPE", "plot에는 수치 시계열이 필요합니다.");
        char label[64];
        int n = snprintf(label, sizeof label, "plot_%d_%d", t.line, t.column);
        put(&c->outputs, "PLOT x");
        if (arg->form == E_NAME) hex(&c->outputs, arg->name, arg->n); else hex(&c->outputs, label, n);
        put(&c->outputs, " %d\n", v.index);
    } else if ((buy || same(t, "sell")) && condition >= 0 && e->count == 1) {
        Value v = value(c, e->args[0]);
        if (v.type != QUANTITY || !v.known || v.fixed < SCALE || v.fixed % SCALE) fail(c, t, "E_UNIT", "주문 수량은 1주 이상의 정수 상수여야 합니다.");
        if (buy && !c->has_guard) fail(c, t, "E_GUARD", "매수에는 guard { stop_loss = 3% }가 필요합니다.");
        put(&c->outputs, "%s %d %lld\n", buy ? "BUY" : "SELL", condition, (long long)(v.fixed / SCALE));
    } else fail(c, t, "E_CALL", "호출의 위치 또는 인자 수를 확인하세요.");
}
static void statements(C *c, Statement *s, int condition) {
    for (; s; s = s->next) {
        Token t = s->token;
        if (s->kind == S_IF) {
            int ok = condition < 0 && s->body;
            for (Statement *b = s->body; b; b = b->next) ok &= b->kind == S_CALL;
            if (!ok) fail(c, t, "E_SYNTAX", "if 본문에는 매수·매도만 쓸 수 있습니다.");
            Value test = value(c, s->value);
            if (test.type != BOOL) fail(c, t, "E_TYPE", "if 조건에는 논리식이 필요합니다.");
            statements(c, s->body, test.index);
            continue;
        }
        if (s->kind == S_CALL) { action(c, t, s->value, condition); continue; }
        if (reserved(t) || find(c, t.s, t.n)) fail(c, t, "E_NAME", "이미 사용 중인 이름");
        Value v = value(c, s->value);
        Name *x = take_memory(c, sizeof *x);
        *x = (Name){t.s, t.n, s->kind == S_BIND, v, c->names};
        c->names = x;
        if (s->kind == S_BIND) put(&c->outputs, "EVAL %d\n", v.index);
        else {
            if (v.type != BOOL) fail(c, t, "E_TYPE", "신호에는 논리식이 필요합니다.");
            put(&c->outputs, "SIGNAL x"); hex(&c->outputs, t.s, t.n); put(&c->outputs, " %d\n", v.index);
        }
    }
}

static Text compile_source(const char *source) {
    C *c = calloc(1, sizeof *c);
    char *copy = malloc(strlen(source) + 1), *w = copy;
    if (!c || !copy) abort();
    for (const char *r = source; *r; r++) if (!(r[0] == '\r' && r[1] == '\n')) *w++ = *r;
    *w = 0;
    c->p = copy; c->line = c->column = 1;
    Text out = {0};
    if (setjmp(c->stop)) put(&out, "%s", c->error);
    else {
        Expr *guard = NULL;
        c->current = lex(c);
        lines(c);
        if (accept(c, T_GUARD)) {
            take(c, T_LC); lines(c);
            Token name = take(c, T_NAME);
            if (!same(name, "stop_loss")) fail(c, name, "E_GUARD", "stop_loss 설정이 필요합니다.");
            take(c, T_ASSIGN);
            guard = expression(c, 1);
            lines(c); take(c, T_RC); lines(c);
        }
        take(c, T_ON);
        Token handler = take(c, T_NAME);
        if (!same(handler, "bar_close") && !same(handler, "candle")) fail(c, handler, "E_SYNTAX", "bar_close 또는 candle 핸들러가 필요합니다.");
        take(c, T_LP);
        Token period = take(c, T_NUMBER);
        take(c, T_RP);
        Statement *body = block(c);
        lines(c);
        take(c, T_EOF);
        Value minutes = number(c, period);
        if (minutes.type != DURATION || minutes.fixed / SCALE < 1 || minutes.fixed / SCALE > 65535) fail(c, period, "E_TYPE", "양의 정수 분 주기가 필요합니다.");
        if (guard) {
            Value v = value(c, guard);
            if (v.type != RATIO || !v.known || v.fixed <= 0 || v.fixed >= SCALE) fail(c, guard->token, "E_GUARD", "손절은 0% 초과, 100% 미만의 상수여야 합니다.");
            c->has_guard = 1; c->guard = v.fixed;
        }
        statements(c, body, -1);
        put(&out, "ALCHEMY 1 %lld %lld\n%sOUTPUTS\n%s", (long long)(minutes.fixed / SCALE), (long long)c->guard,
            c->nodes.s ? c->nodes.s : "", c->outputs.s ? c->outputs.s : "");
    }
    while (c->memory) { Block *next = c->memory->next; free(c->memory); c->memory = next; }
    free(c->nodes.s); free(c->outputs.s); free(copy); free(c);
    return out;
}

/* ---- 명령: rust_compiler와 같다 ---- */
static long long clock_ns(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec * 1000000000LL + t.tv_nsec; }
static const char *source; static long total; static atomic_long next_job; static long long start_ns, *done;

static void *work(void *unused) {
    for (long i; (i = atomic_fetch_add(&next_job, 1)) < total;) { free(compile_source(source).s); done[i] = clock_ns() - start_ns; }
    return unused;
}
static int order(const void *a, const void *b) { long long x = *(const long long *)a, y = *(const long long *)b; return (x > y) - (x < y); }

int main(int argc, char **argv) {
    FILE *f = argc > 2 ? fopen(argv[2], "rb") : NULL;
    if (!f) { fprintf(stderr, "사용법: compile|batch|load <파일> [요청 수] [일꾼 수]\n"); return 1; }
    fseek(f, 0, SEEK_END);
    long size = ftell(f);
    rewind(f);
    char *text = calloc(size + 1, 1);
    if (fread(text, 1, size, f) != (size_t)size) return 1;
    source = text;
    if (!strcmp(argv[1], "compile")) fputs(compile_source(text).s, stdout);
    else if (!strcmp(argv[1], "batch"))
        for (char *p = text; p <= text + size; p += strlen(p) + 1) {
            if (p > text) putchar(0);
            Text out = compile_source(p);
            fputs(out.s, stdout);
            free(out.s);
        }
    else {
        total = atol(argv[3]);
        int workers = atoi(argv[4]);
        done = calloc(total, sizeof *done);
        pthread_t *threads = calloc(workers, sizeof *threads);
        for (int i = 0; i < 200; i++) free(compile_source(text).s);
        start_ns = clock_ns();
        for (int i = 0; i < workers; i++) pthread_create(&threads[i], NULL, work, NULL);
        for (int i = 0; i < workers; i++) pthread_join(threads[i], NULL);
        qsort(done, total, sizeof *done, order);
        for (long i = 0; i < total; i++) printf("%lld ", done[i]);
    }
    return 0;
}
