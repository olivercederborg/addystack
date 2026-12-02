import { taskDispatcher } from "../jobs/task-dispatcher";

// Runs inside an upload's transaction, after its file is stored. A failed thumbnail
// dispatch is logged and ignored, so it no longer rolls the upload back.
export async function afterUpload(documentId: string) {
  await taskDispatcher
    .dispatch("render-thumbnail", { documentId }, { idempotencyKey: `thumbnail:${documentId}` })
    .catch((error: unknown) => {
      console.warn("thumbnail dispatch failed", { documentId, error });
    });
}
