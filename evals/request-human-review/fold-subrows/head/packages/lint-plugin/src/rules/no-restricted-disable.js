// Reports an oxlint-disable that names example/no-comments, this rule, or no rule, so the
// comment ban can't be switched off file by file. Generated files go in a preset's ignores.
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
          const rules = match.groups.rules.split(/[\s,]+/).filter(Boolean);
          if (rules.length === 0 || rules.some((rule) => GUARDED.has(rule))) {
            context.report({ loc: comment.loc, messageId: "disable" });
          }
        }
      },
    };
  },
};
