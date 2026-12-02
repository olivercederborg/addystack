// Reports every comment line except tool directives, shebangs, license headers, a cited
// URL or issue id, and JSDoc on public API.

const DIRECTIVES = [
  /^\s*oxlint-(disable|enable)(-next-line|-line)?\b/,
  /^\s*@ts-(expect-error|ignore|nocheck)\b/,
  /^\s*prettier-ignore\s*$/,
  /^\s*#region\b/,
  /^\s*\/\s*<reference\b/,
  /^\s*[#@]__PURE__\s*$/,
];
const LICENSE = /^\s*(@license\b|SPDX-License-Identifier:|Copyright\b|Licensed under\b)/;
const CITATION = /(https?:\/\/\S+|\b[A-Z]{2,}-\d+\b)/;

const isDirective = (text) => DIRECTIVES.some((pattern) => pattern.test(text));

// What a comment may hold and stay: a tool reads it, or it cites where its reason lives.
// No prefix marker, such as `RULE:` or `QUIRK:`, keeps a comment.
const keeps = (text) => isDirective(text) || LICENSE.test(text) || CITATION.test(text);

const isJsDoc = (comment) => comment.type === "Block" && comment.value.startsWith("*");

// JSDoc stays on a class, interface, type-literal, enum or object-literal member anywhere,
// and on an export or a declaration an export names.
const MEMBERS = new Set([
  "MethodDefinition",
  "PropertyDefinition",
  "TSPropertySignature",
  "TSMethodSignature",
  "TSEnumMember",
  "Property",
]);
const documentsMemberOrExport = (node) =>
  MEMBERS.has(node.type) ||
  node.parent?.type === "ExportNamedDeclaration" ||
  node.parent?.type === "ExportDefaultDeclaration";

// JSDoc also stays on a module-level declaration an export reaches through scope references,
// directly or through other declarations, types and values both.
const reachedFromExports = (sourceCode) => {
  const reached = new Set();
  const pending = sourceCode.ast.body.filter((node) => node.type.startsWith("Export"));
  while (pending.length > 0) {
    const node = pending.pop();
    for (const variable of sourceCode.scopeManager.getDeclaredVariables(node)) {
      for (const reference of variable.references) {
        const declaration = reference.resolved?.defs[0]?.node;
        if (declaration && !reached.has(declaration)) {
          reached.add(declaration);
          pending.push(declaration);
        }
      }
    }
  }
  return reached;
};

export default {
  meta: {
    type: "suggestion",
    messages: { comment: "Put the reason in the commit message, or a name; cite a link if it must stay." },
  },
  create(context) {
    const sourceCode = context.sourceCode;
    const reached = reachedFromExports(sourceCode);
    return {
      Program() {
        for (const comment of sourceCode.getAllComments()) {
          if (comment.type === "Shebang") continue;
          if (isJsDoc(comment)) {
            const node = sourceCode.getNodeByRangeIndex(comment.range[1] + 1);
            if (node && (documentsMemberOrExport(node) || reached.has(node))) continue;
          }
          comment.value.split("\n").forEach((line, index) => {
            if (line.replace(/^\s*\*?/, "").trim() === "" || keeps(line)) return;
            context.report({
              loc: { line: comment.loc.start.line + index, column: 0 },
              messageId: "comment",
            });
          });
        }
      },
    };
  },
};
