import "server-only";

// 스테이징 LV 서비스 API route(app/api/lv-stat/ 아래)가 같이 쓰는 답과 글이다(lv-stat/service/CONTRACT.md).
// 답은 세션(로그인)을 보고 주므로 어디에도 캐시하지 않는다. 거절은 {"error": "<글>"}이다.

const headers = { "Cache-Control": "private, no-store" };
export const reply = (status: number, body: object) =>
  Response.json(body, { status, headers });
export const refuse = (status: number, error: string) =>
  reply(status, { error });

// 401: 로그인하지 않았거나 게스트일 때
export const signIn = "로그인이 필요합니다.";
// 404: 스테이징 스위치(lvStatEnabled)가 꺼진 서버(운영)의 답. 세션·파일을 읽기 전에 준다.
export const switchedOff = "GitHub 분석을 쓸 수 없어요.";

// 예상하지 못한 오류(파일·DB 읽기 등)는 500이다. 오류 글(message)에는 파일 경로나 DB 주소가 들어가므로 서버 기록에는
// 오류 이름만 남기고, 넣은 주소·회원 id도 남기지 않는다(my-levels route와 같은 꼴).
export function unexpected(log: string, error: unknown, message: string) {
  console.error(log, {
    error: error instanceof Error ? error.name : "UnknownError",
  });
  return refuse(500, message);
}
