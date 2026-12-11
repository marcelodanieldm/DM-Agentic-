// Ofertas de DM Agentic en Virtuals ACP y validación de requisitos (specs/11-acp-seller.spec.md, sección 2).

const EVM_ADDRESS = /^0x[0-9a-fA-F]{40}$/;
const BASE58 = /^[1-9A-HJ-NP-Za-km-z]{32,44}$/;
const MAX_AGENT_ID = 2n ** 63n - 1n;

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
    validate(req) {
      if (req.chain !== "ethereum" && req.chain !== "base") return "chain must be 'ethereum' or 'base'";
      if (!Number.isSafeInteger(req.agent_id) || req.agent_id < 0 || BigInt(req.agent_id) > MAX_AGENT_ID) {
        return "agent_id must be a non-negative integer";
      }
      return null;
    },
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
};

function sameKeys(obj, keys) {
  const actual = Object.keys(obj).sort();
  return actual.length === keys.length && [...keys].sort().every((k, i) => k === actual[i]);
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
  if (!sameKeys(requirement, offering.keys)) {
    return { error: `${name} requires exactly these fields: ${offering.keys.join(", ")}` };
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
