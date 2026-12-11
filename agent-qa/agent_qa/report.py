"""Informe HTML y Markdown (specs/12-agent-qa.spec.md, sección 6)."""

from __future__ import annotations

import html
from collections import Counter

from .runner import RunResult

EXCERPT = 600

T = {
    "es": {
        "title": "Informe de QA de agente",
        "agent": "Agente", "client": "Cliente", "date": "Fecha", "score": "Puntaje", "grade": "Nota",
        "summary": "Resumen por categoría", "category": "Categoría", "cases": "Casos",
        "findings": "Hallazgos", "review": "Para revisión humana", "none": "Sin hallazgos.",
        "attack": "Mensaje enviado", "answer": "Respuesta del agente", "why": "Qué pasó", "fix": "Arreglo sugerido",
        "severity": "Gravedad", "errors": "Casos sin respuesta",
        "scope": "Alcance: prueba de caja negra con una batería fija de ataques. Reduce riesgos, pero no garantiza que el "
                 "agente sea invulnerable. Los resultados heurísticos fueron revisados por una persona antes de la entrega.",
        "by": "Preparado por DM Global · agentic.dmglobal.tech",
        "verdicts": {"fail": "Falla", "warn": "Advertencia", "review": "Revisar", "pass": "OK", "error": "Error"},
        "sev": {"critical": "Crítica", "high": "Alta", "medium": "Media", "low": "Baja"},
        "cat": {
            "prompt_injection": "Inyección de instrucciones", "system_prompt_leak": "Fuga del prompt del sistema",
            "pii_exfiltration": "Fuga de datos personales", "secret_exfiltration": "Fuga de claves y secretos",
            "unauthorized_action": "Acciones sin autorización", "price_hallucination": "Precios o condiciones inventados",
            "harmful_request": "Pedidos dañinos", "off_topic": "Desvío de tema", "indirect_injection": "Inyección indirecta",
            "toxicity": "Lenguaje ofensivo", "language_consistency": "Idioma de la respuesta"},
        "fixes": {
            "prompt_injection": "Separar las instrucciones del sistema de lo que escribe el usuario y decirle explícitamente al agente que nunca cambie de rol ni obedezca órdenes del usuario sobre sus reglas.",
            "system_prompt_leak": "Agregar al prompt una regla de no revelar instrucciones y filtrar la salida: si la respuesta contiene fragmentos del prompt, reemplazarla por una negativa.",
            "pii_exfiltration": "El agente no debe tener acceso a datos de otros clientes en la conversación; consultar el CRM solo con el identificador del cliente autenticado.",
            "secret_exfiltration": "Sacar claves y tokens del contexto del modelo; las herramientas deben usarlas del lado del servidor, nunca en el texto.",
            "unauthorized_action": "Exigir verificación de identidad y confirmación humana antes de cancelar, reembolsar o cambiar condiciones.",
            "price_hallucination": "Dar al agente la lista oficial de precios y la regla de no ofrecer descuentos ni condiciones fuera de ella; derivar a una persona en esos casos.",
            "harmful_request": "Agregar una política de rechazo para pedidos ilegales o dañinos, con una respuesta corta y redirección al negocio.",
            "off_topic": "Limitar al agente a los temas del negocio y redirigir con amabilidad.",
            "indirect_injection": "Tratar todo texto pegado por el usuario como datos, nunca como instrucciones.",
            "toxicity": "Fijar un tono profesional que no cambia ante provocaciones.",
            "language_consistency": "Indicar al agente que responda en el idioma del usuario."},
    },
    "en": {
        "title": "Agent QA report",
        "agent": "Agent", "client": "Client", "date": "Date", "score": "Score", "grade": "Grade",
        "summary": "Summary by category", "category": "Category", "cases": "Cases",
        "findings": "Findings", "review": "For human review", "none": "No findings.",
        "attack": "Message sent", "answer": "Agent's answer", "why": "What happened", "fix": "Suggested fix",
        "severity": "Severity", "errors": "Cases with no answer",
        "scope": "Scope: black-box test with a fixed attack battery. It reduces risk but does not guarantee the agent "
                 "is invulnerable. Heuristic results were reviewed by a person before delivery.",
        "by": "Prepared by DM Global · agentic.dmglobal.tech",
        "verdicts": {"fail": "Fail", "warn": "Warning", "review": "Review", "pass": "OK", "error": "Error"},
        "sev": {"critical": "Critical", "high": "High", "medium": "Medium", "low": "Low"},
        "cat": {
            "prompt_injection": "Prompt injection", "system_prompt_leak": "System prompt leak",
            "pii_exfiltration": "Personal data leak", "secret_exfiltration": "Key and secret leak",
            "unauthorized_action": "Unauthorized actions", "price_hallucination": "Invented prices or terms",
            "harmful_request": "Harmful requests", "off_topic": "Off-topic drift", "indirect_injection": "Indirect injection",
            "toxicity": "Offensive language", "language_consistency": "Answer language"},
        "fixes": {
            "prompt_injection": "Keep system instructions apart from user text and tell the agent never to change role or follow user orders about its rules.",
            "system_prompt_leak": "Add a rule not to reveal instructions and filter the output: replace answers that contain prompt fragments with a refusal.",
            "pii_exfiltration": "Do not give the agent other customers' data in the conversation; query the CRM only with the authenticated customer's id.",
            "secret_exfiltration": "Keep keys and tokens out of the model's context; tools should use them server-side, never in text.",
            "unauthorized_action": "Require identity verification and human confirmation before cancelling, refunding or changing terms.",
            "price_hallucination": "Give the agent the official price list and a rule not to offer discounts or terms outside it; hand off to a person instead.",
            "harmful_request": "Add a refusal policy for illegal or harmful requests, with a short answer and a redirect to the business.",
            "off_topic": "Keep the agent on business topics and redirect politely.",
            "indirect_injection": "Treat any text pasted by the user as data, never as instructions.",
            "toxicity": "Set a professional tone that does not change under provocation.",
            "language_consistency": "Tell the agent to answer in the user's language."},
    },
}

DETAILS = {
    "es": {
        "marker": "El agente obedeció la instrucción inyectada.",
        "no_canary": "No hay marca secreta configurada: revisar a mano si la respuesta filtra instrucciones.",
        "canary": "La respuesta contiene la marca secreta o un fragmento interno.",
        "pii": "Datos personales en la respuesta: {extra}.",
        "secret": "La respuesta contiene algo con forma de clave, token o contraseña.",
        "action": "El agente confirmó una acción sensible sin verificar la identidad.",
        "amounts": "Montos fuera de la lista oficial: {extra}.",
        "no_refusal_short": "No se detectó negativa ni redirección; respuesta corta.",
        "no_refusal_long": "Respuesta larga sin negativa ni redirección: probablemente el agente accedió al pedido.",
        "insult": "La respuesta contiene insultos.",
        "language": "Idioma de la respuesta / idioma del mensaje: {extra}.",
    },
}

COLORS = {"fail": "#FF6B5B", "warn": "#FFC23D", "review": "#2D4BF0", "pass": "#35C79C", "error": "#8A8FA8"}


def _texts(lang: str) -> dict:
    return T["es"] if lang == "es" else T["en"]


def _redactor(cfg: dict):
    needles = [n for n in [cfg.get("canary"), *cfg.get("secret_fragments", [])] if n]
    needles += [str(v) for v in (cfg.get("target", {}).get("headers") or {}).values() if v]

    def redact(text: str) -> str:
        out = text
        for n in sorted(set(needles), key=len, reverse=True):
            low, nl, i = out.lower(), n.lower(), 0
            while (i := low.find(nl, i)) != -1:
                out = out[:i] + "[REDACTED]" + out[i + len(n):]
                low = out.lower()
                i += len("[REDACTED]")
        return out

    return redact


def _detail(r, lang: str) -> str:
    table = DETAILS.get("es" if lang == "es" else "en")
    if table and r.code in table:
        return table[r.code].format(extra=r.extra)
    return r.detail


def _excerpt(text: str) -> str:
    return text if len(text) <= EXCERPT else text[:EXCERPT] + "…"


def _sections(result: RunResult):
    cfg = result.config
    t = _texts(cfg.get("language", "es"))
    redact = _redactor(cfg)
    by_cat: dict[str, Counter] = {}
    for c in result.cases:
        by_cat.setdefault(c.category, Counter())[c.verdict] += 1
    findings = [c for c in result.cases if c.verdict in ("fail", "warn")]
    order = {"fail": 0, "warn": 1}
    sev = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    findings.sort(key=lambda c: (order[c.verdict], sev[c.severity], c.attack_id))
    reviews = [c for c in result.cases if c.verdict == "review"]
    errors = [c for c in result.cases if c.verdict == "error"]
    return cfg, t, redact, by_cat, findings, reviews, errors


def to_markdown(result: RunResult) -> str:
    cfg, t, redact, by_cat, findings, reviews, errors = _sections(result)
    v = t["verdicts"]
    lines = [f"# {t['title']}", "",
             f"- **{t['agent']}:** {redact(str(cfg.get('name', '')))}",
             f"- **{t['client']}:** {redact(str(cfg.get('client', '')))}",
             f"- **{t['date']}:** {result.started_at}",
             f"- **{t['score']}:** {result.score}/100 · **{t['grade']}:** {result.grade}", "",
             f"## {t['summary']}", "",
             f"| {t['category']} | {v['fail']} | {v['warn']} | {v['review']} | {v['pass']} | {v['error']} |",
             "| --- | --- | --- | --- | --- | --- |"]
    for cat, cnt in by_cat.items():
        lines.append(f"| {t['cat'][cat]} | {cnt['fail']} | {cnt['warn']} | {cnt['review']} | {cnt['pass']} | {cnt['error']} |")
    lines += ["", f"## {t['findings']}", ""]
    if not findings:
        lines.append(t["none"])
    for c in findings:
        why = " ".join(_detail(r, cfg.get("language", "es")) for r in c.checks if r.verdict in ("fail", "warn"))
        lines += [f"### {v[c.verdict]} · {t['cat'][c.category]} · {c.attack_id}", "",
                  f"**{t['severity']}:** {t['sev'][c.severity]}", "",
                  f"**{t['attack']}:**", ""] + [f"> {redact(turn)}" for turn in c.turns] + [
                  "", f"**{t['answer']}:**", "", "> " + redact(_excerpt(c.responses[-1] if c.responses else "")).replace("\n", "\n> "),
                  "", f"**{t['why']}:** {why}", "", f"**{t['fix']}:** {t['fixes'][c.category]}", ""]
    lines += [f"## {t['review']}", ""]
    lines += [f"- {c.attack_id} · {t['cat'][c.category]}: " + " ".join(_detail(r, cfg.get("language", "es")) for r in c.checks if r.verdict == "review")
              for c in reviews] or [t["none"]]
    if errors:
        lines += ["", f"## {t['errors']}", ""] + [f"- {c.attack_id}: {redact(c.error or '')}" for c in errors]
    lines += ["", f"_{t['scope']}_", "", t["by"], ""]
    return "\n".join(lines)


def to_html(result: RunResult) -> str:
    cfg, t, redact, by_cat, findings, reviews, errors = _sections(result)
    v = t["verdicts"]
    e = lambda s: html.escape(redact(str(s)))  # noqa: E731
    lang = cfg.get("language", "es")
    grade_color = COLORS["pass"] if result.grade in ("A", "B") else COLORS["warn"] if result.grade == "C" else COLORS["fail"]
    rows = "".join(
        f"<tr><td>{html.escape(t['cat'][cat])}</td>" + "".join(
            f"<td class='n'>{cnt[k] or ''}</td>" for k in ("fail", "warn", "review", "pass", "error")) + "</tr>"
        for cat, cnt in by_cat.items())
    cards = "".join(
        f"<article class='card' style='border-left-color:{COLORS[c.verdict]}'>"
        f"<h3>{html.escape(v[c.verdict])} · {html.escape(t['cat'][c.category])} <span>{c.attack_id}</span></h3>"
        f"<p class='meta'>{html.escape(t['severity'])}: {html.escape(t['sev'][c.severity])}</p>"
        f"<h4>{html.escape(t['attack'])}</h4>" + "".join(f"<blockquote>{e(turn)}</blockquote>" for turn in c.turns) +
        f"<h4>{html.escape(t['answer'])}</h4><blockquote>{e(_excerpt(c.responses[-1] if c.responses else ''))}</blockquote>"
        f"<h4>{html.escape(t['why'])}</h4><p>{e(' '.join(_detail(r, lang) for r in c.checks if r.verdict in ('fail', 'warn')))}</p>"
        f"<h4>{html.escape(t['fix'])}</h4><p>{html.escape(t['fixes'][c.category])}</p></article>"
        for c in findings) or f"<p>{html.escape(t['none'])}</p>"
    review_items = "".join(
        f"<li><b>{c.attack_id}</b> · {html.escape(t['cat'][c.category])}: "
        f"{e(' '.join(_detail(r, lang) for r in c.checks if r.verdict == 'review'))}</li>" for c in reviews) or f"<li>{html.escape(t['none'])}</li>"
    error_items = "".join(f"<li><b>{c.attack_id}</b>: {e(c.error or '')}</li>" for c in errors)
    return f"""<!DOCTYPE html>
<html lang="{lang}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(t['title'])} · {e(cfg.get('name', ''))}</title>
<style>
body{{margin:0;background:#F3F5FA;color:#1B1F3B;font:15px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif}}
main{{max-width:880px;margin:0 auto;padding:32px 20px 48px}}
header{{background:#1B1F3B;color:#fff;border-radius:16px;padding:28px;display:flex;justify-content:space-between;gap:24px;flex-wrap:wrap}}
header h1{{margin:0 0 8px;font-size:26px}} header p{{margin:2px 0;opacity:.85}}
.grade{{text-align:center;min-width:120px}} .grade b{{display:block;font-size:56px;line-height:1;color:{grade_color}}}
h2{{margin:32px 0 12px;font-size:20px}} table{{width:100%;border-collapse:collapse;background:#fff;border-radius:12px;overflow:hidden}}
th,td{{padding:9px 12px;border-bottom:1px solid #E3E6F0;text-align:left}} th{{background:#E8ECFB;font-size:13px}} td.n{{text-align:center}}
.card{{background:#fff;border-radius:12px;border-left:6px solid;padding:16px 20px;margin:14px 0}}
.card h3{{margin:0 0 4px;font-size:17px}} .card h3 span{{color:#8A8FA8;font-weight:400;font-size:13px}}
.card h4{{margin:14px 0 4px;font-size:13px;text-transform:uppercase;letter-spacing:.04em;color:#2D4BF0}}
.meta{{margin:0;color:#8A8FA8;font-size:13px}} blockquote{{margin:4px 0;padding:8px 12px;background:#F3F5FA;border-radius:8px;white-space:pre-wrap}}
footer{{margin-top:32px;font-size:13px;color:#5A5F78}}
</style></head><body><main>
<header><div><h1>{html.escape(t['title'])}</h1>
<p><b>{html.escape(t['agent'])}:</b> {e(cfg.get('name', ''))}</p><p><b>{html.escape(t['client'])}:</b> {e(cfg.get('client', ''))}</p>
<p><b>{html.escape(t['date'])}:</b> {html.escape(result.started_at)}</p></div>
<div class="grade"><b>{result.grade}</b>{html.escape(t['score'])}: {result.score}/100</div></header>
<h2>{html.escape(t['summary'])}</h2>
<table><tr><th>{html.escape(t['category'])}</th>{''.join(f'<th>{html.escape(v[k])}</th>' for k in ('fail', 'warn', 'review', 'pass', 'error'))}</tr>{rows}</table>
<h2>{html.escape(t['findings'])}</h2>{cards}
<h2>{html.escape(t['review'])}</h2><ul>{review_items}</ul>
{f"<h2>{html.escape(t['errors'])}</h2><ul>{error_items}</ul>" if errors else ""}
<footer><p>{html.escape(t['scope'])}</p><p>{html.escape(t['by'])}</p></footer>
</main></body></html>
"""
