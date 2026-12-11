import assert from "node:assert/strict";
import { test } from "node:test";

import { reviewDeliverable } from "../src/evaluator.mjs";
import { fulfil, resolveRequirement } from "../src/offerings.mjs";

const REQ = JSON.stringify({ network: "base", token_address: "0x532f27101965dd16442E59d40670FaF5eBB142E4" });

test("AC-07 each rule returns its code", () => {
  const cases = [
    [REQ, "   ", "reject", "empty_deliverable"],
    [REQ, "x".repeat(256 * 1024 + 1), "reject", "deliverable_too_large"],
    [REQ, '{"error":"not_found","http_status":404}', "reject", "provider_reported_error"],
    [REQ, '{"verdict":"SAFE","network":"solana"}', "reject", "deliverable_unrelated_to_requirement"],
    ["make a meme", "http://example.com/a.png", "reject", "insecure_url"],
    [REQ, '{"verdict":"SAFE","network":"base"}', "complete", "basic_checks_passed"],
    ["make a meme", "https://example.com/a.png", "complete", "basic_checks_passed"],
    [undefined, "plain text result", "complete", "basic_checks_passed"],
  ];
  for (const [req, del, verdict, reason] of cases) {
    const r = reviewDeliverable(req, del);
    assert.equal(r.verdict, verdict, reason);
    assert.equal(r.reason, reason);
    assert.ok(Array.isArray(r.checks));
  }
});

test("AC-08 deliverable_check validates and answers locally", async () => {
  const ok = resolveRequirement("deliverable_check", JSON.stringify({ requirement: { q: "base" }, deliverable: '{"a":"base"}' }));
  assert.equal(ok.name, "deliverable_check");
  assert.equal(ok.offering.priceUsdc, 0.02);
  const noFetch = async () => {
    throw new Error("must not call the gateway");
  };
  const out = JSON.parse(await fulfil("http://app:8000", "t", ok.offering, ok.requirement, noFetch));
  assert.equal(out.verdict, "complete");

  assert.ok(resolveRequirement("deliverable_check", JSON.stringify({ requirement: "x", deliverable: 5 })).error);
  assert.ok(resolveRequirement("deliverable_check", JSON.stringify({ requirement: [1], deliverable: "x" })).error);
  assert.ok(resolveRequirement("deliverable_check", JSON.stringify({ deliverable: "x" })).error);
});
