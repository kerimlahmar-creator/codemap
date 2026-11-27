import { bus } from "./bus";
import { missing } from "./does-not-exist";

bus.on("user:loaded", () => missing());
