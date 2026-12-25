# JobMonitor Multi-Fuente (Python + Telegram + Web UI + Ollama + Docker)

Monitor liviano en Python 3.12+ de **solo lectura pública** que revisa periódicamente múltiples plataformas remotas y freelance, aplica un pipeline de filtros en **3 capas** (determinístico + requisitos/límites remotos + evaluador semántico opcional con Ollama local), envía alertas instantáneas por Telegram e incluye una Web UI con progreso en tiempo real y tracker de postulaciones.

### Fuentes soportadas (100% públicas, sin login)
- **LinkedIn** (`source: linkedin`): endpoint público guest (`seeMoreJobPostings/search`) + consulta del detalle público (`jobPosting/{id}`) solo para ofertas candidatas nuevas que pasan los filtros de la card.
- **Workana** (`source: workana`): parseo determinístico del componente público `<search :results-initials>`.
- **Himalayas** (`source: himalayas`): API JSON pública (`/jobs/api`, `/jobs/api/search`) y RSS (`/jobs/rss`).
- **Remote OK** (`source: remoteok`): API JSON pública (`/api`).
- **We Work Remotely** (`source: weworkremotely`): feeds RSS XML públicos por categoría.
- **Get on Board** (`source: getonboard`): API JSON v0 pública (`/api/v0/search/jobs`, `/api/v0/categories/programming/jobs`). Expande automáticamente `location_tenants`, `location_regions` y `location_cities` para detectar restricciones reales en ofertas `remote_local`.

> **Nota sobre Hiring.cafe:** su endpoint interno `/api/search-jobs` devuelve `401 Unauthorized` sin sesión autenticada y no ofrece RSS/API pública, por lo que queda fuera de este monitor de solo lectura pública.

### Principios de operación
- **Sin login ni automatización de postulaciones.**
- **Sin evasión anti-bot:** ante `403`, `429`, `999`, authwall o challenge/Turnstile registra el evento, envía una única alerta a Telegram (con cooldown por fuente) y aplica backoff exponencial. En el fetch de detalle de LinkedIn incluye circuit breaker por ciclo.
- **Parseo determinístico** con `httpx`, `beautifulsoup4` y `xml.etree.ElementTree`, con **Capa 3 opcional vía Ollama local** (`qwen3.5:4b` en CPU, `think: false`, `format: "json"`, `fail_open: true`).
- **Persistencia SQLite** (`/data/monitor.db`) con deduplicación entre búsquedas, columna `reject_reason` para trazabilidad, overrides de configuración desde la Web UI y *seed* inicial **por fuente** (`seed_on_first_run: true`).

---

## 1. Crear el bot en `@BotFather` y obtener el `chat_id`

1. Abre Telegram y busca `@BotFather`.
2. Envía `/newbot`, elige un nombre y un username terminado en `bot`.
3. Copia el **HTTP API Token** que te entrega `@BotFather` (`123456789:AAH...`).
4. Abre un chat con tu nuevo bot y presiona **Start** (o envíale un mensaje cualquiera como `hola`).
5. Obtén tu `chat_id` consultando `getUpdates` desde tu terminal (reemplaza `<TOKEN>`):
   ```bash
   curl -s "https://api.telegram.org/bot<TOKEN>/getUpdates"
   ```
   Busca el campo `"chat": {"id": 123456789, ...}` y copia ese número.
6. Crea el archivo `.env` a partir de la plantilla:
   ```bash
   cp .env.example .env
   ```
   Completa `TELEGRAM_BOT_TOKEN` y `TELEGRAM_CHAT_ID` (y opcionalmente `IMAP_*` para seguimiento de Gmail y `OLLAMA_*` para Capa 3).

---

## 2. Pipeline de filtros (3 capas) y configuración

Todo se define como base en `config.yaml` y **se puede editar en vivo desde la Web UI** (persistido en SQLite `web_config_override`, sin redeploy ni reinicio).

### Capa 1 — Stack y título (determinística)
- `core_keywords`: keywords principales obligatorias cuando `require_include_match: true` (ej. `c#`, `.net`, `dotnet`, `asp.net`, `playwright`, `scraping`, `esp32`). Si se define, `include_keywords` actúan como secundarias/bonus (suman al destacado, pero no alcanzan solas para dejar pasar ofertas como `"DBA + SQL Server"` o `"Java + Kafka"`).
- `include_keywords`: destaca y etiqueta ofertas con coincidencias fuertes (`🔥 Match fuerte`) usando matching inteligente por límites de palabra.
- `exclude_title_keywords`: descarta por **título** con límites de palabra (ej. `dba`, `database administrator`, `java`, `php`, `ruby`, `rails`, `salesforce`, `sap`, `abap`) sin afectar ofertas `.NET` que solo los mencionen en la descripción.
- `exclude_keywords`: descarta ruido sobre todo el texto (`wordpress`, `shopify`, `1xbet`, `apuestas`, etc.).

### Capa 2 — Remoto, experiencia y condiciones (determinística)
- `require_remote`: si es `true`, descarta ofertas presenciales/híbridas.
- `check_remote_limits`: si es `true` (default), inspecciona el texto completo en ES/EN/PT para detectar límites ocultos en ofertas marcadas como remotas (modalidad híbrida/presencial, residencia/ciudades/países restringidos como `"Candidatos de ... também são considerados"`, autorización laboral como `W2 only` / `US citizen`). En LinkedIn dispara el fetch del detalle público solo para ofertas candidatas nuevas.
- `allowed_locations`: lista blanca de regiones permitidas cuando una oferta declara restricciones geográficas (ej. `worldwide`, `anywhere`, `global`, `latam`, `latin america`, `south america`, `americas`, `argentina`). Incluye normalización de acentos y alias bilingües (ej. `"Sudamérica"` ↔ `"south america"`, `"República Dominicana"` ↔ `"dominican republic"`) e ignora tokens genéricos como `"remote"` para evitar falsos positivos tipo `"Remote - US Only"`.
- `exclude_locations`: lista negra alternativa cuando no se usa `allowed_locations`.
- `max_years_experience`: tope opcional de años mínimos requeridos detectados en ES/EN/PT (ej. `8` descarta `"Más de 10 años de experiencia"` o `"10+ years of experience"`, ignorando antigüedad de la empresa).
- `exclude_on_call`: si es `true`, descarta ofertas que exijan `guardia 24x7`, `on-call`, `plantão` o `sobreaviso` (con guard contra negaciones como `"sin guardias"` / `"no on-call"`).
- Específicos de Workana: `max_bids`, `require_verified_payment`, `min_budget_usd`, `min_client_rating`.

### Capa 3 — Evaluación semántica opcional con Ollama local
- Se configura por env vars (`OLLAMA_ENABLED`, `OLLAMA_URL`, `OLLAMA_MODEL`, `OLLAMA_TIMEOUT_SECONDS`, `OLLAMA_MIN_SCORE`, `OLLAMA_FAIL_OPEN`), en `config.yaml` (`ollama:`) o directamente desde la pestaña **`IA / Ollama`** de la Web UI.
- Solo evalúa ofertas nuevas que ya pasaron Capas 1 y 2.
- Usa `think: false`, `format: "json"` y `num_ctx: 4096` (optimizado para modelos como `qwen3.5:4b` corriendo en CPU).
- Si `decision == "reject"` o `score < min_score`, la guarda como `filtered_out` con `reject_reason = llm_reject:{score}:{motivos}`. Si `fail_open: true` y Ollama no responde, deja pasar la oferta con warning en logs.
- En Telegram agrega `🤖 Fit IA: XX/100 — motivos` para las ofertas aceptadas.

### Otros parámetros clave
- **`searches`**: búsquedas públicas por fuente (`workana`, `linkedin`, `himalayas`, `remoteok`, `weworkremotely`, `getonboard`). También soporta `WORKANA_SEARCH_URLS` (separadas por coma).
- **`monitor`**: `poll_interval_seconds`, `poll_jitter_seconds`, `seed_on_first_run`, `notify_on_startup_seed`, `block_alert_cooldown_seconds`, `backoff_base_seconds`, `backoff_max_seconds`.
- **`email`**: seguimiento opcional de respuestas por Gmail IMAP solo lectura (`IMAP_USER`, `IMAP_PASSWORD`, `EMAIL_NOTIFY_TELEGRAM`).

---

## 3. Web UI (`http://<host>:8080`)

- **Postulaciones:** tracker con estados (`to_apply`, `applied`, `contacted`, `interview`, `offer`, `skipped`, `rejected`), notas y actualización automática vía Gmail IMAP.
- **Actividad:** historial de ofertas vistas con **`reject_reason` visible** debajo de cada `filtered_out` y acciones rápidas de seguimiento.
- **IA / Ollama:** activación de Capa 3, `fail-open`, URL, selector de modelos con botón **Probar** (`POST /api/ollama/models`), `score` mínimo, timeout, opciones avanzadas (`num_ctx`, `max_description_chars`), **perfil editable** con contador de chars/tokens y **probador rápido en vivo** (`POST /api/ollama/test`). Los cambios se aplican en caliente sin reiniciar.
- **Fuentes:** configuración independiente de filtros y URLs por fuente, más constructor de URLs de LinkedIn.
- **Progreso en tiempo real:** barra superior conectada a `GET /api/status` mostrando fase actual (`fetching`, `filtering`, `linkedin_detail`, `llm`, `email`), búsqueda/oferta en curso, contadores y tiempo transcurrido. El botón **Ejecutar** se deshabilita mientras hay una ejecución activa (con bloqueo `409 Conflict` en `POST /api/run-now` y lock interno contra solapamiento).

---

## 4. Validación y despliegue en LXC (Docker / Docker Compose)

Prepara el directorio de persistencia SQLite (el contenedor corre como usuario no-root UID `1000`):

```bash
mkdir -p ./data
chown -R 1000:1000 ./data
```

### Construir la imagen
```bash
docker compose build jobmonitor
```

### Probar Telegram antes de activar el daemon
```bash
docker compose run --rm jobmonitor --test-telegram
```

### Probar un ciclo único (sin enviar alertas) para afinar filtros
```bash
docker compose run --rm jobmonitor --once --dry-run
```

### Probar un ciclo real (indexa proyectos base si es el primer arranque)
```bash
docker compose run --rm jobmonitor --once
```

### Levantar como daemon y revisar logs en vivo
```bash
docker compose up -d --build
docker compose logs -f jobmonitor
```

### Limpiar resultados para reaplicar filtros (sin perder `monitor_state` ni overrides de la Web UI)
```bash
docker compose stop jobmonitor
docker compose run --rm jobmonitor python -c "import sqlite3; c=sqlite3.connect('/data/monitor.db'); c.execute('DELETE FROM jobs'); c.execute('DELETE FROM applications'); c.commit(); c.close(); print('OK')"
docker compose up -d jobmonitor
```

*(Si usas `docker-compose.prod.yml`, agrega `-f docker-compose.prod.yml` a los comandos.)*

### Detener limpiamente (`SIGTERM`)
```bash
docker compose down
```

---

## Desarrollo y tests locales

```bash
python -m venv .venv
# Linux/macOS: source .venv/bin/activate | Windows: .\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
pytest
```
