from __future__ import annotations

import unittest
from jsonpath_rfc9535_check import ParseError, parse_query
from jsonpath_rfc9535_check.model import NameSelector


class ParserTests(unittest.TestCase):
    def test_basic_queries(self):
        for query in ('$', '$.café', '$.*', "$['a',0]", "$ ['a']", '$ .a', '$[::-1]'):
            with self.subTest(query=query):
                parse_query(query)

    def test_whitespace_and_root(self):
        for query, code in [('', 'empty_query'), (' $.a', 'leading_trailing_whitespace'),
                            ('$.a ', 'leading_trailing_whitespace'), ('$\u00a0.a', 'invalid_whitespace'),
                            ('a', 'missing_root_identifier')]:
            with self.subTest(query=query), self.assertRaises(ParseError) as err:
                parse_query(query)
            self.assertEqual(err.exception.code, code)

    def test_strings(self):
        ast = parse_query(r"$['\uD83D\uDE00']")
        self.assertEqual(ast.segments[0].selectors[0], NameSelector('😀'))
        for query in (r"$['\uD800']", r"$['\uDC00']", r'''$['\"']''', "$['\x00']"):
            with self.subTest(query=query), self.assertRaises(ParseError):
                parse_query(query)

    def test_integer_bounds(self):
        for value in ('9007199254740991', '-9007199254740991'):
            parse_query('$[' + value + ']')
        for value in ('9007199254740992', '-9007199254740992', '-0', '01', '-01', '+1'):
            with self.subTest(value=value), self.assertRaises(ParseError):
                parse_query('$[' + value + ']')

    def test_singularity(self):
        self.assertTrue(parse_query("$ ['a']").singular)
        self.assertFalse(parse_query("$[ 'a' ]").singular)
        self.assertFalse(parse_query('$..a').singular)


if __name__ == '__main__':
    unittest.main()


class EvaluatorTests(unittest.TestCase):
    def test_paths_slices_and_duplicates(self):
        from jsonpath_rfc9535_check import evaluate_query, format_normalized_path
        self.assertEqual([m.value for m in evaluate_query('$[::-1]', [1, 2, 3])], [3, 2, 1])
        self.assertEqual(evaluate_query('$[::0]', [1, 2]), ())
        self.assertEqual([m.value for m in evaluate_query('$[0,0]', [1])], [1, 1])
        self.assertEqual(format_normalized_path(("a'\\\n\x07é", 0)), r"$['a\'\\\n\u0007é'][0]")

    def test_descendant_and_comparisons(self):
        from jsonpath_rfc9535_check import evaluate_query, NOTHING
        from jsonpath_rfc9535_check.evaluator import rfc_equal, rfc_less_than
        self.assertEqual([m.path for m in evaluate_query('$..*', {'a': [1]})], ["$['a']", "$['a'][0]"])
        self.assertTrue(rfc_equal(NOTHING, NOTHING))
        self.assertFalse(rfc_equal(NOTHING, None))
        self.assertFalse(rfc_equal([1], [True]))
        self.assertFalse(rfc_less_than(False, 1))


class IntegrationTests(unittest.TestCase):
    def test_filter_comparisons_and_selectors(self):
        from jsonpath_rfc9535_check import evaluate_query
        data = {'items': [{'x': 1}, {'x': 2}, {}]}
        self.assertEqual([m.value for m in evaluate_query('$.items[?@.x == 1]', data)], [{'x': 1}])
        self.assertEqual([m.value for m in evaluate_query('$.items[-1]', data)], [{}])
        self.assertEqual([m.value for m in evaluate_query("$['items'][1 : 2]", data)], [{'x': 2}])
        with self.assertRaises(ParseError):
            parse_query('$.[0]')

    def test_filter_type_checking(self):
        from jsonpath_rfc9535_check import check_query
        cases = {'$[?length(@.a)]': 'value_type_as_test_expr',
                 '$[?count(1) == 1]': 'type_mismatch_argument',
                 '$[?match(@.a, "x") == true]': 'logical_type_in_comparison',
                 '$[?@[ \'a\' ] == 1]': 'non_singular_query_in_comparison',
                 '$[?length(@.*) == 1]': 'non_singular_query_for_value_param'}
        for query, code in cases.items():
            with self.subTest(query=query):
                self.assertIn(code, [f.code for f in check_query(query).findings])
        self.assertTrue(check_query("$[?@ ['a'] == 1]").valid)

    def test_functions_and_nothing(self):
        from jsonpath_rfc9535_check import evaluate_query
        data = [{'x': 'abc', 'a': [1, 2]}, {'x': 'b', 'a': []}, {}]
        cases = [('$[?length(@.x) == 3]', [data[0]]),
                 ('$[?count(@.a[*]) == 2]', [data[0]]),
                 ('$[?value(@.a[*]) == 1]', []),
                 ('$[?match(@.x, "abc")]', [data[0]]),
                 ('$[?search(@.x, "b")]', data[:2]),
                 ('$[?@.missing == @.other]', data)]
        for query, expected in cases:
            with self.subTest(query=query):
                self.assertEqual([m.value for m in evaluate_query(query, data)], expected)

    def test_iregexp(self):
        from jsonpath_rfc9535_check import check_iregexp, compile_iregexp
        for pattern, code in [(r'\d', 'iregexp_shorthand_forbidden'), ('(?=a)', 'iregexp_group_extension_forbidden'),
                              (r'(a)\1', 'iregexp_backref_forbidden'), ('a*?', 'iregexp_non_greedy_quantifier'),
                              ('[z-a]', 'iregexp_invalid_syntax'), ('a{01}', 'iregexp_invalid_syntax'),
                              ('a{00}', 'iregexp_invalid_syntax'), ('a{1,02}', 'iregexp_invalid_syntax'),
                              ('a{01,2}', 'iregexp_invalid_syntax'), ('a{1,0}', 'iregexp_invalid_syntax')]:
            with self.subTest(pattern=pattern):
                self.assertEqual(check_iregexp(pattern)[0].code, code)
        for valid_qty in ('a{0}', 'a{0,0}', 'a{0,2}', 'a{1,}', 'a{1,2}'):
            with self.subTest(pattern=valid_qty):
                self.assertEqual(check_iregexp(valid_qty), ())
        self.assertEqual(check_iregexp('^a$')[0].severity, 'warning')
        self.assertIsNotNone(compile_iregexp('^a$').fullmatch('^a$'))
        self.assertIsNone(compile_iregexp('.').fullmatch('\r'))

    def test_dialect_and_masking(self):
        from jsonpath_rfc9535_check import check_query
        for query, code in [('store.x', 'dialect_missing_root'), ('$[store]', 'dialect_unquoted_bracket_key'),
                            ('$[?@.a = 1]', 'dialect_single_equals'), ('$[?@.a =~ /a/]', 'dialect_regex_operator'),
                            ('$..a^', 'dialect_parent_operator'), ('$.a~', 'dialect_property_name_operator'),
                            ('$[(@.x - 1)]', 'dialect_script_or_arithmetic'),
                            ('$[?@.a and @.b]', 'dialect_keyword_boolean_op')]:
            self.assertIn(code, [f.code for f in check_query(query).findings])
        self.assertEqual(check_query("$['a+b']").findings, ())

    def test_nesting_guard(self):
        from jsonpath_rfc9535_check import check_query
        result = check_query('$[?' + '(' * 140 + '@.a' + ')' * 140 + ']')
        self.assertEqual(result.findings[0].code, 'nesting_depth_exceeded')

    def test_bundle_precedence_and_expectations(self):
        from jsonpath_rfc9535_check import check_bundle
        bundle = {'data': [1], 'queries': [{'query': '$', 'data': None, 'expect_valid': True},
                                            {'query': '$[-0]', 'expect_valid': False}]}
        result = check_bundle(bundle, data=[2])
        self.assertTrue(all(r.passed for r in result))
        self.assertIsNone(result[0].matches[0].value)

    def test_samples_and_cli(self):
        import json
        import subprocess
        import sys
        from pathlib import Path
        root = Path(__file__).resolve().parent.parent
        for module in ('jsonpath_rfc9535_check', 'jsonpath_rfc9535_check.cli'):
            def run(*args):
                return subprocess.run([sys.executable, '-B', '-m', module, *args], cwd=root, capture_output=True, text=True)
            self.assertEqual(run('--queries-file', 'samples/valid_queries.txt', '--data', 'samples/store.json').returncode, 0)
            self.assertEqual(run('--queries-file', 'samples/failing_queries.txt').returncode, 1)
            bundle = run('--bundle', 'samples/bundle_sample.json', '--json')
            self.assertEqual(bundle.returncode, 0)
            self.assertEqual(json.loads(bundle.stdout)['summary']['passed'], 5)
            self.assertEqual(run().returncode, 2)

    def test_character_classes_and_categories(self):
        from jsonpath_rfc9535_check import compile_iregexp, check_iregexp
        from jsonpath_rfc9535_check.iregexp import VALID_CATEGORIES
        self.assertEqual(len(VALID_CATEGORIES), 36)
        self.assertNotIn('Cs', VALID_CATEGORIES)
        self.assertIsNotNone(compile_iregexp(r'\p{Lu}\p{Nd}+').fullmatch('É٢'))
        self.assertIsNone(compile_iregexp(r'\P{N}').fullmatch('٢'))
        self.assertIsNotNone(compile_iregexp('[$]').fullmatch('$'))
        self.assertIsNotNone(compile_iregexp('[a&&b]').fullmatch('&'))
        self.assertEqual(check_iregexp('[--a]')[0].code, 'iregexp_invalid_syntax')

    def test_cli_input_errors(self):
        import contextlib
        import io
        from unittest.mock import patch
        from jsonpath_rfc9535_check.cli import main
        from jsonpath_rfc9535_check import check_bundle, InputError
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(['--queries-file', 'no-such-file']), 2)
            with patch('pathlib.Path.read_text', side_effect=UnicodeDecodeError('utf8', b'\xff', 0, 1, 'bad')):
                self.assertEqual(main(['--bundle', 'fixture']), 2)
        for bundle in ([], [{'expect_valid': False}], [{'query': '$', 'expect_valid': 1}]):
            with self.subTest(bundle=bundle), self.assertRaises(InputError):
                check_bundle(bundle)

    def test_strict_warning_and_bundle_precedence(self):
        from jsonpath_rfc9535_check import check_query, check_bundle
        query = '$[?match(@.id, "^x$")]'
        self.assertTrue(check_query(query).passed)
        self.assertFalse(check_query(query, strict=True).passed)
        results = check_bundle({'data': 1, 'queries': [{'query': '$'}, {'query': '$', 'data': None}]}, data=2)
        self.assertEqual(results[0].matches[0].value, 2)
        self.assertIsNone(results[1].matches[0].value)


class RequiredTests(unittest.TestCase):
    def codes(self, query):
        from jsonpath_rfc9535_check import check_query
        return [f.code for f in check_query(query).findings]

    def test_valid_basic_and_shorthand_queries(self):
        ParserTests().test_basic_queries()

    def test_rejects_empty_and_leading_trailing_whitespace(self):
        ParserTests().test_whitespace_and_root()

    def test_rejects_non_rfc9535_whitespace(self):
        for c in ('\x0b', '\x0c', '\u00a0'):
            self.assertIn('invalid_whitespace', self.codes('$' + c + '.a'))

    def test_rejects_invalid_member_name_and_descendant_whitespace(self):
        for q in ('$.foo-bar', '$. a', '$.. a', '$...a', '$..'):
            self.assertTrue(self.codes(q), q)

    def test_string_asymmetric_escapes_and_control_chars(self):
        ParserTests().test_strings()
        for q in (r"$['\'']", r'$["\""]', r"$['\/']", "$['\x7f']"):
            parse_query(q)
        for q in (r'''$["\'"]''', "$['\x1f']"):
            self.assertTrue(self.codes(q))

    def test_string_utf16_surrogate_pairs_and_lone_surrogates(self):
        ParserTests().test_strings()

    def test_selector_int_syntax_and_ijson_bounds(self):
        ParserTests().test_integer_bounds()
        self.assertIn('integer_out_of_ijson_range', self.codes('$[' + '9' * 5000 + ']'))

    def test_filter_number_literals_and_exact_comparison(self):
        from decimal import Decimal
        from jsonpath_rfc9535_check import evaluate_query
        for value in ('-0', '-0.0', '1e2', '1e-2', '1e9999', '0.1234567890123456789'):
            self.assertEqual(len(evaluate_query('$[?@ == ' + value + ']', [Decimal(value)])), 1)
        self.assertTrue(self.codes('$[?@ == 01]'))

    def test_singular_query_inner_whitespace_and_non_singular_compare(self):
        for q in ("$[?@[ 'a' ] == 1]", "$[?@[ 0 ] == 1]", "$[?@[0 ] == 1]", "$[?@[ 0] == 1]", '$[?@.a[*] == 1]', '$[?@..x == 1]'):
            with self.subTest(query=q):
                self.assertIn('non_singular_query_in_comparison', self.codes(q))
        self.assertIn('non_singular_query_for_value_param', self.codes('$[?length(@[0 ]) == 1]'))
        for q in ("$[?@ ['a'] == 1]", "$[?@ [0] == 1]", "$[?@[ 'a' ]]", "$[?@[ 0 ]]", "$[?count(@[ 'a' ]) == 1]"):
            with self.subTest(query=q):
                self.assertEqual(self.codes(q), [])

    def test_filter_grammar_traps(self):
        for q, code in [('$[?true]', 'literal_as_test_expr'), ('$[?1]', 'literal_as_test_expr'), ('$[?!!@.a]', 'double_negation_syntax'), ('$[?!@.a == 1]', 'negated_comparison_missing_parens'), ('$[?(@.a) == 1]', 'paren_expr_in_comparison')]:
            self.assertIn(code, self.codes(q))
        for q in ('$[?!(@.a == 1)]', '$[?!(!@.a)]'):
            self.assertEqual(self.codes(q), [])

    def test_function_typecheck_value_type_as_test_expr(self):
        for q in ('$[?length(@.a)]', '$[?count(@.*)]', '$[?value(@.a)]'):
            self.assertIn('value_type_as_test_expr', self.codes(q))

    def test_function_typecheck_logical_type_in_comparison(self):
        for q in ('$[?match(@.a, "x") == true]', '$[?search(@.a, "x") != false]'):
            self.assertIn('logical_type_in_comparison', self.codes(q))

    def test_function_typecheck_unknown_arity_and_param_types(self):
        for q, code in [('$[?foo(@)]', 'unknown_function'), ('$[?count() == 1]', 'function_arity_mismatch'), ('$[?length(@.*) == 1]', 'non_singular_query_for_value_param'), ('$[?count(1) == 1]', 'type_mismatch_argument'), ('$[?length(match(@.a, "x")) == 1]', 'type_mismatch_argument'), ('$[?count(@.*,) == 1]', 'invalid_function_call')]:
            self.assertIn(code, self.codes(q), q)
        for q in ('$[?Count(@)]', '$[?count (@)]'):
            self.assertTrue(self.codes(q))

    def test_iregexp_rejects_pcre_extensions_and_invalid_escapes(self):
        from jsonpath_rfc9535_check import check_iregexp, check_query, compile_iregexp, evaluate_query
        cases = [
            (r'\d', 'iregexp_shorthand_forbidden'),
            (r'\w', 'iregexp_shorthand_forbidden'),
            (r'\s', 'iregexp_shorthand_forbidden'),
            (r'\b', 'iregexp_shorthand_forbidden'),
            ('(?=a)', 'iregexp_group_extension_forbidden'),
            ('(?:a)', 'iregexp_group_extension_forbidden'),
            ('(?i)a', 'iregexp_group_extension_forbidden'),
            (r'(a)\1', 'iregexp_backref_forbidden'),
            ('a*?', 'iregexp_non_greedy_quantifier'),
            ('a{1,2}?', 'iregexp_non_greedy_quantifier'),
            (r'\$', 'iregexp_invalid_syntax'),
            (r'\/', 'iregexp_invalid_syntax'),
            ('[]', 'iregexp_invalid_syntax'),
            ('[^]', 'iregexp_invalid_syntax'),
            ('[z-a]', 'iregexp_invalid_syntax'),
            ('[--a]', 'iregexp_invalid_syntax'),
            ('{,3}', 'iregexp_invalid_syntax'),
            ('{5,2}', 'iregexp_invalid_syntax'),
            (r'\p{Cs}', 'iregexp_invalid_syntax'),
            (r'\p{Bogus}', 'iregexp_invalid_syntax'),
            ('a{' + '9' * 5000 + ',2}', 'iregexp_invalid_syntax'),
        ]
        for p, expected_code in cases:
            with self.subTest(pattern=p[:30]):
                found = check_iregexp(p)
                self.assertTrue(any(f.severity == 'error' and f.code == expected_code for f in found), (p[:30], found))
        deep = '(' * 600 + 'a' + ')' * 600
        self.assertIsInstance(check_iregexp(deep), tuple)
        self.assertIsNotNone(check_query('$[?match(@.a, "' + deep + '")]'))
        self.assertEqual(evaluate_query('$[?match(@.a, @.pat)]', [{'a': 'a', 'pat': deep}]), ())
        self.assertIsNotNone(compile_iregexp(r'[\p{Lu}\p{Nd}]').fullmatch('É'))
        self.assertIsNotNone(compile_iregexp(r'[^\P{N}]').fullmatch('٢'))

    def test_iregexp_anchor_warning_and_strict_mode(self):
        import contextlib, io
        from jsonpath_rfc9535_check import check_query, evaluate_query
        from jsonpath_rfc9535_check.cli import main
        IntegrationTests().test_strict_warning_and_bundle_precedence()
        IntegrationTests().test_iregexp()
        anchored = '$[?match(@.id, "^bk-[0-9]+$")]'
        res = check_query(anchored)
        self.assertTrue(res.valid and res.passed)
        self.assertEqual({(f.severity, f.code) for f in res.findings}, {('warning', 'iregexp_anchor_literal_trap')})
        self.assertFalse(check_query(anchored, strict=True).passed)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(['--query', anchored]), 0)
            self.assertEqual(main(['--query', anchored, '--strict']), 1)
        data = [{'id': '^bk-1$'}, {'id': 'bk-1'}]
        self.assertEqual([m.value for m in evaluate_query(anchored, data)], [{'id': '^bk-1$'}])
        self.assertEqual(check_query('$[?match(@.id, "[$]")]').findings, ())

    def test_iregexp_dot_and_unicode_categories_eval(self):
        IntegrationTests().test_character_classes_and_categories()
        from jsonpath_rfc9535_check import check_query
        for q, data, count in [('$[?match(@.a, 123)]', [{'a': '123'}], 0), ('$[?match(@.a, @.pat)]', [{'a': 'A', 'pat': '[A-Z]'}, {'a': 'x', 'pat': r'\d'}], 1)]:
            result = check_query(q, data)
            self.assertTrue(result.valid)
            self.assertEqual(len(result.matches), count)

    def test_dialect_traps_all_eight_classified(self):
        IntegrationTests().test_dialect_and_masking()
        self.assertIn('dialect_script_or_arithmetic', self.codes('$[?@.price + 1 == 10]'))
        for q in ('$[?@.x == 1e+2 && ]', '$[?@.x == 1e-2 && ]'):
            self.assertNotIn('dialect_script_or_arithmetic', self.codes(q))

    def test_dialect_masking_avoids_false_positives_in_strings(self):
        for s in ('and', '=', 'a+b', '~', '^'):
            self.assertEqual(self.codes("$['" + s + "']"), [])

    def test_eval_nothing_null_bool_int_and_ordering(self):
        from jsonpath_rfc9535_check import NOTHING, evaluate_query
        from jsonpath_rfc9535_check.evaluator import rfc_equal, rfc_less_than
        for a, b, expected in [(NOTHING, NOTHING, True), (NOTHING, None, False), (None, None, True), (True, 1, False), ([1], [True], False), ({'k': 1}, {'k': True}, False)]:
            self.assertEqual(rfc_equal(a, b), expected)
        self.assertFalse(rfc_less_than(NOTHING, 1))
        for expr, count in [('null <= null', 1), ('true <= true', 1), ('@.x <= @.y', 1), ('false <= true', 0)]:
            self.assertEqual(len(evaluate_query('$[?' + expr + ']', [{}])), count)

    def test_eval_slices_positive_negative_and_zero_step(self):
        from jsonpath_rfc9535_check import evaluate_query
        for q, expected in [('$[1:3]', [1, 2]), ('$[::-1]', [3, 2, 1, 0]), ('$[-3:-1]', [1, 2]), ('$[-99:99]', [0, 1, 2, 3]), ('$[::0]', [])]:
            self.assertEqual([m.value for m in evaluate_query(q, [0, 1, 2, 3])], expected)

    def test_eval_descendant_preorder_and_no_dedup(self):
        EvaluatorTests().test_descendant_and_comparisons()
        EvaluatorTests().test_paths_slices_and_duplicates()

    def test_eval_all_five_standard_functions(self):
        IntegrationTests().test_functions_and_nothing()
        from jsonpath_rfc9535_check import evaluate_query
        data = [{'a': '😀x'}, {'a': [1, 2]}, {'a': {'x': 1, 'y': 2}}, {'a': 2}]
        self.assertEqual(len(evaluate_query('$[?length(@.a) == 2]', data)), 3)
        self.assertEqual(len(evaluate_query('$[?value(@.a[*]) == 1]', [{'a': []}, {'a': [1]}, {'a': [1, 2]}])), 1)

    def test_normalized_paths_canonical_escapes(self):
        from jsonpath_rfc9535_check import format_normalized_path
        self.assertEqual(format_normalized_path(("\b\f\n\r\t'\\\x00\x07\x0b\x1f\"/é", 0)), r'''$['\b\f\n\r\t\'\\\u0000\u0007\u000b\u001f"/é'][0]''')
        with self.assertRaises(ValueError): format_normalized_path((-1,))

    def test_nesting_depth_guard(self):
        import contextlib, io
        from jsonpath_rfc9535_check import check_query, evaluate_query
        from jsonpath_rfc9535_check.cli import main
        IntegrationTests().test_nesting_guard()
        for op in ('&&', '||'):
            long_query = '$[?' + (' ' + op + ' ').join(['@.x'] * 1100) + ']'
            res = check_query(long_query)
            self.assertTrue(res.valid and res.passed)
            self.assertEqual(len(evaluate_query(long_query, [{'x': 1}, {}])), 1)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(['--query', long_query]), 0)

    def test_cli_missing_and_conflicting_input_flags(self):
        import contextlib, io
        from jsonpath_rfc9535_check.cli import main
        for args in ([], ['--query', '$', '--queries-file', 'x'], ['--query', '$', '--bundle', 'x'], ['--queries-file', 'x', '--bundle', 'y']):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as e: main(args)
            self.assertEqual(e.exception.code, 2)

    def test_cli_missing_files_and_malformed_json_exit_2(self):
        import contextlib, io
        from unittest.mock import patch
        from jsonpath_rfc9535_check.cli import main
        for args in (['--queries-file', 'missing'], ['--bundle', 'missing'], ['--query', '$', '--data', 'missing']):
            with contextlib.redirect_stderr(io.StringIO()): self.assertEqual(main(args), 2)
        for text in ('{', 'NaN', 'Infinity', '-Infinity'):
            for flag in ('--data', '--bundle'):
                args = ['--query', '$', flag, 'fixture'] if flag == '--data' else [flag, 'fixture']
                with patch('pathlib.Path.read_text', return_value=text), contextlib.redirect_stderr(io.StringIO()): self.assertEqual(main(args), 2)

    def test_cli_invalid_utf8_exit_2_mocked(self):
        IntegrationTests().test_cli_input_errors()

    def test_cli_queries_file_preserves_whitespace_and_skips_comments(self):
        from unittest.mock import patch
        from jsonpath_rfc9535_check import check_queries_file, InputError
        with patch('pathlib.Path.read_text', return_value='# comment\n$.a\n $.a\n'):
            results = check_queries_file('fixture')
        self.assertEqual([r.line for r in results], [2, 3])
        self.assertEqual(results[1].findings[0].code, 'leading_trailing_whitespace')
        with patch('pathlib.Path.read_text', return_value='# comment\n'), self.assertRaises(InputError): check_queries_file('fixture')

    def test_cli_bundle_object_and_list_forms_with_expect_valid(self):
        from jsonpath_rfc9535_check import check_bundle
        IntegrationTests().test_cli_input_errors()
        self.assertTrue(check_bundle([{'query': '$', 'expect_valid': True}])[0].passed)
        self.assertFalse(check_bundle([{'query': '$', 'expect_valid': False}])[0].passed)
        # Strict mode must compare expect_valid against result.valid while failing warnings independently.
        warn_query = '$[?match(@.a, "^x$")]'
        self.assertFalse(check_bundle([{'query': warn_query, 'expect_valid': False}], strict=True)[0].passed)
        self.assertFalse(check_bundle([{'query': warn_query, 'expect_valid': True}], strict=True)[0].passed)
        self.assertTrue(check_bundle([{'query': warn_query, 'expect_valid': True}], strict=False)[0].passed)
        self.assertTrue(check_bundle([{'query': '$[-0]', 'expect_valid': False}], strict=True)[0].passed)

    def test_cli_bundle_data_precedence_and_json_null(self):
        IntegrationTests().test_bundle_precedence_and_expectations()
        IntegrationTests().test_strict_warning_and_bundle_precedence()

    def test_cli_json_output_and_both_module_entrypoints(self):
        IntegrationTests().test_samples_and_cli()
        import contextlib, io, json
        from unittest.mock import patch
        from jsonpath_rfc9535_check.cli import main
        for flag in ([], ['--json']):
            output = io.StringIO()
            with patch('pathlib.Path.read_text', return_value='[0.1234567890123456789]'), contextlib.redirect_stdout(output):
                self.assertEqual(main(['--query', '$[?@ == 0.1234567890123456789]', '--data', 'fixture'] + flag), 0)
            self.assertIn('0.1234567890123456789', output.getvalue())
            if flag: self.assertEqual(json.loads(output.getvalue())['summary']['passed'], 1)
        # Lone surrogates in input data keys and values must encode cleanly to UTF-8 stdout in text and --json modes.
        surrogate_json = r'{"\ud800": "\udc00"}'
        for flag in ([], ['--json']):
            buf = io.BytesIO()
            utf8_out = io.TextIOWrapper(buf, encoding='utf-8', errors='strict')
            with patch('pathlib.Path.read_text', return_value=surrogate_json), contextlib.redirect_stdout(utf8_out):
                code = main(['--query', '$.*', '--data', 'fixture'] + flag)
            utf8_out.flush()
            decoded = buf.getvalue().decode('utf-8')
            self.assertEqual(code, 0)
            self.assertIn(r'\ud800', decoded)
            self.assertIn(r'\udc00', decoded)
            if flag:
                parsed = json.loads(decoded)
                self.assertEqual(parsed['results'][0]['matches'][0]['value'], '\udc00')

    def test_bundled_samples_end_to_end(self):
        from pathlib import Path
        from jsonpath_rfc9535_check.checker import read_json, check_queries_file, check_bundle
        root = Path(__file__).resolve().parent.parent / 'samples'
        results = check_queries_file(root / 'valid_queries.txt', read_json(root / 'store.json'))
        expected = [["$['store']['book'][1]['title']"], ["$['store']['book'][0]['id']"], ["$['store']['book'][1]['id']", "$['store']['book'][2]['id']"], ["$['store']['book'][2]['id']", "$['store']['book'][1]['id']", "$['store']['book'][0]['id']"], [], ["$['store']['book'][0]['id']", "$['store']['book'][1]['id']", "$['store']['book'][2]['id']"], ["$['store']['book'][0]['id']"], ["$['store']['book'][1]['id']"], [r"$['store']['meta']['owner\'s\\note']"], [r"$['store']['meta']['ctrl\u0007bell']"], ["$['store']['meta']['flags'][0]"], ["$['store']['book'][0]['title']", "$['store']['book'][1]['title']", "$['store']['book'][2]['title']"]]
        self.assertEqual([[m.path for m in r.matches] for r in results], expected)
        self.assertTrue(all(r.passed for r in results))
        self.assertTrue(all(not r.passed for r in check_queries_file(root / 'failing_queries.txt')))
        self.assertTrue(all(r.passed for r in check_bundle(root / 'bundle_sample.json')))
