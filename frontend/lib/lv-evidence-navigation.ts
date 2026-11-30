import { jobDetailUrl } from "./catalog-navigation";

type JobParam = string | string[] | null | undefined;

function postingId(param: JobParam) {
  const id = Array.isArray(param)
    ? param.length === 1
      ? param[0]
      : null
    : param;
  if (!id || id.length > 200 || !/^[a-z0-9_-]+(?::[a-z0-9_-]+)?$/i.test(id))
    return null;
  if (
    id.startsWith("be:") &&
    (!/^be:[1-9]\d*$/.test(id) || !Number.isSafeInteger(Number(id.slice(3))))
  )
    return null;
  return id;
}
export function evidenceHref(param: JobParam) {
  const id = postingId(param);
  return (
    "/comparison/evidence" + (id ? "?" + new URLSearchParams({ job: id }) : "")
  );
}

export function comparisonHref(param: JobParam) {
  const id = postingId(param);
  return id ? jobDetailUrl("/jobs", id, true) : "/comparison";
}
