# SPEC-03: Oráculo de Datos Económicos y Liquidez P2P LatAm

## 1. Objetivo
Proveer datos normalizados en tiempo real sobre brechas cambiarias, liquidez en stablecoins y tasas implícitas en Argentina, Brasil y México para bots DeFAI asiáticos y fintechs europeas.

## 2. Interfaz HTTP & Monetización Dual
- **Ruta:** `GET /v1/oracle-latam`
- **Precio M2M (x402):** `0.05 USDC` (desde 1.10.0; antes 0.15) (Redes: `base`, `solana`)
- **Costo Créditos API Key:** `1 crédito` (desde 1.10.0; antes 3)
- **Herramienta MCP:** `get_latam_fx_oracle`

## 3. Contrato de Datos (Pydantic v2)
### Query Params:
- `country` (Literal["AR", "BR", "MX"], default="AR")

### Response (200 OK):
- `country` (str)
- `timestamp_utc` (datetime)
- `official_rate_usd` (float)
- `parallel_or_crypto_rate_usd` (float)
- `spread_percentage` (float): Diferencia porcentual calculada `(crypto - official) / official * 100`.
- `arbitrage_signal` (Literal["HIGH_SPREAD", "NEUTRAL", "COMPRESSED"])
- `data_signature_hash` (str): SHA-256 del payload para verificación de integridad M2M.

## 4. Lógica de Negocio
1. Para `country == "AR"`, consultar en paralelo (`asyncio.gather`) `https://dolarapi.com/v1/dolares/oficial` y `https://dolarapi.com/v1/dolares/cripto` con timeout de `3.0s`.
2. Calcular `spread_percentage`. Si `spread_percentage > 15.0`, emitir `"HIGH_SPREAD"`; si `< 3.0`, `"COMPRESSED"`; caso contrario `"NEUTRAL"`.
3. Cachear resultado en memoria/Redis por `60 segundos` para responder en <20ms y proteger las fuentes upstream.

## 5. Criterios de Aceptación
- [ ] Rechazar con `402` sin pago válido.
- [ ] Validar `country="ZZ"` con HTTP `422`.
- [ ] Verificar cálculo exacto de `spread_percentage` y `arbitrage_signal` con datos mockeados.
- [ ] Verificar que dos llamadas seguidas dentro de 60s usen caché sin repetir llamada externa.

## 6. Aclaraciones de implementación (agregadas por el agente, 2026-12-05)

Las secciones 1 a 5 son el texto original. Estas aclaraciones resuelven lo que ese texto no definía; se propusieron al usuario antes de implementar.

### 6.1 Fuentes por país
Todas públicas y sin credenciales, consultadas en paralelo con timeout de 3.0 s y un solo intento.

| País | Tasa oficial | Tasa cripto |
|---|---|---|
| `AR` | `GET {DOLARAPI_BASE_URL}/v1/dolares/oficial`, campo `venta` | `GET {DOLARAPI_BASE_URL}/v1/dolares/cripto`, campo `venta` |
| `BR` | `GET {DOLARAPI_BR_BASE_URL}/v1/cotacoes/usd`, campo `venda` | `GET {BINANCE_SPOT_BASE_URL}/api/v3/ticker/price?symbol=USDTBRL`, campo `price` |
| `MX` | `GET {DOLARAPI_MX_BASE_URL}/v1/cotizaciones/usd`, campo `venta` | `GET {BINANCE_SPOT_BASE_URL}/api/v3/ticker/price?symbol=USDTMXN`, campo `price` |

Valores por defecto: `https://dolarapi.com`, `https://br.dolarapi.com`, `https://mx.dolarapi.com` y `https://data-api.binance.vision`. DolarApi no publica tasa cripto para Brasil ni México; por eso se usa el precio spot de USDT.

- Una tasa es válida si es un número, o un texto numérico, finito, mayor o igual que 10⁻⁹ y menor que 10¹². Un booleano no es válido.
- Si cualquiera de las dos fuentes falla (timeout, error de red, HTTP ≠ 200, cuerpo que no es un objeto JSON, o tasa inválida) la respuesta es `503 upstream_unavailable` sin cobro. Un fallo no se guarda en caché.

### 6.2 Cálculo
- Ambas tasas se expresan en moneda local por dólar.
- `spread_percentage` y `arbitrage_signal` se calculan con aritmética exacta sobre las tasas leídas. La señal compara el valor sin redondear: exactamente 3.0 y exactamente 15.0 dan `NEUTRAL`.
- En la respuesta, las tasas se redondean a 4 decimales y `spread_percentage` a 2, mitad hacia arriba.

### 6.3 Caché
- En memoria del proceso, por país, durante 60 s desde que se obtuvo el dato. No hay Redis en la infraestructura.
- Una respuesta servida desde caché es idéntica a la original, incluidos `timestamp_utc` y `data_signature_hash`, y se cobra igual.
- `timestamp_utc` indica cuándo se obtuvieron los datos, en UTC y truncado al segundo.

### 6.4 `data_signature_hash`
SHA-256 en hexadecimal del JSON canónico de los otros seis campos, codificado en UTF-8: claves en orden alfabético, sin espacios, tasas como texto con 4 decimales, `spread_percentage` como texto con 2 decimales y `timestamp_utc` con formato `AAAA-MM-DDTHH:MM:SSZ`. Ejemplo de texto a hashear:

```
{"arbitrage_signal":"NEUTRAL","country":"AR","official_rate_usd":"1645.0000","parallel_or_crypto_rate_usd":"1744.6900","spread_percentage":"6.06","timestamp_utc":"2026-12-05T05:30:00Z"}
```

Es un hash, no una firma: detecta corrupción en tránsito, pero cualquiera puede recalcularlo, así que no prueba el origen del dato.

### 6.5 Contrato
- `country` distingue mayúsculas de minúsculas. Cualquier otro parámetro de consulta es inválido (`422`).
- La respuesta tiene exactamente los siete campos de la sección 3.

### 6.6 Matriz de errores
| HTTP | `error` | Cuándo | ¿Cobra? |
|---|---|---|---|
| `401` | `invalid_api_key` | `X-API-Key` desconocida. | No |
| `402` | `payment_required` y demás de la spec 00 | Falta el pago, es inválido o no alcanzan los créditos. | No |
| `422` | — | `country` fuera de `AR`, `BR`, `MX`, o parámetro desconocido. | No |
| `429` | `rate_limit_exceeded` | Ver spec 00. | No |
| `503` | `upstream_unavailable` | Una fuente falló, superó el timeout o devolvió una tasa inválida. | No |

### 6.7 Limitaciones conocidas
- Para Brasil y México la tasa cripto es el precio de un exchange, no un promedio P2P.
- La caché no se comparte entre procesos ni sobrevive a un reinicio.
