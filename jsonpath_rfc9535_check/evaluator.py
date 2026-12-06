from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any, Iterable, Tuple

from .model import (ChildSegment, DescendantSegment, IndexSelector, MatchItem,
                    NameSelector, NOTHING, QueryAst, SliceSelector, WildcardSelector, FilterSelector, LiteralExpr, FunctionCallExpr, TestExpr, ComparisonExpr, LogicalNotExpr, LogicalAndExpr, LogicalOrExpr)
from .parser import parse_query


def format_normalized_path(parts: Iterable[Any]) -> str:
    result = '$'
    escapes = {'\b': r'\b', '\f': r'\f', '\n': r'\n', '\r': r'\r', '\t': r'\t', "'": r"\'", '\\': r'\\'}
    for part in parts:
        if isinstance(part, int):
            if part < 0:
                raise ValueError('Path indices must be non-negative')
            result += '[' + str(part) + ']'
        else:
            escaped = ''.join(escapes.get(c, '\\u%04x' % ord(c) if ord(c) < 32 else c) for c in part)
            result += "['" + escaped + "']"
    return result


def _number(value: Any) -> bool:
    return isinstance(value, (int, float, Decimal)) and not isinstance(value, bool)


def rfc_equal(a: Any, b: Any) -> bool:
    if a is NOTHING or b is NOTHING:
        return a is b
    if _number(a) and _number(b):
        try:
            return Decimal(str(a)) == Decimal(str(b))
        except InvalidOperation:
            return a == b
    if type(a) is not type(b):
        return False
    if isinstance(a, list):
        return len(a) == len(b) and all(rfc_equal(x, y) for x, y in zip(a, b))
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(rfc_equal(a[k], b[k]) for k in a)
    return a == b


def rfc_less_than(a: Any, b: Any) -> bool:
    if _number(a) and _number(b):
        try:
            return Decimal(str(a)) < Decimal(str(b))
        except InvalidOperation:
            return a < b
    return isinstance(a, str) and isinstance(b, str) and a < b


def _children(node: Tuple[Tuple[Any, ...], Any]):
    path, value = node
    if isinstance(value, dict):
        return [(path + (key,), child) for key, child in value.items()]
    if isinstance(value, list):
        return [(path + (i,), child) for i, child in enumerate(value)]
    return []


def _select(node, selectors, root):
    path, value = node
    result = []
    for selector in selectors:
        if isinstance(selector, NameSelector) and isinstance(value, dict) and selector.name in value:
            result.append((path + (selector.name,), value[selector.name]))
        elif isinstance(selector, IndexSelector) and isinstance(value, list):
            index = selector.index if selector.index >= 0 else len(value) + selector.index
            if 0 <= index < len(value):
                result.append((path + (index,), value[index]))
        elif isinstance(selector, SliceSelector) and isinstance(value, list):
            if selector.step != 0:
                for index in range(*slice(selector.start, selector.end, selector.step).indices(len(value))):
                    result.append((path + (index,), value[index]))
        elif isinstance(selector, FilterSelector):
            result.extend(child for child in _children(node) if _expr(selector.expression, root, child[1]))
        elif isinstance(selector, WildcardSelector):
            result.extend(_children(node))
    return result


def _expr(expr, root, current):
    if isinstance(expr, QueryAst):
        return _evaluate(expr, root, current)
    if isinstance(expr, LiteralExpr):
        return expr.value
    if isinstance(expr, TestExpr):
        result = _expr(expr.expression, root, current)
        return bool(result)
    if isinstance(expr, LogicalNotExpr):
        return not _expr(expr.expression, root, current)
    if isinstance(expr, LogicalAndExpr):
        terms = []
        cur = expr
        while isinstance(cur, LogicalAndExpr):
            terms.append(cur.right)
            cur = cur.left
        terms.append(cur)
        for term in reversed(terms):
            if not _expr(term, root, current):
                return False
        return True
    if isinstance(expr, LogicalOrExpr):
        terms = []
        cur = expr
        while isinstance(cur, LogicalOrExpr):
            terms.append(cur.right)
            cur = cur.left
        terms.append(cur)
        for term in reversed(terms):
            if _expr(term, root, current):
                return True
        return False
    def value(part):
        result = _expr(part, root, current)
        if isinstance(part, QueryAst):
            return result[0][1] if len(result) == 1 else NOTHING
        return result
    if isinstance(expr, ComparisonExpr):
        a, b = value(expr.left), value(expr.right)
        eq, lt, gt = rfc_equal(a, b), rfc_less_than(a, b), rfc_less_than(b, a)
        return {'==': eq, '!=': not eq, '<': lt, '<=': lt or eq, '>': gt, '>=': gt or eq}[expr.operator]
    if isinstance(expr, FunctionCallExpr):
        if expr.name in ('count', 'value'):
            nodes = _expr(expr.arguments[0], root, current)
            return len(nodes) if expr.name == 'count' else (nodes[0][1] if len(nodes) == 1 else NOTHING)
        args = [value(arg) for arg in expr.arguments]
        if expr.name == 'length':
            return len(args[0]) if isinstance(args[0], (str, list, dict)) else NOTHING
        if expr.name in ('match', 'search'):
            if not all(isinstance(arg, str) for arg in args):
                return False
            from .iregexp import compile_iregexp
            try:
                pattern = compile_iregexp(args[1])
                return (pattern.fullmatch(args[0]) if expr.name == 'match' else pattern.search(args[0])) is not None
            except (ValueError, RecursionError):
                return False
    return False


def _evaluate(ast, root, current):
    nodes = [((), root if ast.root == '$' else current)]
    for segment in ast.segments:
        selected = []
        for node in nodes:
            if isinstance(segment, ChildSegment):
                selected.extend(_select(node, segment.selectors, root))
            elif isinstance(segment, DescendantSegment):
                stack = [node]
                while stack:
                    item = stack.pop()
                    selected.extend(_select(item, segment.selectors, root))
                    stack.extend(reversed(_children(item)))
        nodes = selected
    return nodes


def evaluate_query(query: Any, data: Any):
    ast = parse_query(query) if isinstance(query, str) else query
    if not isinstance(ast, QueryAst):
        raise TypeError('Expected query text or QueryAst')
    nodes = _evaluate(ast, data, data)
    return tuple(MatchItem(format_normalized_path(path), value) for path, value in nodes)
