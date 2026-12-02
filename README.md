# Workana Job Monitor (Python + Telegram + Docker)

Monitor liviano en Python 3.12+ de **solo lectura pública** que revisa periódicamente búsquedas de Workana y envía alertas instantáneas por Telegram cuando aparecen proyectos nuevos que cumplen tus filtros.

- **Sin login ni automatización de postulaciones.**
- **Sin evasión anti-bot:** ante `403`, `429` o challenge/Turnstile registra el evento, envía una única alerta a Telegram (con cooldown) y aplica backoff exponencial.
- **Sin LLMs:** parseo 100% determinístico del componente público `<search :results-initials>` de Workana con `httpx` + `beautifulsoup4`.
- **Persistencia SQLite** (`/data/monitor.db`) con deduplicación entre búsquedas y *seed* inicial (`seed_on_first_run: true`) para no spamear al primer arranque.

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

- **`searches`**: agrega una o más URLs públicas de búsqueda de Workana (copiadas directamente desde los filtros web de `workana.com/jobs`). Puedes activar/desactivar cada búsqueda con `enabled: true|false` o sobrescribir `filters:` por búsqueda.
  - También puedes definir URLs rápidas vía variable de entorno `WORKANA_SEARCH_URLS` (separadas por coma).
- **`filters`**:
  - `max_bids`: descarta proyectos que superen esta cantidad de propuestas actuales (ej. `10`). Usa `null` para no limitar.
  - `include_keywords`: destaca y etiqueta proyectos con coincidencias fuertes (`🔥 Match fuerte`) usando matching inteligente por límites de palabra (`c#`, `.net`, `python`, `api`, etc.).
  - `require_include_match`: si lo pasas a `true`, solo alertará proyectos que coincidan con al menos una keyword de `include_keywords`.
  - `exclude_keywords`: descarta ruido (`wordpress`, `shopify`, `1xbet`, `apuestas`, etc.).
  - `require_verified_payment`: si es `true`, exige método de pago verificado del cliente.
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
