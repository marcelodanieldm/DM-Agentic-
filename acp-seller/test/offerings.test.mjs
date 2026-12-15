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

test("AC-08 new offerings: KYA, travel booking guard and localization", () => {
  const kya = resolveRequirement("know_your_agent", JSON.stringify({ chain: "base", agent_id: 7, amount_usd: 80 }));
  assert.equal(kya.name, "know_your_agent");
  assert.equal(kya.offering.route, "/v1/kya");
  assert.equal(kya.offering.priceUsdc, 0.08);
  const booking = resolveRequirement("check_travel_booking", JSON.stringify({
    kind: "hotel", merchant: "example-hotel.com", amount_usd: 420, check_in: "2027-03-10", check_out: "2027-03-13",
  }));
  assert.equal(booking.offering.route, "/v1/travel/booking-guard");
  const loc = resolveRequirement(undefined, JSON.stringify({ target: "pt", items: [{ id: "a", text: "Hello" }] }));
  assert.equal(loc.name, "localize_for_agents");
  assert.equal(loc.offering.priceUsdc, 0.03);
  const plainTrust = resolveRequirement(undefined, JSON.stringify({ chain: "ethereum", agent_id: 1 }));
  assert.equal(plainTrust.name, "agent_trust_check");
});

test("AC-08 new offerings reject bad requirements", () => {
  const cases = [
    ["know_your_agent", { chain: "base", agent_id: 1, extra: true }],
    ["know_your_agent", { chain: "base", agent_id: 1, amount_usd: -5 }],
    ["check_travel_booking", { kind: "boat", merchant: "a.com", amount_usd: 1, check_in: "2027-01-01" }],
    ["check_travel_booking", { kind: "hotel", merchant: "not a domain", amount_usd: 1, check_in: "2027-01-01" }],
    ["check_travel_booking", { kind: "hotel", merchant: "a.com", amount_usd: 0, check_in: "2027-01-01" }],
    ["check_travel_booking", { kind: "hotel", merchant: "a.com", amount_usd: 1, check_in: "01/01/2027" }],
    ["localize_for_agents", { target: "fr", items: [{ id: "a", text: "x" }] }],
    ["localize_for_agents", { target: "es", items: [] }],
    ["localize_for_agents", { target: "es", items: [{ id: "a", text: "x" }, { id: "a", text: "y" }] }],
    ["localize_for_agents", { target: "es", items: [{ id: "a", text: "x".repeat(3001) }] }],
  ];
  for (const [desc, req] of cases) {
    assert.ok(resolveRequirement(desc, JSON.stringify(req)).error, JSON.stringify(req));
  }
});

test("AC-09 check_spend offering", () => {
  const ok = resolveRequirement("check_spend", JSON.stringify({ agent_id: "buyer-1", amount_usd: 20, merchant: "a.com", spent_month_usd: 80 }));
  assert.equal(ok.offering.route, "/v1/spend/check");
  assert.equal(ok.offering.priceUsdc, 0.01);
  assert.ok(resolveRequirement("check_spend", JSON.stringify({ agent_id: "a b", amount_usd: 1, merchant: "a.com" })).error);
  assert.ok(resolveRequirement("check_spend", JSON.stringify({ agent_id: "a", amount_usd: 1, merchant: "a.com", record: true })).error);
});

test("notifyPayment avisa al gateway con el token interno y el monto en USDC", async () => {
  const { notifyPayment } = await import("../src/offerings.mjs");
  let seen;
  const fake = async (url, init) => {
    seen = { url, init };
    return { status: 200 };
  };
  const ok = await notifyPayment("http://app:8000", "tok", { reference: "8453:7", amountUsdc: 0.1, concept: "Virtuals ACP pre_trade_scan" }, fake);
  assert.equal(ok, true);
  assert.equal(seen.url, "http://app:8000/internal/payment-notice");
  assert.equal(seen.init.headers["X-Internal-Token"], "tok");
  assert.deepEqual(JSON.parse(seen.init.body), { reference: "8453:7", amount_usdc: "0.100000", concept: "Virtuals ACP pre_trade_scan" });
});

test("notifyPayment no avisa trabajos sin cobro y nunca lanza", async () => {
  const { notifyPayment } = await import("../src/offerings.mjs");
  let called = false;
  const fake = async () => {
    called = true;
    throw new Error("red caída");
  };
  assert.equal(await notifyPayment("http://app:8000", "tok", { reference: "1:1", amountUsdc: 0, concept: "x" }, fake), false);
  assert.equal(called, false);
  assert.equal(await notifyPayment("http://app:8000", "tok", { reference: "1:2", amountUsdc: 0.05, concept: "x" }, fake), false);
});

test("budgetAmount lee el monto de la descripción del presupuesto", async () => {
  const { budgetAmount } = await import("../src/offerings.mjs");
  assert.equal(budgetAmount("0.1 USDC"), 0.1);
  assert.equal(budgetAmount("5 USDC (alta de suscripción 3, 2592000 s)"), 5);
  assert.equal(budgetAmount("0 USDC (suscripción 3 activa)"), 0);
});
