from __future__ import annotations

import re
import unicodedata
from functools import lru_cache
from .model import Finding

VALID_CATEGORIES = frozenset('Lu Ll Lt Lm Lo Mn Mc Me Nd Nl No Pc Pd Ps Pe Pi Pf Po Sm Sc Sk So Zs Zl Zp Cc Cf Co Cn L M N P S Z C'.split())


@lru_cache(maxsize=None)
def _category(name, inverse):
    intervals = []
    start = None
    for n in range(0x110000):
        included = not 0xd800 <= n <= 0xdfff and ((unicodedata.category(chr(n)).startswith(name)) != inverse)
        if included and start is None:
            start = n
        elif not included and start is not None:
            intervals.append((start, n - 1))
            start = None
    if start is not None:
        intervals.append((start, 0x10ffff))
    return tuple(intervals)


def _format_intervals(intervals):
    return ''.join('\\U%08x' % a + ('-\\U%08x' % b if b != a else '') for a, b in intervals)


def _translate(pattern):
    findings = []
    out = []
    i = 0
    depth = 0
    def fail(code, pos):
        findings.append(Finding('error', code, pos, 'Invalid I-Regexp'))
        raise ValueError(code)
    try:
        while i < len(pattern):
            c = pattern[i]
            if c == '\\':
                if i + 1 == len(pattern):
                    fail('iregexp_invalid_syntax', i)
                n = pattern[i + 1]
                if n in 'dDwWsSbBAZ': fail('iregexp_shorthand_forbidden', i)
                if n in '123456789': fail('iregexp_backref_forbidden', i)
                if n in 'pP':
                    m = re.match(r'\\[pP]\{([A-Za-z]+)\}', pattern[i:])
                    if not m or m.group(1) not in VALID_CATEGORIES: fail('iregexp_invalid_syntax', i)
                    out.append('[' + _format_intervals(_category(m.group(1), n == 'P')) + ']')
                    i += len(m.group())
                    continue
                if n not in '()*+-.?[]\\^nrt{|}': fail('iregexp_invalid_syntax', i)
                out.append('\\' + n)
                i += 2
                continue
            if c == '[':
                end = i + 1
                negate = end < len(pattern) and pattern[end] == '^'
                if negate:
                    end += 1
                tokens = []
                while end < len(pattern) and pattern[end] != ']':
                    char = pattern[end]
                    if char == '[':
                        fail('iregexp_invalid_syntax', end)
                    if char == '\\':
                        end += 1
                        if end >= len(pattern):
                            fail('iregexp_invalid_syntax', end)
                        char = pattern[end]
                        if char in 'pP':
                            m = re.match(r'\\[pP]\{([A-Za-z]+)\}', pattern[end - 1:])
                            if not m or m.group(1) not in VALID_CATEGORIES:
                                fail('iregexp_invalid_syntax', end - 1)
                            tokens.append((_category(m.group(1), char == 'P'), True))
                            end += len(m.group()) - 1
                            continue
                        if char in 'dDwWsSbBAZ': fail('iregexp_shorthand_forbidden', end - 1)
                        if char in '123456789': fail('iregexp_backref_forbidden', end - 1)
                        if char not in '()*+-.?[]\\^nrt{|}': fail('iregexp_invalid_syntax', end - 1)
                        char = {'n': '\n', 'r': '\r', 't': '\t'}.get(char, char)
                        tokens.append((char, True))
                    else:
                        tokens.append((char, False))
                    end += 1
                if end >= len(pattern) or not tokens:
                    fail('iregexp_invalid_syntax', i)
                intervals = []
                j = 0
                while j < len(tokens):
                    first, escaped = tokens[j]
                    if first == '-' and not escaped:
                        fail('iregexp_invalid_syntax', i)
                    if isinstance(first, tuple):
                        intervals.extend(first)
                        j += 1
                        continue
                    low = high = ord(first)
                    if j + 1 < len(tokens) and tokens[j + 1] == ('-', False):
                        if j + 2 >= len(tokens) or tokens[j + 2] == ('-', False):
                            fail('iregexp_invalid_syntax', i)
                        if isinstance(tokens[j + 2][0], tuple):
                            fail('iregexp_invalid_syntax', i)
                        high = ord(tokens[j + 2][0])
                        if low > high:
                            fail('iregexp_invalid_syntax', i)
                        j += 2
                    intervals.append((low, high))
                    j += 1
                intervals.sort()
                merged = []
                for low, high in intervals:
                    if merged and low <= merged[-1][1] + 1:
                        merged[-1] = (merged[-1][0], max(merged[-1][1], high))
                    else:
                        merged.append((low, high))
                if negate:
                    inverse = []
                    low = 0
                    for first, last in merged:
                        if low < first: inverse.append((low, first - 1))
                        low = last + 1
                    if low <= 0x10ffff: inverse.append((low, 0x10ffff))
                    merged = inverse
                scalar = []
                for low, high in merged:
                    if low < 0xd800: scalar.append((low, min(high, 0xd7ff)))
                    if high > 0xdfff: scalar.append((max(low, 0xe000), high))
                out.append('[' + ''.join('\\U%08x' % low + ('-\\U%08x' % high if high != low else '') for low, high in scalar) + ']')
                i = end + 1
                continue
            if c == '(':
                if pattern[i:i+2] == '(?': fail('iregexp_group_extension_forbidden', i)
                depth += 1
                out.append('(?:')
            elif c == ')':
                depth -= 1
                if depth < 0: fail('iregexp_invalid_syntax', i)
                out.append(c)
            elif c in '^$':
                findings.append(Finding('warning', 'iregexp_anchor_literal_trap', i, 'Anchors are literals', 'Use match() for full-string matching; use \\^ or [$] for literals.'))
                out.append('\\' + c)
            elif c == '.': out.append('[^\\n\\r]')
            elif c in '*+?':
                if i + 1 < len(pattern) and pattern[i+1] in '?+': fail('iregexp_non_greedy_quantifier', i)
                out.append(c)
            elif c == '{':
                m = re.match(r'\{(0|[1-9][0-9]*)(?:,(0|[1-9][0-9]*)?)?\}', pattern[i:])
                if not m or (m.group(2) is not None and int(m.group(1)) > int(m.group(2))): fail('iregexp_invalid_syntax', i)
                i += len(m.group()) - 1
                if i + 1 < len(pattern) and pattern[i+1] in '?+': fail('iregexp_non_greedy_quantifier', i)
                out.append(m.group())
            elif c in '}]': fail('iregexp_invalid_syntax', i)
            else: out.append(c)
            i += 1
        if depth: fail('iregexp_invalid_syntax', i)
        try:
            compiled = re.compile(''.join(out))
        except (re.error, OverflowError, RecursionError):
            fail('iregexp_invalid_syntax', i)
        return compiled, tuple(findings)
    except (ValueError, OverflowError, RecursionError):
        if not any(f.severity == 'error' for f in findings):
            findings.append(Finding('error', 'iregexp_invalid_syntax', i, 'Invalid I-Regexp'))
        return None, tuple(findings)


def check_iregexp(pattern):
    return _translate(pattern)[1]


def compile_iregexp(pattern):
    compiled, findings = _translate(pattern)
    if compiled is None:
        raise ValueError(findings[0].message)
    return compiled
