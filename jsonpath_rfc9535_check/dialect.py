from __future__ import annotations

import re
from .model import Finding


def classify(text):
    masked = list(text)
    quote = None
    escaped = False
    for i, c in enumerate(text):
        if quote:
            masked[i] = ' '
            if escaped: escaped = False
            elif c == '\\': escaped = True
            elif c == quote: quote = None
        elif c in "'\"":
            quote = c
            masked[i] = ' '
    text_mask = ''.join(masked)
    text_mask = re.sub(r'(?<![A-Za-z0-9_])(?:0|[1-9][0-9]*)(?:\.[0-9]+)?[eE][+-][0-9]+', lambda m: ' ' * len(m.group()), text_mask)
    patterns = [
        ('dialect_missing_root', r'^[^\s$]', 'Start the query with $.'),
        ('dialect_unquoted_bracket_key', r'\[\s*[A-Za-z_][A-Za-z0-9_]*\s*\]', 'Quote member names inside brackets.'),
        ('dialect_regex_operator', r'=~', 'Use match() or search().'),
        ('dialect_single_equals', r'(?<![!<>=])=(?!=|~)', 'Use == for equality.'),
        ('dialect_keyword_boolean_op', r'\?.*\b(?:and|or|not)\b', 'Use &&, ||, or !.'),
        ('dialect_parent_operator', r'\^', 'Select from the root or restructure the query.'),
        ('dialect_property_name_operator', r'(?<!=)~', 'Select member values by name.'),
        ('dialect_script_or_arithmetic', r'\[\s*\(|\?.*\s[+*/%\-]\s|\?.*[A-Za-z0-9_)\]]\s*[+/%]\s*[A-Za-z0-9_(@$]', 'Use selectors and comparisons without arithmetic.')]
    result = []
    for code, pattern, hint in patterns:
        match = re.search(pattern, text_mask)
        if match:
            result.append(Finding('error', code, match.start(), code.replace('_', ' '), hint))
    return tuple(result)
