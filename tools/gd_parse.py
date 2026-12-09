import re

class Sym(str):
    """An unresolved identifier or expression, kept as text."""
    pass

class Parser:
    def __init__(self, text, consts=None):
        self.t = text
        self.i = 0
        self.consts = consts or {}

    def ws(self):
        t = self.t
        n = len(t)
        while self.i < n:
            c = t[self.i]
            if c in ' \t\r\n':
                self.i += 1
            elif c == '#':
                while self.i < n and t[self.i] != '\n':
                    self.i += 1
            else:
                break

    def peek(self):
        self.ws()
        return self.t[self.i] if self.i < len(self.t) else ''

    def value(self):
        v = self.atom()
        # binary + for string concatenation, and arithmetic on numbers
        while True:
            self.ws()
            if self.t.startswith('+', self.i) and not self.t.startswith('+=', self.i):
                self.i += 1
                w = self.atom()
                if isinstance(v, str) and isinstance(w, str) and not isinstance(v, Sym) and not isinstance(w, Sym):
                    v = v + w
                elif isinstance(v, (int, float)) and isinstance(w, (int, float)):
                    v = v + w
                else:
                    v = Sym(str(v) + '+' + str(w))
            elif self.t.startswith('*', self.i) or (self.t.startswith('-', self.i) and not self.t.startswith('->', self.i)):
                op = self.t[self.i]
                self.i += 1
                w = self.atom()
                if isinstance(v, (int, float)) and isinstance(w, (int, float)):
                    v = v * w if op == '*' else v - w
                else:
                    v = Sym(str(v) + op + str(w))
            else:
                return v

    def atom(self):
        self.ws()
        t = self.t
        c = t[self.i]
        if c == '{':
            return self.dict_()
        if c == '[':
            return self.list_()
        if c == '"' or (c == '&' and t[self.i+1] == '"') or (c == '^' and t[self.i+1] == '"'):
            if c in '&^':
                self.i += 1
            return self.string()
        if c == "'":
            return self.string("'")
        if c == '-' or c.isdigit() or (c == '.' and t[self.i+1].isdigit()):
            m = re.compile(r'-?(0x[0-9a-fA-F]+|\d[\d_]*\.?\d*(?:[eE][-+]?\d+)?|\.\d+)').match(t, self.i)
            s = m.group(0)
            self.i = m.end()
            if s.startswith(('0x', '-0x')):
                return int(s, 16)
            s = s.replace('_', '')
            return float(s) if ('.' in s or 'e' in s.lower()) else int(s)
        if c == '(':
            self.i += 1
            v = self.value()
            self.ws()
            assert t[self.i] == ')'
            self.i += 1
            return v
        m = re.compile(r'[A-Za-z_][A-Za-z_0-9]*(?:\.[A-Za-z_][A-Za-z_0-9]*)*').match(t, self.i)
        if not m:
            raise ValueError('bad atom at %d: %r' % (self.i, t[self.i:self.i+40]))
        name = m.group(0)
        self.i = m.end()
        if name == 'true':
            return True
        if name == 'false':
            return False
        if name == 'null':
            return None
        if t.startswith('(', self.i):
            self.i += 1
            args = []
            while True:
                if self.peek() == ')':
                    self.i += 1
                    break
                args.append(self.value())
                if self.peek() == ',':
                    self.i += 1
            if name == 'Color':
                return {'__color': args[0] if args else None}
            if name in ('Vector2', 'Vector2i'):
                return {'__vec': args}
            return Sym('%s(%s)' % (name, ','.join(map(str, args))))
        if name in self.consts:
            return self.consts[name]
        return Sym(name)

    def string(self, q='"'):
        t = self.t
        assert t[self.i] == q
        self.i += 1
        out = []
        while True:
            c = t[self.i]
            if c == '\\':
                n = t[self.i+1]
                out.append({'n': '\n', 't': '\t', '"': '"', "'": "'", '\\': '\\'}.get(n, n))
                self.i += 2
            elif c == q:
                self.i += 1
                break
            else:
                out.append(c)
                self.i += 1
        return ''.join(out)

    def dict_(self):
        self.i += 1
        d = {}
        while True:
            if self.peek() == '}':
                self.i += 1
                return d
            k = self.value()
            self.ws()
            if self.t[self.i] == ':':
                self.i += 1
            elif self.t[self.i] == '=':
                self.i += 1
            else:
                raise ValueError('expected : at %d %r' % (self.i, self.t[self.i:self.i+40]))
            v = self.value()
            d[k] = v
            if self.peek() == ',':
                self.i += 1

    def list_(self):
        self.i += 1
        a = []
        while True:
            if self.peek() == ']':
                self.i += 1
                return a
            a.append(self.value())
            if self.peek() == ',':
                self.i += 1


def extract_literal(src, name, consts=None):
    """Find 'const NAME ... = <literal>' or 'static var NAME = ...' and parse the literal."""
    m = re.search(r'^(?:static\s+)?(?:const|var)\s+' + re.escape(name) + r'\b[^=\n]*:?=\s*', src, re.M)
    if not m:
        raise KeyError(name)
    p = Parser(src, consts)
    p.i = m.end()
    return p.value()


def fix_mojibake(s):
    if not isinstance(s, str):
        return s
    if 'Ã' in s or 'â€' in s:
        try:
            return s.encode('cp1252').decode('utf-8')
        except Exception:
            try:
                return s.encode('latin-1').decode('utf-8')
            except Exception:
                return s
    return s
