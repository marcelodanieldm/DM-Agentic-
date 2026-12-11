# Spec 08 — Créditos con license keys de Polar

## 1. Metadatos y Objetivo

| Campo | Valor |
|---|---|
| Alcance | Core Gateway (`verify_payment_or_credits`) |
| Versión | 1.0.0 |
| Estado | Redactada por el agente a pedido del usuario; pendiente de revisión manual |
| Depende de | Specs 00 (1.5.0), 05 y 07 |
| Archivos | `src/config.py`, `src/gateway.py`, `src/ledger.py`, `src/services/polar_service.py` |
| Pruebas | `tests/test_polar.py` |
| Versión del servicio | `SERVICE_VERSION` = `1.6.0` |

**Problema.** No hay forma de cobrar los créditos con tarjeta:
- Lemon Squeezy no acepta tiendas nuevas desde el 16 de noviembre de 2026 y deja de procesar pagos el 31 de marzo de 2027.
- Crossmint no habilita en producción la venta de NFT a proyectos nuevos.

**Decisión del usuario (2026-12-10).** Cobrar con Polar (polar.sh), que es *merchant of record* y paga a vendedores de Argentina. El producto de Polar entrega como beneficio una **license key**, y esa license key es la API key del comprador.

**Diseño.** Alta perezosa, sin webhook ni secretos. La primera vez que llega una `X-API-Key` desconocida a una ruta paga, el gateway la valida contra la API pública de Polar. Si Polar la confirma para el beneficio configurado, se da de alta con `CREDITS_PER_LICENSE` créditos (1000), una sola vez.

## 2. Configuración

| Variable | Default | Uso |
|---|---|---|
| `POLAR_ORGANIZATION_ID` | `""` | UUID de la organización en Polar. Es un dato público. |
| `POLAR_BENEFIT_ID` | `""` | UUID del beneficio *License Keys* del producto de créditos. Es un dato público. |
| `POLAR_API_BASE_URL` | `https://api.polar.sh` | Para pruebas: `https://sandbox-api.polar.sh`. |

Si falta el ID de la organización o el del beneficio, la integración queda apagada: una clave desconocida responde `401`, como hasta ahora.

## 3. Flujo

Solo aplica a rutas pagas, con `X-API-Key` presente y una clave que no existe en `api_keys`, ni activa ni desactivada.

1. El rate-limit se aplica por IP antes de consultar a Polar.
2. Si la clave no tiene la forma `[A-Za-z0-9_-]{16,128}`, responde `401 invalid_api_key` sin consultar a Polar.
3. `POST {POLAR_API_BASE_URL}/v1/customer-portal/license-keys/validate` con `{"key", "organization_id", "benefit_id"}`. Timeout: `min(external_timeout_seconds, 5.0)`. Este endpoint no requiere autenticación.
4. Respuesta `200` con `status = "granted"`, `benefit_id` y `organization_id` iguales a los configurados → `register_api_key(api_key, client=<customer.email o "Polar_Customer">, credits=1000, provider="polar")` y se sigue con el cobro normal de créditos.
5. `404` (clave inexistente, revocada, deshabilitada o vencida), `422`, o un `200` que no coincide → `401 invalid_api_key`.
6. Error de red, timeout, `5xx` o `429` de Polar → `503 upstream_unavailable`, sin cobro ni alta.

La clave se guarda solo como hash. Ni la clave ni el email del comprador se escriben en los logs.

## 4. Página de venta

El paso 2 de "Prepaid credits" dice: `Polar gives you a license key with your purchase. You can find it in your receipt and in your Polar customer portal.` El botón de compra usa `CREDITS_CHECKOUT_URL` (spec 07), que pasa a ser el link de checkout de Polar.

## 5. Limitaciones conocidas

- Los créditos se otorgan una vez por license key. Un reembolso o una revocación posterior en Polar no los quita.
- Cuántas claves recibe un cliente que compra varias veces depende de la configuración del beneficio en Polar.
- Cualquiera puede hacer que el gateway consulte a Polar con claves inventadas. El rate-limit por IP y el filtro de forma del paso 2 lo acotan.

## 6. Criterios de Aceptación (Checklist QA)

- [ ] **PO-01** Una clave válida y desconocida se valida en Polar, se da de alta con 1000 créditos y la llamada responde `200` cobrando sus créditos.
- [ ] **PO-02** La segunda llamada con la misma clave no vuelve a consultar a Polar ni suma créditos.
- [ ] **PO-03** Polar responde `404` → `401 invalid_api_key`, sin alta.
- [ ] **PO-04** Polar responde con otro `benefit_id` u otro `organization_id`, o con un `status` distinto de `granted` → `401`.
- [ ] **PO-05** Timeout o `500` de Polar → `503 upstream_unavailable`, sin alta ni cobro; un reintento posterior que sí valida da de alta.
- [ ] **PO-06** Sin `POLAR_ORGANIZATION_ID` o sin `POLAR_BENEFIT_ID` → `401` sin consultar a Polar.
- [ ] **PO-07** Una clave con forma inválida → `401` sin consultar a Polar.
- [ ] **PO-08** En una ruta gratuita no se consulta a Polar.
- [ ] **PO-09** Una clave desactivada (`is_active = 0`) no se vuelve a validar ni a dar de alta.
- [ ] **PO-10** La petición a Polar lleva exactamente `key`, `organization_id` y `benefit_id`, y la clave no aparece en los logs.
