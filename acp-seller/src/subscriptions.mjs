// Suscripciones de Virtuals ACP (specs/11-acp-seller.spec.md, sección 7).
//
// Un comprador puede pedir un trabajo con un paquete de suscripción (packageId). Si todavía no la tiene
// activa, el primer trabajo la compra: presupuesto = precio del paquete, con setBudgetWithSubscription.
// Mientras está activa, los trabajos de ese paquete no se cobran (presupuesto 0). Sin paquete, precio normal.

/**
 * Decide el presupuesto de un trabajo.
 * @returns {Promise<{type:"standard"}|{type:"free",packageId:number}|{type:"subscription",price:number,duration:number,packageId:number}>}
 */
export async function budgetPlan({ entryPackageId, clientSubscription, isActive }) {
  const packageId = Number(entryPackageId ?? clientSubscription?.packageId ?? 0);
  if (!packageId) return { type: "standard" };
  const sub = clientSubscription && Number(clientSubscription.packageId) === packageId ? clientSubscription : null;
  let active = false;
  try {
    active = Boolean(await isActive(packageId));
  } catch {
    active = false;
  }
  if (active) return { type: "free", packageId };
  if (!sub || !(Number(sub.price) > 0) || !(Number(sub.duration) > 0)) return { type: "standard" };
  return { type: "subscription", price: Number(sub.price), duration: Number(sub.duration), packageId };
}

/**
 * Aplica el plan sobre la sesión. Si la vía de suscripción falla, cae al precio normal de la oferta.
 * @returns {Promise<string>} descripción para el registro
 */
export async function applyBudget(session, plan, offering, AssetToken) {
  const standard = async () => {
    await session.setBudget(AssetToken.usdc(offering.priceUsdc, session.chainId));
    return `${offering.priceUsdc} USDC`;
  };
  try {
    if (plan.type === "free") {
      await session.setBudget(AssetToken.usdc(0, session.chainId));
      return `0 USDC (suscripción ${plan.packageId} activa)`;
    }
    if (plan.type === "subscription") {
      await session.setBudgetWithSubscription(
        AssetToken.usdc(plan.price, session.chainId),
        BigInt(plan.duration),
        BigInt(plan.packageId),
      );
      return `${plan.price} USDC (alta de suscripción ${plan.packageId}, ${plan.duration} s)`;
    }
  } catch (err) {
    const fallback = await standard();
    return `${fallback} (la vía de suscripción falló: ${err?.message ?? err})`;
  }
  return standard();
}
