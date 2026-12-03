export default {
  plugins: ["typescript", "import"],
  jsPlugins: ["@example/lint-plugin"],
  rules: {
    "example/no-raw-dispatch": "error",
  },
};
