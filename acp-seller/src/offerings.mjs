// Ofertas de DM Agentic en Virtuals ACP y validación de requisitos (specs/11-acp-seller.spec.md, sección 2).

const EVM_ADDRESS = /^0x[0-9a-fA-F]{40}$/;
const BASE58 = /^[1-9A-HJ-NP-Za-km-z]{32,44}$/;
const MAX_AGENT_ID = 2n ** 63n - 1n;
const DOMAIN = /^(www\.)?([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$/i;
const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/;
const KINDS = ["hotel", "flight", "tour", "transfer", "package", "other"];
const LANGS = ["en", "es", "pt", "zh"];

function validChain(req) {
  if (req.chain !== "ethereum" && req.chain !== "base") return "chain must be 'ethereum' or 'base'";
  if (!Number.isSafeInteger(req.agent_id) || req.agent_id < 0 || BigInt(req.agent_id) > MAX_AGENT_ID) {
    return "agent_id must be a non-negative integer";
  }
  return null;
}

function isObject(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

import { reviewDeliverable } from "./evaluator.mjs";

export const OFFERINGS = {
  pre_trade_scan: {
    priceUsdc: 0.1,
    route: "/v1/pre-trade",
    keys: ["network", "token_address"],
    validate(req) {
      if (req.network !== "base" && req.network !== "solana") return "network must be 'base' or 'solana'";
      if (typeof req.token_address !== "string") return "token_address must be a string";
      const pattern = req.network === "base" ? EVM_ADDRESS : BASE58;
      if (!pattern.test(req.token_address)) return `token_address is not a valid ${req.network} address`;
      return null;
    },
  },
  agent_trust_check: {
    priceUsdc: 0.05,
    route: "/v1/agent-trust",
    keys: ["chain", "agent_id"],
    validate: validChain,
  },
  deliverable_check: {
    priceUsdc: 0.02,
    route: null,
    keys: ["deliverable", "requirement"],
    validate(req) {
      if (typeof req.deliverable !== "string") return "deliverable must be a string";
      const r = req.requirement;
      if (typeof r !== "string" && (r === null || typeof r !== "object" || Array.isArray(r))) {
        return "requirement must be a string or a JSON object";
      }
      return null;
    },
    local(req) {
      return reviewDeliverable(req.requirement, req.deliverable);
    },
  },
  know_your_agent: {
    priceUsdc: 0.08,
    route: "/v1/kya",
    keys: ["chain", "agent_id"],
    optional: ["amount_usd", "policy"],
    validate(req) {
      const problem = validChain(req);
      if (problem) return problem;
      if (req.amount_usd !== undefined && !(typeof req.amount_usd === "number" && req.amount_usd >= 0)) {
        return "amount_usd must be a number >= 0";
      }
      if (req.policy !== undefined && !isObject(req.policy)) return "policy must be a JSON object";
      return null;
    },
  },
  check_travel_booking: {
    priceUsdc: 0.03,
    route: "/v1/travel/booking-guard",
    keys: ["kind", "merchant", "amount_usd", "check_in"],
    optional: ["check_out", "refundable", "free_cancellation_until", "travelers", "summary_language", "policy"],
    validate(req) {
      if (!KINDS.includes(req.kind)) return `kind must be one of: ${KINDS.join(", ")}`;
      if (typeof req.merchant !== "string" || !DOMAIN.test(req.merchant.trim())) {
        return "merchant must be a domain such as example.com";
      }
      if (typeof req.amount_usd !== "number" || !(req.amount_usd > 0)) return "amount_usd must be a number > 0";
      if (typeof req.check_in !== "string" || !ISO_DATE.test(req.check_in)) return "check_in must be YYYY-MM-DD";
      if (req.check_out !== undefined && req.check_out !== null
          && (typeof req.check_out !== "string" || !ISO_DATE.test(req.check_out))) {
        return "check_out must be YYYY-MM-DD";
      }
      if (req.summary_language !== undefined && !["en", "es", "pt"].includes(req.summary_language)) {
        return "summary_language must be en, es or pt";
      }
      if (req.policy !== undefined && !isObject(req.policy)) return "policy must be a JSON object";
      return null;
    },
  },
  check_spend: {
    priceUsdc: 0.01,
    route: "/v1/spend/check",
    keys: ["agent_id", "amount_usd", "merchant"],
    optional: ["category", "policy", "human_approved", "spent_today_usd", "spent_month_usd", "summary_language"],
    validate(req) {
      if (typeof req.agent_id !== "string" || !/^[A-Za-z0-9_.:-]{1,64}$/.test(req.agent_id)) {
        return "agent_id must be 1-64 letters, digits or _ . : -";
      }
      if (typeof req.amount_usd !== "number" || !(req.amount_usd > 0)) return "amount_usd must be a number > 0";
      if (typeof req.merchant !== "string" || !DOMAIN.test(req.merchant.trim())) {
        return "merchant must be a domain such as example.com";
      }
      if (req.policy !== undefined && !isObject(req.policy)) return "policy must be a JSON object";
      for (const k of ["spent_today_usd", "spent_month_usd"]) {
        if (req[k] !== undefined && !(typeof req[k] === "number" && req[k] >= 0)) return `${k} must be a number >= 0`;
      }
      return null;
    },
  },
  localize_for_agents: {
    priceUsdc: 0.03,
    route: "/v1/localize",
    keys: ["target", "items"],
    optional: ["locale", "source", "glossary", "tone"],
    validate(req) {
      if (!LANGS.includes(req.target)) return `target must be one of: ${LANGS.join(", ")}`;
      const items = req.items;
      if (!Array.isArray(items) || items.length < 1 || items.length > 20) return "items must have 1 to 20 entries";
      const ids = new Set();
      let total = 0;
      for (const item of items) {
        if (!isObject(item) || typeof item.id !== "string" || typeof item.text !== "string" || !item.text) {
          return "each item needs an 'id' and a non-empty 'text' string";
        }
        ids.add(item.id);
        total += item.text.length;
      }
      if (ids.size !== items.length) return "item ids must be unique";
      if (total > 3000) return "items may have at most 3000 characters in total";
      if (req.glossary !== undefined && !(Array.isArray(req.glossary) && req.glossary.every((t) => typeof t === "string"))) {
        return "glossary must be a list of strings";
      }
      return null;
    },
  },
};

function sameKeys(obj, keys) {
  const actual = Object.keys(obj).sort();
  return actual.length === keys.length && [...keys].sort().every((k, i) => k === actual[i]);
}

/** Tiene todas las claves obligatorias y ninguna fuera de las obligatorias u opcionales. */
function fitsKeys(obj, offering) {
  const allowed = new Set([...offering.keys, ...(offering.optional ?? [])]);
  return offering.keys.every((k) => k in obj) && Object.keys(obj).every((k) => allowed.has(k));
}

/** Devuelve {name, offering, requirement} o {error}. */
export function resolveRequirement(description, content) {
  let requirement;
  try {
    requirement = JSON.parse(content);
  } catch {
    return { error: "requirement must be a JSON object" };
  }
  if (requirement === null || typeof requirement !== "object" || Array.isArray(requirement)) {
    return { error: "requirement must be a JSON object" };
  }
  let name = typeof description === "string" && OFFERINGS[description.trim()] ? description.trim() : null;
  if (!name) name = Object.keys(OFFERINGS).find((key) => sameKeys(requirement, OFFERINGS[key].keys)) ?? null;
  if (!name) return { error: `unknown offering; available: ${Object.keys(OFFERINGS).join(", ")}` };
  const offering = OFFERINGS[name];
  if (!fitsKeys(requirement, offering)) {
    const optional = offering.optional?.length ? `; optional: ${offering.optional.join(", ")}` : "";
    return { error: `${name} requires these fields: ${offering.keys.join(", ")}${optional}` };
  }
  const problem = offering.validate(requirement);
  if (problem) return { error: problem };
  return { name, offering, requirement };
}

/** Llama al gateway y arma la entrega como texto JSON. Nunca lanza. */
export async function fulfil(gatewayUrl, internalToken, offering, requirement, fetchImpl = fetch) {
  if (offering.local) return JSON.stringify(offering.local(requirement));
  try {
    const response = await fetchImpl(`${gatewayUrl}${offering.route}`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Internal-Token": internalToken },
      body: JSON.stringify(requirement),
      signal: AbortSignal.timeout(20_000),
    });
    const text = await response.text();
    if (response.status === 200) return text;
    let error = "upstream_error";
    try {
      error = JSON.parse(text).error ?? error;
    } catch {
      // cuerpo no JSON: se informa el código genérico
    }
    return JSON.stringify({ error, http_status: response.status });
  } catch (err) {
    return JSON.stringify({ error: "gateway_unreachable", http_status: 0, detail: err?.name ?? "Error" });
  }
}

/**
 * Avisa al gateway que un trabajo pagado se completó (spec 25): el gateway manda el aviso de cobro por email.
 * Nunca lanza: un aviso que falla no puede afectar al trabajo.
 * @returns {Promise<boolean>} true si el gateway lo aceptó
 */
export async function notifyPayment(gatewayUrl, internalToken, notice, fetchImpl = fetch) {
  if (!(Number(notice.amountUsdc) > 0)) return false;
  try {
    const response = await fetchImpl(`${gatewayUrl}/internal/payment-notice`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Internal-Token": internalToken },
      body: JSON.stringify({
        reference: notice.reference,
        amount_usdc: Number(notice.amountUsdc).toFixed(6),
        concept: notice.concept,
      }),
      signal: AbortSignal.timeout(10_000),
    });
    return response.status === 200;
  } catch {
    return false;
  }
}

/** Monto en USDC al principio de la descripción que devuelve applyBudget («0.1 USDC (…)»). */
export function budgetAmount(description) {
  const amount = Number.parseFloat(String(description));
  return Number.isFinite(amount) && amount > 0 ? amount : 0;
}

/** Configuración desde el entorno; devuelve {config} o {missing}. */
export function readConfig(env) {
  const config = {
    walletAddress: env.ACP_WALLET_ADDRESS?.trim(),
    walletId: env.ACP_WALLET_ID?.trim(),
    signerPrivateKey: env.ACP_SIGNER_PRIVATE_KEY?.trim(),
    internalToken: env.INTERNAL_API_TOKEN?.trim(),
    gatewayUrl: (env.GATEWAY_URL?.trim() || "http://app:8000").replace(/\/$/, ""),
  };
  const missing = [];
  if (!config.walletAddress || !EVM_ADDRESS.test(config.walletAddress)) missing.push("ACP_WALLET_ADDRESS");
  if (!config.walletId) missing.push("ACP_WALLET_ID");
  if (!config.signerPrivateKey) missing.push("ACP_SIGNER_PRIVATE_KEY");
  if (!config.internalToken) missing.push("INTERNAL_API_TOKEN");
  return missing.length ? { missing } : { config };
}
