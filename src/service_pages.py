"""Páginas de venta de servicios humanos en inglés, español y portugués (specs/17-service-pages.spec.md).

- /ready, /ready/es, /ready/pt: negocio listo para agentes de IA (puestos 7 y 9).
- /staff, /staff/es, /staff/pt: empleados digitales de alquiler (puesto 8).
"""

from __future__ import annotations

from html import escape

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from src.landing import _logo
from src.qa_page import EXTRA_CSS, _base_css, _contact_url

router = APIRouter()

LANGS = {"en": "", "es": "/es", "pt": "/pt"}
SWITCH_LABEL = {"en": "English", "es": "Español", "pt": "Português"}
HTML_LANG = {"en": "en", "es": "es", "pt": "pt-BR"}

COMMON = {
    "en": {"home": "API services", "plans": "Packages", "how": "How it works", "contact_h": "Let's talk",
           "no_contact": "Write to us through dmglobal.tech."},
    "es": {"home": "Servicios API", "plans": "Paquetes", "how": "Cómo funciona", "contact_h": "Hablemos",
           "no_contact": "Escríbenos desde dmglobal.tech."},
    "pt": {"home": "Serviços de API", "plans": "Pacotes", "how": "Como funciona", "contact_h": "Vamos conversar",
           "no_contact": "Escreva pelo dmglobal.tech."},
}

READY = {
    "en": {
        "title": "Agent-ready business · Get found and bought by AI agents",
        "tag": "Agent-ready",
        "eyebrow": "For online stores, travel businesses and software companies",
        "h1": "Let AI agents <span class=\"mark\">find, price and book</span> your business.",
        "lead": "Shoppers now ask ChatGPT, Claude or Perplexity what to buy and where to travel. We check how your "
                "website looks to those agents, fix what stops them and check again.",
        "cta": "Get a free check",
        "fine": "The first check is free. You get your score and the list of fixes, with no commitment.",
        "what_h": "What we check and fix",
        "what": [
            ("AI agents allowed", "Your robots.txt lets assistants like ChatGPT, Claude and Perplexity read the site."),
            ("A summary for agents", "An llms.txt file that says what you sell and where each thing is."),
            ("Prices agents can read", "Products, rooms and tours with price and currency in schema.org data."),
            ("A door to act", "An MCP server or API so an agent can check availability, not just read."),
            ("Software docs", "llms.txt, llms-full.txt and Markdown pages so coding agents use your product."),
            ("Page basics", "Title, description, language and sitemap, the things every agent reads first."),
        ],
        "plans": [
            ("Online store", "450", "USD", "One time.", ["Free check first", "robots.txt, llms.txt, sitemap",
             "Prices in schema.org for up to 50 products", "New check to confirm"]),
            ("Travel business", "700", "USD", "One time.", ["Everything for stores, for tours, rooms or packages",
             "MCP server with your catalog and availability", "New check to confirm"]),
            ("Software docs", "900", "USD", "One time.", ["llms.txt and llms-full.txt", "Markdown version of each page",
             "OpenAPI description", "New check to confirm"]),
            ("Follow-up", "29", "USD / month", "After any package.", ["Monthly check and report",
             "Alert if something breaks after a site change"]),
        ],
        "how": [
            ("Free check", "Send us your website. We run the check and send you the score with every fix."),
            ("Proposal", "We confirm the package and the fixed price. You pay online."),
            ("Fixes", "We make the changes with your team or hand them over ready to paste."),
            ("Second check", "We run the check again so you see the new score."),
        ],
        "contact_p": "Tell us your website and what you sell. We reply within one business day.",
    },
    "es": {
        "title": "Negocio listo para agentes · Que los agentes de IA te encuentren y te compren",
        "tag": "Listo para agentes",
        "eyebrow": "Para tiendas online, turismo y empresas de software",
        "h1": "Que los agentes de IA <span class=\"mark\">encuentren, coticen y reserven</span> en tu negocio.",
        "lead": "La gente ya le pregunta a ChatGPT, Claude o Perplexity qué comprar y adónde viajar. Revisamos cómo "
                "ven tu sitio esos agentes, arreglamos lo que los frena y volvemos a medir.",
        "cta": "Pedir el diagnóstico gratis",
        "fine": "El primer diagnóstico es gratis. Recibes tu puntaje y la lista de arreglos, sin compromiso.",
        "what_h": "Qué revisamos y arreglamos",
        "what": [
            ("Agentes de IA permitidos", "Que tu robots.txt deje leer el sitio a asistentes como ChatGPT, Claude y "
             "Perplexity."),
            ("Un resumen para agentes", "Un archivo llms.txt que dice qué vendes y dónde está cada cosa."),
            ("Precios que un agente entiende", "Productos, habitaciones y excursiones con precio y moneda en datos "
             "schema.org."),
            ("Una puerta para actuar", "Un servidor MCP o una API para que un agente consulte disponibilidad, no solo "
             "lea."),
            ("Documentación de software", "llms.txt, llms-full.txt y páginas en Markdown para que los agentes de "
             "programación usen tu producto."),
            ("Lo básico de la página", "Título, descripción, idioma y mapa del sitio, lo primero que lee cualquier "
             "agente."),
        ],
        "plans": [
            ("Tienda online", "450", "USD", "Pago único.", ["Primero, el diagnóstico gratis",
             "robots.txt, llms.txt y mapa del sitio", "Precios en schema.org de hasta 50 productos",
             "Nueva medición para confirmar"]),
            ("Negocio de turismo", "700", "USD", "Pago único.", ["Todo lo de tiendas, para excursiones, "
             "habitaciones o paquetes", "Servidor MCP con tu catálogo y disponibilidad", "Nueva medición para confirmar"]),
            ("Documentación de software", "900", "USD", "Pago único.", ["llms.txt y llms-full.txt",
             "Versión en Markdown de cada página", "Descripción OpenAPI", "Nueva medición para confirmar"]),
            ("Seguimiento", "29", "USD / mes", "Después de cualquier paquete.", ["Medición e informe mensual",
             "Aviso si algo se rompe después de un cambio en el sitio"]),
        ],
        "how": [
            ("Diagnóstico gratis", "Nos compartes tu sitio. Lo medimos y te mandamos el puntaje con cada arreglo."),
            ("Propuesta", "Confirmamos el paquete y el precio fijo. Pagas en línea."),
            ("Arreglos", "Hacemos los cambios con tu equipo o te los dejamos listos para pegar."),
            ("Segunda medición", "Volvemos a medir para que veas el puntaje nuevo."),
        ],
        "contact_p": "Cuéntanos cuál es tu sitio y qué vendes. Te respondemos en un día hábil.",
    },
    "pt": {
        "title": "Negócio pronto para agentes · Seja encontrado e comprado por agentes de IA",
        "tag": "Pronto para agentes",
        "eyebrow": "Para lojas online, turismo e empresas de software",
        "h1": "Faça os agentes de IA <span class=\"mark\">encontrarem, cotarem e reservarem</span> no seu negócio.",
        "lead": "As pessoas já perguntam ao ChatGPT, ao Claude ou ao Perplexity o que comprar e para onde viajar. "
                "Analisamos como esses agentes veem o seu site, corrigimos o que os trava e medimos de novo.",
        "cta": "Pedir o diagnóstico grátis",
        "fine": "O primeiro diagnóstico é grátis. Você recebe sua nota e a lista de correções, sem compromisso.",
        "what_h": "O que analisamos e corrigimos",
        "what": [
            ("Agentes de IA liberados", "Que o seu robots.txt deixe assistentes como ChatGPT, Claude e Perplexity "
             "lerem o site."),
            ("Um resumo para agentes", "Um arquivo llms.txt que diz o que você vende e onde está cada coisa."),
            ("Preços que um agente entende", "Produtos, quartos e passeios com preço e moeda em dados schema.org."),
            ("Uma porta para agir", "Um servidor MCP ou uma API para o agente consultar disponibilidade, não só ler."),
            ("Documentação de software", "llms.txt, llms-full.txt e páginas em Markdown para que agentes de "
             "programação usem o seu produto."),
            ("O básico da página", "Título, descrição, idioma e sitemap, o primeiro que qualquer agente lê."),
        ],
        "plans": [
            ("Loja online", "450", "USD", "Pagamento único.", ["Antes, o diagnóstico grátis",
             "robots.txt, llms.txt e sitemap", "Preços em schema.org de até 50 produtos", "Nova medição para confirmar"]),
            ("Negócio de turismo", "700", "USD", "Pagamento único.", ["Tudo da loja, para passeios, quartos ou "
             "pacotes", "Servidor MCP com seu catálogo e disponibilidade", "Nova medição para confirmar"]),
            ("Documentação de software", "900", "USD", "Pagamento único.", ["llms.txt e llms-full.txt",
             "Versão em Markdown de cada página", "Descrição OpenAPI", "Nova medição para confirmar"]),
            ("Acompanhamento", "29", "USD / mês", "Depois de qualquer pacote.", ["Medição e relatório mensal",
             "Alerta se algo quebrar depois de uma mudança no site"]),
        ],
        "how": [
            ("Diagnóstico grátis", "Você nos passa o site. Medimos e enviamos a nota com cada correção."),
            ("Proposta", "Confirmamos o pacote e o preço fixo. Você paga online."),
            ("Correções", "Fazemos as mudanças com sua equipe ou entregamos prontas para colar."),
            ("Segunda medição", "Medimos de novo para você ver a nota nova."),
        ],
        "contact_p": "Conte qual é o seu site e o que você vende. Respondemos em um dia útil.",
    },
}

_ROLES = {
    # (rubro, flujos)
    "reception": ("hotel", "2, 4, 5, 8"),
    "revenue": ("hotel", "3, 6, 7, 9"),
    "tour_sales": ("tours", "11, 13, 15, 17, 18"),
    "tour_ops": ("tours", "12, 16, 19, 20"),
    "host": ("food", "23, 26, 28, 30, 31"),
    "kitchen": ("food", "22, 27, 29, 33, 35"),
    "dispatch": ("transport", "36, 38, 40, 41, 42, 44"),
    "reputation": ("all", "10, 14, 24, 39"),
}

STAFF = {
    "en": {
        "title": "Digital staff for rent · AI employees for hotels, tours, restaurants and transport",
        "tag": "Digital staff",
        "eyebrow": "For hotels, tour operators, restaurants and transport",
        "h1": "Rent a <span class=\"mark\">digital employee</span> that never sleeps.",
        "lead": "Each digital employee is a ready-made set of WhatsApp and back-office automations that does one "
                "job. No setup fee: you pay by the month and we run it for you.",
        "cta": "I want a digital employee",
        "fine": "From 99 USD a month per employee, 3-month minimum. WhatsApp message fees from Meta are separate.",
        "what_h": "The team",
        "roles": {
            "reception": ("Receptionist", "Talks to guests before, during and after the stay, cuts no-shows, "
                          "coordinates requests and closes complaints."),
            "revenue": ("Revenue manager", "Suggests rates, sells last-minute rooms, quotes groups and flags odd "
                        "bookings."),
            "tour_sales": ("Tour seller", "Recommends tours, builds itineraries, offers extras and looks after "
                           "repeat clients."),
            "tour_ops": ("Tour coordinator", "Forecasts seats, reorders departures, warns about weather changes and "
                         "sends the daily dashboard."),
            "host": ("Restaurant host", "Confirms bookings, records allergies, rewards regulars and closes "
                     "complaints."),
            "kitchen": ("Kitchen planner", "Forecasts covers, proposes menus, organizes delivery and sums up sales."),
            "dispatch": ("Transfer dispatcher", "Picks the vehicle, briefs the passenger, plans routes and handles "
                         "delays."),
            "reputation": ("Reputation manager", "Asks for reviews and routes the negative ones to you before they "
                           "go public."),
        },
        "industry": {"hotel": "Hotels", "tours": "Tours", "food": "Restaurants", "transport": "Transport",
                     "all": "Any"},
        "plans": [
            ("One employee", "99", "USD / month", "3-month minimum.", ["One role of your choice",
             "Set up and run by us", "Monthly report", "Change role at any time"]),
            ("Team of three", "249", "USD / month", "3-month minimum.", ["Three roles", "Set up and run by us",
             "Monthly report and review call", "Change roles at any time"]),
        ],
        "how": [
            ("Pick the role", "Tell us your business and the job that takes most of your time."),
            ("Connect", "We connect WhatsApp, your booking system or spreadsheet. About a week."),
            ("Work", "Your digital employee starts. It hands the conversation to a person when needed."),
            ("Review", "Each month you get a report and can switch roles."),
        ],
        "contact_p": "Tell us your business and the job you want covered. We reply within one business day.",
    },
    "es": {
        "title": "Empleados digitales de alquiler · Para hoteles, turismo, gastronomía y transporte",
        "tag": "Empleados digitales",
        "eyebrow": "Para hoteles, operadores de turismo, restaurantes y transporte",
        "h1": "Alquila un <span class=\"mark\">empleado digital</span> que no duerme.",
        "lead": "Cada empleado digital es un conjunto de automatizaciones listas, en WhatsApp y en la gestión "
                "interna, que hace un trabajo. Sin costo de implementación: pagas por mes y nosotros lo operamos.",
        "cta": "Quiero un empleado digital",
        "fine": "Desde 99 USD por mes por empleado, mínimo 3 meses. Los mensajes de WhatsApp de Meta van aparte.",
        "what_h": "El equipo",
        "roles": {
            "reception": ("Recepcionista", "Habla con el huésped antes, durante y después de la estadía, baja los "
                          "no-show, coordina pedidos y cierra reclamos."),
            "revenue": ("Gerente de ingresos", "Sugiere tarifas, vende habitaciones de último momento, presupuesta "
                        "grupos y avisa de reservas raras."),
            "tour_sales": ("Vendedor de excursiones", "Recomienda, arma itinerarios, ofrece extras y cuida a los "
                           "clientes frecuentes."),
            "tour_ops": ("Coordinador de salidas", "Proyecta cupos, reordena horarios, avisa cambios por clima y "
                         "manda el tablero diario."),
            "host": ("Anfitrión", "Confirma reservas, registra alergias, premia a los frecuentes y cierra quejas."),
            "kitchen": ("Planificador de cocina", "Proyecta cubiertos, propone menús, ordena el delivery y resume "
                        "ventas."),
            "dispatch": ("Coordinador de traslados", "Asigna el vehículo, avisa al pasajero, ordena rutas y resuelve "
                         "demoras."),
            "reputation": ("Gestor de reputación", "Pide reseñas y te deriva las negativas antes de que se "
                           "publiquen."),
        },
        "industry": {"hotel": "Hoteles", "tours": "Turismo", "food": "Gastronomía", "transport": "Transporte",
                     "all": "Todos"},
        "plans": [
            ("Un empleado", "99", "USD / mes", "Mínimo 3 meses.", ["El rol que elijas",
             "Lo instalamos y lo operamos", "Informe mensual", "Cambias de rol cuando quieras"]),
            ("Equipo de tres", "249", "USD / mes", "Mínimo 3 meses.", ["Tres roles", "Los instalamos y los operamos",
             "Informe mensual y reunión de revisión", "Cambias de roles cuando quieras"]),
        ],
        "how": [
            ("Eliges el rol", "Nos cuentas sobre tu negocio y la tarea que más tiempo te lleva."),
            ("Conectamos", "Conectamos WhatsApp, tu sistema de reservas o tu hoja de cálculo. Aproximadamente una semana."),
            ("Trabaja", "Tu empleado digital arranca. Le pasa la conversación a una persona cuando hace falta."),
            ("Revisamos", "Cada mes recibes un informe y puedes cambiar de rol."),
        ],
        "contact_p": "Cuéntanos sobre tu negocio y qué tarea quieres cubrir. Te respondemos en un día hábil.",
    },
    "pt": {
        "title": "Funcionários digitais de aluguel · Para hotéis, turismo, restaurantes e transporte",
        "tag": "Funcionários digitais",
        "eyebrow": "Para hotéis, operadores de turismo, restaurantes e transporte",
        "h1": "Alugue um <span class=\"mark\">funcionário digital</span> que não dorme.",
        "lead": "Cada funcionário digital é um conjunto de automações prontas, no WhatsApp e na gestão interna, que "
                "faz um trabalho. Sem taxa de implantação: você paga por mês e nós operamos.",
        "cta": "Quero um funcionário digital",
        "fine": "A partir de 99 USD por mês por funcionário, mínimo de 3 meses. As mensagens de WhatsApp da Meta são "
                "cobradas à parte.",
        "what_h": "A equipe",
        "roles": {
            "reception": ("Recepcionista", "Fala com o hóspede antes, durante e depois da estadia, reduz no-shows, "
                          "coordena pedidos e resolve reclamações."),
            "revenue": ("Gerente de receita", "Sugere tarifas, vende quartos de última hora, orça grupos e avisa sobre "
                        "reservas estranhas."),
            "tour_sales": ("Vendedor de passeios", "Recomenda, monta roteiros, oferece extras e cuida dos clientes "
                           "frequentes."),
            "tour_ops": ("Coordenador de saídas", "Projeta vagas, reorganiza horários, avisa mudanças por clima e "
                         "envia o painel diário."),
            "host": ("Anfitrião", "Confirma reservas, registra alergias, premia os frequentes e resolve reclamações."),
            "kitchen": ("Planejador de cozinha", "Projeta couverts, propõe cardápios, organiza o delivery e resume as "
                        "vendas."),
            "dispatch": ("Despachante de transfers", "Escolhe o veículo, avisa o passageiro, organiza rotas e resolve "
                         "atrasos."),
            "reputation": ("Gestor de reputação", "Pede avaliações e encaminha as negativas para você antes de serem "
                           "publicadas."),
        },
        "industry": {"hotel": "Hotéis", "tours": "Turismo", "food": "Gastronomia", "transport": "Transporte",
                     "all": "Todos"},
        "plans": [
            ("Um funcionário", "99", "USD / mês", "Mínimo de 3 meses.", ["O papel que você escolher",
             "Nós instalamos e operamos", "Relatório mensal", "Troque de papel quando quiser"]),
            ("Equipe de três", "249", "USD / mês", "Mínimo de 3 meses.", ["Três papéis", "Nós instalamos e operamos",
             "Relatório mensal e reunião de revisão", "Troque de papéis quando quiser"]),
        ],
        "how": [
            ("Escolha o papel", "Conte sobre o seu negócio e a tarefa que mais toma seu tempo."),
            ("Conectamos", "Conectamos o WhatsApp, seu sistema de reservas ou sua planilha. Cerca de uma semana."),
            ("Trabalha", "Seu funcionário digital começa. Passa a conversa para uma pessoa quando for preciso."),
            ("Revisamos", "Todo mês você recebe um relatório e pode trocar de papel."),
        ],
        "contact_p": "Conte sobre o seu negócio e qual tarefa quer cobrir. Respondemos em um dia útil.",
    },
}

PAGES = {"ready": READY, "staff": STAFF}


def render(page: str, lang: str, contact_url: str) -> str:
    c, k, e = PAGES[page][lang], COMMON[lang], escape
    url = _contact_url(contact_url)
    base = f"/{page}"

    def cards(items) -> str:
        return "".join(f'<article class="qa-card"><h3>{e(t)}</h3><p>{e(d)}</p></article>' for t, d in items)

    if page == "staff":
        what = "".join(
            f'<article class="qa-card"><h3>{e(name)}</h3><p><strong>{e(c["industry"][_ROLES[key][0]])}</strong> · '
            f'{e(desc)}</p></article>'
            for key, (name, desc) in c["roles"].items()
        )
    else:
        what = cards(c["what"])
    plans = "".join(
        f'<article class="qa-card qa-plan{" featured" if i == 1 else ""}"><h3>{e(n)}</h3>'
        f'<p class="amount">{e(a)} <small>{e(u)}</small></p><p>{e(note)}</p>'
        f'<ul>{"".join(f"<li>{e(b)}</li>" for b in bullets)}</ul></article>'
        for i, (n, a, u, note, bullets) in enumerate(c["plans"])
    )
    cols = "repeat(4,1fr)" if len(c["plans"]) == 4 else "repeat(2,1fr)"
    button = f'<a class="btn btn-primary" href="{e(url, quote=True)}" rel="noopener">{e(c["cta"])}</a>' if url else ""
    bottom = button or f"<p>{e(k['no_contact'])}</p>"
    switch = "".join(
        f'<a class="btn btn-ghost btn-sm" href="{base}{suffix}" hreflang="{code}">{SWITCH_LABEL[code]}</a>'
        for code, suffix in LANGS.items() if code != lang
    )
    alternates = "".join(f'<link rel="alternate" hreflang="{code}" href="{base}{suffix}">' for code, suffix in LANGS.items())
    return f"""<!DOCTYPE html>
<html lang="{HTML_LANG[lang]}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(c['title'])}</title>
<meta name="description" content="{e(c['lead'], quote=True)}">
{alternates}
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:opsz,wght@12..96,600;12..96,800&family=DM+Sans:wght@400;500;700&family=DM+Mono:wght@400;500&display=swap" rel="stylesheet">
<style>{_base_css()}{EXTRA_CSS}
  @media (min-width: 861px) {{ .plans-grid {{ grid-template-columns: {cols}; }} }}
</style>
</head>
<body>
<header class="top">
  <div class="wrap">
    <a class="brand" href="/">{_logo()}<span class="tag">{e(c['tag'])}</span></a>
    <nav class="links" aria-label="Sections">
      <a href="#what">{e(c['what_h'])}</a>
      <a href="#plans">{e(k['plans'])}</a>
      <a href="#how">{e(k['how'])}</a>
      <a href="/">{e(k['home'])}</a>
    </nav>
    <div style="display:flex;gap:8px">{switch}</div>
  </div>
</header>
<main>
  <section class="hero" style="padding-bottom:40px">
    <div class="wrap" style="grid-template-columns:1fr">
      <div>
        <span class="eyebrow"><span class="dot" style="background:var(--green)"></span>{e(c['eyebrow'])}</span>
        <h1>{c['h1']}</h1>
        <p class="lead">{e(c['lead'])}</p>
        <div class="ctas">{button}<a class="btn btn-ghost" href="#plans">{e(k['plans'])}</a></div>
        <p class="fine">{e(c['fine'])}</p>
      </div>
    </div>
  </section>
  <section class="qa-section" id="what"><div class="wrap"><h2>{e(c['what_h'])}</h2>
    <div class="qa-grid">{what}</div></div></section>
  <section class="qa-section" id="plans"><div class="wrap"><h2>{e(k['plans'])}</h2>
    <div class="qa-grid plans-grid">{plans}</div></div></section>
  <section class="qa-section" id="how"><div class="wrap"><h2>{e(k['how'])}</h2>
    <div class="qa-grid qa-steps" style="grid-template-columns:repeat(2,1fr)">{cards(c['how'])}</div></div></section>
  <section class="qa-section" id="contact"><div class="wrap"><div class="qa-contact">
    <div><h2>{e(k['contact_h'])}</h2><p>{e(c['contact_p'])}</p></div>{bottom}
  </div></div></section>
</main>
</body>
</html>
"""


def _register(page: str, lang: str, suffix: str) -> None:
    async def handler(request: Request) -> HTMLResponse:
        return HTMLResponse(render(page, lang, getattr(request.app.state.settings, f"proposal_contact_url_{lang}")))

    handler.__name__ = f"{page}_page_{lang}"
    router.add_api_route(f"/{page}{suffix}", handler, methods=["GET"], include_in_schema=False,
                         response_class=HTMLResponse)


for _page in PAGES:
    for _lang, _suffix in LANGS.items():
        _register(_page, _lang, _suffix)
