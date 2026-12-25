import { readFileSync } from "node:fs";
import { saveName } from "./profile.ts";
const { cases } = JSON.parse(readFileSync(0, "utf8"));
console.log(JSON.stringify(cases.map(({ id, args }) => ({ id, actual: saveName(...args) }))));
