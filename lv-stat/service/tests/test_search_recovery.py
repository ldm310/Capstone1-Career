"""합성 HTTP 응답으로 커밋·PR 검색 복구와 중복 방문을 점검한다."""
import os
import unittest
import urllib.parse
from unittest import mock

from test_analyze import FakeAPI, OWNED, PR_SEARCH, SEARCH, analyze, rate_limited, repo_obj
import repo_discovery


def page(total, items=(), *, incomplete=False, following=None):
    headers = {"Link": '<%s>; rel="next"' % following} if following else {}
    return 200, dict(total_count=total, incomplete_results=incomplete, items=list(items)), headers


def stamp(second):
    return "2020-01-01T00:00:%02dZ" % second


def window(path, start, end):
    sort = "created" if path == PR_SEARCH else "committer-date"
    term = " %s:%s..%s" % (sort, stamp(start), stamp(end))
    return path.replace("&sort=", urllib.parse.quote(term, safe="") + "&sort=")


def probe(path, order):
    return path.replace("desc&per_page=100", order + "&per_page=1")


class SearchRecoveryTest(unittest.TestCase):
    def setUp(self):
        self.api = FakeAPI()
        self.addCleanup(self.api.close)
        self.enter_patch(mock.patch.dict(os.environ, LV_GITHUB_API=self.api.base, LV_GITHUB_OFFLINE="", LV_GITHUB_TOKEN=""))
        self.delay = self.enter_patch(mock.patch.object(analyze.G, "_sleep"))
        self.api.routes.update({
            "/users/tester": (200, {"login": "tester", "type": "User"}, {}),
            OWNED: (200, [], {}), SEARCH: page(0), PR_SEARCH: page(0),
        })

    def enter_patch(self, patch):
        self.addCleanup(patch.stop)
        return patch.start()

    def item(self, path, n):
        name = "group/r%d" % n
        repo = repo_obj(name, None)
        if path == SEARCH:
            self.api.routes["/repos/" + name] = (200, repo, {})
            return dict(sha="%040x" % n, commit={"committer": {"date": stamp(n)}}, repository=repo)
        detail = "/repos/%s/pulls/1" % name
        self.api.routes[detail] = (200, {"base": {"repo": repo}, "head": {"repo": None}}, {})
        return dict(id=n + 1, created_at=stamp(n), pull_request={"url": self.api.base + detail})

    def found(self):
        _, projects = analyze.discover("tester", [])
        return [repo["full_name"] for repo in projects]

    def test_first_page_recovers_and_follows_only_the_complete_link(self):
        one, two = [self.item(SEARCH, i) for i in range(2)]
        second = SEARCH + "&page=2"
        self.api.routes[SEARCH] = iter([
            page(99, [self.item(SEARCH, 9)], incomplete=True, following="/stale"),
            page(2, [one], following=second),
        ]).__next__
        self.api.routes[second] = page(2, [two])
        self.assertCountEqual(self.found(), ["group/r0", "group/r1"])
        self.assertNotIn("/stale", self.api.seen)
        self.assertNotIn("/repos/group/r9", self.api.seen)
        self.delay.assert_called_once_with(1)

    def test_next_pr_page_retries_through_rate_limit_and_visits_each_pull_once(self):
        one, two, three = [self.item(PR_SEARCH, i) for i in range(3)]
        second, third = (PR_SEARCH + "&page=%d" % n for n in (2, 3))
        self.api.routes[PR_SEARCH] = page(3, [one], following=second)
        self.api.routes[second] = iter([
            page(1, [one], incomplete=True), rate_limited(), page(3, [two], following=third),
        ]).__next__
        self.api.routes[third] = page(3, [three])
        wait = mock.Mock()
        with analyze.G.wait_for_rate_limit(wait):
            self.assertCountEqual(self.found(), ["group/r0", "group/r1", "group/r2"])
        self.assertEqual(self.api.seen.count(PR_SEARCH), 1)
        self.assertEqual(self.api.seen.count(second), 3)
        for i in range(3):
            self.assertEqual(self.api.seen.count("/repos/group/r%d/pulls/1" % i), 1)
        wait.assert_called_once()
        self.delay.assert_called_once_with(1)

    def test_persistent_timeout_within_a_window_discards_its_earlier_pr_page(self):
        rows = [self.item(PR_SEARCH, i) for i in range(4)]
        self.enter_patch(mock.patch.object(repo_discovery, "SEARCH_LIMIT", 3))
        self.api.routes[PR_SEARCH] = page(4, [rows[3]])
        self.api.routes[probe(PR_SEARCH, "asc")] = page(4, [rows[0]])
        left = window(PR_SEARCH, 0, 1)
        second = left + "&page=2"
        self.api.routes[left] = page(2, [rows[1]], following=second)
        self.api.routes[second] = page(12, incomplete=True)
        for i in (0, 1):
            self.api.routes[window(PR_SEARCH, i, i)] = page(1, [rows[i]])
        self.api.routes[window(PR_SEARCH, 2, 3)] = page(2, rows[2:])
        self.assertCountEqual(self.found(), ["group/r%d" % i for i in range(4)])
        self.assertEqual(self.api.seen.count(second), 4)
        self.assertEqual(self.delay.call_args_list, [mock.call(1), mock.call(2), mock.call(4)])
        for i in range(4):
            self.assertEqual(self.api.seen.count("/repos/group/r%d/pulls/1" % i), 1)

        # 왼쪽의 첫 정상 페이지는 총계 2였다. 오른쪽 총계로 손실을 상쇄할 수 없다.
        self.api.routes[window(PR_SEARCH, 0, 0)] = page(0)
        extra = dict(rows[3], id=101)
        self.api.routes[window(PR_SEARCH, 2, 3)] = page(3, rows[2:] + [extra])
        with self.assertRaises(analyze.UserError):
            self.found()

    def test_persistent_incomplete_first_page_uses_only_confirmed_bounds_and_counts(self):
        rows = [self.item(SEARCH, i) for i in range(4)]
        self.api.routes[SEARCH] = page(0, [self.item(SEARCH, 9)], incomplete=True)
        self.api.routes[probe(SEARCH, "desc")] = page(4, [rows[3]])
        self.api.routes[probe(SEARCH, "asc")] = page(4, [rows[0]])
        self.api.routes[window(SEARCH, 0, 1)] = page(99, incomplete=True)
        for i in (0, 1):
            self.api.routes[window(SEARCH, i, i)] = page(1, [rows[i]])
        self.api.routes[window(SEARCH, 2, 3)] = page(2, rows[2:])
        self.assertCountEqual(self.found(), ["group/r%d" % i for i in range(4)])
        self.assertNotIn("/repos/group/r9", self.api.seen)
        self.assertEqual(self.api.seen.count(SEARCH), 4)
        self.assertEqual(self.api.seen.count(window(SEARCH, 0, 1)), 4)

        # 한 항목이 양쪽에 겹치고 다른 하나가 빠지면 합계만은 일치한다.
        self.api.routes[window(SEARCH, 2, 3)] = page(2, [rows[1], rows[3]])
        with self.assertRaises(analyze.UserError):
            self.found()

    def test_failed_inconsistent_or_reversed_bounds_stop(self):
        first = self.item(SEARCH, 0)
        incomplete = page(1, [first], incomplete=True)
        self.api.routes[SEARCH] = incomplete
        self.api.routes[probe(SEARCH, "asc")] = incomplete
        self.api.routes[probe(SEARCH, "desc")] = incomplete
        with self.assertRaises(analyze.UserError):
            self.found()
        self.assertEqual(self.api.seen.count(SEARCH), 4)
        self.assertEqual(self.delay.call_args_list, [mock.call(1), mock.call(2), mock.call(4)] * 2)

        self.api.routes[probe(SEARCH, "asc")] = page(2, [first])
        self.api.routes[probe(SEARCH, "desc")] = page(1, [first])
        with self.assertRaises(analyze.UserError):
            self.found()
        self.api.routes[probe(SEARCH, "asc")] = page(1, [self.item(SEARCH, 1)])
        with self.assertRaises(analyze.UserError):
            self.found()
        self.assertNotIn(window(SEARCH, 1, 0), self.api.seen)

    def single_second_search(self, path, count):
        first = self.item(path, 0)
        self.api.routes[path] = page(0, incomplete=True)
        for order in ("asc", "desc"):
            self.api.routes[probe(path, order)] = page(count, [first])
        return window(path, 0, 0), first

    def test_incomplete_search_with_equal_bounds_recovers_in_the_exact_second(self):
        for path in (SEARCH, PR_SEARCH):
            with self.subTest(path=path), mock.patch.dict(self.api.routes):
                exact, first = self.single_second_search(path, 1)
                self.api.routes[exact] = page(1, [first])
                self.assertEqual(self.found(), ["group/r0"])
                self.assertEqual(self.api.seen.count(exact), 1)

    def test_equal_bounds_reject_incomplete_over_limit_or_changed_exact_count(self):
        self.enter_patch(mock.patch.object(repo_discovery, "SEARCH_LIMIT", 1))
        first = self.item(SEARCH, 0)
        second = dict(first, sha="a" * 40)
        for reason, count, response, attempts in (
            ("incomplete", 1, page(0, incomplete=True), 4),
            ("over limit", 2, page(2, [first, second]), 1),
            ("changed count", 1, page(0), 1),
        ):
            with self.subTest(reason=reason):
                exact, _ = self.single_second_search(SEARCH, count)
                self.api.routes[exact] = response
                self.api.seen.clear()
                with self.assertRaises(analyze.UserError):
                    self.found()
                self.assertEqual(self.api.seen.count(exact), attempts)

    def test_indivisible_dated_window_stops_after_four_requests(self):
        rows = [self.item(SEARCH, i) for i in range(2)]
        self.api.routes[SEARCH] = page(0, incomplete=True)
        self.api.routes[probe(SEARCH, "asc")] = page(2, [rows[0]])
        self.api.routes[probe(SEARCH, "desc")] = page(2, [rows[1]])
        exact = window(SEARCH, 0, 0)
        self.api.routes[exact] = page(0, incomplete=True)
        with self.assertRaises(analyze.UserError):
            self.found()
        self.assertEqual(self.api.seen.count(exact), 4)
        self.assertNotIn(window(SEARCH, 1, 1), self.api.seen)

    def test_confirmed_empty_bounds_recover(self):
        self.api.routes[SEARCH] = page(9, [self.item(SEARCH, 9)], incomplete=True)
        for order in ("asc", "desc"):
            self.api.routes[probe(SEARCH, order)] = page(0)
        self.assertEqual(self.found(), [])
        self.assertNotIn("/repos/group/r9", self.api.seen)

    def test_malformed_page_does_not_retry_or_probe(self):
        for field, invalid in (("total_count", True), ("items", {}), ("incomplete_results", 1)):
            with self.subTest(field=field):
                _, body, _ = page(1, incomplete=True)
                body[field] = invalid
                self.api.routes[SEARCH] = (200, body, {})
                self.api.seen.clear()
                with self.assertRaises(analyze.UserError):
                    self.found()
                self.delay.assert_not_called()
                self.assertEqual([seen for seen in self.api.seen if seen.startswith("/search/")], [SEARCH])
