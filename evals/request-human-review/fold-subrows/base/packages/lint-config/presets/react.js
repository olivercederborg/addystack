import app from "./app.js";

export default {
  ...app,
  plugins: [...app.plugins, "react"],
};
