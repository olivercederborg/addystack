import { queueClient } from "../jobs/queue-client";

// Runs inside an upload's transaction, after its file is stored. A throw rolls the upload back.
export async function afterUpload(documentId: string) {
  await queueClient.trigger("render-thumbnail", { documentId }, { idempotencyKey: `thumbnail:${documentId}` });
}
