from __future__ import annotations

import argparse
import json
import sys
from decimal import Decimal
from dataclasses import asdict
from .checker import MISSING, InputError, read_json, check_query, check_queries_file, check_bundle


def _escape_surrogates(text: str) -> str:
    if not any(0xD800 <= ord(ch) <= 0xDFFF for ch in text):
        return text
    return ''.join('\\u%04x' % ord(ch) if 0xD800 <= ord(ch) <= 0xDFFF else ch for ch in text)


def _json_dump(value):
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, list) or isinstance(value, tuple):
        return '[' + ', '.join(_json_dump(item) for item in value) + ']'
    if isinstance(value, dict):
        return '{' + ', '.join(_escape_surrogates(json.dumps(key, ensure_ascii=False)) + ': ' + _json_dump(item) for key, item in value.items()) + '}'
    return _escape_surrogates(json.dumps(value, ensure_ascii=False, allow_nan=False))


def main(argv=None):
    parser = argparse.ArgumentParser(description='Check RFC 9535 JSONPath queries')
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument('--query')
    inputs.add_argument('--queries-file')
    inputs.add_argument('--bundle')
    parser.add_argument('--data')
    parser.add_argument('--json', action='store_true')
    parser.add_argument('--strict', action='store_true')
    args = parser.parse_args(argv)
    try:
        data = read_json(args.data) if args.data else MISSING
        if args.query is not None:
            results = [check_query(args.query, data, args.strict)]
        elif args.queries_file:
            results = check_queries_file(args.queries_file, data, args.strict)
        else:
            results = check_bundle(args.bundle, data, args.strict)
    except InputError as error:
        print('error: ' + str(error), file=sys.stderr)
        return 2
    passed = sum(r.passed for r in results)
    warnings = sum(f.severity == 'warning' for r in results for f in r.findings)
    summary = {'total': len(results), 'valid': sum(r.valid for r in results), 'invalid': sum(not r.valid for r in results), 'passed': passed, 'failed': len(results)-passed, 'warnings': warnings}
    if args.json:
        print(_json_dump({'strict': args.strict, 'summary': summary, 'results': [asdict(r) for r in results]}))
    else:
        for r in results:
            print(_escape_surrogates(('PASS' if r.passed else 'FAIL') + (' (valid): ' if r.valid else ' (invalid): ') + r.query))
            for f in r.findings:
                print(_escape_surrogates('  %s: %s: %s' % (f.severity, f.code, f.message)))
            if r.matches is not None:
                print('  matches (%d):' % len(r.matches))
                for item in r.matches:
                    print('    %s => %s' % (_escape_surrogates(item.path), _json_dump(item.value)))
        print('Summary: %d/%d passed, %d failed, %d warning(s) (strict=%s).' % (passed, len(results), len(results)-passed, warnings, 'on' if args.strict else 'off'))
    return 0 if passed == len(results) else 1


if __name__ == '__main__':
    raise SystemExit(main())
