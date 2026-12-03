import { RuleTester } from "oxlint/plugins-dev";
import rule from "./no-restricted-disable.js";

new RuleTester().run("no-restricted-disable", rule, {
  valid: [
    "// oxlint-disable-next-line no-console\nconsole.log(1);",
    "// oxlint-disable-next-line no-console -- prints the build banner\nconsole.log(1);",
  ],
  invalid: [
    { code: "// oxlint-disable\nconst a = 1;", errors: 1 },
    { code: "// oxlint-disable -- legacy reasons\nconst a = 1;", errors: 1 },
    { code: "// oxlint-disable-next-line example/no-comments\n// why\nconst a = 1;", errors: 1 },
    { code: "/* oxlint-disable example/no-restricted-disable, no-console */\nconst a = 1;", errors: 1 },
  ],
});
