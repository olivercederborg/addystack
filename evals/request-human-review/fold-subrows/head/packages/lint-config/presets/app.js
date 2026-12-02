export default {
  plugins: ["typescript", "import"],
  jsPlugins: ["@example/lint-plugin"],
  ignorePatterns: ["**/generated/**"],
  rules: {
    "example/no-raw-dispatch": "error",
    "example/no-comments": "error",
    "example/no-restricted-disable": "error",
  },
};
