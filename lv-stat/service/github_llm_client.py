"""GitHub 분석 전용 Haiku 요청과 응답 경계. 키와 SDK는 open_client에서만 다룬다."""
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
import hashlib
import json
import re

from detail_protocol import compact

MODEL = 'claude-haiku-5-5'
MAX_INPUT = 90_000
MAX_OUTPUT = 4096
FRAME = 4096


class GithubLLMError(ValueError):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Request:
    kwargs: dict
    input_bound: int
    bound_usd: Decimal
    digest: str


def cost(input_tokens, output_tokens):
    """USD의 10⁻⁷ 단위로 입력 1, 출력 5."""
    return Decimal(input_tokens + 5 * output_tokens).scaleb(-7)


def make_request(system: str, content: dict, schema: dict) -> Request:
    if (not isinstance(system, str) or not system.strip() or not isinstance(content, dict)
            or not isinstance(schema, dict) or schema.get('type') != 'object'):
        raise GithubLLMError('invalid_request')
    try:
        args = dict(model=MODEL, max_tokens=MAX_OUTPUT, system=system,
                    messages=[{'role': 'user', 'content': compact(content)}],
                    output_config={'effort': 'low', 'format': {'type': 'json_schema', 'schema': schema}})
        body = compact(args).encode('utf-8')
        size = len(body) + FRAME
        if size > MAX_INPUT:
            raise GithubLLMError('input_too_large')
        # 외부에서 schema를 나중에 바꿔도 이미 계산한 해시·상한과 요청은 같다.
        return Request(json.loads(body), size, cost(size, MAX_OUTPUT), hashlib.sha256(body).hexdigest())
    except GithubLLMError:
        raise
    except (TypeError, ValueError, OverflowError, RecursionError):
        raise GithubLLMError('invalid_request') from None


def checked_request(request):
    """중첩 dict의 변경이나 임의로 구성한 SDK 인자를 검사하고 전송용 사본을 돌려준다."""
    try:
        args = request.kwargs
        checked = make_request(args['system'], json.loads(args['messages'][0]['content']),
                               args['output_config']['format']['schema'])
        if checked != request:
            raise ValueError
    except (AttributeError, KeyError, IndexError, ValueError, TypeError, OverflowError, RecursionError):
        raise GithubLLMError('invalid_request') from None
    return checked


def open_client(env: Mapping):
    if env.get('LV_GITHUB_LLM_ENABLED') != 'on':
        return None, Decimal(0), 'disabled'
    raw = env.get('LV_GITHUB_LLM_BUDGET_USD')
    if not isinstance(raw, str) or not re.fullmatch(r'[0-9]+(?:\.[0-9]+)?', raw) or not Decimal(raw):
        return None, Decimal(0), 'invalid_budget'
    budget = Decimal(raw)
    key = env.get('ANTHROPIC_API_KEY')
    if not isinstance(key, str) or not key.strip():
        return None, budget, 'no_key'
    transport = None
    try:
        import anthropic
        transport = anthropic.DefaultHttpxClient(follow_redirects=False, trust_env=False)
        client = anthropic.Anthropic(api_key=key.strip(), base_url='https://api.anthropic.com',
                                     http_client=transport, timeout=60.0, max_retries=0)
    except Exception:
        if transport is not None:
            transport.close()
        return None, budget, 'no_sdk'
    return client, budget, None


def _zero_counts(counts):
    if counts is None:
        return True
    if not isinstance(counts, dict):
        counts = vars(counts)
    return all(n is None or (type(n) is int and n == 0) for n in counts.values())


def billed_tokens(reply, request):
    """모델·토큰 범위·단가가 예약한 범위에서 확인되는 응답만 정산한다."""
    try:
        if not re.fullmatch(re.escape(MODEL) + r'(?:-[0-9]{8})?', reply.model):
            raise ValueError
        usage = reply.usage
        inputs, outputs = usage.input_tokens, usage.output_tokens
        if (type(inputs) is not int or not 0 < inputs <= request.input_bound or
                type(outputs) is not int or not 0 < outputs <= MAX_OUTPUT):
            raise ValueError
        if (not _zero_counts({k: getattr(usage, k, None) for k in
                              ('cache_read_input_tokens', 'cache_creation_input_tokens')})
                or not _zero_counts(getattr(usage, 'cache_creation', None))
                or not _zero_counts(getattr(usage, 'server_tool_use', None))
                or getattr(usage, 'service_tier', None) not in (None, 'standard')):
            raise ValueError
        return inputs, outputs
    except (TypeError, ValueError, AttributeError):
        raise GithubLLMError('invalid_usage') from None


def answer_text(reply):
    try:
        if (reply.stop_reason != 'end_turn' or
                any(b.type not in ('text', 'thinking', 'redacted_thinking') for b in reply.content)):
            raise ValueError
        text, = [b.text for b in reply.content if b.type == 'text']
        if not isinstance(text, str) or not text.strip():
            raise ValueError
        return text
    except (TypeError, ValueError, AttributeError):
        raise GithubLLMError('invalid_result') from None
