// 요청의 회원 값은 현재 세션과의 동일성만 검증한다. 조회 소유자는 항상 서버에서 결정한다.
export const expectedMemberHeader = "X-LV-Member";
export const checkedMemberHeader = "X-LV-Member-Checked";
export const memberChangedMessage =
  "로그인한 회원이 바뀌었어요. 현재 회원을 다시 확인해 주세요.";
