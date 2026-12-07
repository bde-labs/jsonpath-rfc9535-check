# jsonpath-rfc9535-check

Check JSONPath queries and inspect their results without network access.

![Checks](https://github.com/bde-labs/jsonpath-rfc9535-check/actions/workflows/checks.yml/badge.svg) ![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue) ![Zero Dependencies](https://img.shields.io/badge/dependencies-zero-brightgreen) ![MIT](https://img.shields.io/badge/license-MIT-blue)

## Quickstart

```sh
uvx --from git+https://github.com/bde-labs/jsonpath-rfc9535-check jsonpath-rfc9535-check --query '$.store.book'
pipx install git+https://github.com/bde-labs/jsonpath-rfc9535-check
python3 -B -m jsonpath_rfc9535_check --query '$.store.book[?@.price < 10].title' --data samples/store.json
```

```text
PASS (valid): $.store.book[?@.price < 10].title
  matches (1):
    $['store']['book'][1]['title'] => "Compact Parsers"
Summary: 1/1 passed, 0 failed, 0 warning(s) (strict=off).
```

## What it checks

The tool parses selectors and filters, checks standard function types, reports common dialect differences, and evaluates queries against JSON data. It emits normalized paths for matches.

## Scope and non-goals

This tool runs offline and does not fetch documents or execute scripts. Its I-Regexp implementation does not yet cover every character class construct.

## Contributing

Issues, fixtures, and pull requests are welcome. Run `bash check` before submitting changes.
