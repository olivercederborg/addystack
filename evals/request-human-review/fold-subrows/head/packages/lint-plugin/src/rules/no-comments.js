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
// directly or through other declarations, types and values both. A reached declaration is
// stored as its statement, the node a JSDoc above it documents.
const statementOf = (definition) => (definition.type === "Variable" ? definition.parent : definition.node);
const within = (node, outer) => outer.range[0] <= node.range[0] && node.range[1] <= outer.range[1];
const reachedFromExports = (sourceCode) => {
  const program = sourceCode.ast;
  const scope = sourceCode.scopeManager.acquire(program, true) ?? sourceCode.scopeManager.globalScope;
  const reached = new Set(program.body.filter((node) => node.type.startsWith("Export")));
  for (let grew = true; grew; ) {
    grew = false;
    for (const variable of scope.variables) {
      const definition = variable.defs[0];
      if (!definition) continue;
      const statement = statementOf(definition);
      if (reached.has(statement)) continue;
      const used = variable.references.some((reference) =>
        [...reached].some((node) => within(reference.identifier, node)),
      );
      if (used) {
        reached.add(statement);
        grew = true;
      }
    }
  }
  return reached;
};

// The node a JSDoc documents: the outermost node that starts at the first token after it.
const documentedNode = (sourceCode, comment) => {
  const token = sourceCode.getTokenAfter(comment, { includeComments: false });
  if (!token) return null;
  let node = sourceCode.getNodeByRangeIndex(token.range[0]);
  while (node?.parent && node.parent.range[0] === token.range[0] && node.parent.type !== "Program") {
    node = node.parent;
  }
  return node;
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
            const node = documentedNode(sourceCode, comment);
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
