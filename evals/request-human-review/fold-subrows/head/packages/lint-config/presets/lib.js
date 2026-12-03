export default {
  plugins: ["typescript", "import"],
  // lib loads the example plugin only for the comment ban; the app rules stay app-only.
  jsPlugins: ["@example/lint-plugin"],
  ignorePatterns: ["**/generated/**"],
  rules: {
    "example/no-comments": "error",
    "example/no-restricted-disable": "error",
  },
};
