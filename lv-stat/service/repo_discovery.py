"""공개 개인 계정의 소유 레포, 작성 커밋 및 작성 PR이 가리키는 레포를 찾는다."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
from itertools import chain
import re

import ghapi as G

# GitHub REST Search API는 검색 하나에서 최대 1,000건만 돌려준다.
SEARCH_LIMIT = 1000
FULL_NAME = r'[A-Za-z0-9-]+/[A-Za-z0-9_.-]+'
PR_PATH = re.compile(r'repos/(' + FULL_NAME + r')/pulls/[1-9][0-9]*')
INCOMPLETE = 'GitHub에서 공개 프로젝트 목록을 끝까지 확인하지 못했습니다. 다시 시도해 주세요.'


def _repo_id(info):
    value = info.get('id')
    return value if type(value) is int and value > 0 else None


def repo_info(info, owned):
    """색인에 필요한 공개 메타데이터만 보관한다."""
    size = info.get('size')
    repo = dict(full_name=info['full_name'], default_branch=info.get('default_branch') or 'main',
                size=size if isinstance(size, int) else 0, pushed_at=info.get('pushed_at'), owned=owned,
                fork=bool(info.get('fork')))
    repo_id = _repo_id(info)
    if info.get('private') is False and info.get('visibility', 'public') == 'public' and repo_id is not None:
        repo['repoId'] = repo_id
    return repo


def _full_name(repo):
    name = repo.get('full_name')
    if not isinstance(name, str) or not re.fullmatch(FULL_NAME, name) or name.split('/')[1] in ('.', '..'):
        raise G.GitHubError(INCOMPLETE)
    return name


def _public(repo):
    if not isinstance(repo, dict) or type(repo.get('private')) is not bool:
        raise G.GitHubError(INCOMPLETE)
    return not repo['private'] and repo.get('visibility', 'public') == 'public'


class _IncompletePage(G.GitHubError):
    """정상 형식의 검색 응답이 재시도 뒤에도 불완전해 구간 분할이 필요하다."""


def _request_search_page(path):
    for attempt in range(G.RETRY_LIMIT + 1):
        body, headers = G.request(path)
        if (not isinstance(body, dict) or type(body.get('incomplete_results')) is not bool
                or type(body.get('total_count')) is not int or body['total_count'] < 0
                or not isinstance(body.get('items'), list)):
            raise G.GitHubError(INCOMPLETE)
        if not body['incomplete_results']:
            return (body['total_count'], body['items']), headers
        if attempt < G.RETRY_LIMIT:
            G._sleep(2 ** attempt)
    raise _IncompletePage(INCOMPLETE)


def _timestamp(item, commits):
    try:
        stamp = item['commit']['committer']['date'] if commits else item['created_at']
        value = datetime.fromisoformat(stamp.replace('Z', '+00:00'))
        if value.tzinfo is None or value.microsecond:
            raise ValueError
        return value.astimezone(timezone.utc)
    except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
        raise G.GitHubError(INCOMPLETE) from None


def _utc_stamp(value):
    return value.isoformat(timespec='seconds').replace('+00:00', 'Z')


def _item_key(item, commits):
    if not isinstance(item, dict):
        raise G.GitHubError(INCOMPLETE)
    if commits:
        repo = item.get('repository')
        if not isinstance(repo, dict) or not isinstance(item.get('sha'), str) or not item['sha']:
            raise G.GitHubError(INCOMPLETE)
        return (_full_name(repo).lower(), item['sha'])
    if type(item.get('id')) is not int:
        raise G.GitHubError(INCOMPLETE)
    return item['id']


def _read_window(path, low, high, commits):
    """완전한 구간만 방문용으로 돌려준다. 분할할 때는 확인된 총계와 최신 표본만 남긴다."""
    count = newest = None
    with closing(G.pages(path, fetch=_request_search_page)) as pages:
        try:
            count, first = next(pages)
            if low is None and first:
                newest = first[0]
            if count <= SEARCH_LIMIT:
                found = {}
                for page_count, rows in chain([(count, first)], pages):
                    if page_count != count or len(found) + len(rows) > count:
                        raise G.GitHubError(INCOMPLETE)
                    for item in rows:
                        key = _item_key(item, commits)
                        if key in found or (low is not None and not low <= _timestamp(item, commits) <= high):
                            raise G.GitHubError(INCOMPLETE)
                        found[key] = item
                if len(found) != count:
                    raise G.GitHubError(INCOMPLETE)
                return count, None, found.values()
        except _IncompletePage:
            pass
    return count, newest, None


def _search(login, resource, visit):
    """각각 1,000건 이하인 시간 구간에서 모든 쪽의 고유 항목 수를 검색 총계와 대조한다."""
    commits = resource == 'commits'
    sort = 'committer-date' if commits else 'created'
    query = f'author:{login} is:public' + ('' if commits else ' is:pr')

    def path(term, order='desc', size=100):
        return f'search/{resource}?q={G.q(term)}&sort={sort}&order={order}&per_page={size}'

    def boundary(order):
        (count, items), _ = _request_search_page(path(query, order, 1))
        if len(items) != min(count, 1):
            raise G.GitHubError(INCOMPLETE)
        return count, items[0] if items else None

    def scan(low=None, high=None):
        term = query
        if low is not None:
            term += f' {sort}:{_utc_stamp(low)}..{_utc_stamp(high)}'
        count, newest, rows = _read_window(path(term), low, high, commits)
        if rows is not None:
            for item in rows:
                visit(item)
            return count

        if low is None:
            # 전체 검색의 첫 페이지가 끝내 불완전하면 최신 시각·총계도 새로 확인한다.
            if count is None:
                count, newest = boundary('desc')
            oldest_count, oldest = boundary('asc')
            if oldest_count != count:
                raise G.GitHubError(INCOMPLETE)
            if count == 0:
                return 0
            low, high = _timestamp(oldest, commits), _timestamp(newest, commits)
            if low == high:
                if scan(low, high) != count:
                    raise G.GitHubError(INCOMPLETE)
                return count
        if low >= high:
            raise G.GitHubError(INCOMPLETE)
        middle = (low + (high - low) / 2).replace(microsecond=0)
        total = scan(low, middle) + scan(middle + timedelta(seconds=1), high)
        if count is not None and total != count:
            raise G.GitHubError(INCOMPLETE)
        return total

    scan()


def repositories(login, owned_count):
    """레포 이름 변경·이전을 반영하고, 공개 저장소만 한 번씩 돌려준다."""
    projects, names_by_id, resolved = {}, {}, set()

    def remember(repo):
        if not _public(repo):
            return
        name = _full_name(repo).lower()
        repo_id = _repo_id(repo)
        previous_id = projects.get(name, {}).get('repoId')
        if repo_id is not None:
            if (previous_id is not None and previous_id != repo_id) or names_by_id.get(repo_id, name) != name:
                raise G.GitHubError(INCOMPLETE)
            names_by_id[repo_id] = name
        if name not in projects or (previous_id is None and repo_id is not None):
            projects[name] = repo_info(repo, owned=name.split('/')[0] == login.lower())

    for page in G.pages(f'users/{G.q(login)}/repos?type=owner&sort=pushed&per_page=100'):
        if not isinstance(page, list):
            raise G.GitHubError(INCOMPLETE)
        for repo in page:
            remember(repo)

    if owned_count is not None and len(projects) != owned_count:
        raise G.GitHubError(INCOMPLETE)

    def from_commit(item):
        repo = item['repository']
        full = _full_name(repo)
        name, repo_id = full.lower(), _repo_id(repo)
        if not _public(repo) or (name, repo_id) in resolved:
            return
        if (repo_id is None and name in projects) or names_by_id.get(repo_id) == name:
            return
        current = G.get('repos/' + full)
        if repo_id is not None and (not isinstance(current, dict) or _repo_id(current) != repo_id):
            # 이전 이름이 재사용됐다. 공개 레포 생성 순서에서 이 ID의 현재 이름을 찾는다.
            listed, _ = G.request(f'repositories?since={repo_id - 1}')
            if (not isinstance(listed, list) or not listed or not isinstance(listed[0], dict)
                    or _repo_id(listed[0]) != repo_id):
                raise G.GitHubError(INCOMPLETE)
            current = G.get('repos/' + _full_name(listed[0]))
            if not isinstance(current, dict) or _repo_id(current) != repo_id:
                raise G.GitHubError(INCOMPLETE)
        remember(current)
        resolved.add((name, repo_id))

    def from_pull(item):
        pr = item.get('pull_request')
        path = G.api_path(pr.get('url') if isinstance(pr, dict) else None)
        if not PR_PATH.fullmatch(path):
            raise G.GitHubError(INCOMPLETE)
        details, _ = G.request(path)
        if not isinstance(details, dict):
            raise G.GitHubError(INCOMPLETE)
        for side in ('base', 'head'):
            ref = details.get(side)
            if not isinstance(ref, dict) or 'repo' not in ref:
                raise G.GitHubError(INCOMPLETE)
            if side == 'head' and ref['repo'] is None:  # 삭제된 head 포크는 null일 수 있다.
                continue
            remember(ref['repo'])

    _search(login, 'commits', from_commit)
    _search(login, 'issues', from_pull)
    return list(projects.values())
