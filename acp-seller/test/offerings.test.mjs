import assert from "node:assert/strict";
import { test } from "node:test";

import { fulfil, readConfig, resolveRequirement } from "../src/offerings.mjs";

const TOKEN = "0x532f27101965dd16442E59d40670FaF5eBB142E4";

test("AC-04 valid requirements resolve to their offering", () => {
  const scan = resolveRequirement("pre_trade_scan", JSON.stringify({ network: "base", token_address: TOKEN }));
  assert.equal(scan.name, "pre_trade_scan");
  assert.equal(scan.offering.priceUsdc, 0.1);
  const trust = resolveRequirement(undefined, JSON.stringify({ chain: "ethereum", agent_id: 56903 }));
  assert.equal(trust.name, "agent_trust_check");
  assert.equal(trust.offering.route, "/v1/agent-trust");
});

test("AC-04 invalid requirements are rejected", () => {
  const cases = [
    ["pre_trade_scan", { network: "tron", token_address: TOKEN }],
    ["pre_trade_scan", { network: "base", token_address: "" }],
    ["pre_trade_scan", { network: "base", token_address: TOKEN, extra: 1 }],
    ["agent_trust_check", { chain: "ethereum", agent_id: -1 }],
    ["agent_trust_check", { chain: "ethereum", agent_id: 1.5 }],
    ["agent_trust_check", { chain: "solana", agent_id: 1 }],
    [undefined, { foo: "bar" }],
  ];
  for (const [desc, req] of cases) {
    assert.ok(resolveRequirement(desc, JSON.stringify(req)).error, JSON.stringify(req));
  }
  assert.ok(resolveRequirement("pre_trade_scan", "not json").error);
  assert.ok(resolveRequirement("pre_trade_scan", "[1]").error);
});

test("AC-05 deliverable from gateway responses", async () => {
  const offering = { route: "/v1/pre-trade" };
  const calls = [];
  const ok = async (url, init) => {
    calls.push([url, init.headers["X-Internal-Token"]]);
    return new Response('{"verdict":"SAFE"}', { status: 200 });
  };
  assert.equal(await fulfil("http://app:8000", "tok", offering, { a: 1 }, ok), '{"verdict":"SAFE"}');
  assert.deepEqual(calls, [["http://app:8000/v1/pre-trade", "tok"]]);

  const notFound = async () => new Response('{"error":"not_found"}', { status: 404 });
  assert.deepEqual(JSON.parse(await fulfil("http://x", "t", offering, {}, notFound)), { error: "not_found", http_status: 404 });

  const down = async () => {
    throw new TypeError("fetch failed");
  };
  assert.equal(JSON.parse(await fulfil("http://x", "t", offering, {}, down)).error, "gateway_unreachable");
});

test("AC-06 missing configuration is reported", () => {
  assert.deepEqual(readConfig({}).missing, ["ACP_WALLET_ADDRESS", "ACP_WALLET_ID", "ACP_SIGNER_PRIVATE_KEY", "INTERNAL_API_TOKEN"]);
  const { config } = readConfig({
    ACP_WALLET_ADDRESS: TOKEN,
    ACP_WALLET_ID: "w",
    ACP_SIGNER_PRIVATE_KEY: "k",
    INTERNAL_API_TOKEN: "t",
  });
  assert.equal(config.gatewayUrl, "http://app:8000");
});
