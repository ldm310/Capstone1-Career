"""GitHub Haiku 요청 경계. SDK·키·전송은 합성 객체만 사용한다."""
import hashlib
import json
import sys
import unittest
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import github_llm_client as api


class GithubClientTests(unittest.TestCase):
    def setUp(self):
        self.env = {'LV_GITHUB_LLM_ENABLED': 'on', 'LV_GITHUB_LLM_BUDGET_USD': '0.04',
                    'ANTHROPIC_API_KEY': 'synthetic-test-only'}
        self.schema = {'type': 'object', 'properties': {}, 'additionalProperties': False}

    def test_off_invalid_budget_missing_sdk_or_key(self):
        with patch.dict(sys.modules, {'anthropic': None}):
            self.assertEqual(api.open_client({}), (None, Decimal(0), 'disabled'))
            for budget in ('', '0', '-1', 'NaN', 'Infinity', '1e10', True, None):
                with self.subTest(budget=budget):
                    self.assertEqual(api.open_client(dict(self.env, LV_GITHUB_LLM_BUDGET_USD=budget)),
                                     (None, Decimal(0), 'invalid_budget'))
            self.assertEqual(api.open_client(dict(self.env, ANTHROPIC_API_KEY=' ')),
                             (None, Decimal('.04'), 'no_key'))
            self.assertEqual(api.open_client(self.env), (None, Decimal('.04'), 'no_sdk'))

    def test_fixed_https_host_no_redirects_proxies_or_retries(self):
        sdk = SimpleNamespace(Anthropic=Mock(), DefaultHttpxClient=Mock())
        with patch.dict(sys.modules, {'anthropic': sdk}):
            client, budget, reason = api.open_client(dict(self.env, ANTHROPIC_BASE_URL='https://invalid.test'))
        self.assertIs(client, sdk.Anthropic.return_value)
        self.assertEqual((budget, reason), (Decimal('0.04'), None))
        options = sdk.Anthropic.call_args.kwargs
        self.assertEqual(options['base_url'], 'https://api.anthropic.com')
        self.assertEqual(options['max_retries'], 0)
        self.assertIs(options['http_client'], sdk.DefaultHttpxClient.return_value)
        self.assertIs(sdk.DefaultHttpxClient.call_args.kwargs['follow_redirects'], False)
        self.assertIs(sdk.DefaultHttpxClient.call_args.kwargs['trust_env'], False)

    def test_request_is_fixed_structured_full_body_is_bounded_and_hashed(self):
        request = api.make_request('평가', {'line': '합성'}, self.schema)
        args = request.kwargs
        self.assertEqual(set(args), {'model', 'max_tokens', 'system', 'messages', 'output_config'})
        self.assertEqual((args['model'], args['max_tokens'], args['system']), ('claude-haiku-5-5', 4096, '평가'))
        self.assertEqual(args['messages'], [{'role': 'user', 'content': '{"line":"합성"}'}])
        self.assertEqual(args['output_config'], {'effort': 'low', 'format': {'type': 'json_schema', 'schema': self.schema}})
        wire = json.dumps(args, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
        self.assertEqual(request.digest, hashlib.sha256(wire).hexdigest())
        self.assertEqual(request.input_bound, len(wire) + 4096)
        self.assertEqual(request.bound_usd, Decimal(len(wire) + 4096 + 5 * 4096) / 10_000_000)
        self.schema['description'] = 'changed'
        self.assertNotIn('description', args['output_config']['format']['schema'])

    def test_exact_utf8_limit_includes_system_and_schema(self):
        base = api.make_request('s', {}, self.schema)
        system = 's' + 'z' * (90000 - base.input_bound)
        self.assertEqual(api.make_request(system, {}, self.schema).input_bound, 90000)
        for arguments in ((system + '가', {}, self.schema),
                          (system, {}, dict(self.schema, description='x')),
                          ('s', {'x': float('nan')}, self.schema), ('s', [], self.schema),
                          ('', {}, self.schema), ('s', {}, []), ('s', {'x': '\ud800'}, self.schema)):
            with self.subTest(), self.assertRaises(api.GithubLLMError) as failure:
                api.make_request(*arguments)
            self.assertIn(failure.exception.code, ('invalid_request', 'input_too_large'))
