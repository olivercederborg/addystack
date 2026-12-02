import { RuleTester } from "oxlint/rule-tester";
import rule from "./no-comments.js";

new RuleTester().run("no-comments", rule, {
  valid: [
    "// oxlint-disable-next-line no-console\nconsole.log(1);",
    "// see https://example.com/spec\nconst a = 1;",
    "// EX-118\nconst a = 1;",
    "/** The fee. */\nexport function feeFor() {}",
    "class A {\n  /** Kept on a member. */\n  run() {}\n}",
    "/** Reached. */\nconst helper = 1;\nexport const value = helper;",
  ],
  invalid: [
    { code: "// add up each line\nlet total = 0;", errors: 1 },
    { code: "// RULE: never undercharge\nconst a = 1;", errors: 1 },
    { code: "function f() {\n  /** Not public. */\n  const inner = 1;\n}", errors: 1 },
  ],
});
