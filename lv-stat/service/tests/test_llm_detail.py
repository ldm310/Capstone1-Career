"""잠금 버전의 실제 SDK를 합성 MockTransport에만 연결한다."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import detail_llm as llm

@unittest.skipUnless(importlib.util.find_spec('anthropic') or os.environ.get('LV_REQUIRE_LLM') == '1',
                     '작업자 SDK venv 전용')
class SdkDetail(unittest.TestCase):
    def test_single_structured_request_no_retry_no_tools(self):
        import anthropic
        import httpx2
        seen = []
        def handler(req):
            seen.append(req)
            raise httpx2.ReadTimeout('synthetic', request=req)
        http = anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handler))
        self.addCleanup(http.close)
        client, budget, why = llm.open_client(dict(LV_DETAIL_ENABLED='on', LV_DETAIL_BUDGET_USD='1',
                                                   ANTHROPIC_API_KEY='synthetic'), http_client=http)
        self.assertIsNone(why)
        self.assertEqual(budget, 1)
        self.addCleanup(client.close)
        focus = [dict(seq=1, focus='a', criterion='b')]
        args, _, _ = llm.request(focus, dict(availability='partial', evidence=[]))
        with self.assertRaises(anthropic.APITimeoutError):
            client.messages.create(**args)
        req, = seen
        wire = json.loads(req.content)
        self.assertEqual(set(wire), {'model', 'system', 'messages', 'output_config', 'max_tokens'})
        self.assertEqual(wire['output_config']['format']['type'], 'json_schema')
        self.assertEqual(req.headers['x-stainless-retry-count'], '0')
        self.assertEqual(req.extensions['timeout']['read'], 60.0)
