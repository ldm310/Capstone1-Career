"""공개 개인 계정의 소유 레포, 작성 커밋 및 작성 PR이 가리키는 레포를 찾는다."""
from datetime import datetime, timedelta, timezone
from itertools import chain
import re

import ghapi as G

# GitHub REST Search API는 검색 하나에서 최대 1,000건만 돌려준다.
SEARCH_LIMIT = 1000
FULL_NAME = r'[A-Za-z0-9-]+/[A-Za-z0-9_.-]+'
PR_PATH = re.compile(r'repos/(' + FULL_NAME + r')/pulls/[1-9][0-9]*')
INCOMPLETE = 'GitHub에서 공개 프로젝트 목록을 끝까지 확인하지 못했습니다. 다시 시도해 주세요.'


def repo_info(info, owned):
    """색인에 필요한 공개 메타데이터만 보관한다."""
    size = info.get('size')
    repo = dict(full_name=info['full_name'], default_branch=info.get('default_branch') or 'main',
                size=size if isinstance(size, int) else 0, pushed_at=info.get('pushed_at'), owned=owned,
                fork=bool(info.get('fork')))
    repo_id = info.get('id')
    if (info.get('private') is False and info.get('visibility', 'public') == 'public'
            and type(repo_id) is int and repo_id > 0):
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


def _search_page(body):
    if (not isinstance(body, dict) or body.get('incomplete_results') is not False
            or type(body.get('total_count')) is not int or body['total_count'] < 0
            or not isinstance(body.get('items'), list)):
        raise G.GitHubError(INCOMPLETE)
    return body['total_count'], body['items']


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


def _search(login, resource, visit):
    """각각 1,000건 이하인 시간 구간에서 모든 쪽의 고유 항목 수를 검색 총계와 대조한다."""
    commits = resource == 'commits'
    sort = 'committer-date' if commits else 'created'
    query = f'author:{login} is:public' + ('' if commits else ' is:pr')

    def path(term, order='desc', size=100):
        return f'search/{resource}?q={G.q(term)}&sort={sort}&order={order}&per_page={size}'

    def scan(low=None, high=None):
        term = query
        if low is not None:
            term += f' {sort}:{_utc_stamp(low)}..{_utc_stamp(high)}'
        pages = G.pages(path(term))
        count, items = _search_page(next(pages))
        if count > SEARCH_LIMIT:
            if low is None:
                # 계정 생성 전·현재보다 미래의 커밋도 있으므로 실제 양 끝을 조회한다.
                oldest_count, oldest = _search_page(G.request(path(term, 'asc', 1))[0])
                if oldest_count != count or not oldest or not items:
                    raise G.GitHubError(INCOMPLETE)
                low, high = _timestamp(oldest[0], commits), _timestamp(items[0], commits)
            pages.close()
            del items  # 중첩된 구간마다 큰 커밋·PR 응답 본문을 쌓지 않는다.
            if low >= high:
                raise G.GitHubError(INCOMPLETE)
            middle = (low + (high - low) / 2).replace(microsecond=0)
            left = scan(low, middle)
            right = scan(middle + timedelta(seconds=1), high)
            if left + right != count:
                raise G.GitHubError(INCOMPLETE)
            return count

        seen = set()
        for page_count, rows in chain([(count, items)], map(_search_page, pages)):
            if page_count != count:
                raise G.GitHubError(INCOMPLETE)
            for item in rows:
                if not isinstance(item, dict):
                    raise G.GitHubError(INCOMPLETE)
                if commits:
                    repo = item.get('repository')
                    if not isinstance(repo, dict) or not isinstance(item.get('sha'), str) or not item['sha']:
                        raise G.GitHubError(INCOMPLETE)
                    key = (_full_name(repo).lower(), item['sha'])
                else:
                    key = item.get('id')
                    if type(key) is not int:
                        raise G.GitHubError(INCOMPLETE)
                if key in seen:
                    raise G.GitHubError(INCOMPLETE)
                seen.add(key)
                visit(item)
        if len(seen) != count:
            raise G.GitHubError(INCOMPLETE)
        return count

    scan()


def repositories(login, owned_count):
    """레포 이름 변경·이전을 반영하고, 공개 저장소만 한 번씩 돌려준다."""
    projects, names, ids = [], set(), set()

    def remember(repo):
        if not _public(repo):
            return
        name = _full_name(repo).lower()
        repo_id = repo.get('id')
        known_id = type(repo_id) is int and repo_id > 0
        if name not in names and not (known_id and repo_id in ids):
            projects.append(repo_info(repo, owned=name.split('/')[0] == login.lower()))
        names.add(name)
        if known_id:
            ids.add(repo_id)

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
        repo_id = repo.get('id')
        known_id = type(repo_id) is int and repo_id > 0
        if not _public(repo) or (repo_id in ids if known_id else full.lower() in names):
            return
        current = G.get('repos/' + full)
        if known_id and (not isinstance(current, dict) or current.get('id') != repo_id):
            # 이전 이름이 재사용됐다. 공개 레포 생성 순서에서 이 ID의 현재 이름을 찾는다.
            listed, _ = G.request(f'repositories?since={repo_id - 1}')
            if (not isinstance(listed, list) or not listed or not isinstance(listed[0], dict)
                    or listed[0].get('id') != repo_id):
                raise G.GitHubError(INCOMPLETE)
            current = G.get('repos/' + _full_name(listed[0]))
            if not isinstance(current, dict) or current.get('id') != repo_id:
                raise G.GitHubError(INCOMPLETE)
        remember(current)
        if not known_id:
            names.add(full.lower())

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
            if ref['repo'] is not None:  # 삭제된 head 포크는 null일 수 있다.
                remember(ref['repo'])

    _search(login, 'commits', from_commit)
    _search(login, 'issues', from_pull)
    return projects
