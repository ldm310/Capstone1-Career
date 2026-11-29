// 의미 입력과 고정 출처 링크에 같은 발급자 표식 검사를 적용한다.
export const sensitiveReviewPart =
  /(?:^|[-_.])(?:password|passwd|secret|credentials?|tokens?|api[-_]?keys?|private[-_]?keys?)(?:$|[-_.])|gh[pousr]_|github_pat_|AKIA[0-9A-Z]|^sk[-_]|(?:sk-(?:ant|proj)-|(?:^|[^a-z0-9])sk-)[a-z0-9_-]{12,}/i;
