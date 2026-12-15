# Spec 25 — Avisos de ingresos por Telegram e informe de actividad

| Campo | Valor |
|---|---|
| Alcance | Servicio `notifier/` y contador diario `actividad` en el gateway |
| Estado | Redactada por el agente a pedido del usuario; pendiente de revisión manual |
| Depende de | Specs 00, 08 y 11 |

**Objetivo.** Avisar por Telegram cada ingreso real de los agentes y dar, cada quincena, su estado de actividad.

## Reglas

1. Se vigilan los USDC que llegan a `WALLET_USDC_BASE`, `WALLET_USDC_SOLANA`, `ACP_WALLET_ADDRESS` e `INCOME_EXTRA_WALLETS`, y las ventas pagadas de Polar si hay `POLAR_ACCESS_TOKEN` (permiso `orders:read`).
2. No cuentan: movimientos entre billeteras propias vigiladas de la misma red, transferencias menores a 0,001 USDC, transacciones fallidas ni ingresos anteriores a la puesta en marcha.
3. Cada ingreso se guarda una vez. Si Telegram falla, queda pendiente y se reintenta. Si se cae un nodo, se retoma desde el último bloque revisado; tras una hora de falla se avisa.
4. El bot se vincula con el primer `/start` en chat privado y después ignora a cualquier otra persona. Comandos: `/informe`, `/estado`.
5. Los días 1 y 16 a las 9 (hora argentina) manda el resumen de 15 días. Cada 6 horas escribe el mismo resumen en el registro como `INFORME_JSON`, sin claves ni nombres de clientes.
6. El servicio no recibe claves privadas y lee la base del Hub en modo solo lectura.
7. El gateway suma un contador por día, ruta con precio y resultado (`cobrado`, `acp`, `gratis`, `sin_pago`, `rechazado`, `error`). Una falla del contador no afecta la respuesta ni el cobro.
