import { lstat, mkdir, open } from "node:fs/promises";
import path from "node:path";
import { DatabaseSync } from "node:sqlite";
import { setTimeout as delay } from "node:timers/promises";

// Python review_queue.admission과 같은 큐 입장 잠금. 동기 SQLite 호출은 기다리지 않는다.
export class QueueBusy extends Error {}

export async function queueAdmission<T>(root: string, task: () => Promise<T>) {
  await mkdir(root, { recursive: true, mode: 0o700 });
  const file = path.join(root, ".queue-admission.sqlite");
  try {
    await (await open(file, "wx", 0o600)).close();
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code !== "EEXIST") throw error;
    if (!(await lstat(file)).isFile()) throw new Error("잘못된 큐 잠금 파일");
  }
  const db = new DatabaseSync(file, { timeout: 0 });
  try {
    const end = performance.now() + 2000;
    for (;;) {
      try {
        db.exec("BEGIN IMMEDIATE");
        break;
      } catch (error) {
        if ((error as { errcode?: number }).errcode !== 5) throw error;
        if (performance.now() >= end) throw new QueueBusy();
        await delay(20);
      }
    }
    return await task();
  } finally {
    db.close();
  }
}
