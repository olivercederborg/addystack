import noComments from "./rules/no-comments.js";
import noRawDispatch from "./rules/no-raw-dispatch.js";
import noRestrictedDisable from "./rules/no-restricted-disable.js";

export default {
  meta: { name: "example" },
  rules: {
    "no-comments": noComments,
    "no-raw-dispatch": noRawDispatch,
    "no-restricted-disable": noRestrictedDisable,
  },
};
