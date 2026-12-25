import { saveName } from "./profile.ts";
import assert from "node:assert/strict";
import test from "node:test";

test("short name", () => assert.deepEqual(saveName("A"), [200, 1]));
