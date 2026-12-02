export default {
  meta: { type: "problem", messages: { raw: "Dispatch tasks through taskDispatcher." } },
  create(context) {
    return {
      CallExpression(node) {
        if (node.callee.type === "MemberExpression" && node.callee.object.name === "queueClient") {
          context.report({ node, messageId: "raw" });
        }
      },
    };
  },
};
