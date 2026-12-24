# Job Monitor Multi-Fuente (Python + Telegram + Docker)

Monitor liviano en Python 3.12+ de **solo lectura pública** que revisa periódicamente múltiples plataformas remotas y freelance, enviando alertas instantáneas por Telegram cuando aparecen ofertas nuevas que cumplen tus filtros.

### Fuentes soportadas (100% públicas, sin login)
- **Workana** (`source: workana`): parseo determinístico del componente público `<search :results-initials>`.
- **Himalayas** (`source: himalayas`): API JSON pública (`/jobs/api`, `/jobs/api/search`) y RSS (`/jobs/rss`).
- **Remote OK** (`source: remoteok`): API JSON pública (`/api`).
- **We Work Remotely** (`source: weworkremotely`): feeds RSS XML públicos por categoría.
- **Get on Board** (`source: getonboard`): API JSON v0 pública (`/api/v0/search/jobs`, `/api/v0/categories/programming/jobs`).

> **Nota sobre Hiring.cafe:** su endpoint interno `/api/search-jobs` devuelve `401 Unauthorized` sin sesión autenticada y no ofrece RSS/API pública, por lo que queda fuera de este monitor de solo lectura pública.

### Principios de operación
- **Sin login ni automatización de postulaciones.**
- **Sin evasión anti-bot:** ante `403`, `429` o challenge/Turnstile registra el evento, envía una única alerta a Telegram (con cooldown por fuente) y aplica backoff exponencial.
- **Sin LLMs:** parseo 100% determinístico con `httpx`, `beautifulsoup4` y `xml.etree.ElementTree`.
- **Persistencia SQLite** (`/data/monitor.db`) con deduplicación entre búsquedas y *seed* inicial **por fuente** (`seed_on_first_run: true`): al agregar fuentes nuevas a una base ya existente, solo se indexa su línea base sin spamear Telegram.

---

## 1. Crear el bot en `@BotFather` y obtener el `chat_id`

1. Abre Telegram y busca `@BotFather`.
2. Envía `/newbot`, elige un nombre y un username terminado en `bot` (ej. `mi_workana_monitor_bot`).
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
   Completa `TELEGRAM_BOT_TOKEN` y `TELEGRAM_CHAT_ID`.

---

## 2. Configurar búsquedas y filtros en `config.yaml`

Edita `config.yaml` según tu perfil:

- **`searches`**: agrega una o más fuentes públicas (`source: workana | himalayas | remoteok | weworkremotely | getonboard`; si se omite, se infiere automáticamente del dominio de la URL). Puedes activar/desactivar cada búsqueda con `enabled: true|false` o sobrescribir `filters:` por búsqueda.
  - También puedes definir URLs rápidas vía variable de entorno `WORKANA_SEARCH_URLS` (separadas por coma).
- **`filters`**:
  - `max_bids`: descarta proyectos que superen esta cantidad de propuestas actuales (solo aplica a fuentes con `bids_count`, como Workana). Usa `null` para no limitar.
  - `core_keywords`: keywords principales obligatorias cuando `require_include_match: true` (ej. `c#`, `.net`, `dotnet`, `playwright`, `esp32`). Si se define, las `include_keywords` actúan como secundarias/bonus (suman al destacado, pero no alcanzan solas para dejar pasar ofertas como `"DBA + SQL Server"` o `"Java + Kafka"`).
  - `include_keywords`: destaca y etiqueta ofertas con coincidencias fuertes (`🔥 Match fuerte`) usando matching inteligente por límites de palabra (`c#`, `.net`, `dotnet`, `kafka`, `playwright`, `esp32`, etc.).
  - `require_include_match`: si lo pasas a `true`, solo alertará ofertas que coincidan con al menos una keyword de `core_keywords` (si está definida) o de `include_keywords` (recomendado en boards globales como Remote OK, Himalayas, WWR y Get on Board).
  - `exclude_title_keywords`: descarta por **título** con límites de palabra (ej. `dba`, `java`, `php`, `salesforce`, `sap`) sin afectar ofertas `.NET` que solo los mencionen en la descripción.
  - `exclude_keywords`: descarta ruido (`wordpress`, `shopify`, `1xbet`, `apuestas`, etc.).
  - `max_years_experience`: tope opcional de años mínimos requeridos detectados en ES/EN/PT (ej. `8` descarta `"Más de 10 años de experiencia"` o `"10+ years of experience"`, ignorando antigüedad de la empresa).
  - `exclude_on_call`: si es `true`, descarta ofertas que exijan `guardia 24x7`, `on-call` o `plantão` (con protección ante negaciones como `"no on-call"` / `"sin guardias"`).
  - `require_verified_payment`: si es `true`, exige método de pago verificado del cliente (aplica solo a Workana).
  - `require_remote`: si es `true`, descarta ofertas presenciales/no remotas (ej. en Get on Board).
  - `check_remote_limits`: si es `true` (default), inspecciona el texto completo de la oferta en ES/EN/PT para detectar límites ocultos en ofertas marcadas como remotas (modalidad híbrida/presencial, residencia/ciudades/países restringidos como `"Candidatos de ... também são considerados"`, o restricciones de autorización laboral como `W2 only` / `US citizen`). En LinkedIn, consulta además el detalle público de las ofertas candidatas nuevas antes de notificar.
  - `allowed_locations`: lista blanca de regiones permitidas cuando una oferta declara restricciones geográficas (ej. `worldwide`, `anywhere`, `latam`, `latin america`, `south america`, `americas`, `argentina`). Las ofertas sin restricción geográfica siempre pasan; las restringidas a `US Only`, `United Kingdom`, `Europe Only`, etc. se descartan automáticamente.
  - `exclude_locations`: lista negra alternativa de regiones a descartar cuando no se usa `allowed_locations`.
- **`monitor`**:
  - `poll_interval_seconds`: intervalo base de consulta (recomendado `>= 300`).
  - `poll_jitter_seconds`: variación aleatoria `±N` segundos para evitar patrones fijos.
  - `seed_on_first_run`: si es `true`, el primer ciclo indexa los proyectos ya publicados sin enviar alertas masivas (y opcionalmente envía un único aviso de inicio si `notify_on_startup_seed: true`).
  - `block_alert_cooldown_seconds` / `backoff_base_seconds` / `backoff_max_seconds`: controlan el cooldown de alertas de bloqueo y el backoff exponencial.

---

## 3. Validación y despliegue en LXC (Docker / Docker Compose)

Prepara el directorio de persistencia SQLite (el contenedor corre como usuario no-root UID `1000`):

```bash
mkdir -p ./data
chown -R 1000:1000 ./data
```

### Construir la imagen
```bash
docker compose build
```

### Probar Telegram antes de activar el daemon
```bash
docker compose run --rm workana-monitor --test-telegram
```

### Probar un ciclo único (sin enviar alertas) para afinar filtros
```bash
docker compose run --rm workana-monitor --once --dry-run
```

### Probar un ciclo real (indexa proyectos base si es el primer arranque)
```bash
docker compose run --rm workana-monitor --once
```

### Levantar como daemon y revisar logs en vivo
```bash
docker compose up -d --build
docker compose logs -f
```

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
