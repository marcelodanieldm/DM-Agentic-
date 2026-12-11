// Revisión determinista de entregas para el rol de evaluador (specs/11-acp-seller.spec.md, sección 3b).

const MAX_BYTES = 256 * 1024;

function parseJson(text) {
  if (typeof text !== "string") return text;
  try {
    return JSON.parse(text);
  } catch {
    return undefined;
  }
}

function isPlainObject(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function stringValues(value, out = []) {
  if (typeof value === "string") out.push(value);
  else if (Array.isArray(value)) value.forEach((v) => stringValues(v, out));
  else if (isPlainObject(value)) Object.values(value).forEach((v) => stringValues(v, out));
  return out;
}

/** Devuelve {verdict: "complete"|"reject", reason, checks}. Nunca lanza. */
export function reviewDeliverable(requirement, deliverable) {
  const checks = [];
  const result = (verdict, reason) => ({ verdict, reason, checks });

  const text = typeof deliverable === "string" ? deliverable : JSON.stringify(deliverable ?? "");
  checks.push("not_empty");
  if (!text || !text.trim()) return result("reject", "empty_deliverable");

  checks.push("size");
  if (Buffer.byteLength(text, "utf8") > MAX_BYTES) return result("reject", "deliverable_too_large");

  const parsed = parseJson(text);
  checks.push("provider_error");
  if (isPlainObject(parsed) && Object.hasOwn(parsed, "error")) return result("reject", "provider_reported_error");

  const req = parseJson(requirement);
  if (isPlainObject(req) && isPlainObject(parsed)) {
    checks.push("related_to_requirement");
    const needles = stringValues(req).filter((v) => v.trim().length >= 3).map((v) => v.trim().toLowerCase());
    const haystack = text.toLowerCase();
    if (needles.length && !needles.some((n) => haystack.includes(n))) {
      return result("reject", "deliverable_unrelated_to_requirement");
    }
  }

  const trimmed = text.trim();
  if (/^[a-z][a-z0-9+.-]*:\/\/\S+$/i.test(trimmed)) {
    checks.push("secure_url");
    if (!trimmed.toLowerCase().startsWith("https://")) return result("reject", "insecure_url");
  }

  return result("complete", "basic_checks_passed");
}
