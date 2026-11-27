import React from "react";
import { formatName as fmt } from "./lib/format";
import * as lib from "./lib";

function App() {
  return fmt("x") + lib.shout("y");
}
export default App;
