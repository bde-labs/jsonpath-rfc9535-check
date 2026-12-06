from __future__ import annotations

from .model import (Finding, QueryAst, FilterSelector, LiteralExpr, FunctionCallExpr,
                    TestExpr, ComparisonExpr, LogicalNotExpr, LogicalAndExpr, LogicalOrExpr)

SIGNATURES = {'length': ('value', ('value',)), 'count': ('value', ('nodes',)),
              'value': ('value', ('nodes',)), 'match': ('logical', ('value', 'value')),
              'search': ('logical', ('value', 'value'))}


def typecheck(ast):
    findings = []
    def error(code):
        findings.append(Finding('error', code, 0, code.replace('_', ' ')))
    def visit(expr):
        if isinstance(expr, QueryAst):
            for segment in expr.segments:
                for selector in segment.selectors:
                    if isinstance(selector, FilterSelector):
                        visit(selector.expression)
            return 'nodes'
        if isinstance(expr, LiteralExpr):
            return 'value'
        if isinstance(expr, FunctionCallExpr):
            signature = SIGNATURES.get(expr.name)
            types = [visit(arg) for arg in expr.arguments]
            if signature is None:
                error('unknown_function')
                return 'unknown'
            result, params = signature
            if len(params) != len(types):
                error('function_arity_mismatch')
            for arg, actual, expected in zip(expr.arguments, types, params):
                if expected == 'value' and actual == 'nodes':
                    if not arg.singular:
                        error('non_singular_query_for_value_param')
                elif actual != expected and actual != 'unknown':
                    error('type_mismatch_argument')
            if expr.name in ('match', 'search') and len(expr.arguments) == 2:
                pattern = expr.arguments[1]
                if isinstance(pattern, LiteralExpr) and isinstance(pattern.value, str):
                    from .iregexp import check_iregexp
                    findings.extend(check_iregexp(pattern.value))
            return result
        if isinstance(expr, TestExpr):
            kind = visit(expr.expression)
            if kind == 'value':
                error('value_type_as_test_expr')
            return 'logical'
        if isinstance(expr, ComparisonExpr):
            for part in (expr.left, expr.right):
                kind = visit(part)
                if kind == 'logical':
                    error('logical_type_in_comparison')
                if isinstance(part, QueryAst) and not part.singular:
                    error('non_singular_query_in_comparison')
            return 'logical'
        if isinstance(expr, LogicalNotExpr):
            visit(expr.expression)
        elif isinstance(expr, (LogicalAndExpr, LogicalOrExpr)):
            stack = [expr.right, expr.left]
            while stack:
                item = stack.pop()
                if isinstance(item, (LogicalAndExpr, LogicalOrExpr)):
                    stack.append(item.right)
                    stack.append(item.left)
                else:
                    visit(item)
        return 'logical'
    visit(ast)
    return tuple(findings)
