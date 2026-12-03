// Reports an oxlint-disable that names example/no-comments, this rule, or no rule, so the
// comment ban can't be switched off file by file. A description after ` -- ` names no rule. Generated files go in a preset's ignores.
const DISABLE = /^\s*oxlint-disable(-next-line|-line)?(?<rules>.*)$/;
const GUARDED = new Set(["example/no-comments", "example/no-restricted-disable"]);

export default {
  meta: { type: "problem", messages: { disable: "The comment ban can't be disabled." } },
  create(context) {
    return {
      Program() {
        for (const comment of context.sourceCode.getAllComments()) {
          const match = DISABLE.exec(comment.value);
          if (!match) continue;
          // Everything after ` -- ` is the directive's description, not a rule name.
          const rules = match.groups.rules.split(/\s--\s|\s--$/)[0].split(/[\s,]+/).filter(Boolean);
          if (rules.length === 0 || rules.some((rule) => GUARDED.has(rule))) {
            context.report({ loc: comment.loc, messageId: "disable" });
          }
        }
      },
    };
  },
};
