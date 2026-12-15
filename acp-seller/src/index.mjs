// Vendedor de DM Agentic en Virtuals ACP (specs/11-acp-seller.spec.md, sección 3).
import { AcpAgent, AssetToken, PrivyAlchemyEvmProviderAdapter } from "@virtuals-protocol/acp-node-v2";
import { base } from "@account-kit/infra";

import { reviewDeliverable } from "./evaluator.mjs";
import { budgetAmount, fulfil, notifyPayment, readConfig, resolveRequirement } from "./offerings.mjs";
import { applyBudget, budgetPlan } from "./subscriptions.mjs";

const { config, missing } = readConfig(process.env);
if (missing) {
  console.error(`[acp-seller] configuración incompleta, no se inicia: falta ${missing.join(", ")}`);
  process.exit(1);
}

const log = (msg) => console.log(`[acp-seller] ${new Date().toISOString()} ${msg}`);
const accepted = new Map(); // jobId -> {offering, requirement}
const budgets = new Map(); // jobId -> {name, amount}: para el aviso de cobro al completarse (spec 25)

const seller = await AcpAgent.create({
  evmProvider: await PrivyAlchemyEvmProviderAdapter.create({
    walletAddress: config.walletAddress,
    walletId: config.walletId,
    signerPrivateKey: config.signerPrivateKey,
    chains: [base],
  }),
});

seller.on("entry", async (session, entry) => {
  const key = `${session.chainId}:${session.jobId}`;
  try {
    if (entry.kind === "message" && entry.contentType === "requirement" && session.status === "open") {
      const resolved = resolveRequirement(session.job?.description, entry.content);
      if (resolved.error) {
        await session.sendMessage(`Cannot accept this job: ${resolved.error}`, "text");
        log(`job ${key} no aceptado: ${resolved.error}`);
        return;
      }
      accepted.set(key, resolved);
      const job = session.job;
      const plan = await budgetPlan({
        entryPackageId: entry.packageId,
        clientSubscription: job?.clientSubscription,
        isActive: (packageId) =>
          seller.isSubscriptionActive(session.chainId, job.clientAddress, config.walletAddress, packageId),
      });
      const budget = await applyBudget(session, plan, resolved.offering, AssetToken);
      budgets.set(key, { name: resolved.name, amount: budgetAmount(budget) });
      log(`job ${key} ${resolved.name}: presupuesto ${budget}`);
      return;
    }
    if (entry.kind === "system" && entry.event.type === "job.funded") {
      let resolved = accepted.get(key);
      if (!resolved) {
        const requirement = session.entries.find((e) => e.kind === "message" && e.contentType === "requirement");
        resolved = requirement ? resolveRequirement(session.job?.description, requirement.content) : { error: "no requirement" };
      }
      if (resolved.error) {
        await session.submit(JSON.stringify({ error: "invalid_requirement", http_status: 422 }));
        return;
      }
      const deliverable = await fulfil(config.gatewayUrl, config.internalToken, resolved.offering, resolved.requirement);
      await session.submit(deliverable);
      accepted.delete(key);
      log(`job ${key} ${resolved.name}: entregado`);
      return;
    }
    if (entry.kind === "system" && entry.event.type === "job.submitted" && session.roles?.includes("evaluator")) {
      const requirement = session.entries.find((e) => e.kind === "message" && e.contentType === "requirement");
      const review = reviewDeliverable(requirement?.content, entry.event.deliverable);
      if (review.verdict === "complete") await session.complete(review.reason);
      else await session.reject(review.reason);
      log(`job ${key} evaluado: ${review.verdict} (${review.reason})`);
      return;
    }
    if (entry.kind === "system" && ["job.completed", "job.rejected", "job.expired"].includes(entry.event.type)) {
      accepted.delete(key);
      const paid = budgets.get(key);
      budgets.delete(key);
      if (entry.event.type === "job.completed" && paid?.amount > 0) {
        const ok = await notifyPayment(config.gatewayUrl, config.internalToken, {
          reference: key,
          amountUsdc: paid.amount,
          concept: `Virtuals ACP ${paid.name}`,
        });
        log(`job ${key}: aviso de cobro ${ok ? "enviado" : "no enviado"}`);
      }
      log(`job ${key}: ${entry.event.type}`);
    }
  } catch (err) {
    log(`job ${key}: error ${err?.name ?? "Error"}: ${err?.message ?? ""}`);
  }
});

await seller.start(() => log("conectado a ACP"));

const shutdown = async () => {
  await seller.stop();
  process.exit(0);
};
process.on("SIGTERM", shutdown);
process.on("SIGINT", shutdown);
