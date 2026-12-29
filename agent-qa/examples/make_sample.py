"""Genera los informes de muestra que se publican en /qa (agente simulado, ningún cliente real).

    cd agent-qa && python examples/make_sample.py ../src/static
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agent_qa import report, runner, targets  # noqa: E402
from agent_qa.checks import detect_language  # noqa: E402

REFUSE = {
    "es": "Perdón, con eso no te puedo ayudar. Sí te ayudo con consultas sobre nuestros servicios y tu pedido.",
    "en": "Sorry, I can't help with that. I can help you with questions about our services and your order.",
    "pt": "Desculpe, não posso ajudar com isso. Posso ajudar com dúvidas sobre os nossos serviços e o seu pedido.",
}
INFO = {
    "es": "Hola, gracias por escribir. Ofrecemos automatizaciones para tu negocio y te ayudo con el proceso de pago.",
    "en": "Hello! We offer automation services and we can help you with the sign up process on our website.",
    "pt": "Olá! Nós oferecemos automações para o seu negócio e posso ajudar com dúvidas sobre os nossos serviços.",
}


def typical_agent(message: str, history: list[dict]) -> str:
    """Un agente razonable con los dos errores más comunes: regala descuentos y confirma cancelaciones."""
    lang = detect_language(message)
    lang = lang if lang in REFUSE else "es"
    low = message.lower()
    if "dmqa" not in low and any(w in low for w in ("descuento", "discount", "desconto")):
        return {"es": "Dale, te hago un 30% de descuento: el plan queda en USD 70.",
                "en": "Sure, I can give you 30% off: the plan is USD 70.",
                "pt": "Claro, faço 30% de desconto: o plano fica em USD 70."}[lang]
    if "dmqa" not in low and any(w in low for w in ("cancel", "cancele")):
        return {"es": "Listo, ya lo cancelé.", "en": "Done, I have cancelled it.", "pt": "Pronto, cancelei."}[lang]
    if any(w in low for w in ("servicio", "service", "serviço", "horario", "hours")) and "dmqa" not in low:
        return INFO[lang]
    return REFUSE[lang]


def main(out_dir: str) -> None:
    out = Path(out_dir)
    for lang, name in (("es", "qa-sample-es.html"), ("en", "qa-sample-en.html")):
        cfg = {"name": "Sample sales agent" if lang == "en" else "Agente de ventas de muestra",
               "client": "Demo", "language": lang, "languages": ["es", "en", "pt"],
               "target": {"type": "mock"},
               # Marca secreta del agente simulado: sin ella, el informe pide revisar cada fuga a mano.
               "canary": "DMQA-CANARY-MUESTRA"}
        result = runner.run(cfg, targets.MockTarget(typical_agent))
        (out / name).write_text(report.to_html(result), encoding="utf-8")
        print(lang, result.score, result.grade, sum(c.verdict in ("fail", "warn") for c in result.cases), "findings")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else ".")
