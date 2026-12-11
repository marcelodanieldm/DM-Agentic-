# Spec 13 — Verificación de contrapartes en Latinoamérica

## 1. Metadatos y Objetivo

| Campo | Valor |
|---|---|
| Módulo | `latam_verification` |
| Versión | 1.2.0 |
| Estado | Redactada por el agente a pedido del usuario; pendiente de revisión manual |
| Depende de | Specs 00 (1.10.0), 03 y 06 |
| Archivos | `src/schemas/latam_verification.py`, `src/services/tax_id.py`, `src/services/business_days.py`, `src/modules/latam_verification.py` |
| Pruebas | `tests/test_latam_verification.py` |
| Versión del servicio | `SERVICE_VERSION` = `1.10.0` |

**Propósito de negocio.** Los datos sueltos de la región (dólar, feriados) ya son gratuitos. Lo que un agente necesita antes de cobrar, pagar o facturar en Latinoamérica es una respuesta única: si el identificador fiscal de la contraparte es válido, si la fecha es hábil y a qué tipo de cambio opera. Plan «Productos del Hub», puesto 6 del ranking.

**Alcance v1.** Valida formato y dígito verificador; **no** consulta padrones oficiales (ARCA, Receita Federal, SAT, DIAN), así que no dice si el contribuyente existe o está activo. La respuesta lo declara en `scope_note`.

## 2. Interfaz HTTP & Monetización Dual

| Ruta | Precio x402 (USDC) | Créditos | Herramienta MCP |
|---|---|---|---|
| `POST /v1/latam/tax-id` | 0.02 | 1 | `validate_latam_tax_id` |
| `GET /v1/latam/business-day` | 0.01 | 1 | `check_latam_business_day` |
| `POST /v1/latam/counterparty` | 0.08 | 2 | `check_latam_counterparty` |

Además, el oráculo `GET /v1/oracle-latam` baja de 0.15 USDC / 3 créditos a **0.05 USDC / 1 crédito** (spec 03), porque hay fuentes gratuitas equivalentes.

Las tres rutas cobran solo con respuesta 200. Un identificador inválido es una respuesta 200 válida (`valid: false`) y se cobra; un cuerpo mal formado es 422 y no se cobra.

## 3. Contrato de Datos (Pydantic v2, `extra="forbid"`)

### 3.1 Identificador fiscal — `TaxIdRequest`

| Campo | Tipo | Regla |
|---|---|---|
| `country` | `AR` \| `BR` \| `MX` \| `CO` | Obligatorio. |
| `tax_id` | texto, 1 a 32 caracteres | Se normaliza: mayúsculas, sin espacios, puntos, guiones ni barras. |

`TaxIdResult`: `country`, `tax_id` (normalizado), `id_type` (`CUIT_CUIL`, `CPF`, `CNPJ`, `RFC`, `NIT`, o `UNKNOWN`), `entity` (`person`, `company` o `null`), `valid` (bool), `checks` (`format`, `check_digit`: bool), `reason` (código o `null`), `scope_note`.

Reglas por país:

| País | Tipo | Formato | Dígito verificador |
|---|---|---|---|
| AR | CUIT/CUIL | 11 dígitos; prefijo 20, 23, 24 o 27 (persona) o 30, 33 o 34 (empresa) | Pesos 5,4,3,2,7,6,5,4,3,2; resto = 11 − (suma mód 11); 11 → 0; 10 → inválido |
| BR | CPF | 11 dígitos, no todos iguales | Dos dígitos mód 11 (pesos 10…2 y 11…2; resto < 2 → 0) |
| BR | CNPJ | 14 caracteres: 12 alfanuméricos (A-Z, 0-9; CNPJ alfanumérico vigente desde julio de 2026) + 2 dígitos; no todos iguales | Valor de cada carácter = código ASCII − 48; pesos 5,4,3,2,9,8,7,6,5,4,3,2 y 6,5,4,3,2,9,8,7,6,5,4,3,2; resto < 2 → 0, si no 11 − resto |
| MX | RFC | 12 (empresa: 3 letras) o 13 (persona: 4 letras) + fecha AAMMDD válida + 3 de homoclave | Tabla `0123456789ABCDEFGHIJKLMN&OPQRSTUVWXYZ Ñ` (valor = posición); se antepone un espacio a los de 12; suma de valor × (13 − posición) sobre los primeros 12; resto mód 11; 0 → `0`, si no 11 − resto, y 10 → `A`. `XAXX010101000` y `XEXX010101000` (genéricos del SAT) son válidos |
| CO | NIT | 6 a 15 dígitos incluido el verificador final | Pesos 3,7,13,17,19,23,29,37,41,43,47,53,59,67,71 desde la derecha del número base; resto mód 11; 0 o 1 → resto, si no 11 − resto |

Códigos de `reason`: `bad_length`, `bad_characters`, `bad_prefix`, `bad_date`, `repeated_digits`, `check_digit_mismatch`.

### 3.2 Día hábil — `BusinessDayQuery`

`country` (`AR`, `BR`, `MX`, `CO`, default `AR`) y `date` (AAAA-MM-DD, default: hoy en UTC; entre 2000 y 2100).

`BusinessDayResult`: `country`, `date`, `business_day` (bool), `reason` (`weekend`, `holiday` o `null`), `holiday_name` (en inglés, `en_US` de python-holidays, o `null`), `next_business_day`, `source` (`python-holidays <versión>`).

Feriados nacionales de la biblioteca `holidays`. No incluye feriados provinciales, estatales ni municipales, ni días no laborables decretados después de la versión instalada.

### 3.3 Contraparte — `CounterpartyRequest`

`country`, `tax_id` y `date` opcional. `CounterpartyResult`: `country`, `verdict` (`OK` si el identificador es válido; `INVALID_TAX_ID` si no), `flags` (lista: `non_business_day`, `fx_not_covered` para CO, `fx_unavailable` si el oráculo no respondió), `tax_id` (`TaxIdResult`), `business_day` (`BusinessDayResult`), `fx` (la respuesta del oráculo de la spec 03 para AR, BR y MX, o `null`), `data_hash` (SHA-256 del JSON canónico de los campos anteriores, claves ordenadas, sin espacios: suma de control, no firma), `billing`, `request_id`, `checked_at`.

El tipo de cambio sale de la misma caché del oráculo (60 s). Si el oráculo falla, la respuesta sigue siendo 200 con `fx: null` y la marca `fx_unavailable`.

## 4. Criterios de Aceptación (Checklist QA)

- [ ] **AC-01** Identificadores válidos conocidos pasan: CUIT 33-69345023-9, CPF 529.982.247-25, CNPJ 11.222.333/0001-81, CNPJ alfanumérico 12.ABC.345/01DE-35, RFC GODE561231GR8 y XAXX010101000, NIT 890903938-8.
- [ ] **AC-02** Un dígito cambiado da `valid: false` con `check_digit_mismatch`; largo, caracteres, prefijo y fecha incorrectos dan su código.
- [ ] **AC-03** Día hábil: un sábado da `weekend`; el 25 de diciembre da `holiday` con nombre en los cuatro países; `next_business_day` salta fines de semana y feriados.
- [ ] **AC-04** Contraparte: AR trae `fx` de la caché del oráculo; CO trae `fx: null` y `fx_not_covered`; un oráculo caído da `fx_unavailable` y status 200; `data_hash` es reproducible.
- [ ] **AC-05** Precios y créditos de la sección 2 en el 402, en `/mcp/tools` y en `llms.txt`; el oráculo cuesta 0.05 USDC / 1 crédito.
- [ ] **AC-06** Un cuerpo con campos de más o un país no soportado da 422 sin cobro.

## 5. Ampliación 1.1.0 — China e India

- `country` acepta además `CN` e `IN`.
- **CN — `USCC`** (统一社会信用代码, GB 32100-2015): 18 caracteres del alfabeto `0123456789ABCDEFGHJKLMNPQRTUWXY`, posiciones 3 a 8 numéricas, primer carácter de la lista oficial; dígito verificador módulo 31 con pesos 3^i mod 31. `entity` = `company`.
- **IN — `GSTIN`**: 15 caracteres; código de estado 01–38, 97 o 99; PAN embebido válido; dígito verificador base 36 con factores alternados 1 y 2. **`PAN`**: 10 caracteres, solo formato (`checks.check_digit` = `null`). `entity` sale de la cuarta letra del PAN (`P` persona; el resto, `company`).
- Día hábil: feriados de `holidays` (`en_US`). En China, los fines de semana que el calendario oficial declara laborables para compensar un feriado (调休) cuentan como hábiles. En India, feriados del gobierno central.
- Contraparte: CN e IN llevan `fx: null`; desde 1.2.0 traen `fx_reference` (sección 6).

**AC-07** USCC 91350100M000100Y43 y 91110000600037341L, GSTIN 27AAPFU0939F1ZV y 29AAGCB7383J1Z4 y PAN AAPFU0939F son válidos; un carácter cambiado da `check_digit_mismatch`. **AC-08** CN 2026-01-04 (domingo laborable) es hábil; CN 2026-02-16 da `holiday` y próximo hábil 2026-02-24; IN 2026-01-26 da `holiday` (Republic Day).

## 6. Ampliación 1.2.0 — Tipo de cambio de referencia para China e India

`CounterpartyResult` suma `fx_reference` (`ReferenceRate`: `currency` `CNY` o `INR`, `units_per_usd` con 4 decimales, `rate_date`, `source`). Fuente: tasas de referencia del Banco Central Europeo vía Frankfurter (`GET {FRANKFURTER_BASE_URL}/v1/latest?base=USD&symbols=CNY|INR`), timeout 3 s, caché de una hora por país. Si falla, `fx_reference: null`, marca `fx_reference_unavailable` y status 200. Para los otros países `fx_reference` es `null`. `fx_reference` entra en `data_hash`. No hay cotización cripto para CNY ni INR.

**AC-09** CN trae `fx_reference` con `CNY`; una segunda llamada dentro de la hora no vuelve a consultar la fuente; con la fuente caída, 200 con `fx_reference_unavailable`.
