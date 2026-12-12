"""Páginas de venta de servicios humanos en inglés, español y portugués (specs/17-service-pages.spec.md).

- /ready, /ready/es, /ready/pt: negocio listo para agentes de IA (puestos 7 y 9).
- /staff, /staff/es, /staff/pt: empleados digitales de alquiler (puesto 8).
- /kya, /kya/es, /kya/pt: conoce a tu agente (puesto 12).
- /travel, /publishers, /localize (y /es, /pt): reservas que pagan con reglas, pago por lectura y traducción
  para agentes (puestos 13, 14 y 15).
- /spend (y /es, /pt): límites de gasto para agentes que compran (spec 22).
- /commerce (y /es, /pt): tienda vendible por agentes (spec 23).
- /quality (y /es, /pt): tablero de calidad del agente (spec 24).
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

KYA = {
    "en": {
        "title": "Know Your Agent · Decide which AI agents can buy from you",
        "tag": "Know Your Agent",
        "eyebrow": "For online stores, marketplaces, fintechs and travel businesses",
        "h1": "Let the <span class=\"mark\">right</span> AI agents buy from you.",
        "lead": "AI agents are starting to pay and check out on their own. Before you accept one, one call tells you "
                "to allow it, review it or block it, with the reasons, from its on-chain identity, its trust score, "
                "the amount and your own rules.",
        "cta": "Talk to us",
        "fine": "Pay per check from 0.08 USD, or a monthly plan. You set the rules; nothing is sent to the buyer.",
        "what_h": "What it checks",
        "what": [
            ("Identity", "Is the agent registered on the ERC-8004 registry, active, and who owns it?"),
            ("Trust score", "Registration file, domain verification, a live endpoint and payment support, 0 to 100."),
            ("Reputation", "On-chain feedback from other clients; negative feedback blocks."),
            ("Amount", "Above your limit, only highly trusted agents pass without review."),
            ("Your rules", "Minimum score, verified domain, payment wallet: you choose."),
            ("Ongoing watch", "Get a signed alert when an agent you trust loses its score."),
        ],
        "plans": [
            ("Pay per check", "0.08", "USD / check", "No contract.", ["API and MCP tool", "Pay in USDC or with credits",
             "ALLOW, REVIEW or BLOCK with reasons"]),
            ("Merchant plan", "49", "USD / month", "Cancel any time.", ["Up to 1,000 checks a month",
             "Watch up to 10 agents with alerts", "Your rules set up with you", "Monthly report"]),
            ("Integration", "450", "USD", "One time.", ["We connect the check to your checkout or payment flow",
             "Rules and limits for your business", "Test with real agents before going live"]),
        ],
        "how": [
            ("Rules", "We agree on what to allow, review and block, and the amount limits."),
            ("Connect", "One API call at checkout, or the MCP tool if your own agent sells."),
            ("Decide", "Each agent gets ALLOW, REVIEW or BLOCK with the reasons, in under a few seconds."),
            ("Watch", "Agents you trust are re-checked and you get an alert if they change."),
        ],
        "contact_p": "Tell us what you sell and how agents reach you. We reply within one business day.",
    },
    "es": {
        "title": "Conoce a tu agente · Decide qué agentes de IA pueden comprarte",
        "tag": "Conoce a tu agente",
        "eyebrow": "Para tiendas online, marketplaces, fintechs y turismo",
        "h1": "Que te compren los agentes de IA <span class=\"mark\">correctos</span>.",
        "lead": "Los agentes de IA ya empiezan a pagar y comprar solos. Antes de aceptar uno, una consulta te dice si "
                "permitirlo, revisarlo o bloquearlo, con los motivos, a partir de su identidad en la cadena, su "
                "puntaje de confianza, el monto y tus propias reglas.",
        "cta": "Hablemos",
        "fine": "Pago por consulta desde 0,08 USD o un plan mensual. Tú pones las reglas; al comprador no se le envía nada.",
        "what_h": "Qué revisa",
        "what": [
            ("Identidad", "¿El agente está registrado en ERC-8004, está activo y quién es su dueño?"),
            ("Puntaje de confianza", "Archivo de registro, dominio verificado, servicio activo y soporte de pagos, de 0 a 100."),
            ("Reputación", "Opiniones de otros clientes en la cadena; las negativas bloquean."),
            ("Monto", "Por encima de tu límite, solo pasan sin revisión los agentes de mucha confianza."),
            ("Tus reglas", "Puntaje mínimo, dominio verificado, billetera de pago: tú eliges."),
            ("Vigilancia continua", "Recibe un aviso firmado si un agente de confianza baja su puntaje."),
        ],
        "plans": [
            ("Pago por consulta", "0,08", "USD / consulta", "Sin contrato.", ["API y herramienta MCP",
             "Pago en USDC o con créditos", "Permitir, revisar o bloquear con motivos"]),
            ("Plan comercio", "49", "USD / mes", "Cancelas cuando quieras.", ["Hasta 1.000 consultas por mes",
             "Vigilancia de hasta 10 agentes con avisos", "Tus reglas configuradas con nosotros", "Informe mensual"]),
            ("Integración", "450", "USD", "Pago único.", ["Conectamos la consulta a tu checkout o flujo de pago",
             "Reglas y límites para tu negocio", "Pruebas con agentes reales antes de salir"]),
        ],
        "how": [
            ("Reglas", "Acordamos qué permitir, qué revisar y qué bloquear, y los límites de monto."),
            ("Conexión", "Una llamada a la API en el checkout, o la herramienta MCP si vende tu propio agente."),
            ("Decisión", "Cada agente recibe permitir, revisar o bloquear con los motivos, en pocos segundos."),
            ("Vigilancia", "Los agentes de confianza se vuelven a revisar y recibes un aviso si cambian."),
        ],
        "contact_p": "Cuéntanos qué vendes y cómo te llegan los agentes. Te respondemos en un día hábil.",
    },
    "pt": {
        "title": "Conheça seu agente · Decida quais agentes de IA podem comprar de você",
        "tag": "Conheça seu agente",
        "eyebrow": "Para lojas online, marketplaces, fintechs e turismo",
        "h1": "Venda para os agentes de IA <span class=\"mark\">certos</span>.",
        "lead": "Os agentes de IA já começam a pagar e comprar sozinhos. Antes de aceitar um, uma consulta diz se "
                "você deve permitir, revisar ou bloquear, com os motivos, a partir da identidade na blockchain, da "
                "nota de confiança, do valor e das suas próprias regras.",
        "cta": "Vamos conversar",
        "fine": "Pagamento por consulta a partir de 0,08 USD ou plano mensal. Você define as regras; nada é enviado ao comprador.",
        "what_h": "O que verifica",
        "what": [
            ("Identidade", "O agente está registrado no ERC-8004, está ativo e quem é o dono?"),
            ("Nota de confiança", "Arquivo de registro, domínio verificado, serviço ativo e suporte a pagamentos, de 0 a 100."),
            ("Reputação", "Avaliações de outros clientes na blockchain; as negativas bloqueiam."),
            ("Valor", "Acima do seu limite, só passam sem revisão os agentes de alta confiança."),
            ("Suas regras", "Nota mínima, domínio verificado, carteira de pagamento: você escolhe."),
            ("Vigilância contínua", "Receba um alerta assinado se um agente de confiança perder nota."),
        ],
        "plans": [
            ("Pagamento por consulta", "0,08", "USD / consulta", "Sem contrato.", ["API e ferramenta MCP",
             "Pagamento em USDC ou com créditos", "Permitir, revisar ou bloquear com motivos"]),
            ("Plano lojista", "49", "USD / mês", "Cancele quando quiser.", ["Até 1.000 consultas por mês",
             "Vigilância de até 10 agentes com alertas", "Suas regras configuradas com a gente", "Relatório mensal"]),
            ("Integração", "450", "USD", "Pagamento único.", ["Conectamos a consulta ao seu checkout ou fluxo de pagamento",
             "Regras e limites para o seu negócio", "Testes com agentes reais antes de entrar no ar"]),
        ],
        "how": [
            ("Regras", "Combinamos o que permitir, revisar e bloquear, e os limites de valor."),
            ("Conexão", "Uma chamada à API no checkout, ou a ferramenta MCP se o seu próprio agente vende."),
            ("Decisão", "Cada agente recebe permitir, revisar ou bloquear com os motivos, em poucos segundos."),
            ("Vigilância", "Os agentes de confiança são verificados de novo e você recebe um alerta se mudarem."),
        ],
        "contact_p": "Conte o que você vende e como os agentes chegam até você. Respondemos em um dia útil.",
    },
}

TRAVEL = {
    "en": {
        "title": "Booking agents that pay safely · For travel agencies and companies",
        "tag": "Travel agents",
        "eyebrow": "For travel agencies, tour operators and companies that book trips",
        "h1": "Let your AI agent <span class=\"mark\">book and pay</span>, with your rules.",
        "lead": "An agent that books and pays hotels, tours and transfers is only useful if it never pays what it "
                "shouldn't. Every payment goes through your rules first: approve, ask you on WhatsApp, or block.",
        "cta": "Talk to us",
        "fine": "From 0.03 USD per checked payment. DM Global never holds your money: you pay with your own account "
                "or card.",
        "what_h": "What it checks before paying",
        "what": [
            ("Limits", "Up to your limit the agent pays alone; above it, it asks; far above it, it stops."),
            ("Trip budget", "It never spends more than what is left for the trip or the month."),
            ("Dates and nights", "No past dates, no check-out before check-in, no stays longer than allowed."),
            ("Refund terms", "Non-refundable or unclear bookings need a person, unless you allow them."),
            ("Sellers", "Pays only the hotels, airlines and operators on your list; never the ones you block."),
            ("Approval on WhatsApp", "One short message with the reasons. You answer YES and the agent pays."),
        ],
        "plans": [
            ("Pay per check", "0.03", "USD / check", "No contract.", ["API and MCP tool",
             "Approve, ask a person or block, with reasons", "Approval message in English, Spanish or Portuguese"]),
            ("Booking agent", "600", "USD", "One time.", ["Agent connected to your catalog or suppliers",
             "Your limits and sellers", "Approvals by WhatsApp", "Tests with real bookings before going live"]),
            ("Operation", "49", "USD / month", "Cancel any time.", ["Up to 2,000 checks a month",
             "Monthly report of spending and approvals", "Rule changes included"]),
        ],
        "how": [
            ("Rules", "We agree on limits, budget, refund terms and the sellers you trust."),
            ("Connect", "Your agent calls the check before every payment, through the API or MCP."),
            ("Approve", "What needs you arrives on WhatsApp with the reasons. Everything else flows."),
            ("Report", "Each month you see what was paid, approved and blocked."),
        ],
        "contact_p": "Tell us what you book and how many trips a month. We reply within one business day.",
    },
    "es": {
        "title": "Agentes de reservas que pagan seguro · Para agencias de viaje y empresas",
        "tag": "Agentes de viaje",
        "eyebrow": "Para agencias de viaje, operadores de turismo y empresas que reservan viajes",
        "h1": "Que tu agente de IA <span class=\"mark\">reserve y pague</span>, con tus reglas.",
        "lead": "Un agente que reserva y paga hoteles, excursiones y traslados solo sirve si nunca paga lo que no "
                "debe. Cada pago pasa antes por tus reglas: se aprueba, te pregunta por WhatsApp o se frena.",
        "cta": "Hablemos",
        "fine": "Desde 0,03 USD por pago revisado. DM Global nunca toca tu dinero: pagas con tu propia cuenta o "
                "tarjeta.",
        "what_h": "Qué revisa antes de pagar",
        "what": [
            ("Topes", "Hasta tu límite el agente paga solo; por encima, pregunta; muy por encima, se frena."),
            ("Presupuesto del viaje", "Nunca gasta más de lo que queda para el viaje o el mes."),
            ("Fechas y noches", "Nada de fechas pasadas, salidas antes de la entrada ni estadías más largas de lo "
             "permitido."),
            ("Reembolso", "Lo no reembolsable o dudoso necesita a una persona, salvo que lo permitas."),
            ("Proveedores", "Solo paga a los hoteles, aerolíneas y operadores de tu lista; nunca a los que bloqueas."),
            ("Aprobación por WhatsApp", "Un mensaje corto con los motivos. Respondes SÍ y el agente paga."),
        ],
        "plans": [
            ("Pago por revisión", "0,03", "USD / revisión", "Sin contrato.", ["API y herramienta MCP",
             "Aprobar, preguntar o frenar, con motivos", "Mensaje de aprobación en español, inglés o portugués"]),
            ("Agente de reservas", "600", "USD", "Pago único.", ["Agente conectado a tu catálogo o proveedores",
             "Tus topes y proveedores", "Aprobaciones por WhatsApp", "Pruebas con reservas reales antes de salir"]),
            ("Operación", "49", "USD / mes", "Cancelas cuando quieras.", ["Hasta 2.000 revisiones al mes",
             "Informe mensual de gastos y aprobaciones", "Cambios de reglas incluidos"]),
        ],
        "how": [
            ("Reglas", "Acordamos topes, presupuesto, condiciones de reembolso y los proveedores de confianza."),
            ("Conexión", "Tu agente consulta la revisión antes de cada pago, por API o MCP."),
            ("Aprobación", "Lo que te necesita llega por WhatsApp con los motivos. Lo demás sigue solo."),
            ("Informe", "Cada mes ves qué se pagó, qué se aprobó y qué se frenó."),
        ],
        "contact_p": "Cuéntanos qué reservas y cuántos viajes al mes. Te respondemos en un día hábil.",
    },
    "pt": {
        "title": "Agentes de reservas que pagam com segurança · Para agências de viagem e empresas",
        "tag": "Agentes de viagem",
        "eyebrow": "Para agências de viagem, operadoras de turismo e empresas que reservam viagens",
        "h1": "Deixe seu agente de IA <span class=\"mark\">reservar e pagar</span>, com as suas regras.",
        "lead": "Um agente que reserva e paga hotéis, passeios e traslados só serve se nunca pagar o que não deve. "
                "Cada pagamento passa antes pelas suas regras: é aprovado, pergunta a você no WhatsApp ou é barrado.",
        "cta": "Vamos conversar",
        "fine": "A partir de 0,03 USD por pagamento revisado. A DM Global nunca toca no seu dinheiro: você paga com "
                "sua própria conta ou cartão.",
        "what_h": "O que ele confere antes de pagar",
        "what": [
            ("Limites", "Até o seu limite o agente paga sozinho; acima, pergunta; muito acima, para."),
            ("Orçamento da viagem", "Nunca gasta mais do que resta para a viagem ou o mês."),
            ("Datas e noites", "Nada de datas passadas, saída antes da entrada ou estadias maiores que o permitido."),
            ("Reembolso", "O que não é reembolsável ou não está claro precisa de uma pessoa, a menos que você permita."),
            ("Fornecedores", "Só paga os hotéis, companhias aéreas e operadoras da sua lista; nunca os bloqueados."),
            ("Aprovação no WhatsApp", "Uma mensagem curta com os motivos. Você responde SIM e o agente paga."),
        ],
        "plans": [
            ("Pagamento por revisão", "0,03", "USD / revisão", "Sem contrato.", ["API e ferramenta MCP",
             "Aprovar, perguntar ou barrar, com motivos", "Mensagem de aprovação em português, espanhol ou inglês"]),
            ("Agente de reservas", "600", "USD", "Pagamento único.", ["Agente conectado ao seu catálogo ou "
             "fornecedores", "Seus limites e fornecedores", "Aprovações pelo WhatsApp",
             "Testes com reservas reais antes de entrar no ar"]),
            ("Operação", "49", "USD / mês", "Cancele quando quiser.", ["Até 2.000 revisões por mês",
             "Relatório mensal de gastos e aprovações", "Mudanças de regras incluídas"]),
        ],
        "how": [
            ("Regras", "Combinamos limites, orçamento, condições de reembolso e os fornecedores de confiança."),
            ("Conexão", "Seu agente consulta a revisão antes de cada pagamento, por API ou MCP."),
            ("Aprovação", "O que precisa de você chega no WhatsApp com os motivos. O resto segue sozinho."),
            ("Relatório", "Todo mês você vê o que foi pago, aprovado e barrado."),
        ],
        "contact_p": "Conte o que você reserva e quantas viagens por mês. Respondemos em um dia útil.",
    },
}

PUBLISHERS = {
    "en": {
        "title": "Pay per read · Get paid when AI agents read your content",
        "tag": "Pay per read",
        "eyebrow": "For news sites, blogs, newsletters and paid reports",
        "h1": "AI agents read your work. <span class=\"mark\">Now they pay</span> for it.",
        "lead": "ChatGPT, Claude and Perplexity read your articles to answer their users. With pay per read, people "
                "keep reading for free and AI agents pay a few cents per page, in USDC or with prepaid credits.",
        "cta": "Talk to us",
        "fine": "The kit is open source (MIT) and free. We only charge for setting it up.",
        "what_h": "How it works on your site",
        "what": [
            ("People read free", "Readers and search engines like Google see your site as always."),
            ("Agents pay per page", "Known AI agents get a price and how to pay before they read."),
            ("Your prices", "One price for the site and another for premium sections or reports."),
            ("Charged only on success", "If the page fails, nothing is charged."),
            ("Terms agents find", "robots.txt and llms.txt stay free and explain your terms."),
            ("Two ways to pay", "USDC on Base or Solana, or credits bought by card."),
        ],
        "plans": [
            ("Open-source kit", "0", "USD", "Free forever.", ["dm-paywall on GitHub",
             "For Python sites (FastAPI, Django, Starlette)", "Guide in English and Spanish"]),
            ("Setup", "350", "USD", "One time.", ["Installed on your site, or in front of it as a proxy",
             "Your wallet and card credits", "Prices by section", "robots.txt and llms.txt with your terms"]),
            ("Report", "19", "USD / month", "Cancel any time.", ["Reads and revenue by agent and page",
             "Monthly price review"]),
        ],
        "how": [
            ("Free check", "We look at which AI agents already read your site and how often."),
            ("Prices", "We set the price per page and per section with you."),
            ("Setup", "We install the kit and test it with real agents."),
            ("Report", "Each month you see which agents read and paid."),
        ],
        "contact_p": "Tell us your site and how you publish. We reply within one business day.",
    },
    "es": {
        "title": "Pago por lectura · Cobra cuando los agentes de IA leen tu contenido",
        "tag": "Pago por lectura",
        "eyebrow": "Para medios, blogs, newsletters e informes pagos",
        "h1": "Los agentes de IA leen tu trabajo. <span class=\"mark\">Ahora lo pagan</span>.",
        "lead": "ChatGPT, Claude y Perplexity leen tus artículos para responder a sus usuarios. Con el pago por "
                "lectura, las personas siguen leyendo gratis y los agentes de IA pagan unos centavos por página, en "
                "USDC o con créditos prepagos.",
        "cta": "Hablemos",
        "fine": "El kit es de código abierto (MIT) y gratis. Solo cobramos la puesta en marcha.",
        "what_h": "Cómo funciona en tu sitio",
        "what": [
            ("Las personas leen gratis", "Los lectores y buscadores como Google ven tu sitio como siempre."),
            ("Los agentes pagan por página", "Los agentes de IA conocidos reciben el precio y cómo pagar antes de "
             "leer."),
            ("Tus precios", "Un precio para el sitio y otro para secciones o informes premium."),
            ("Se cobra solo si funciona", "Si la página falla, no se cobra nada."),
            ("Condiciones a la vista", "robots.txt y llms.txt siguen gratis y explican tus condiciones."),
            ("Dos formas de pago", "USDC en Base o Solana, o créditos comprados con tarjeta."),
        ],
        "plans": [
            ("Kit abierto", "0", "USD", "Gratis para siempre.", ["dm-paywall en GitHub",
             "Para sitios en Python (FastAPI, Django, Starlette)", "Guía en español e inglés"]),
            ("Puesta en marcha", "350", "USD", "Pago único.", ["Instalado en tu sitio o delante, como proxy",
             "Tu billetera y créditos con tarjeta", "Precios por sección", "robots.txt y llms.txt con tus condiciones"]),
            ("Informe", "19", "USD / mes", "Cancelas cuando quieras.", ["Lecturas e ingresos por agente y página",
             "Revisión mensual de precios"]),
        ],
        "how": [
            ("Diagnóstico gratis", "Vemos qué agentes de IA ya leen tu sitio y con qué frecuencia."),
            ("Precios", "Definimos contigo el precio por página y por sección."),
            ("Instalación", "Instalamos el kit y lo probamos con agentes reales."),
            ("Informe", "Cada mes ves qué agentes leyeron y pagaron."),
        ],
        "contact_p": "Cuéntanos cuál es tu sitio y cómo publicas. Te respondemos en un día hábil.",
    },
    "pt": {
        "title": "Pagamento por leitura · Receba quando agentes de IA leem seu conteúdo",
        "tag": "Pagamento por leitura",
        "eyebrow": "Para sites de notícias, blogs, newsletters e relatórios pagos",
        "h1": "Agentes de IA leem o seu trabalho. <span class=\"mark\">Agora eles pagam</span>.",
        "lead": "ChatGPT, Claude e Perplexity leem seus artigos para responder aos usuários deles. Com o pagamento por "
                "leitura, as pessoas continuam lendo de graça e os agentes de IA pagam alguns centavos por página, em "
                "USDC ou com créditos pré-pagos.",
        "cta": "Vamos conversar",
        "fine": "O kit é de código aberto (MIT) e grátis. Só cobramos a implantação.",
        "what_h": "Como funciona no seu site",
        "what": [
            ("Pessoas leem grátis", "Leitores e buscadores como o Google veem o seu site como sempre."),
            ("Agentes pagam por página", "Agentes de IA conhecidos recebem o preço e como pagar antes de ler."),
            ("Seus preços", "Um preço para o site e outro para seções ou relatórios premium."),
            ("Só cobra se funcionar", "Se a página falhar, nada é cobrado."),
            ("Condições à vista", "robots.txt e llms.txt continuam grátis e explicam suas condições."),
            ("Duas formas de pagamento", "USDC na Base ou Solana, ou créditos comprados com cartão."),
        ],
        "plans": [
            ("Kit aberto", "0", "USD", "Grátis para sempre.", ["dm-paywall no GitHub",
             "Para sites em Python (FastAPI, Django, Starlette)", "Guia em inglês e espanhol"]),
            ("Implantação", "350", "USD", "Pagamento único.", ["Instalado no seu site ou na frente dele, como proxy",
             "Sua carteira e créditos com cartão", "Preços por seção", "robots.txt e llms.txt com suas condições"]),
            ("Relatório", "19", "USD / mês", "Cancele quando quiser.", ["Leituras e receita por agente e página",
             "Revisão mensal de preços"]),
        ],
        "how": [
            ("Diagnóstico grátis", "Vemos quais agentes de IA já leem o seu site e com que frequência."),
            ("Preços", "Definimos com você o preço por página e por seção."),
            ("Implantação", "Instalamos o kit e testamos com agentes reais."),
            ("Relatório", "Todo mês você vê quais agentes leram e pagaram."),
        ],
        "contact_p": "Conte qual é o seu site e como você publica. Respondemos em um dia útil.",
    },
}

LOCALIZE = {
    "en": {
        "title": "Translation for AI agents · Sell in English, Spanish, Portuguese and Chinese",
        "tag": "Localize",
        "eyebrow": "For stores, marketplaces, travel businesses and the agents that sell for them",
        "h1": "Your catalog in <span class=\"mark\">four languages</span>, with prices that never change.",
        "lead": "Agents sell to buyers in many countries. We translate product, travel and support texts into "
                "English, Spanish, Portuguese and Chinese, and check every translation: prices, numbers, currencies, "
                "links and brand names stay exactly as in the original.",
        "cta": "Talk to us",
        "fine": "Pay per call from 0.03 USD for up to 20 texts, or ask us to translate your whole catalog.",
        "what_h": "What you get",
        "what": [
            ("Four languages", "English, Spanish, Portuguese and Chinese, in one call."),
            ("Regional variants", "Spanish for Mexico, Argentina, Colombia or Spain; Brazilian Portuguese; "
             "simplified or traditional Chinese."),
            ("Prices untouched", "Every number and currency code is checked against the original."),
            ("Links and emails", "URLs and addresses come back exactly as they were."),
            ("Your brand words", "A glossary of names that are never translated."),
            ("Clear flags", "Each text says whether it passed the check and what changed."),
        ],
        "plans": [
            ("Pay per call", "0.03", "USD / call", "Up to 20 texts per call.", ["API and MCP tool",
             "Integrity check on every text", "Pay in USDC or with credits"]),
            ("Catalog", "150", "USD", "One time.", ["Up to 500 products or tours in 3 languages",
             "A person reviews every flagged text", "Delivered as CSV or JSON, or in your store"]),
            ("Updates", "29", "USD / month", "Cancel any time.", ["New and changed products every month",
             "Up to 200 texts a month"]),
        ],
        "how": [
            ("Free sample", "We translate 10 of your products so you can judge the quality."),
            ("Glossary", "We list the brand and product names that stay as they are."),
            ("Translate", "Your whole catalog, in the languages you sell in."),
            ("Review", "Anything flagged is fixed by a person before delivery."),
        ],
        "contact_p": "Tell us what you sell and in which countries. We reply within one business day.",
    },
    "es": {
        "title": "Traducción para agentes de IA · Vende en español, inglés, portugués y chino",
        "tag": "Traducción",
        "eyebrow": "Para tiendas, marketplaces, turismo y los agentes que venden por ellos",
        "h1": "Tu catálogo en <span class=\"mark\">cuatro idiomas</span>, con precios que nunca cambian.",
        "lead": "Los agentes venden a compradores de muchos países. Traducimos textos de productos, viajes y atención "
                "al español, inglés, portugués y chino, y revisamos cada traducción: precios, números, monedas, "
                "enlaces y marcas quedan exactamente como en el original.",
        "cta": "Hablemos",
        "fine": "Pago por consulta desde 0,03 USD por hasta 20 textos, o te traducimos el catálogo completo.",
        "what_h": "Qué recibes",
        "what": [
            ("Cuatro idiomas", "Español, inglés, portugués y chino, en una sola consulta."),
            ("Variantes regionales", "Español de México, Argentina, Colombia o España; portugués de Brasil; chino "
             "simplificado o tradicional."),
            ("Precios intactos", "Cada número y código de moneda se compara con el original."),
            ("Enlaces y correos", "Las URL y direcciones vuelven tal cual estaban."),
            ("Tus marcas", "Un glosario de nombres que nunca se traducen."),
            ("Avisos claros", "Cada texto dice si pasó la revisión y qué cambió."),
        ],
        "plans": [
            ("Pago por consulta", "0,03", "USD / consulta", "Hasta 20 textos por consulta.", ["API y herramienta MCP",
             "Revisión de integridad en cada texto", "Pago en USDC o con créditos"]),
            ("Catálogo", "150", "USD", "Pago único.", ["Hasta 500 productos o excursiones en 3 idiomas",
             "Una persona revisa cada texto marcado", "Entrega en CSV o JSON, o en tu tienda"]),
            ("Actualizaciones", "29", "USD / mes", "Cancelas cuando quieras.", ["Productos nuevos y cambios cada mes",
             "Hasta 200 textos al mes"]),
        ],
        "how": [
            ("Muestra gratis", "Traducimos 10 de tus productos para que juzgues la calidad."),
            ("Glosario", "Listamos los nombres de marca y producto que no se tocan."),
            ("Traducción", "Todo tu catálogo, en los idiomas en los que vendes."),
            ("Revisión", "Lo que salga marcado lo corrige una persona antes de entregarlo."),
        ],
        "contact_p": "Cuéntanos qué vendes y en qué países. Te respondemos en un día hábil.",
    },
    "pt": {
        "title": "Tradução para agentes de IA · Venda em português, inglês, espanhol e chinês",
        "tag": "Tradução",
        "eyebrow": "Para lojas, marketplaces, turismo e os agentes que vendem por eles",
        "h1": "Seu catálogo em <span class=\"mark\">quatro idiomas</span>, com preços que nunca mudam.",
        "lead": "Agentes vendem para compradores de muitos países. Traduzimos textos de produtos, viagens e "
                "atendimento para português, inglês, espanhol e chinês, e conferimos cada tradução: preços, números, "
                "moedas, links e marcas ficam exatamente como no original.",
        "cta": "Vamos conversar",
        "fine": "Pagamento por consulta a partir de 0,03 USD para até 20 textos, ou traduzimos o catálogo inteiro.",
        "what_h": "O que você recebe",
        "what": [
            ("Quatro idiomas", "Português, inglês, espanhol e chinês, em uma só consulta."),
            ("Variantes regionais", "Português do Brasil ou de Portugal; espanhol do México, da Argentina, da "
             "Colômbia ou da Espanha; chinês simplificado ou tradicional."),
            ("Preços intactos", "Cada número e código de moeda é comparado com o original."),
            ("Links e e-mails", "URLs e endereços voltam exatamente como estavam."),
            ("Suas marcas", "Um glossário de nomes que nunca são traduzidos."),
            ("Avisos claros", "Cada texto diz se passou na conferência e o que mudou."),
        ],
        "plans": [
            ("Pagamento por consulta", "0,03", "USD / consulta", "Até 20 textos por consulta.",
             ["API e ferramenta MCP", "Conferência de integridade em cada texto", "Pagamento em USDC ou com créditos"]),
            ("Catálogo", "150", "USD", "Pagamento único.", ["Até 500 produtos ou passeios em 3 idiomas",
             "Uma pessoa revisa cada texto marcado", "Entrega em CSV ou JSON, ou na sua loja"]),
            ("Atualizações", "29", "USD / mês", "Cancele quando quiser.", ["Produtos novos e alterados todo mês",
             "Até 200 textos por mês"]),
        ],
        "how": [
            ("Amostra grátis", "Traduzimos 10 dos seus produtos para você avaliar a qualidade."),
            ("Glossário", "Listamos os nomes de marca e produto que não mudam."),
            ("Tradução", "Todo o seu catálogo, nos idiomas em que você vende."),
            ("Revisão", "O que sair marcado é corrigido por uma pessoa antes da entrega."),
        ],
        "contact_p": "Conte o que você vende e em quais países. Respondemos em um dia útil.",
    },
}

SPEND = {
    "en": {
        "title": "Spending limits for AI agents · Approve, ask or block every payment",
        "tag": "Spending limits",
        "eyebrow": "For wallets, fintechs and companies whose agents buy",
        "h1": "Let your agents buy, <span class=\"mark\">within your limits</span>.",
        "lead": "Agents now pay for ads, software, supplies and travel. Before every payment, one call checks your "
                "limits per agent, day, month, category and team, and answers approve, ask a person or block, with "
                "the reasons.",
        "cta": "Talk to us",
        "fine": "From 0.01 USD per checked payment. DM Global never holds your money: we only say yes, ask or no.",
        "what_h": "What it checks before every payment",
        "what": [
            ("Per payment", "Small payments go through; larger ones ask a person; very large ones stop."),
            ("Per day and month", "Running totals for each agent, so no agent overspends its budget."),
            ("Per category", "Separate limits for ads, travel, software or whatever you buy."),
            ("Per team", "One monthly ceiling for all your agents together."),
            ("Sellers", "Pay only the sellers on your list, never the ones you block, and ask on the first payment."),
            ("Approval on WhatsApp", "One short message with the reasons. A person answers YES and the agent pays."),
        ],
        "plans": [
            ("Pay per check", "0.01", "USD / check", "No contract.", ["API and MCP tool",
             "Approve, ask a person or block, with reasons", "Free spending summary per agent"]),
            ("Team", "49", "USD / month", "Cancel any time.", ["Up to 20 agents and 10,000 checks a month",
             "Monthly spending report", "Your rules set up with you"]),
            ("Integration", "600", "USD", "One time.", ["Connected to your wallet, app or purchase flow",
             "Approvals by WhatsApp", "Tests with real payments before going live"]),
        ],
        "how": [
            ("Rules", "We agree on limits per payment, agent, category and team, and the sellers you trust."),
            ("Connect", "Your agent calls the check before each payment, through the API or MCP."),
            ("Approve", "What needs a person arrives on WhatsApp with the reasons. Everything else flows."),
            ("Report", "Each month you see what each agent spent, where, and what was stopped."),
        ],
        "contact_p": "Tell us what your agents buy and how many you run. We reply within one business day.",
    },
    "es": {
        "title": "Límites de gasto para agentes de IA · Aprobar, preguntar o frenar cada pago",
        "tag": "Límites de gasto",
        "eyebrow": "Para billeteras, fintechs y empresas cuyos agentes compran",
        "h1": "Que tus agentes compren, <span class=\"mark\">dentro de tus límites</span>.",
        "lead": "Los agentes ya pagan publicidad, software, insumos y viajes. Antes de cada pago, una consulta revisa "
                "tus límites por agente, día, mes, categoría y equipo, y responde aprobar, preguntar a una persona o "
                "frenar, con los motivos.",
        "cta": "Hablemos",
        "fine": "Desde 0,01 USD por pago revisado. DM Global nunca toca tu dinero: solo dice sí, pregunta o no.",
        "what_h": "Qué revisa antes de cada pago",
        "what": [
            ("Por pago", "Los pagos chicos pasan; los más grandes preguntan a una persona; los muy grandes se frenan."),
            ("Por día y por mes", "Lleva la cuenta de cada agente para que ninguno se pase de su presupuesto."),
            ("Por categoría", "Límites separados para publicidad, viajes, software o lo que compres."),
            ("Por equipo", "Un tope mensual para todos tus agentes juntos."),
            ("Proveedores", "Solo paga a los de tu lista, nunca a los que bloqueas, y pregunta en el primer pago."),
            ("Aprobación por WhatsApp", "Un mensaje corto con los motivos. Una persona responde SÍ y el agente paga."),
        ],
        "plans": [
            ("Pago por revisión", "0,01", "USD / revisión", "Sin contrato.", ["API y herramienta MCP",
             "Aprobar, preguntar o frenar, con motivos", "Resumen de gasto por agente, gratis"]),
            ("Equipo", "49", "USD / mes", "Cancelas cuando quieras.", ["Hasta 20 agentes y 10.000 revisiones al mes",
             "Informe mensual de gastos", "Tus reglas armadas contigo"]),
            ("Integración", "600", "USD", "Pago único.", ["Conectado a tu billetera, app o flujo de compras",
             "Aprobaciones por WhatsApp", "Pruebas con pagos reales antes de salir"]),
        ],
        "how": [
            ("Reglas", "Acordamos límites por pago, agente, categoría y equipo, y los proveedores de confianza."),
            ("Conexión", "Tu agente consulta antes de cada pago, por API o MCP."),
            ("Aprobación", "Lo que necesita a una persona llega por WhatsApp con los motivos. Lo demás sigue solo."),
            ("Informe", "Cada mes ves cuánto gastó cada agente, dónde, y qué se frenó."),
        ],
        "contact_p": "Cuéntanos qué compran tus agentes y cuántos tienes. Te respondemos en un día hábil.",
    },
    "pt": {
        "title": "Limites de gasto para agentes de IA · Aprovar, perguntar ou barrar cada pagamento",
        "tag": "Limites de gasto",
        "eyebrow": "Para carteiras, fintechs e empresas cujos agentes compram",
        "h1": "Deixe seus agentes comprarem, <span class=\"mark\">dentro dos seus limites</span>.",
        "lead": "Os agentes já pagam anúncios, software, insumos e viagens. Antes de cada pagamento, uma consulta "
                "confere seus limites por agente, dia, mês, categoria e equipe, e responde aprovar, perguntar a uma "
                "pessoa ou barrar, com os motivos.",
        "cta": "Vamos conversar",
        "fine": "A partir de 0,01 USD por pagamento revisado. A DM Global nunca toca no seu dinheiro: só diz sim, "
                "pergunta ou não.",
        "what_h": "O que ele confere antes de cada pagamento",
        "what": [
            ("Por pagamento", "Pagamentos pequenos passam; os maiores perguntam a uma pessoa; os muito grandes param."),
            ("Por dia e por mês", "Acompanha o total de cada agente para nenhum passar do orçamento."),
            ("Por categoria", "Limites separados para anúncios, viagens, software ou o que você compra."),
            ("Por equipe", "Um teto mensal para todos os seus agentes juntos."),
            ("Fornecedores", "Só paga os da sua lista, nunca os bloqueados, e pergunta no primeiro pagamento."),
            ("Aprovação no WhatsApp", "Uma mensagem curta com os motivos. Uma pessoa responde SIM e o agente paga."),
        ],
        "plans": [
            ("Pagamento por revisão", "0,01", "USD / revisão", "Sem contrato.", ["API e ferramenta MCP",
             "Aprovar, perguntar ou barrar, com motivos", "Resumo de gasto por agente, grátis"]),
            ("Equipe", "49", "USD / mês", "Cancele quando quiser.", ["Até 20 agentes e 10.000 revisões por mês",
             "Relatório mensal de gastos", "Suas regras montadas com você"]),
            ("Integração", "600", "USD", "Pagamento único.", ["Conectado à sua carteira, app ou fluxo de compras",
             "Aprovações pelo WhatsApp", "Testes com pagamentos reais antes de entrar no ar"]),
        ],
        "how": [
            ("Regras", "Combinamos limites por pagamento, agente, categoria e equipe, e os fornecedores de confiança."),
            ("Conexão", "Seu agente consulta antes de cada pagamento, por API ou MCP."),
            ("Aprovação", "O que precisa de uma pessoa chega no WhatsApp com os motivos. O resto segue sozinho."),
            ("Relatório", "Todo mês você vê quanto cada agente gastou, onde, e o que foi barrado."),
        ],
        "contact_p": "Conte o que seus agentes compram e quantos você tem. Respondemos em um dia útil.",
    },
}

COMMERCE = {
    "en": {
        "title": "Agent-ready store · Sell when shoppers use AI agents",
        "tag": "Agent commerce",
        "eyebrow": "For online stores on Tiendanube, Mercado Pago, WooCommerce or a spreadsheet",
        "h1": "Your store, <span class=\"mark\">buyable by AI agents</span>.",
        "lead": "Shoppers are starting to ask ChatGPT and other agents to find and buy for them. We turn your catalog "
                "into data agents read, with prices, stock and a buy link, host it for them to search, and connect "
                "your checkout.",
        "cta": "Get a free check",
        "fine": "The first check of your store is free. You only pay for the package you choose.",
        "what_h": "What we set up",
        "what": [
            ("Catalog for agents", "Your products with price, currency and stock as schema.org data and llms.txt."),
            ("Hosted for agents", "Your catalog published on the Hub so agents can search it, even before you touch "
             "your site."),
            ("Buy links", "Each product with its page or a direct payment link, for example from Mercado Pago."),
            ("Agent checkout", "Connection with the agent checkout of Mercado Pago or your store platform."),
            ("Know Your Agent", "Rules on which agents can buy and from what amount a person reviews."),
            ("Real test", "A full purchase by an AI agent before going live."),
        ],
        "plans": [
            ("Store", "450", "USD", "One time.", ["Up to 200 products", "Catalog for agents, hosted",
             "Buy links and checkout connection", "Test purchase by an agent"]),
            ("Store + KYA", "650", "USD", "One time.", ["Everything in Store", "Know Your Agent rules at checkout",
             "Limits and review by amount"]),
            ("Travel", "900", "USD", "One time.", ["Tours, rooms or packages", "Availability for agents",
             "Booking guard and approvals"]),
            ("Maintenance", "39", "USD / month", "After any package.", ["Catalog updates every month",
             "Monthly check and alerts"]),
        ],
        "how": [
            ("Free check", "We measure how agents see your store today and send you the gaps."),
            ("Catalog", "You send your product export; we publish the catalog for agents."),
            ("Checkout", "We connect your payment links or the agent checkout of your platform."),
            ("Test", "An AI agent finds a product and buys it, before going live."),
        ],
        "contact_p": "Tell us your store and how many products you sell. We reply within one business day.",
    },
    "es": {
        "title": "Tienda lista para agentes · Vende cuando tus clientes usan agentes de IA",
        "tag": "Comercio con agentes",
        "eyebrow": "Para tiendas online en Tiendanube, Mercado Pago, WooCommerce o una planilla",
        "h1": "Tu tienda, <span class=\"mark\">vendible por agentes de IA</span>.",
        "lead": "Los compradores ya empiezan a pedirle a ChatGPT y otros agentes que busquen y compren por ellos. "
                "Convertimos tu catálogo en datos que los agentes leen, con precio, stock y link de compra, lo "
                "publicamos para que lo encuentren y conectamos tu cobro.",
        "cta": "Pedir el diagnóstico gratis",
        "fine": "El primer diagnóstico de tu tienda es gratis. Solo pagas el paquete que elijas.",
        "what_h": "Qué dejamos armado",
        "what": [
            ("Catálogo para agentes", "Tus productos con precio, moneda y stock en datos schema.org y llms.txt."),
            ("Publicado para agentes", "Tu catálogo en el Hub para que los agentes lo busquen, aunque todavía no "
             "toques tu sitio."),
            ("Links de compra", "Cada producto con su página o un link de pago directo, por ejemplo de Mercado Pago."),
            ("Cobro con agentes", "Conexión con el checkout para agentes de Mercado Pago o de tu plataforma."),
            ("Conoce a tu agente", "Reglas sobre qué agentes pueden comprar y desde qué monto revisa una persona."),
            ("Prueba real", "Una compra completa hecha por un agente de IA antes de salir."),
        ],
        "plans": [
            ("Tienda", "450", "USD", "Pago único.", ["Hasta 200 productos", "Catálogo para agentes, publicado",
             "Links de compra y conexión del cobro", "Compra de prueba con un agente"]),
            ("Tienda + KYA", "650", "USD", "Pago único.", ["Todo lo de Tienda", "Reglas de Conoce a tu agente en el "
             "cobro", "Límites y revisión por monto"]),
            ("Turismo", "900", "USD", "Pago único.", ["Excursiones, habitaciones o paquetes",
             "Disponibilidad para agentes", "Control de pago de reservas y aprobaciones"]),
            ("Mantenimiento", "39", "USD / mes", "Después de cualquier paquete.", ["Actualización del catálogo cada "
             "mes", "Medición mensual y alertas"]),
        ],
        "how": [
            ("Diagnóstico gratis", "Medimos cómo ven hoy tu tienda los agentes y te mandamos lo que falta."),
            ("Catálogo", "Nos mandas la exportación de productos; publicamos el catálogo para agentes."),
            ("Cobro", "Conectamos tus links de pago o el checkout para agentes de tu plataforma."),
            ("Prueba", "Un agente de IA encuentra un producto y lo compra, antes de salir."),
        ],
        "contact_p": "Cuéntanos cuál es tu tienda y cuántos productos vendes. Te respondemos en un día hábil.",
    },
    "pt": {
        "title": "Loja pronta para agentes · Venda quando seus clientes usam agentes de IA",
        "tag": "Comércio com agentes",
        "eyebrow": "Para lojas online na Nuvemshop, Mercado Pago, WooCommerce ou uma planilha",
        "h1": "Sua loja, <span class=\"mark\">comprável por agentes de IA</span>.",
        "lead": "Os compradores já começam a pedir ao ChatGPT e a outros agentes que busquem e comprem por eles. "
                "Transformamos seu catálogo em dados que os agentes leem, com preço, estoque e link de compra, "
                "publicamos para que o encontrem e conectamos sua cobrança.",
        "cta": "Pedir o diagnóstico grátis",
        "fine": "O primeiro diagnóstico da sua loja é grátis. Você só paga o pacote que escolher.",
        "what_h": "O que deixamos pronto",
        "what": [
            ("Catálogo para agentes", "Seus produtos com preço, moeda e estoque em dados schema.org e llms.txt."),
            ("Publicado para agentes", "Seu catálogo no Hub para os agentes buscarem, mesmo antes de mexer no seu "
             "site."),
            ("Links de compra", "Cada produto com sua página ou um link de pagamento direto, por exemplo do Mercado "
             "Pago."),
            ("Cobrança com agentes", "Conexão com o checkout para agentes do Mercado Pago ou da sua plataforma."),
            ("Conheça seu agente", "Regras sobre quais agentes podem comprar e a partir de qual valor uma pessoa "
             "revisa."),
            ("Teste real", "Uma compra completa feita por um agente de IA antes de entrar no ar."),
        ],
        "plans": [
            ("Loja", "450", "USD", "Pagamento único.", ["Até 200 produtos", "Catálogo para agentes, publicado",
             "Links de compra e conexão da cobrança", "Compra de teste com um agente"]),
            ("Loja + KYA", "650", "USD", "Pagamento único.", ["Tudo da Loja", "Regras de Conheça seu agente na "
             "cobrança", "Limites e revisão por valor"]),
            ("Turismo", "900", "USD", "Pagamento único.", ["Passeios, quartos ou pacotes",
             "Disponibilidade para agentes", "Controle de pagamento de reservas e aprovações"]),
            ("Manutenção", "39", "USD / mês", "Depois de qualquer pacote.", ["Atualização do catálogo todo mês",
             "Medição mensal e alertas"]),
        ],
        "how": [
            ("Diagnóstico grátis", "Medimos como os agentes veem sua loja hoje e enviamos o que falta."),
            ("Catálogo", "Você envia a exportação de produtos; publicamos o catálogo para agentes."),
            ("Cobrança", "Conectamos seus links de pagamento ou o checkout para agentes da sua plataforma."),
            ("Teste", "Um agente de IA encontra um produto e compra, antes de entrar no ar."),
        ],
        "contact_p": "Conte qual é a sua loja e quantos produtos você vende. Respondemos em um dia útil.",
    },
}

QUALITY = {
    "en": {
        "title": "Agent quality report · Know if your WhatsApp agent sells well",
        "tag": "Agent quality",
        "eyebrow": "For businesses with a sales or support agent on WhatsApp, Instagram or web chat",
        "h1": "Does your agent sell well, <span class=\"mark\">or does it make things up?</span>",
        "lead": "Every week you get a simple report on your AI agent: how many conversations it handled and closed, "
                "how many it passed to a person, what it sold, which answers had invented data and which questions "
                "it could not answer.",
        "cta": "Ask for a sample report",
        "fine": "Free for 3 months with every WhatsApp agent from DM Global. We read conversations only with your "
                "permission and store nothing.",
        "what_h": "What you see every week",
        "what": [
            ("Handled and closed", "Conversations the agent solved on its own and the ones passed to a person."),
            ("Sales and bookings", "What the agent closed, counted from your Chatwoot labels."),
            ("Invented answers", "Prices, schedules or policies that are not in your knowledge base, with the "
             "exact answer."),
            ("Unanswered questions", "What customers asked and the agent did not know, ready to add to its base."),
            ("Score and alerts", "A score from 0 to 100 and an alert when quality drops from one week to the next."),
            ("Report on WhatsApp", "The summary arrives on WhatsApp and by email, in Spanish, Portuguese or "
             "English."),
        ],
        "plans": [
            ("Basic", "29", "USD / month", "Cancel anytime.", ["One agent", "Up to 2,000 conversations a month",
             "Weekly report on WhatsApp and email", "Quality alerts"]),
            ("Pro", "79", "USD / month", "Cancel anytime.", ["Up to 3 agents", "Everything in Basic",
             "Monthly review with DM Global", "Knowledge base updates"]),
        ],
        "how": [
            ("Connect", "We connect your Chatwoot inbox with your permission."),
            ("Knowledge base", "You give us what is true: prices, schedules, policies."),
            ("Weekly review", "Every Monday we review the week and audit a sample of answers."),
            ("Report", "You get the score, the invented answers and the questions to add."),
        ],
        "contact_p": "Tell us which agent you use and how many conversations it handles. We reply within one "
                     "business day.",
    },
    "es": {
        "title": "Informe de calidad del agente · Sabe si tu agente de WhatsApp vende bien",
        "tag": "Calidad del agente",
        "eyebrow": "Para negocios con un agente de ventas o atención en WhatsApp, Instagram o el chat web",
        "h1": "¿Tu agente vende bien <span class=\"mark\">o inventa?</span>",
        "lead": "Cada semana recibes un informe simple de tu agente de IA: cuántas conversaciones atendió y "
                "resolvió, cuántas pasó a una persona, qué vendió, qué respuestas tenían datos inventados y qué "
                "preguntas no supo responder.",
        "cta": "Pedir un informe de muestra",
        "fine": "Gratis 3 meses con cada agente de WhatsApp de DM Global. Leemos las conversaciones solo con tu "
                "permiso y no guardamos nada.",
        "what_h": "Qué ves cada semana",
        "what": [
            ("Atendidas y resueltas", "Las conversaciones que el agente resolvió solo y las que pasó a una "
             "persona."),
            ("Ventas y reservas", "Lo que cerró el agente, contado con las etiquetas de tu Chatwoot."),
            ("Respuestas inventadas", "Precios, horarios o políticas que no están en tu base, con la respuesta "
             "exacta."),
            ("Preguntas sin respuesta", "Lo que preguntaron los clientes y el agente no supo, listo para sumar a "
             "su base."),
            ("Puntaje y alertas", "Un puntaje de 0 a 100 y una alerta cuando la calidad baja de una semana a otra."),
            ("Informe por WhatsApp", "El resumen llega por WhatsApp y por correo, en español, portugués o inglés."),
        ],
        "plans": [
            ("Básico", "29", "USD / mes", "Cancelas cuando quieras.", ["Un agente", "Hasta 2.000 conversaciones "
             "al mes", "Informe semanal por WhatsApp y correo", "Alertas de calidad"]),
            ("Pro", "79", "USD / mes", "Cancelas cuando quieras.", ["Hasta 3 agentes", "Todo lo del Básico",
             "Revisión mensual con DM Global", "Actualización de la base de conocimiento"]),
        ],
        "how": [
            ("Conexión", "Conectamos tu bandeja de Chatwoot con tu permiso."),
            ("Base de conocimiento", "Nos das lo que es cierto: precios, horarios, políticas."),
            ("Revisión semanal", "Cada lunes revisamos la semana y auditamos una muestra de respuestas."),
            ("Informe", "Recibes el puntaje, las respuestas inventadas y las preguntas para sumar."),
        ],
        "contact_p": "Cuéntanos qué agente usas y cuántas conversaciones atiende. Te respondemos en un día hábil.",
    },
    "pt": {
        "title": "Relatório de qualidade do agente · Saiba se seu agente de WhatsApp vende bem",
        "tag": "Qualidade do agente",
        "eyebrow": "Para negócios com um agente de vendas ou atendimento no WhatsApp, Instagram ou chat do site",
        "h1": "Seu agente vende bem <span class=\"mark\">ou inventa?</span>",
        "lead": "Toda semana você recebe um relatório simples do seu agente de IA: quantas conversas atendeu e "
                "resolveu, quantas passou para uma pessoa, o que vendeu, quais respostas tinham dados inventados e "
                "quais perguntas não soube responder.",
        "cta": "Pedir um relatório de exemplo",
        "fine": "Grátis por 3 meses com cada agente de WhatsApp da DM Global. Lemos as conversas só com sua "
                "permissão e não guardamos nada.",
        "what_h": "O que você vê toda semana",
        "what": [
            ("Atendidas e resolvidas", "As conversas que o agente resolveu sozinho e as que passou para uma "
             "pessoa."),
            ("Vendas e reservas", "O que o agente fechou, contado com as etiquetas do seu Chatwoot."),
            ("Respostas inventadas", "Preços, horários ou políticas que não estão na sua base, com a resposta "
             "exata."),
            ("Perguntas sem resposta", "O que os clientes perguntaram e o agente não soube, pronto para entrar na "
             "base."),
            ("Pontuação e alertas", "Uma pontuação de 0 a 100 e um alerta quando a qualidade cai de uma semana "
             "para outra."),
            ("Relatório no WhatsApp", "O resumo chega no WhatsApp e por e-mail, em português, espanhol ou inglês."),
        ],
        "plans": [
            ("Básico", "29", "USD / mês", "Cancele quando quiser.", ["Um agente", "Até 2.000 conversas por mês",
             "Relatório semanal no WhatsApp e por e-mail", "Alertas de qualidade"]),
            ("Pro", "79", "USD / mês", "Cancele quando quiser.", ["Até 3 agentes", "Tudo do Básico",
             "Revisão mensal com a DM Global", "Atualização da base de conhecimento"]),
        ],
        "how": [
            ("Conexão", "Conectamos sua caixa do Chatwoot com sua permissão."),
            ("Base de conhecimento", "Você nos passa o que é verdade: preços, horários, políticas."),
            ("Revisão semanal", "Toda segunda revisamos a semana e auditamos uma amostra de respostas."),
            ("Relatório", "Você recebe a pontuação, as respostas inventadas e as perguntas para incluir."),
        ],
        "contact_p": "Conte qual agente você usa e quantas conversas ele atende. Respondemos em um dia útil.",
    },
}

PAGES = {"ready": READY, "staff": STAFF, "kya": KYA, "travel": TRAVEL, "publishers": PUBLISHERS,
         "localize": LOCALIZE, "spend": SPEND, "commerce": COMMERCE,
         "quality": QUALITY}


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
    cols = {4: "repeat(4,1fr)", 3: "repeat(3,1fr)"}.get(len(c["plans"]), "repeat(2,1fr)")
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
