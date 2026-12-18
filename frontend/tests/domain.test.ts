import test from "node:test";
import assert from "node:assert/strict";
import { score, inside, formatScore, valid } from "../src/score";
import { migrate } from "../src/watchlist";
test("T06 权重与缺失项", () => {
  const result = score([3, 12, 15], ["5", "3", "2"]);
  assert.equal(result.total, 8100n);
  assert.deepEqual(result.parts, ["15.00", "36.00", "30.00"]);
  assert.equal(score([null, 12, 15], ["5", "3", "2"]).total, null);
  assert(inside(score([null, 12, 15], ["0", "3", "2"]).total, "66", "66.00"));
  assert(!inside(null, "0", ""));
});
test("T07 先加总后舍入", () => {
  const w = ["1", "1", "1"];
  const s = score(["0.004", "0.004", 0], w);
  assert.deepEqual(s.parts, ["0.00", "0.00", "0.00"]);
  assert.equal(s.total, 1n);
  assert.equal(formatScore(score([-1.005, 0, 0], w).total), "-1.01");
  assert(!valid(["0", "0", "0"]));
  assert(!valid(["-1", "0", "1"]));
});
test("关注迁移不重复初始化", () => {
  assert.equal(migrate(null).selected, "023313");
  assert.equal(migrate('{"funds":[]}').funds.length, 0);
  assert.deepEqual(
    migrate(
      '{"funds":[{"code":"123456","name":"甲"},{"code":"123456","name":"乙"},{"code":"3"}]}',
    ).funds,
    [{ code: "123456", name: "甲", order: 0 }],
  );
  assert.throws(() => migrate("no"));
});
