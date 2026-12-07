from __future__ import annotations

import json
from decimal import Decimal, DecimalException
from dataclasses import replace
from pathlib import Path
from .model import Finding, QueryResult
from .parser import parse_query, ParseError
from .evaluator import evaluate_query
from .typecheck import typecheck
from .dialect import classify


class InputError(ValueError):
    pass


MISSING = object()


def read_text(path):
    try:
        return Path(path).read_text(encoding='utf-8')
    except (OSError, UnicodeError) as error:
        raise InputError(str(error)) from error


def _reject_constant(value):
    raise ValueError('Invalid JSON constant: ' + value)


def read_json(path):
    try:
        return json.loads(read_text(path), parse_float=Decimal, parse_constant=_reject_constant)
    except (ValueError, RecursionError, DecimalException) as error:
        raise InputError(str(error)) from error


def check_query(query, data=MISSING, strict=False):
    try:
        ast = parse_query(query)
        findings = typecheck(ast)
    except ParseError as error:
        findings = (Finding('error', error.code, error.position, error.message),) + classify(query)
        ast = None
    valid = not any(f.severity == 'error' for f in findings)
    passed = valid and not (strict and any(f.severity == 'warning' for f in findings))
    matches = evaluate_query(ast, data) if valid and data is not MISSING else None
    return QueryResult(query, valid, passed, findings, matches)


def check_queries_file(path, data=MISSING, strict=False):
    results = [replace(check_query(line, data, strict), line=n)
               for n, line in enumerate(read_text(path).splitlines(), 1)
               if line and not line.startswith('#')]
    if not results:
        raise InputError('Empty queries file')
    return results


def check_bundle(bundle, data=MISSING, strict=False):
    if isinstance(bundle, (str, Path)):
        bundle = read_json(bundle)
    bundle_data = MISSING
    if isinstance(bundle, dict):
        bundle_data = bundle.get('data', MISSING)
        bundle = bundle.get('queries')
    if not isinstance(bundle, list) or not bundle:
        raise InputError('Bundle must contain a non-empty query list')
    results = []
    for entry in bundle:
        if not isinstance(entry, dict) or not isinstance(entry.get('query'), str) or ('id' in entry and not isinstance(entry['id'], str)) or ('expect_valid' in entry and not isinstance(entry['expect_valid'], bool)):
            raise InputError('Invalid bundle entry')
        actual_data = entry.get('data', data if data is not MISSING else bundle_data)
        result = check_query(entry['query'], actual_data, strict)
        expected = entry.get('expect_valid')
        has_warning = any(f.severity == 'warning' for f in result.findings)
        if expected is None:
            passed = result.passed
        else:
            passed = (result.valid == expected) and not (strict and has_warning)
        results.append(replace(result, passed=passed, id=entry.get('id'), expect_valid=expected))
    return results
