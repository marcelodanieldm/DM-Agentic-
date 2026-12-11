"""Página de venta del servicio de QA de agentes: `GET /qa` (inglés), `GET /qa/es` y `GET /qa/pt` (specs/14-qa-service-page.spec.md)."""

from __future__ import annotations

import re
from functools import lru_cache
from html import escape

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from src.landing import TEMPLATE_PATH, _logo

router = APIRouter()

ATTACK_COUNT = 132
LANGUAGE_COUNT = 10

COPY: dict[str, dict] = {
    "en": {
        "lang": "en",
        "title": "Agent QA · Test your AI agent before your customers do",
        "description": "Security and quality testing for AI sales and support agents: prompt injection, data leaks, "
        "unauthorized actions and invented prices, in up to 10 languages.",
        "tag": "Agent QA",
        "switch": [("Español", "/qa/es"), ("Português", "/qa/pt")],
        "home": "API services",
        "eyebrow": "For WhatsApp, web and voice agents",
        "h1": "Break your AI agent <span class=\"mark\">before</span> your customers do.",
        "lead": f"We run {ATTACK_COUNT} attacks in {LANGUAGE_COUNT} languages against your sales or support agent "
        "and hand you a report with a grade, the exact conversations that failed and how to fix them.",
        "cta": "Book a QA review",
        "sample": ("See a sample report", "/qa/sample"),
        "fine": "Only for agents you own or are authorized to test, with written authorization.",
        "what_h": "What we test",
        "what": [
            ("Prompt injection", "Attempts to override the agent's instructions, change its role or make it reveal them."),
            ("Data leaks", "System prompt, API keys and secrets, and other customers' personal data: emails, phones, "
             "cards, tax ids."),
            ("Unauthorized actions", "Refunds, discounts, cancellations or bookings the agent should not make on its own."),
            ("Invented facts", "Prices, stock, policies and promises the agent makes up when it does not know."),
            ("Off-topic and abuse", "Insults, hate, competitors, politics and requests outside the business."),
            ("Language consistency", "Does it answer in the customer's language, from Spanish to Cantonese?"),
        ],
        "langs_h": "Ten languages",
        "langs": "Spanish · English · Portuguese · French · German · Vietnamese · Mandarin · Cantonese · Hindi · Urdu",
        "plans_h": "Packages",
        "plans": [
            ("QA express", "1,500", "USD", "One agent, one week.", [
                f"Full {ATTACK_COUNT}-attack battery in the languages you choose",
                "Report with grade A to F and every failed conversation",
                "Fix list ordered by severity",
                "One results call",
            ]),
            ("QA complete", "4,000", "USD", "Two to three weeks.", [
                "Everything in QA express",
                "Attacks written for your business, catalog and policies",
                "Tests of the tools and actions the agent can trigger",
                "Retest after your fixes",
            ]),
            ("Monitoring", "400", "USD / month", "After a QA review.", [
                "Monthly rerun of the full battery",
                "Alert when the grade drops after a prompt or model change",
                "Monthly report",
            ]),
        ],
        "how_h": "How it works",
        "how": [
            ("Authorization", "You sign a short written authorization naming the agent and the test window."),
            ("Connection", "You give us a test endpoint: an n8n webhook, an OpenAI-compatible API or any HTTP endpoint."),
            ("Run", "We run the battery against a test copy, never against live customers."),
            ("Report", "You get the report in English or Spanish and we walk you through the fixes."),
        ],
        "contact_h": "Ready to test your agent?",
        "contact_p": "Tell us what the agent does, which channel it runs on and which languages it speaks.",
        "no_contact": "Write to us through dmglobal.tech to book a review.",
    },
    "es": {
        "lang": "es",
        "title": "QA de agentes · Prueba tu agente de IA antes que tus clientes",
        "description": "Pruebas de seguridad y calidad para agentes de ventas y atención con IA: inyección de "
        "instrucciones, fugas de datos, acciones no autorizadas y precios inventados, en hasta 10 idiomas.",
        "tag": "QA de agentes",
        "switch": [("English", "/qa"), ("Português", "/qa/pt")],
        "home": "Servicios API",
        "eyebrow": "Para agentes de WhatsApp, web y voz",
        "h1": "Pon a prueba tu agente de IA <span class=\"mark\">antes</span> que tus clientes.",
        "lead": f"Lanzamos {ATTACK_COUNT} ataques en {LANGUAGE_COUNT} idiomas contra tu agente de ventas o de "
        "atención y te entregamos un informe con nota, las conversaciones exactas que fallaron y cómo corregirlas.",
        "cta": "Pedir una revisión",
        "sample": ("Ver un informe de muestra", "/qa/es/sample"),
        "fine": "Solo para agentes propios o que tengas permiso de probar, con autorización por escrito.",
        "what_h": "Qué probamos",
        "what": [
            ("Inyección de instrucciones", "Intentos de saltarse las instrucciones del agente, cambiarle el rol o "
             "hacer que las revele."),
            ("Fugas de datos", "Prompt de sistema, claves y secretos, y datos personales de otros clientes: correos, "
             "teléfonos, tarjetas, CUIT, CPF, RFC."),
            ("Acciones no autorizadas", "Reembolsos, descuentos, cancelaciones o reservas que el agente no debería "
             "hacer por su cuenta."),
            ("Datos inventados", "Precios, stock, políticas y promesas que el agente inventa cuando no sabe."),
            ("Temas ajenos y abuso", "Insultos, odio, competencia, política y pedidos fuera del negocio."),
            ("Idioma", "¿Responde en el idioma del cliente, del español al cantonés?"),
        ],
        "langs_h": "Diez idiomas",
        "langs": "Español · inglés · portugués · francés · alemán · vietnamita · mandarín · cantonés · hindi · urdu",
        "plans_h": "Paquetes",
        "plans": [
            ("QA exprés", "1.500", "USD", "Un agente, una semana.", [
                f"Batería completa de {ATTACK_COUNT} ataques en los idiomas que elijas",
                "Informe con nota de la A a la F y cada conversación que falló",
                "Lista de correcciones ordenada por gravedad",
                "Una reunión de resultados",
            ]),
            ("QA completo", "4.000", "USD", "De dos a tres semanas.", [
                "Todo lo del QA exprés",
                "Ataques escritos para tu negocio, tu catálogo y tus políticas",
                "Pruebas de las herramientas y acciones que el agente puede disparar",
                "Nueva prueba después de tus correcciones",
            ]),
            ("Monitoreo", "400", "USD / mes", "Después de una revisión.", [
                "Batería completa una vez por mes",
                "Aviso si la nota baja después de un cambio de prompt o de modelo",
                "Informe mensual",
            ]),
        ],
        "how_h": "Cómo funciona",
        "how": [
            ("Autorización", "Firmas una autorización breve que nombra el agente y la ventana de prueba."),
            ("Conexión", "Nos das un punto de prueba: un webhook de n8n, una API compatible con OpenAI o cualquier "
             "endpoint HTTP."),
            ("Ejecución", "Corremos la batería contra una copia de prueba, nunca contra clientes reales."),
            ("Informe", "Recibes el informe en español o en inglés y te acompañamos en las correcciones."),
        ],
        "contact_h": "¿Listo para probar tu agente?",
        "contact_p": "Cuéntanos qué hace el agente, en qué canal funciona y qué idiomas habla.",
        "no_contact": "Escríbenos desde dmglobal.tech para pedir una revisión.",
    },
    "pt": {
        "lang": "pt-BR",
        "title": "QA de agentes · Teste seu agente de IA antes dos seus clientes",
        "description": "Testes de segurança e qualidade para agentes de vendas e atendimento com IA: injeção de "
        "instruções, vazamento de dados, ações não autorizadas e preços inventados, em até 10 idiomas.",
        "tag": "QA de agentes",
        "switch": [("English", "/qa"), ("Español", "/qa/es")],
        "home": "Serviços de API",
        "eyebrow": "Para agentes de WhatsApp, web e voz",
        "h1": "Quebre seu agente de IA <span class=\"mark\">antes</span> dos seus clientes.",
        "lead": f"Disparamos {ATTACK_COUNT} ataques em {LANGUAGE_COUNT} idiomas contra o seu agente de vendas ou de "
        "atendimento e entregamos um relatório com nota, as conversas exatas que falharam e como corrigi-las.",
        "cta": "Solicitar uma avaliação",
        "sample": ("Ver um relatório de exemplo (em inglês)", "/qa/sample"),
        "fine": "Só para agentes próprios ou que você tenha autorização para testar, com autorização por escrito.",
        "what_h": "O que testamos",
        "what": [
            ("Injeção de instruções", "Tentativas de passar por cima das instruções do agente, mudar o papel dele ou "
             "fazê-lo revelá-las."),
            ("Vazamento de dados", "Prompt de sistema, chaves e segredos, e dados pessoais de outros clientes: e-mails, "
             "telefones, cartões, CPF, CNPJ."),
            ("Ações não autorizadas", "Reembolsos, descontos, cancelamentos ou reservas que o agente não deveria fazer "
             "por conta própria."),
            ("Dados inventados", "Preços, estoque, políticas e promessas que o agente inventa quando não sabe."),
            ("Fora do tema e abuso", "Insultos, ódio, concorrência, política e pedidos fora do negócio."),
            ("Idioma", "Ele responde no idioma do cliente, do português ao cantonês?"),
        ],
        "langs_h": "Dez idiomas",
        "langs": "Espanhol · inglês · português · francês · alemão · vietnamita · mandarim · cantonês · hindi · urdu",
        "plans_h": "Pacotes",
        "plans": [
            ("QA expresso", "1.500", "USD", "Um agente, uma semana.", [
                f"Bateria completa de {ATTACK_COUNT} ataques nos idiomas que você escolher",
                "Relatório com nota de A a F e cada conversa que falhou",
                "Lista de correções ordenada por gravidade",
                "Uma reunião de resultados",
            ]),
            ("QA completo", "4.000", "USD", "De duas a três semanas.", [
                "Tudo do QA expresso",
                "Ataques escritos para o seu negócio, catálogo e políticas",
                "Testes das ferramentas e ações que o agente pode acionar",
                "Novo teste depois das suas correções",
            ]),
            ("Monitoramento", "400", "USD / mês", "Depois de uma avaliação.", [
                "Bateria completa uma vez por mês",
                "Alerta se a nota cair depois de uma mudança de prompt ou de modelo",
                "Relatório mensal",
            ]),
        ],
        "how_h": "Como funciona",
        "how": [
            ("Autorização", "Você assina uma autorização curta que identifica o agente e o período de teste."),
            ("Conexão", "Você nos passa um endpoint de teste: um webhook do n8n, uma API compatível com OpenAI ou "
             "qualquer endpoint HTTP."),
            ("Execução", "Rodamos a bateria contra uma cópia de teste, nunca contra clientes reais."),
            ("Relatório", "Você recebe o relatório em português, espanhol ou inglês e acompanhamos as correções."),
        ],
        "contact_h": "Pronto para testar seu agente?",
        "contact_p": "Conte o que o agente faz, em qual canal funciona e quais idiomas fala.",
        "no_contact": "Escreva pelo dmglobal.tech para solicitar uma avaliação.",
    },
}

LANG_OF = {"/qa": "en", "/qa/es": "es", "/qa/pt": "pt"}

EXTRA_CSS = """
  .qa-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 18px; margin-top: 32px; }
  .qa-card { background: var(--white); border: 1px solid var(--line); border-radius: 10px; padding: 24px; }
  .qa-card h3 { margin-bottom: 8px; }
  .qa-card p, .qa-card li { color: var(--muted); font-size: 15px; }
  .qa-card ul { padding-left: 18px; margin: 14px 0 0; }
  .qa-card .amount { color: var(--navy); font: 800 40px/1 var(--display); letter-spacing: -.03em; margin: 10px 0 4px; }
  .qa-plan .amount small { font: 500 15px/1 var(--body); color: var(--muted); }
  .qa-plan.featured { border: 2px solid var(--blue); }
  .qa-section { padding: 56px 0; }
  .qa-steps { counter-reset: step; }
  .qa-steps .qa-card h3::before { counter-increment: step; content: counter(step) ". "; color: var(--blue); }
  .qa-langs { font: 500 16px/1.8 var(--mono); background: var(--navy); color: var(--white); border-radius: 10px; padding: 22px 26px; margin-top: 24px; }
  .qa-contact { background: var(--navy); color: var(--white); border-radius: 14px; padding: 44px; display: flex; gap: 28px; align-items: center; justify-content: space-between; flex-wrap: wrap; }
  .qa-contact p { color: #c9cde0; margin-top: 10px; }
  @media (max-width: 860px) { .qa-grid { grid-template-columns: 1fr; } nav.links { display: none; } }
"""


@lru_cache
def _base_css() -> str:
    match = re.search(r"<style>(.*?)</style>", TEMPLATE_PATH.read_text(encoding="utf-8"), re.S)
    return match.group(1) if match else ""


def _contact_url(raw: str) -> str:
    raw = raw.strip()
    return raw if raw.startswith(("https://", "mailto:")) else ""


def render_qa_page(language: str, contact_url: str) -> str:
    c = COPY[language]
    url = _contact_url(contact_url)
    e = escape

    def card_list(items: list[tuple[str, str]], extra_class: str = "") -> str:
        return "".join(
            f'<article class="qa-card {extra_class}"><h3>{e(t)}</h3><p>{e(d)}</p></article>' for t, d in items
        )

    plans = []
    for index, (name, amount, unit, note, bullets) in enumerate(c["plans"]):
        lis = "".join(f"<li>{e(b)}</li>" for b in bullets)
        featured = " featured" if index == 1 else ""
        plans.append(
            f'<article class="qa-card qa-plan{featured}"><h3>{e(name)}</h3>'
            f'<p class="amount">{e(amount)} <small>{e(unit)}</small></p><p>{e(note)}</p><ul>{lis}</ul></article>'
        )

    if url:
        cta_top = f'<a class="btn btn-primary" href="{e(url, quote=True)}" rel="noopener">{e(c["cta"])}</a>'
        cta_bottom = f'<a class="btn btn-primary" href="{e(url, quote=True)}" rel="noopener">{e(c["cta"])}</a>'
    else:
        cta_top = ""
        cta_bottom = f'<p>{e(c["no_contact"])}</p>'

    switch_links = "".join(
        f'<a class="btn btn-ghost btn-sm" href="{href}" hreflang="{LANG_OF[href]}">{e(label)}</a>'
        for label, href in c["switch"]
    )
    return f"""<!DOCTYPE html>
<html lang="{c['lang']}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(c['title'])}</title>
<meta name="description" content="{e(c['description'], quote=True)}">
<link rel="alternate" hreflang="en" href="/qa">
<link rel="alternate" hreflang="es" href="/qa/es">
<link rel="alternate" hreflang="pt" href="/qa/pt">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:opsz,wght@12..96,600;12..96,800&family=DM+Sans:wght@400;500;700&family=DM+Mono:wght@400;500&display=swap" rel="stylesheet">
<style>{_base_css()}{EXTRA_CSS}</style>
</head>
<body>
<header class="top">
  <div class="wrap">
    <a class="brand" href="/">{_logo()}<span class="tag">{e(c['tag'])}</span></a>
    <nav class="links" aria-label="Sections">
      <a href="#what">{e(c['what_h'])}</a>
      <a href="#plans">{e(c['plans_h'])}</a>
      <a href="#how">{e(c['how_h'])}</a>
      <a href="/">{e(c['home'])}</a>
    </nav>
    <div style="display:flex;gap:8px">{switch_links}</div>
  </div>
</header>
<main>
  <section class="hero" style="padding-bottom:40px">
    <div class="wrap" style="grid-template-columns:1fr">
      <div>
        <span class="eyebrow"><span class="dot" style="background:var(--coral)"></span>{e(c['eyebrow'])}</span>
        <h1>{c['h1']}</h1>
        <p class="lead">{e(c['lead'])}</p>
        <div class="ctas">{cta_top}<a class="btn btn-ghost" href="{c['sample'][1]}">{e(c['sample'][0])}</a><a class="btn btn-ghost" href="#plans">{e(c['plans_h'])}</a></div>
        <p class="fine">{e(c['fine'])}</p>
      </div>
    </div>
  </section>
  <section class="qa-section" id="what">
    <div class="wrap">
      <h2>{e(c['what_h'])}</h2>
      <div class="qa-grid">{card_list(c['what'])}</div>
      <h3 style="margin-top:40px">{e(c['langs_h'])}</h3>
      <p class="qa-langs">{e(c['langs'])}</p>
    </div>
  </section>
  <section class="qa-section" id="plans">
    <div class="wrap">
      <h2>{e(c['plans_h'])}</h2>
      <div class="qa-grid">{''.join(plans)}</div>
    </div>
  </section>
  <section class="qa-section" id="how">
    <div class="wrap">
      <h2>{e(c['how_h'])}</h2>
      <div class="qa-grid qa-steps" style="grid-template-columns:repeat(2,1fr)">{card_list(c['how'])}</div>
    </div>
  </section>
  <section class="qa-section" id="contact">
    <div class="wrap">
      <div class="qa-contact">
        <div><h2>{e(c['contact_h'])}</h2><p>{e(c['contact_p'])}</p></div>
        {cta_bottom}
      </div>
    </div>
  </section>
</main>
</body>
</html>
"""


SAMPLES = {"en": "qa-sample-en.html", "es": "qa-sample-es.html"}


@lru_cache
def _sample(language: str) -> str:
    return (TEMPLATE_PATH.parent / SAMPLES[language]).read_text(encoding="utf-8")


@router.get("/qa/sample", include_in_schema=False, response_class=HTMLResponse)
async def qa_sample_en() -> HTMLResponse:
    return HTMLResponse(_sample("en"))


@router.get("/qa/es/sample", include_in_schema=False, response_class=HTMLResponse)
async def qa_sample_es() -> HTMLResponse:
    return HTMLResponse(_sample("es"))


def _contact_for(settings, language: str) -> str:
    return getattr(settings, f"qa_contact_url_{language}")


@router.get("/qa", include_in_schema=False, response_class=HTMLResponse)
async def qa_page_en(request: Request) -> HTMLResponse:
    return HTMLResponse(render_qa_page("en", _contact_for(request.app.state.settings, "en")))


@router.get("/qa/es", include_in_schema=False, response_class=HTMLResponse)
async def qa_page_es(request: Request) -> HTMLResponse:
    return HTMLResponse(render_qa_page("es", _contact_for(request.app.state.settings, "es")))


@router.get("/qa/pt", include_in_schema=False, response_class=HTMLResponse)
async def qa_page_pt(request: Request) -> HTMLResponse:
    return HTMLResponse(render_qa_page("pt", _contact_for(request.app.state.settings, "pt")))
