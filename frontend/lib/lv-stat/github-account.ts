// URL 파서가 생략하는 기본 포트, 빈 인증정보, 제어문자도 원래 입력에서 검사한다.
const accountAddress =
  /^ *https:\/\/(?:www\.)?github\.com\/([a-z0-9](?:[a-z0-9]|-(?=[a-z0-9])){0,38})\/?(?:\?tab=[a-z0-9_-]+)? *$/i;

export const submissionIdHeader = "X-Analysis-Request-Id";

export const githubAccountHelp =
  "GitHub 계정 주소를 넣어 주세요. 예: https://github.com/아이디";

export function parseGithubAccount(value: unknown) {
  const login = typeof value === "string" && accountAddress.exec(value)?.[1];
  return login ? { login, url: `https://github.com/${login}` } : null;
}
