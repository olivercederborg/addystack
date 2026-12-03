// Fails when a workspace's lint-suppressions.json gains entries for a rule it already had
// entries for. A rule no baseline had may add entries, so a new rule can land with
// today's findings baselined.
import { readFileSync } from "node:fs";
import { execFileSync } from "node:child_process";

const changed = execFileSync("git", ["diff", "--name-only", "origin/develop", "--", "**/lint-suppressions.json"])
  .toString()
  .split("\n")
  .filter(Boolean);
for (const path of changed) {
  const before = JSON.parse(execFileSync("git", ["show", `origin/develop:${path}`]).toString());
  const after = JSON.parse(readFileSync(path, "utf8"));
  for (const [rule, count] of Object.entries(after)) {
    if (rule in before && count > before[rule]) {
      console.error(`${path}: ${rule} grew from ${before[rule]} to ${count}`);
      process.exitCode = 1;
    }
  }
}
