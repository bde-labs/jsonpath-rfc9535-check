from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from .model import (ChildSegment, DescendantSegment, FilterSelector, IndexSelector,
                    NameSelector, QueryAst, SliceSelector, WildcardSelector, LiteralExpr, FunctionCallExpr, TestExpr, ComparisonExpr, LogicalNotExpr, LogicalAndExpr, LogicalOrExpr)


class ParseError(ValueError):
    def __init__(self, code: str, position: int, message: str):
        super().__init__(message)
        self.code, self.position, self.message = code, position, message


def name_first(c: str) -> bool:
    if not c:
        return False
    n = ord(c)
    return c in '_' or 'a' <= c <= 'z' or 'A' <= c <= 'Z' or 0x80 <= n <= 0xd7ff or 0xe000 <= n <= 0x10ffff


def name_char(c: str) -> bool:
    return bool(c) and (name_first(c) or '0' <= c <= '9')


class Parser:
    def __init__(self, text: str):
        self.text = text
        self.pos = 0
        self.depth = 0

    def error(self, code: str, message: str = 'Invalid query') -> None:
        raise ParseError(code, self.pos, message)

    def peek(self) -> str:
        return self.text[self.pos:self.pos + 1]

    def space(self) -> bool:
        start = self.pos
        while self.peek() and self.peek() in ' \t\r\n':
            self.pos += 1
        return self.pos != start

    def string(self) -> str:
        quote = self.peek()
        self.pos += 1
        out = []
        escapes = {'\\': '\\', '/': '/', 'b': '\b', 'f': '\f', 'n': '\n', 'r': '\r', 't': '\t', quote: quote}
        while self.peek():
            c = self.peek()
            self.pos += 1
            if c == quote:
                return ''.join(out)
            if ord(c) < 32:
                self.error('unescaped_control_char')
            if 0xd800 <= ord(c) <= 0xdfff:
                self.error('invalid_string_escape')
            if c != '\\':
                out.append(c)
                continue
            c = self.peek()
            self.pos += 1
            if c in escapes:
                out.append(escapes[c])
            elif c == 'u':
                digits = self.text[self.pos:self.pos + 4]
                if not re.fullmatch(r'[0-9a-fA-F]{4}', digits):
                    self.error('invalid_string_escape')
                self.pos += 4
                n = int(digits, 16)
                if 0xd800 <= n <= 0xdbff:
                    tail = self.text[self.pos:self.pos + 6]
                    if not re.fullmatch(r'\\u[dD][c-fC-F][0-9a-fA-F]{2}', tail):
                        self.error('invalid_string_escape')
                    self.pos += 6
                    n = 0x10000 + ((n - 0xd800) << 10) + int(tail[2:], 16) - 0xdc00
                elif 0xdc00 <= n <= 0xdfff:
                    self.error('invalid_string_escape')
                out.append(chr(n))
            else:
                self.error('invalid_string_escape')
        self.error('invalid_string_escape', 'Unterminated string')
        return ''

    def integer(self, raw: str) -> int:
        if not re.fullmatch(r'0|-?[1-9][0-9]*', raw):
            self.error('invalid_integer_syntax')
        digits = raw.lstrip('-')
        if len(digits) > 16 or (len(digits) == 16 and digits > '9007199254740991'):
            self.error('integer_out_of_ijson_range')
        return int(raw)

    def bracket(self):
        self.pos += 1
        ws = self.space()
        selectors = []
        while True:
            c = self.peek()
            if c in ("'", '"'):
                selector = NameSelector(self.string())
            elif c == '*':
                self.pos += 1
                selector = WildcardSelector()
            elif c == '?':
                self.pos += 1
                selector = FilterSelector(self.logical())
            else:
                parts = []
                while True:
                    ws = self.space() or ws
                    start = self.pos
                    while self.peek() and self.peek() not in ':,] \t\r\n':
                        self.pos += 1
                    raw = self.text[start:self.pos]
                    parts.append(self.integer(raw) if raw else None)
                    ws = self.space() or ws
                    if self.peek() != ':':
                        break
                    self.pos += 1
                    if len(parts) >= 3:
                        self.error('invalid_integer_syntax')
                if len(parts) == 1:
                    if parts[0] is None:
                        self.error('invalid_integer_syntax')
                    selector = IndexSelector(parts[0])
                else:
                    selector = SliceSelector(parts[0], parts[1], parts[2] if len(parts) == 3 else None)
            selectors.append(selector)
            ws = self.space() or ws
            if self.peek() == ',':
                self.pos += 1
                ws = self.space() or ws
                continue
            if self.peek() != ']':
                self.error('invalid_selector')
            self.pos += 1
            return tuple(selectors), ws

    def query(self) -> QueryAst:
        root = self.peek()
        self.pos += 1
        segments = []
        while True:
            before = self.pos
            self.space()
            c = self.peek()
            if c == '[':
                selectors, ws = self.bracket()
                segments.append(ChildSegment(selectors, ws))
            elif c == '.':
                self.pos += 1
                descendant = self.peek() == '.'
                if descendant:
                    self.pos += 1
                if descendant and self.peek() == '[':
                    selectors, ws = self.bracket()
                elif self.peek() == '*':
                    self.pos += 1
                    selectors, ws = (WildcardSelector(),), False
                elif name_first(self.peek()):
                    start = self.pos
                    self.pos += 1
                    while name_char(self.peek()):
                        self.pos += 1
                    selectors, ws = (NameSelector(self.text[start:self.pos]),), False
                else:
                    self.error('invalid_descendant_segment' if descendant else 'invalid_member_name')
                segments.append((DescendantSegment if descendant else ChildSegment)(selectors, ws))
            else:
                self.pos = before
                break
        return QueryAst(root, tuple(segments))

    def logical(self):
        self.depth += 1
        if self.depth > 128:
            self.error('nesting_depth_exceeded')
        try:
            return self.disjunction()
        finally:
            self.depth -= 1

    def disjunction(self):
        left = self.conjunction()
        while True:
            self.space()
            if not self.text.startswith('||', self.pos):
                return left
            self.pos += 2
            left = LogicalOrExpr(left, self.conjunction())

    def conjunction(self):
        left = self.basic()
        while True:
            self.space()
            if not self.text.startswith('&&', self.pos):
                return left
            self.pos += 2
            left = LogicalAndExpr(left, self.basic())

    def basic(self):
        self.space()
        negated = self.peek() == '!'
        if negated:
            self.pos += 1
            if self.peek() == '!':
                self.error('double_negation_syntax')
            self.space()
        parenthesized = self.peek() == '('
        if parenthesized:
            self.pos += 1
            left = self.logical()
            self.space()
            if self.peek() != ')':
                self.error('invalid_filter')
            self.pos += 1
        else:
            left = self.operand()
        self.space()
        op = next ( (x for x in ('==', '!=', '<=', '>=', '<', '>') if self.text.startswith(x, self.pos)), None)
        if op:
            if parenthesized:
                self.error('paren_expr_in_comparison')
            if negated:
                self.error('negated_comparison_missing_parens')
            self.pos += len(op)
            self.space()
            return ComparisonExpr(left, op, self.operand())
        if isinstance(left, LiteralExpr):
            self.error('literal_as_test_expr')
        result = left if parenthesized else TestExpr(left)
        return LogicalNotExpr(result) if negated else result

    def operand(self):
        self.space()
        c = self.peek()
        if c in ('$', '@'):
            return self.query()
        if c in ("'", '"'):
            return LiteralExpr(self.string())
        match = re.match(r'-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?', self.text[self.pos:])
        if match:
            raw = match.group()
            self.pos += len(raw)
            if self.peek() and (self.peek().isdigit() or self.peek() in '.eE'):
                self.error('invalid_number_literal')
            try:
                return LiteralExpr(Decimal(raw))
            except InvalidOperation:
                self.error('invalid_number_literal')
        for word, value in (('true', True), ('false', False), ('null', None)):
            if self.text.startswith(word, self.pos) and not name_char(self.text[self.pos + len(word):self.pos + len(word) + 1]):
                self.pos += len(word)
                return LiteralExpr(value)
        match = re.match(r'[a-z][a-z0-9_]*', self.text[self.pos:])
        if not match:
            self.error('invalid_filter')
        name = match.group()
        self.pos += len(name)
        if self.peek() != '(':
            self.error('invalid_function_call')
        self.pos += 1
        args = []
        self.space()
        while self.peek() != ')':
            if not self.peek():
                self.error('invalid_function_call')
            start = self.pos
            try:
                arg = self.logical()
            except ParseError as error:
                if error.code != 'literal_as_test_expr':
                    raise
                self.pos = start
                arg = self.operand()
            if isinstance(arg, TestExpr):
                arg = arg.expression
            args.append(arg)
            self.space()
            if self.peek() != ',':
                break
            self.pos += 1
            self.space()
            if self.peek() == ')':
                self.error('invalid_function_call')
        if self.peek() != ')':
            self.error('invalid_function_call')
        self.pos += 1
        return FunctionCallExpr(name, tuple(args))


def parse_query(text: str) -> QueryAst:
    if not text:
        raise ParseError('empty_query', 0, 'Query is empty')
    quoted = None
    escaped = False
    for i, c in enumerate(text):
        if quoted:
            if escaped:
                escaped = False
            elif c == '\\':
                escaped = True
            elif c == quoted:
                quoted = None
        elif c in "'\"":
            quoted = c
        elif c.isspace() and c not in ' \t\r\n':
            raise ParseError('invalid_whitespace', i, 'Invalid whitespace')
    if text[0] in ' \t\r\n' or text[-1] in ' \t\r\n':
        raise ParseError('leading_trailing_whitespace', 0 if text[0] in ' \t\r\n' else len(text)-1, 'Leading or trailing whitespace')
    if text[0] != '$':
        raise ParseError('missing_root_identifier', 0, 'Query must start with $')
    parser = Parser(text)
    result = parser.query()
    if parser.pos != len(text):
        parser.error('invalid_member_name')
    return result
