"""Textos de la página de venta en inglés, español latino y portugués de Brasil (specs/07-landing-and-checkout.spec.md).

`/` está en inglés (la leen agentes y navegadores); `/es` y `/pt` son las versiones para personas de LatAm y Brasil.
Los marcadores [COUNT], [COUNT_WORD], [PACK] y [MIN_PRICE] se reemplazan al armar la página.
"""

from __future__ import annotations

LANG_PATHS = {"en": "/", "es": "/es", "pt": "/pt"}
HTML_LANG = {"en": "en", "es": "es-419", "pt": "pt-BR"}
LANG_SHORT = {"en": "EN", "es": "ES", "pt": "PT"}
PAGE_SUFFIX = {"en": "", "es": "/es", "pt": "/pt"}


def _items(*lines: str) -> str:
    return "".join(f"<li>{line}</li>" for line in lines)


STRINGS: dict[str, dict[str, str]] = {
    "en": {
        "title": "DM Agentic · Pay-per-call services for AI agents",
        "description": "Trust and payment checks, answer audits, store catalogs, LatAm data and quality reports "
                       "for AI agents. Pay per call in USDC with x402 on Base or Solana, or with prepaid credits. "
                       "Charged only on 200.",
        "nav_label": "Sections", "nav_catalog": "Catalog", "nav_business": "For businesses",
        "nav_pay": "How to pay", "nav_pricing": "Pricing", "nav_agents": "For agents", "lang_label": "Language",
        "eyebrow": "Services for AI agents",
        "h1": "Everything your agents need to <span class=\"mark\">pay, sell and behave</span>",
        "lead": "[COUNT] services in four areas: trust and payments, quality and safety, commerce and travel, and "
                "LatAm and Asia data. Your agent calls them per use, by REST or MCP. You are only charged when "
                "the answer is a 200.",
        "cta_catalog": "Explore the catalog",
        "fine": "No sign-up · MCP server included · [COUNT] services live",
        "path1_t": "I am building an agent",
        "path1_p": "Call any service per use, with USDC or credits. No account needed.",
        "path2_t": "I run a business",
        "path2_p": "We set it up with you: fixed-price packages for stores, travel and support teams.",
        "areas_kicker": "Four areas", "areas_h2": "Four problems agents run into, <span class=\"mark\">solved</span>",
        "areas_p": "Each area groups the services that solve one problem. Start with the one that hurts today.",
        "catalog_kicker": "Catalog", "catalog_h2": "[COUNT_WORD] services, <span class=\"mark\">one gateway</span>",
        "catalog_p": "Each one is a REST route and an MCP tool with a strict JSON schema. Same price, same payment "
                     "headers, either way.",
        "filter_label": "Filter by area", "all": "All",
        "use_when": "Use it when", "returns": "Returns", "done_for_you": "Done-for-you package",
        "see_services": "See the [COUNT] services", "problem": "The problem", "outcome": "Outcome",
        "free": "Free", "or_credits": "or [N] credits", "or_credit": "or 1 credit",
        "custom_h": "Need something your agent can't find?",
        "custom_p": "We build pay-per-call services on the same gateway. Tell us what your agent needs.",
        "custom_cta": "Talk to DM Global",
        "why_kicker": "Why one gateway", "why_h2": "One endpoint instead of <span class=\"mark\">ten accounts</span>",
        "why_p": "Agents should not need a human to sign up, top up and rotate keys for every data source.",
        "usual_label": "The usual way",
        "usual_items": _items("An account and an API key per provider.", "Monthly plans you pay even when idle.",
                              "Every provider bills its own way.", "Errors cost you the same as answers."),
        "ours_label": "With DM Agentic Hub",
        "ours_items": _items("One MCP endpoint with [COUNT] tools.", "Pay per call in USDC, or with credits that "
                             "never expire.", "No account: the 402 tells your agent how to pay.",
                             "Charged only on a 200. Errors are free."),
        "biz_kicker": "For businesses", "biz_h2": "Services <span class=\"mark\">done with you</span>",
        "biz_p": "Fixed-price packages, in English, Spanish and Portuguese. Pick the goal, then the package.",
        "free_kit": "Free kit", "from": "From",
        "pay_h2": "Two ways to pay. <span class=\"mark\">No accounts.</span>",
        "pay_p": "Call any paid route without credentials and you get a <code>402 Payment Required</code> with "
                 "everything needed to pay.",
        "x402_h": "x402 in USDC", "x402_badge": "For agents",
        "x402_1": "Call the route. The <code>402</code> lists the price and the payment options in x402 v2 format.",
        "x402_2": "Sign the payment in USDC on Base or Solana. Any x402 client does it, with no network fee for you.",
        "x402_3": "Repeat the call with <code>PAYMENT-SIGNATURE</code>. The payment settles only if the answer "
                  "is a 200.",
        "cred_h": "Prepaid credits", "cred_badge": "For teams",
        "cred_1": "Buy a pack of [PACK] credits with a card. Polar handles checkout and sales tax.",
        "cred_2": "Polar gives you a license key with your purchase. You can find it in your receipt and in your "
                  "Polar customer portal.",
        "cred_3": "Send that license key as <code>X-API-Key</code>. Your [PACK] credits activate on the first call "
                  "and are deducted only on a 200.",
        "term_label": "Example 402 response", "term_1": "1. Call without paying",
        "term_2": "2. Pay 0.10 USDC, then repeat the call with the proof",
        "rule": "404, 422 and 503 never charge. The proof or the credits stay unused.",
        "pricing_h2": "Pay for answers, <span class=\"mark\">not for seats</span>",
        "pricing_p": "No subscription and no minimum. Credits do not expire.",
        "pack_kicker": "Credit pack", "credits": "credits", "yield_label": "What the pack covers",
        "calls": "calls", "one_time": "one-time",
        "ppc_kicker": "Pay per call", "ppc_h2": "From [MIN_PRICE] USDC a call",
        "ppc_p": "Your agent pays as it goes, with no key and no top-up. Built on the open x402 protocol.",
        "agents_h2": "Plug it into <span class=\"mark\">your agent</span>",
        "agents_p": "Point an MCP client at the endpoint, or let your agent read <code>llms.txt</code>.",
        "ep_mcp": "MCP server, Streamable HTTP, protocol 2025-06-18.", "ep_card": "Server card with tools and prices.",
        "ep_llms": "Usage guide written for language models.", "ep_openapi": "Full OpenAPI contract.",
        "ep_tools": "Tool manifest with input schemas.",
        "footer": "DM Agentic Hub by",
        "buy": "Buy credits", "get": "Get credits",
    },
    "es": {
        "title": "DM Agentic · Servicios por uso para agentes de IA",
        "description": "Controles de confianza y pagos, auditoría de respuestas, catálogos de tiendas, datos de "
                       "Latinoamérica e informes de calidad para agentes de IA. Pago por uso en USDC o con "
                       "créditos. Solo se cobra cuando la respuesta es 200.",
        "nav_label": "Secciones", "nav_catalog": "Catálogo", "nav_business": "Para negocios",
        "nav_pay": "Cómo pagar", "nav_pricing": "Precios", "nav_agents": "Para agentes", "lang_label": "Idioma",
        "eyebrow": "Servicios para agentes de IA",
        "h1": "Todo lo que tus agentes necesitan para <span class=\"mark\">pagar, vender y portarse bien</span>",
        "lead": "[COUNT] servicios en cuatro áreas: confianza y pagos, calidad y seguridad, comercio y turismo, y "
                "datos de Latinoamérica y Asia. Tu agente los usa por llamada, por REST o MCP. Solo pagas cuando "
                "la respuesta es un 200.",
        "cta_catalog": "Ver el catálogo",
        "fine": "Sin registro · Servidor MCP incluido · [COUNT] servicios activos",
        "path1_t": "Estoy construyendo un agente",
        "path1_p": "Usa cualquier servicio por llamada, con USDC o créditos. Sin cuenta.",
        "path2_t": "Tengo un negocio",
        "path2_p": "Lo armamos contigo: paquetes de precio fijo para tiendas, turismo y equipos de atención.",
        "areas_kicker": "Cuatro áreas",
        "areas_h2": "Cuatro problemas de los agentes, <span class=\"mark\">resueltos</span>",
        "areas_p": "Cada área agrupa los servicios que resuelven un problema. Empieza por el que más te duele hoy.",
        "catalog_kicker": "Catálogo", "catalog_h2": "[COUNT] servicios, <span class=\"mark\">una sola puerta</span>",
        "catalog_p": "Cada uno es una ruta REST y una herramienta MCP con un esquema JSON estricto. El mismo precio "
                     "y los mismos encabezados de pago por cualquiera de las dos vías.",
        "filter_label": "Filtrar por área", "all": "Todos",
        "use_when": "Úsalo cuando", "returns": "Devuelve", "done_for_you": "Paquete hecho contigo",
        "see_services": "Ver los [COUNT] servicios", "problem": "El problema", "outcome": "Resultado",
        "free": "Gratis", "or_credits": "o [N] créditos", "or_credit": "o 1 crédito",
        "custom_h": "¿Tu agente necesita algo que no encuentra?",
        "custom_p": "Creamos servicios por uso sobre la misma puerta. Cuéntanos qué necesita tu agente.",
        "custom_cta": "Hablar con DM Global",
        "why_kicker": "Por qué una sola puerta",
        "why_h2": "Un endpoint en lugar de <span class=\"mark\">diez cuentas</span>",
        "why_p": "Un agente no debería necesitar a una persona para registrarse, recargar saldo y cambiar claves en "
                 "cada fuente de datos.",
        "usual_label": "Lo de siempre",
        "usual_items": _items("Una cuenta y una clave por proveedor.", "Abonos mensuales que pagas aunque no los "
                              "uses.", "Cada proveedor cobra a su manera.", "Los errores cuestan lo mismo que las "
                              "respuestas."),
        "ours_label": "Con DM Agentic Hub",
        "ours_items": _items("Un endpoint MCP con [COUNT] herramientas.", "Pago por llamada en USDC, o con "
                             "créditos que no vencen.", "Sin cuenta: el 402 le dice a tu agente cómo pagar.",
                             "Solo se cobra el 200. Los errores son gratis."),
        "biz_kicker": "Para negocios", "biz_h2": "Servicios <span class=\"mark\">hechos contigo</span>",
        "biz_p": "Paquetes de precio fijo, en español, inglés y portugués. Elige el objetivo y después el paquete.",
        "free_kit": "Kit gratis", "from": "Desde",
        "pay_h2": "Dos formas de pagar. <span class=\"mark\">Sin cuentas.</span>",
        "pay_p": "Si llamas a una ruta paga sin credenciales recibes un <code>402 Payment Required</code> con todo "
                 "lo necesario para pagar.",
        "x402_h": "x402 en USDC", "x402_badge": "Para agentes",
        "x402_1": "Llama a la ruta. El <code>402</code> trae el precio y las opciones de pago en formato x402 v2.",
        "x402_2": "Firma el pago en USDC por Base o Solana. Lo hace cualquier cliente x402, sin comisión de red para ti.",
        "x402_3": "Repite la llamada con <code>PAYMENT-SIGNATURE</code>. El pago se liquida solo si la respuesta "
                  "es un 200.",
        "cred_h": "Créditos prepagos", "cred_badge": "Para equipos",
        "cred_1": "Compra un paquete de [PACK] créditos con tarjeta. Polar se encarga del cobro y los impuestos.",
        "cred_2": "Polar te da una clave de licencia con la compra. Está en tu recibo y en tu portal de cliente de "
                  "Polar.",
        "cred_3": "Envía esa clave como <code>X-API-Key</code>. Tus [PACK] créditos se activan en la primera llamada "
                  "y solo se descuentan con un 200.",
        "term_label": "Ejemplo de respuesta 402", "term_1": "1. Llamar sin pagar",
        "term_2": "2. Pagar 0.10 USDC y repetir la llamada con el comprobante",
        "rule": "Un 404, 422 o 503 nunca se cobra. El comprobante o los créditos quedan sin usar.",
        "pricing_h2": "Pagas por respuestas, <span class=\"mark\">no por usuarios</span>",
        "pricing_p": "Sin abono y sin mínimo. Los créditos no vencen.",
        "pack_kicker": "Paquete de créditos", "credits": "créditos", "yield_label": "Qué cubre el paquete",
        "calls": "llamadas", "one_time": "pago único",
        "ppc_kicker": "Pago por llamada", "ppc_h2": "Desde [MIN_PRICE] USDC por llamada",
        "ppc_p": "Tu agente paga a medida que usa, sin clave y sin recargas. Sobre el protocolo abierto x402.",
        "agents_h2": "Conéctalo a <span class=\"mark\">tu agente</span>",
        "agents_p": "Apunta un cliente MCP al endpoint, o deja que tu agente lea <code>llms.txt</code>.",
        "ep_mcp": "Servidor MCP, Streamable HTTP, protocolo 2025-06-18.",
        "ep_card": "Tarjeta del servidor con herramientas y precios.",
        "ep_llms": "Guía de uso escrita para modelos de lenguaje.", "ep_openapi": "Contrato OpenAPI completo.",
        "ep_tools": "Manifiesto de herramientas con sus esquemas.",
        "footer": "DM Agentic Hub de",
        "buy": "Comprar créditos", "get": "Conseguir créditos",
    },
    "pt": {
        "title": "DM Agentic · Serviços por uso para agentes de IA",
        "description": "Verificações de confiança e pagamentos, auditoria de respostas, catálogos de lojas, dados "
                       "da América Latina e relatórios de qualidade para agentes de IA. Pagamento por uso em USDC "
                       "ou com créditos. Só cobramos quando a resposta é 200.",
        "nav_label": "Seções", "nav_catalog": "Catálogo", "nav_business": "Para empresas",
        "nav_pay": "Como pagar", "nav_pricing": "Preços", "nav_agents": "Para agentes", "lang_label": "Idioma",
        "eyebrow": "Serviços para agentes de IA",
        "h1": "Tudo o que seus agentes precisam para <span class=\"mark\">pagar, vender e se comportar</span>",
        "lead": "[COUNT] serviços em quatro áreas: confiança e pagamentos, qualidade e segurança, comércio e "
                "turismo, e dados da América Latina e da Ásia. Seu agente usa por chamada, via REST ou MCP. Você só "
                "paga quando a resposta é um 200.",
        "cta_catalog": "Ver o catálogo",
        "fine": "Sem cadastro · Servidor MCP incluído · [COUNT] serviços no ar",
        "path1_t": "Estou construindo um agente",
        "path1_p": "Use qualquer serviço por chamada, com USDC ou créditos. Sem conta.",
        "path2_t": "Tenho uma empresa",
        "path2_p": "Montamos com você: pacotes de preço fixo para lojas, turismo e equipes de atendimento.",
        "areas_kicker": "Quatro áreas",
        "areas_h2": "Quatro problemas dos agentes, <span class=\"mark\">resolvidos</span>",
        "areas_p": "Cada área reúne os serviços que resolvem um problema. Comece pelo que mais dói hoje.",
        "catalog_kicker": "Catálogo", "catalog_h2": "[COUNT] serviços, <span class=\"mark\">uma só porta</span>",
        "catalog_p": "Cada um é uma rota REST e uma ferramenta MCP com um esquema JSON estrito. Mesmo preço e "
                     "mesmos cabeçalhos de pagamento pelos dois caminhos.",
        "filter_label": "Filtrar por área", "all": "Todos",
        "use_when": "Use quando", "returns": "Retorna", "done_for_you": "Pacote feito com você",
        "see_services": "Ver os [COUNT] serviços", "problem": "O problema", "outcome": "Resultado",
        "free": "Grátis", "or_credits": "ou [N] créditos", "or_credit": "ou 1 crédito",
        "custom_h": "Seu agente precisa de algo que não encontra?",
        "custom_p": "Criamos serviços por uso na mesma porta. Conte o que seu agente precisa.",
        "custom_cta": "Falar com a DM Global",
        "why_kicker": "Por que uma só porta",
        "why_h2": "Um endpoint em vez de <span class=\"mark\">dez contas</span>",
        "why_p": "Um agente não deveria precisar de uma pessoa para se cadastrar, recarregar saldo e trocar chaves "
                 "em cada fonte de dados.",
        "usual_label": "O jeito de sempre",
        "usual_items": _items("Uma conta e uma chave por fornecedor.", "Planos mensais que você paga mesmo sem "
                              "usar.", "Cada fornecedor cobra de um jeito.", "Os erros custam o mesmo que as "
                              "respostas."),
        "ours_label": "Com o DM Agentic Hub",
        "ours_items": _items("Um endpoint MCP com [COUNT] ferramentas.", "Pagamento por chamada em USDC, ou com "
                             "créditos que não vencem.", "Sem conta: o 402 diz ao seu agente como pagar.",
                             "Só cobramos o 200. Os erros são grátis."),
        "biz_kicker": "Para empresas", "biz_h2": "Serviços <span class=\"mark\">feitos com você</span>",
        "biz_p": "Pacotes de preço fixo, em português, espanhol e inglês. Escolha o objetivo e depois o pacote.",
        "free_kit": "Kit grátis", "from": "A partir de",
        "pay_h2": "Duas formas de pagar. <span class=\"mark\">Sem contas.</span>",
        "pay_p": "Se você chamar uma rota paga sem credenciais, recebe um <code>402 Payment Required</code> com "
                 "tudo o que precisa para pagar.",
        "x402_h": "x402 em USDC", "x402_badge": "Para agentes",
        "x402_1": "Chame a rota. O <code>402</code> traz o preço e as opções de pagamento no formato x402 v2.",
        "x402_2": "Assine o pagamento em USDC pela Base ou Solana. Qualquer cliente x402 faz isso, sem taxa de rede para você.",
        "x402_3": "Repita a chamada com <code>PAYMENT-SIGNATURE</code>. O pagamento só é liquidado se a resposta "
                  "for um 200.",
        "cred_h": "Créditos pré-pagos", "cred_badge": "Para equipes",
        "cred_1": "Compre um pacote de [PACK] créditos com cartão. A Polar cuida da cobrança e dos impostos.",
        "cred_2": "A Polar envia uma chave de licença com a compra. Ela está no seu recibo e no seu portal de "
                  "cliente da Polar.",
        "cred_3": "Envie essa chave como <code>X-API-Key</code>. Seus [PACK] créditos ativam na primeira chamada e "
                  "só são descontados com um 200.",
        "term_label": "Exemplo de resposta 402", "term_1": "1. Chamar sem pagar",
        "term_2": "2. Pagar 0.10 USDC e repetir a chamada com o comprovante",
        "rule": "Um 404, 422 ou 503 nunca é cobrado. O comprovante ou os créditos ficam sem uso.",
        "pricing_h2": "Você paga por respostas, <span class=\"mark\">não por usuários</span>",
        "pricing_p": "Sem assinatura e sem mínimo. Os créditos não vencem.",
        "pack_kicker": "Pacote de créditos", "credits": "créditos", "yield_label": "O que o pacote cobre",
        "calls": "chamadas", "one_time": "pagamento único",
        "ppc_kicker": "Pagamento por chamada", "ppc_h2": "A partir de [MIN_PRICE] USDC por chamada",
        "ppc_p": "Seu agente paga conforme usa, sem chave e sem recarga. Sobre o protocolo aberto x402.",
        "agents_h2": "Conecte ao <span class=\"mark\">seu agente</span>",
        "agents_p": "Aponte um cliente MCP para o endpoint, ou deixe seu agente ler o <code>llms.txt</code>.",
        "ep_mcp": "Servidor MCP, Streamable HTTP, protocolo 2025-06-18.",
        "ep_card": "Cartão do servidor com ferramentas e preços.",
        "ep_llms": "Guia de uso escrito para modelos de linguagem.", "ep_openapi": "Contrato OpenAPI completo.",
        "ep_tools": "Manifesto de ferramentas com seus esquemas.",
        "footer": "DM Agentic Hub da",
        "buy": "Comprar créditos", "get": "Obter créditos",
    },
}

# Áreas: (título, problema, resultado) por idioma.
AREA_TEXT: dict[str, dict[str, tuple[str, str, str]]] = {
    "es": {
        "trust": ("Confianza y pagos",
                  "Los agentes ya pagan a otros agentes, tiendas y sitios de viaje. Alguien tiene que decir sí, "
                  "preguntar a una persona o frenar.",
                  "Cada pago revisado contra tus reglas, con un registro que puedes auditar."),
        "quality": ("Calidad y seguridad",
                    "Los agentes inventan datos, filtran datos personales y no entienden lo que pide el cliente.",
                    "Respuestas revisadas contra tus fuentes y un puntaje semanal por agente."),
        "commerce": ("Comercio y turismo",
                     "Los compradores le piden a un agente que busque y compre. La mayoría de las tiendas y "
                     "excursiones no existen para ellos.",
                     "Catálogos, precios y links de compra que los agentes leen, en cuatro idiomas."),
        "latam": ("Datos de LatAm y Asia",
                  "Los agentes que facturan o pagan en Latinoamérica, China o India necesitan reglas y "
                  "cotizaciones locales.",
                  "CUIT, días hábiles y cotización del dólar, cada uno en una llamada."),
    },
    "pt": {
        "trust": ("Confiança e pagamentos",
                  "Os agentes já pagam outros agentes, lojas e sites de viagem. Alguém tem que dizer sim, "
                  "perguntar a uma pessoa ou bloquear.",
                  "Cada pagamento conferido com suas regras, com um registro que você pode auditar."),
        "quality": ("Qualidade e segurança",
                    "Os agentes inventam dados, vazam dados pessoais e não entendem o que o cliente pede.",
                    "Respostas conferidas com suas fontes e uma pontuação semanal por agente."),
        "commerce": ("Comércio e turismo",
                     "Os compradores pedem a um agente que busque e compre. A maioria das lojas e passeios não "
                     "existe para eles.",
                     "Catálogos, preços e links de compra que os agentes leem, em quatro idiomas."),
        "latam": ("Dados da América Latina e Ásia",
                  "Agentes que faturam ou pagam na América Latina, China ou Índia precisam de regras e cotações "
                  "locais.",
                  "CNPJ, dias úteis e cotação do dólar, cada um em uma chamada."),
    },
}

# Servicios: (nombre, descripción, cuándo usarlo, qué devuelve) por idioma.
SERVICE_TEXT: dict[str, dict[str, tuple[str, str, str, tuple[str, ...]]]] = {
    "es": {
        "/v1/pre-trade": ("Escáner de tokens antes de comprar",
                          "Revisa un token de Base o Solana con GoPlus antes de que tu bot lo compre: honeypots, "
                          "permisos de emisión e impuestos. Devuelve SAFE, CAUTION o REJECT.",
                          "Un agente de trading va a comprar un token que nunca vio.",
                          ("SAFE / CAUTION / REJECT", "alertas de riesgo", "impuesto de compra y venta")),
        "/v1/agent-trust": ("Puntaje de confianza de agentes",
                            "Antes de que tu agente le pague a otro, revísalo: identidad ERC-8004, archivo de "
                            "registro, dominio verificado, endpoint activo y opiniones on-chain, en un puntaje de "
                            "0 a 100.",
                            "Tu agente va a contratar o pagarle a un agente que no conoce.",
                            ("puntaje 0-100", "TRUSTED / CAUTION / UNTRUSTED", "controles fallidos")),
        "/v1/kya": ("Conoce a tu agente (KYA)",
                    "Permite, revisa o bloquea a un agente de IA antes de que pague, según su identidad on-chain, su "
                    "puntaje de confianza y tus reglas.",
                    "Un agente de IA quiere comprar en tu tienda o tu API.",
                    ("ALLOW / REVIEW / BLOCK", "motivos", "detalle de confianza")),
        "/v1/spend/check": ("Límites de gasto para agentes",
                            "Antes de que un agente pague: aprueba, pregunta a una persona o bloquea, con el "
                            "acumulado por agente, día, mes y equipo.",
                            "Tus agentes compran publicidad, insumos o servicios con una tarjeta o billetera de la "
                            "empresa.",
                            ("APPROVE / ASK_HUMAN / BLOCK", "gastado en el mes", "mensaje de aprobación")),
        "/v1/travel/booking-guard": ("Control de pago de reservas",
                                     "Antes de que tu agente de viajes pague: aprueba, pregunta a una persona o "
                                     "bloquea, según tus límites, fechas y condiciones de reembolso.",
                                     "Un agente de reservas va a pagar un hotel, un vuelo o una excursión.",
                                     ("APPROVE / ASK_HUMAN / BLOCK", "precio por noche", "id de decisión")),
        "/v1/audit-llm": ("Auditor de respuestas de IA",
                          "Te dice si una respuesta está respaldada por su fuente y no tiene datos personales, "
                          "antes de que la vea tu cliente. Cualquier idioma de entrada, informe en inglés.",
                          "Tu agente responde a clientes con tus documentos y no puede inventar.",
                          ("aprobada sí / no", "fidelidad 0-1", "datos personales")),
        "/v1/quality/report": ("Informe de calidad del agente",
                               "Una semana de conversaciones se convierte en un puntaje, respuestas inventadas, "
                               "preguntas sin respuesta y un informe para WhatsApp.",
                               "Tienes un agente de ventas o atención en WhatsApp y quieres saber si vende bien.",
                               ("puntaje 0-100", "respuestas inventadas", "preguntas sin respuesta",
                                "texto del informe")),
        "/v1/agent-ready": ("Diagnóstico de sitio listo para agentes",
                            "¿Los agentes de IA pueden leer, cotizar y comprar en este sitio? robots.txt, llms.txt, "
                            "precios en schema.org, MCP y una solución para cada falla.",
                            "Quieres que ChatGPT, Claude o Perplexity encuentren y recomienden un sitio.",
                            ("puntaje 0-100", "READY / PARTIAL / NOT_READY", "solución por falla")),
        "/v1/commerce/catalog": ("Catálogo de tienda para agentes",
                                 "Una lista de productos o un CSV se convierte en datos schema.org, llms.txt y un "
                                 "feed JSON donde los agentes buscan y compran.",
                                 "Vendes en Tiendanube, WooCommerce o una planilla y quieres que te encuentren "
                                 "los compradores con IA.",
                                 ("datos schema.org", "llms.txt", "feed JSON", "qué le falta a cada producto")),
        "/v1/commerce/search": ("Buscar en una tienda",
                                "Búsqueda gratis en los catálogos publicados en el Hub: precio, disponibilidad y "
                                "link de compra.",
                                "Un agente de compras busca un producto en una tienda publicada en el Hub.",
                                ("productos", "precio y stock", "link de compra")),
        "/v1/localize": ("Traducción para agentes",
                         "Textos de productos y viajes en inglés, español, portugués o chino, con precios y links "
                         "verificados.",
                         "Tu catálogo tiene que llegar a compradores y agentes de otros idiomas sin romper precios.",
                         ("textos traducidos", "control de integridad", "precios o links cambiados")),
        "/v1/tourism/china-adapt": ("Excursiones listas para China",
                                    "Convierte la descripción de una excursión en un título y una publicación de "
                                    "Xiaohongshu en chino simplificado, con precio sugerido en yuanes.",
                                    "Vendes excursiones y quieres llegar a viajeros chinos.",
                                    ("título en chino", "texto para Xiaohongshu", "precio en yuanes")),
        "/v1/travel-bridge": ("Catálogo de viajes",
                              "Un catálogo de muestra de paquetes de viaje con títulos en mandarín, inglés o "
                              "español y los medios de pago de cada uno.",
                              "Estás probando un agente de viajes y necesitas paquetes para buscar.",
                              ("paquetes", "títulos traducidos", "medios de pago")),
        "/v1/oracle-latam": ("Cotización del dólar en LatAm",
                             "Dólar oficial y cripto de Argentina, Brasil y México, la brecha entre ambos y una "
                             "señal de arbitraje.",
                             "Tu agente cotiza, paga o liquida en pesos o reales.",
                             ("dólar oficial", "dólar cripto", "brecha", "señal de arbitraje")),
        "/v1/latam/tax-id": ("Validación de identificación fiscal",
                             "CUIT/CUIL, CPF, CNPJ, RFC, NIT, USCC de China y GSTIN y PAN de India: formato y dígito "
                             "verificador antes de que tu agente facture o pague.",
                             "Tu agente va a facturarle o pagarle a una empresa de otro país.",
                             ("válido sí / no", "tipo de id", "persona o empresa")),
        "/v1/latam/business-day": ("Días hábiles: LatAm, China, India",
                                   "¿Es día hábil en Argentina, Brasil, México, Colombia, China o India? Feriados "
                                   "nacionales, días laborables de recuperación de China y el próximo día hábil.",
                                   "Tu agente programa un pago, una entrega o un vencimiento.",
                                   ("día hábil sí / no", "nombre del feriado", "próximo día hábil")),
        "/v1/latam/counterparty": ("Control de contraparte",
                                   "Identificación fiscal, día hábil y cotización en una sola llamada, con una "
                                   "huella que puedes guardar como registro.",
                                   "Quieres los tres controles anteriores antes de un pago, en una sola llamada.",
                                   ("OK / INVALID_TAX_ID", "alertas", "cotizaciones", "huella")),
    },
    "pt": {
        "/v1/pre-trade": ("Scanner de tokens antes da compra",
                          "Verifica um token da Base ou Solana com a GoPlus antes que seu bot compre: honeypots, "
                          "permissão de emissão e taxas. Retorna SAFE, CAUTION ou REJECT.",
                          "Um agente de trading vai comprar um token que nunca viu.",
                          ("SAFE / CAUTION / REJECT", "alertas de risco", "taxa de compra e venda")),
        "/v1/agent-trust": ("Pontuação de confiança de agentes",
                            "Antes que seu agente pague outro, verifique: identidade ERC-8004, arquivo de registro, "
                            "domínio verificado, endpoint ativo e avaliações on-chain, numa pontuação de 0 a 100.",
                            "Seu agente vai contratar ou pagar um agente que não conhece.",
                            ("pontuação 0-100", "TRUSTED / CAUTION / UNTRUSTED", "verificações que falharam")),
        "/v1/kya": ("Conheça seu agente (KYA)",
                    "Permite, revisa ou bloqueia um agente de IA antes que ele pague, pela identidade on-chain, "
                    "pontuação de confiança e suas regras.",
                    "Um agente de IA quer comprar na sua loja ou API.",
                    ("ALLOW / REVIEW / BLOCK", "motivos", "detalhes de confiança")),
        "/v1/spend/check": ("Limites de gasto para agentes",
                            "Antes que um agente pague: aprova, pergunta a uma pessoa ou bloqueia, com o acumulado "
                            "por agente, dia, mês e equipe.",
                            "Seus agentes compram anúncios, insumos ou serviços com um cartão ou carteira da "
                            "empresa.",
                            ("APPROVE / ASK_HUMAN / BLOCK", "gasto no mês", "mensagem de aprovação")),
        "/v1/travel/booking-guard": ("Controle de pagamento de reservas",
                                     "Antes que seu agente de viagens pague: aprova, pergunta a uma pessoa ou "
                                     "bloqueia, pelos seus limites, datas e condições de reembolso.",
                                     "Um agente de reservas vai pagar um hotel, voo ou passeio.",
                                     ("APPROVE / ASK_HUMAN / BLOCK", "preço por noite", "id da decisão")),
        "/v1/audit-llm": ("Auditor de respostas de IA",
                          "Diz se uma resposta está apoiada na fonte e sem dados pessoais, antes que o cliente "
                          "veja. Qualquer idioma de entrada, relatório em inglês.",
                          "Seu agente responde clientes com seus documentos e não pode inventar.",
                          ("aprovada sim / não", "fidelidade 0-1", "dados pessoais")),
        "/v1/quality/report": ("Relatório de qualidade do agente",
                               "Uma semana de conversas vira uma pontuação, respostas inventadas, perguntas sem "
                               "resposta e um relatório para o WhatsApp.",
                               "Você tem um agente de vendas ou atendimento no WhatsApp e quer saber se ele vende "
                               "bem.",
                               ("pontuação 0-100", "respostas inventadas", "perguntas sem resposta",
                                "texto do relatório")),
        "/v1/agent-ready": ("Diagnóstico de site pronto para agentes",
                            "Os agentes de IA conseguem ler, cotar e comprar neste site? robots.txt, llms.txt, "
                            "preços em schema.org, MCP e uma correção para cada falha.",
                            "Você quer que o ChatGPT, o Claude ou o Perplexity encontrem e recomendem um site.",
                            ("pontuação 0-100", "READY / PARTIAL / NOT_READY", "correção por falha")),
        "/v1/commerce/catalog": ("Catálogo de loja para agentes",
                                 "Uma lista de produtos ou um CSV vira dados schema.org, llms.txt e um feed JSON "
                                 "onde os agentes buscam e compram.",
                                 "Você vende na Nuvemshop, WooCommerce ou numa planilha e quer ser encontrado por "
                                 "compradores com IA.",
                                 ("dados schema.org", "llms.txt", "feed JSON", "o que falta em cada produto")),
        "/v1/commerce/search": ("Buscar numa loja",
                                "Busca grátis nos catálogos publicados no Hub: preço, disponibilidade e link de "
                                "compra.",
                                "Um agente de compras procura um produto numa loja publicada no Hub.",
                                ("produtos", "preço e estoque", "link de compra")),
        "/v1/localize": ("Tradução para agentes",
                         "Textos de produtos e viagens em inglês, espanhol, português ou chinês, com preços e links "
                         "conferidos.",
                         "Seu catálogo precisa chegar a compradores e agentes de outros idiomas sem quebrar preços.",
                         ("textos traduzidos", "controle de integridade", "preços ou links alterados")),
        "/v1/tourism/china-adapt": ("Passeios prontos para a China",
                                    "Transforma a descrição de um passeio em título e anúncio do Xiaohongshu em "
                                    "chinês simplificado, com preço sugerido em yuans.",
                                    "Você vende passeios e quer alcançar viajantes chineses.",
                                    ("título em chinês", "texto para Xiaohongshu", "preço em yuans")),
        "/v1/travel-bridge": ("Catálogo de viagens",
                              "Um catálogo de exemplo de pacotes de viagem com títulos em mandarim, inglês ou "
                              "espanhol e as formas de pagamento de cada um.",
                              "Você está testando um agente de viagens e precisa de pacotes para buscar.",
                              ("pacotes", "títulos traduzidos", "formas de pagamento")),
        "/v1/oracle-latam": ("Cotação do dólar na América Latina",
                             "Dólar oficial e cripto da Argentina, Brasil e México, a diferença entre eles e um "
                             "sinal de arbitragem.",
                             "Seu agente cota, paga ou liquida em pesos ou reais.",
                             ("dólar oficial", "dólar cripto", "diferença", "sinal de arbitragem")),
        "/v1/latam/tax-id": ("Validação de documento fiscal",
                             "CUIT/CUIL, CPF, CNPJ, RFC, NIT, USCC da China e GSTIN e PAN da Índia: formato e dígito "
                             "verificador antes que seu agente fature ou pague.",
                             "Seu agente vai faturar ou pagar uma empresa de outro país.",
                             ("válido sim / não", "tipo de documento", "pessoa ou empresa")),
        "/v1/latam/business-day": ("Dias úteis: América Latina, China, Índia",
                                   "É dia útil na Argentina, Brasil, México, Colômbia, China ou Índia? Feriados "
                                   "nacionais, dias de trabalho compensados da China e o próximo dia útil.",
                                   "Seu agente agenda um pagamento, uma entrega ou um vencimento.",
                                   ("dia útil sim / não", "nome do feriado", "próximo dia útil")),
        "/v1/latam/counterparty": ("Verificação de contraparte",
                                   "Documento fiscal, dia útil e cotação numa só chamada, com uma assinatura que "
                                   "você pode guardar como registro.",
                                   "Você quer as três verificações acima antes de um pagamento, numa só chamada.",
                                   ("OK / INVALID_TAX_ID", "alertas", "cotações", "assinatura")),
    },
}

# Paquetes para negocios: títulos de objetivo y (nombre, texto) por ruta.
GOAL_TITLES: dict[str, tuple[str, str, str]] = {
    "en": ("Sell to AI agents", "Control what agents pay", "Run your own agents well"),
    "es": ("Vender a agentes de IA", "Controlar lo que pagan los agentes", "Que tus agentes trabajen bien"),
    "pt": ("Vender para agentes de IA", "Controlar o que os agentes pagam", "Seus agentes trabalhando bem"),
}

PACKAGE_TEXT: dict[str, dict[str, tuple[str, str]]] = {
    "es": {
        "/ready": ("Sitios listos para agentes", "Que los agentes de IA encuentren, coticen y reserven tu negocio."),
        "/commerce": ("Tienda vendible por agentes", "Tu tienda, comprable por agentes de IA: catálogo, links de "
                      "compra y cobro."),
        "/localize": ("Traducción", "Tu catálogo en cuatro idiomas, con precios verificados."),
        "/publishers": ("Pago por lectura", "Las personas leen gratis; los agentes de IA pagan por página."),
        "/kya": ("Conoce a tu agente", "Decide qué agentes de IA pueden comprarte."),
        "/spend": ("Límites de gasto", "Tus agentes compran dentro de tus límites, por agente, mes y equipo."),
        "/travel": ("Agentes de viaje", "Agentes de reservas que pagan solo dentro de tus reglas."),
        "/staff": ("Empleados digitales", "Alquila una recepcionista, un vendedor o un gerente de ingresos que "
                   "trabaja 24/7."),
        "/qa": ("QA de agentes", "Pruebas de ataque y un informe antes de que tu agente atienda clientes reales."),
        "/quality": ("Informe de calidad", "Puntaje semanal de tu agente de WhatsApp: ventas, respuestas inventadas "
                     "y preguntas sin respuesta."),
    },
    "pt": {
        "/ready": ("Sites prontos para agentes", "Que os agentes de IA encontrem, cotem e reservem seu negócio."),
        "/commerce": ("Loja comprável por agentes", "Sua loja, comprável por agentes de IA: catálogo, links de "
                      "compra e cobrança."),
        "/localize": ("Tradução", "Seu catálogo em quatro idiomas, com preços conferidos."),
        "/publishers": ("Pagamento por leitura", "Pessoas leem grátis; agentes de IA pagam por página."),
        "/kya": ("Conheça seu agente", "Decida quais agentes de IA podem comprar de você."),
        "/spend": ("Limites de gasto", "Seus agentes compram dentro dos seus limites, por agente, mês e equipe."),
        "/travel": ("Agentes de viagem", "Agentes de reservas que pagam só dentro das suas regras."),
        "/staff": ("Funcionários digitais", "Alugue uma recepcionista, um vendedor ou um gerente de receita que "
                   "trabalha 24/7."),
        "/qa": ("QA de agentes", "Testes de ataque e um relatório antes que seu agente atenda clientes reais."),
        "/quality": ("Relatório de qualidade", "Pontuação semanal do seu agente de WhatsApp: vendas, respostas "
                     "inventadas e perguntas sem resposta."),
    },
}

# El precio de entrada de /qa vive en qa_page.py.
QA_FROM = {"en": ("1,500", "USD"), "es": ("1.500", "USD"), "pt": ("1.500", "USD")}
