import assert from "node:assert/strict";
import { test } from "node:test";

import { applyBudget, budgetPlan } from "../src/subscriptions.mjs";

const SUB = { packageId: 7, name: "monthly", price: 5, duration: 2592000 };
const AssetToken = { usdc: (amount, chainId) => ({ amount, chainId }) };
const offering = { priceUsdc: 0.1 };

function fakeSession({ failSub = false, failZero = false } = {}) {
  const calls = [];
  return {
    chainId: 8453,
    calls,
    async setBudget(token) {
      if (failZero && token.amount === 0) throw new Error("zero budget not allowed");
      calls.push(["setBudget", token.amount]);
    },
    async setBudgetWithSubscription(token, duration, packageId) {
      if (failSub) throw new Error("no hook");
      calls.push(["setBudgetWithSubscription", token.amount, duration, packageId]);
    },
  };
}

test("no package means the standard price", async () => {
  const plan = await budgetPlan({ entryPackageId: undefined, clientSubscription: null, isActive: async () => true });
  assert.deepEqual(plan, { type: "standard" });
  const s = fakeSession();
  await applyBudget(s, plan, offering, AssetToken);
  assert.deepEqual(s.calls, [["setBudget", 0.1]]);
});

test("first job with a package buys the subscription", async () => {
  const plan = await budgetPlan({ entryPackageId: 7, clientSubscription: SUB, isActive: async () => false });
  assert.deepEqual(plan, { type: "subscription", price: 5, duration: 2592000, packageId: 7 });
  const s = fakeSession();
  const note = await applyBudget(s, plan, offering, AssetToken);
  assert.deepEqual(s.calls, [["setBudgetWithSubscription", 5, 2592000n, 7n]]);
  assert.match(note, /alta de suscripción 7/);
});

test("active subscription costs zero", async () => {
  const plan = await budgetPlan({ entryPackageId: 7, clientSubscription: SUB, isActive: async () => true });
  assert.deepEqual(plan, { type: "free", packageId: 7 });
  const s = fakeSession();
  await applyBudget(s, plan, offering, AssetToken);
  assert.deepEqual(s.calls, [["setBudget", 0]]);
});

test("failures fall back to the standard price", async () => {
  const sub = await budgetPlan({ entryPackageId: 7, clientSubscription: SUB, isActive: async () => { throw new Error("rpc"); } });
  assert.equal(sub.type, "subscription");
  const s1 = fakeSession({ failSub: true });
  assert.match(await applyBudget(s1, sub, offering, AssetToken), /falló/);
  assert.deepEqual(s1.calls, [["setBudget", 0.1]]);
  const s2 = fakeSession({ failZero: true });
  await applyBudget(s2, { type: "free", packageId: 7 }, offering, AssetToken);
  assert.deepEqual(s2.calls, [["setBudget", 0.1]]);
  const unknown = await budgetPlan({ entryPackageId: 9, clientSubscription: SUB, isActive: async () => false });
  assert.deepEqual(unknown, { type: "standard" });
});
