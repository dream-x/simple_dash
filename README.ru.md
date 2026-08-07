[English](README.md) · **Русский**

# Simple Dash

> Статический Homer-like дашборд для homelab: автообнаружение сервисов, ручные ссылки, bookmarks, статусы, fingerprint приложений, Docker-запуск с пересканированием каждую минуту.

![Static](https://img.shields.io/badge/static-HTML%20%2B%20JSON-79f2c0)
![No backend](https://img.shields.io/badge/backend-none-7cc7ff)
![Docker](https://img.shields.io/badge/docker-ready-2496ed)
![Python](https://img.shields.io/badge/python-3.12%2B-ffd166)
[![Release](https://img.shields.io/github/v/release/dream-x/simple_dash)](https://github.com/dream-x/simple_dash/releases)

> ⚠️ Дашборд показывает топологию сети (IP, MAC, hostnames, баннеры) **без аутентификации**. Используйте только во внутренней сети — не пробрасывайте 8080 за NAT и не вешайте на публичный IP.

---

## Что умеет

- автообнаружение портов в одной или нескольких подсетях;
- host discovery через ARP и/или ICMP, чтобы видеть машины без открытых сканируемых портов;
- ручные сервисы и bookmarks, всегда отображаются и проверяются;
- статусы `online | auth | offline | error | unknown` без ping (TCP connect + HTTP probe);
- fingerprint сервисов: HTTP status, `<title>`, `Server`/`X-Powered-By`, TCP banner, reverse DNS, NetBIOS;
- автоопределение Home Assistant, Grafana, Prometheus, Portainer, Proxmox, OpenWrt, MikroTik, TrueNAS, Jellyfin, Plex, Pi-hole, AdGuard и др.;
- favicons и иконки на карточках;
- операторский command center со scope-фильтрами attention, machines, services и links и структурированным поиском;
- duplicate groups: один физический девайс с разными IP в разных VLAN;
- snapshot обнаруженных хостов в редактируемый `dashboard_overrides.json`;
- watch-режим переписывает файлы только при изменениях;
- Docker + healthcheck.

## Command center

Сгенерированный дашборд открывает **Attention**, если какой-либо probe требует внимания; иначе открывается **All**. Левая панель показывает состояние сети и позволяет перейти к подсети. У машин, требующих проверки, строка показывает число alerts и янтарный индикатор узла; машины раскрываются на месте, а строки сервисов и bookmarks сразу открывают целевой адрес.

Поиск принимает свободный текст и структурированные токены:

```text
type:machine | service | link
status:online | auth | offline | error | unknown
subnet:192.168.140.0/24
port:22 | 443 | 8123
tag:infrastructure | media
```

Scope-кнопки переключают тип результата, готовые запросы запускают частые проверки. Без запроса scope **All** показывает первые 24 строки, а **Load all results** раскрывает остальные. `/` или `Cmd/Ctrl+K` переводит фокус в командную строку, `Esc` очищает её, `Enter` открывает первый видимый результат. Ссылка `data.json` в шапке отдаёт тот же сгенерированный инвентарь в JSON.

---

## Быстрый старт

### Готовый Docker-образ (быстрее всего)

Мультиарх-образы (amd64/arm64) публикуются в GHCR на каждый релиз:

```bash
docker run -d --name simple-dash \
  -p 8080:8080 \
  -e SUBNETS="192.168.1.0/24" \
  -v "$PWD/data:/data" \
  ghcr.io/dream-x/simple_dash:latest
```

Откройте http://localhost:8080 — контейнер пересканирует `SUBNETS` каждые 60 секунд. Конфиг живёт в `./data/`: `dashboard_config.json` и `ports_catalog.json` копируются туда при первом запуске; правьте их — следующий скан подхватит изменения. Версию можно зафиксировать: `ghcr.io/dream-x/simple_dash:1.0.0`. На Linux добавьте `--network host`, если нужен `HOST_DISCOVERY=arp` для машин без открытых портов (bridge-сеть скрывает ARP-таблицу LAN; TCP-скан портов работает в любом режиме).

### Из исходников

```bash
brew install just
cp .env.example .env
cp dashboard_config.json dashboard_config.local.json
just validate
just dev
```

Для отдельных окружений держите приватные конфиги в `configs/` и задавайте `PROFILE`:

```bash
mkdir -p configs
cp dashboard_config.json configs/homelab.json
cp dashboard_config.json configs/internal.json
cp dashboard_config.json configs/external.json
PROFILE=homelab just dev
PROFILE=internal just generate
PROFILE=external just generate
```

Открыть:

```text
http://localhost:8080
```

Исходные файлы:

- `.env` — runtime-параметры (подсети, порт UI, discovery, concurrency, активный `PROFILE`);
- `dashboard_config.local.json` — приватная локальная настройка для дефолтного запуска без профиля;
- `configs/<profile>.json` — основной конфиг именованного профиля, например `homelab`, `internal` или `external`;
- `dashboard_config.json` — безопасный публичный пример для git;
- `dashboard_overrides.json` / `dashboard_overrides.<profile>.json` — overlay найденных хостов, который пишут snapshot-команды.

---

## Команды

```bash
just --list
```

| Команда | Что делает |
|---|---|
| `just dev` | watcher + локальный HTTP-сервер |
| `just generate` | один проход → активный output `index.html` + `data.json` |
| `just watch` | пересканирование каждые `SCAN_INTERVAL` секунд, без перезаписи если ничего не поменялось |
| `just serve` | поднять HTTP-сервер для уже сгенерированных файлов (без шумных BrokenPipe) |
| `just stop-local` | остановить локальные процессы по PID-файлам в `.pids/` |
| `just validate` | компиляция Python, проверка `docker-entrypoint.sh` и JSON-валидация активных конфига/overlay/catalog/Postman |
| `just test` | запустить unit-тесты (`unittest` из стандартной библиотеки, без зависимостей) |
| `just postman-test` | запустить Postman-коллекцию против работающего дашборда через Newman |
| `just clean` | удалить активный output `index.html`, `data.json`, `*.state.json` |
| `just scan-host 192.168.1.10` | скан одного хоста с catalog-портами |
| `just snapshot` | сохранить найденное в активный overlay |
| `just snapshot-host 192.168.1.10` | snapshot одного хоста в активный overlay |
| `just docker-up` / `docker-down` / `docker-logs` / `docker-restart` / `docker-shell` | Docker-обёртки |

Задайте `PROFILE` на любой Just-команде, чтобы выбрать окружение. Например, `PROFILE=homelab just dev` читает `configs/homelab.json`, накладывает `dashboard_overrides.homelab.json` и пишет локальный результат в `out/homelab/index.html`, рядом с `data.json`. `PROFILE=internal ...` и `PROFILE=external ...` работают так же. Без `PROFILE` команды по-прежнему используют `dashboard_config.json` + `dashboard_config.local.json` + `dashboard_overrides.json` и пишут `index.html`/`data.json` в корень проекта.

Доп. порты/диапазоны передаются через `PORTS`:

```bash
PORTS="1883,32400,8000-9000" just scan-host 192.168.1.152
PORTS="8000-9000,32400" just snapshot-host 192.168.1.152
```

---

## `.env`

`Justfile` автоматически загружает `.env` (`set dotenv-load := true`); `docker-compose.yml` использует те же переменные через interpolation.

| Переменная | По умолчанию | Назначение |
|---|---|---|
| `HTTP_PORT` | `8080` | порт хоста для `just dev`/`serve` и Docker mapping |
| `PORT` | `8080` | внутренний порт контейнера |
| `SUBNETS` | пусто | подсети через запятую; пусто = берётся из конфига |
| `SCAN_INTERVAL` | `60` | интервал watch-скана в секундах |
| `DISCOVER_PORTS` | `common` | `none` или `common` (читает `ports_catalog.json`) |
| `PORTS` | пусто | дополнительные порты/диапазоны, например `8000-9000,32400` |
| `HOST_DISCOVERY` | `arp` | `none`, `arp`, `icmp`, `arp,icmp` |
| `CONCURRENCY` / `PORT_CONCURRENCY` / `DISCOVERY_CONCURRENCY` | `64` / `512` / `128` | параллелизм |
| `*_TIMEOUT` (`PORT`, `SERVICE`, `DNS`, `NETBIOS`, `ARP`, `DISCOVERY`) | секунды | таймауты |
| `PROFILE` | пусто | именованное окружение; например `homelab` даёт `configs/homelab.json`, `dashboard_overrides.homelab.json` и локальный output `out/homelab/` |
| `CONFIG` | пусто | явный путь к конфигу; с `PROFILE` заменяет дефолтный primary config `configs/<profile>.json` |
| `OVERRIDES` | auto | путь к overlay для Just; по умолчанию `dashboard_overrides.json` или `dashboard_overrides.<profile>.json` |
| `OUTPUT_DIR` / `OUTPUT` | `.` / `index.html` или `out/<profile>/` / `out/<profile>/index.html` | локальная директория/файл; явный `OUTPUT` также задаёт родительскую директорию для `serve` и `clean` |
| `SNAPSHOT_OUTPUT` | как `OVERRIDES` | куда `just snapshot*` пишет overlay найденных хостов |
| `EXTRA_ARGS` | пусто | дополнительные raw CLI-аргументы для `generate_dashboard.py` |
| `NEWMAN` | `newman` | исполняемый файл Newman для `just postman-test` |
| `POSTMAN_BASE_URL` | `http://127.0.0.1:<HTTP_PORT>` | URL дашборда для Postman-коллекции |

Значения concurrency и таймаутов должны быть положительными. `--watch-interval` не может быть отрицательным (`0` означает один проход), а `HOST_DISCOVERY` отклоняет неизвестные режимы и сочетание `none` с другим режимом.

---

## Конфигурация

Без профиля три источника мерджатся в строгой последовательности:

```text
dashboard_config.json          публичный пример, в git
  ⬇ override
dashboard_config.local.json    приватный локальный, в .gitignore
  ⬇ overlay (snapshot)
dashboard_overrides.json       снимок обнаруженных хостов/сервисов
```

Все три опциональны. `services`/`manual_services`/`bookmarks`/`groups`/`hosts` мерджатся (поздние слои добавляются к ранним). Поведение `subnets`:

- `.local.json` **перезаписывает** `subnets` публичного `.json`;
- `dashboard_overrides.json` **никогда не перезаписывает** `subnets` (это снимок данных, не источник конфига).

С `PROFILE=homelab` или `--profile homelab` именованный профиль заменяет дефолтную пару primary/local:

```text
configs/homelab.json           основной конфиг профиля
  ⬇ overlay (snapshot)
dashboard_overrides.homelab.json
```

Just по умолчанию пишет локальный результат профиля в `out/homelab/index.html` и `out/homelab/data.json`. Для `PROFILE=internal` и `PROFILE=external` используется та же схема.

CLI-флаги напрямую:

- `--profile NAME` по умолчанию берёт primary config из `configs/NAME.json`, overlay — из `dashboard_overrides.NAME.json`; в имени разрешены буквы, цифры, точки, дефисы и подчёркивания;
- `--config PATH` задаёт явный primary config; с `--profile` профильный overlay продолжает применяться, если не задан `--overrides`;
- `--overrides PATH` задаёт явный путь к overlay.

Для прямого CLI передавайте `--output`, если нужен тот же layout результата, что у Just:

```bash
python3 generate_dashboard.py --profile homelab --output out/homelab/index.html
python3 generate_dashboard.py --profile internal --output out/internal/index.html
python3 generate_dashboard.py --profile external --config configs/external.json --overrides dashboard_overrides.external.json --output out/external/index.html
```

### Подсети, сервисы, ручные ссылки

```json
{
  "subnets": ["192.168.1.0/24", "192.168.2.0/24"],
  "groups": [
    {"name": "Infrastructure", "icon": "🖧"},
    {"name": "Web", "icon": "🌐"},
    {"name": "Smart Home", "icon": "🏠"}
  ],
  "services": [
    {"port": 80, "name": "HTTP", "protocol": "http", "icon": "🌐", "group": "Web", "favicon": true},
    {"port": 8123, "name": "Home Assistant", "protocol": "http", "icon": "🏠", "group": "Smart Home", "favicon": true}
  ],
  "manual_services": [
    {"name": "Router", "url": "http://192.168.1.1", "group": "Infrastructure", "icon": "📡", "favicon": true}
  ],
  "bookmarks": [
    {"group": "Cloud", "items": [
      {"name": "GitHub", "url": "https://github.com"},
      {"name": "Cloudflare", "url": "https://dash.cloudflare.com", "icon": "☁"}
    ]}
  ],
  "hosts": {
    "192.168.1.1": {
      "name": "Router",
      "services": [
        {"port": 80, "name": "Router UI", "protocol": "http", "icon": "📡", "group": "Infrastructure"}
      ]
    },
    "aa:bb:cc:dd:ee:ff": "NAS"
  },
  "duplicates": [
    {"id": "main-router", "name": "Main Router", "hosts": ["192.168.10.1", "192.168.20.1"]}
  ]
}
```

Поля `services` / `manual_services` / `bookmarks`:

| Поле | Описание |
|---|---|
| `port` | TCP-порт (только для `services`) |
| `name` | название |
| `url` | кастомная ссылка, шаблоны `{ip}` и `{port}` поддерживаются (`services`); для `manual_services`/`bookmarks` — нормальный URL |
| `protocol` | `http`, `https` или пусто |
| `icon` | emoji, URL или путь к иконке |
| `group` | секция/категория |
| `tags` | массив тегов для фильтрации |
| `favicon` | пробовать favicon сервиса |

URL-поля в `services`, `manual_services` и `bookmarks` валидируются: разрешены `http://`, `https://`, `mailto:`, `tel:` и кастомные ссылки `<scheme>://...`. Потенциально исполняемые схемы `javascript:`, `data:` и `vbscript:` отклоняются без учёта регистра.

Встроенные значения по умолчанию уже покрывают частые порты (22, 80, 443, 3000, 5000, 8000, 8080, 8123, 8443, 9000, 9090), поэтому в `services` достаточно перечислить только то, что нужно добавить, переименовать или перегруппировать — поставляемый `dashboard_config.json` намеренно минимален.

Ручные сервисы и автообнаружение не дублируют друг друга: если URL из `manual_services` указывает на хост и порт, который скан уже нашёл открытым, показывается только discovered-строка (с живыми данными probe). Если порт перестанет отвечать, ручная строка вернётся и покажет сбой.

`duplicates` помечают один физический девайс с разными IP — на карточках появляется бейдж `duplicate: <name>`.

### Снапшот

```bash
just snapshot                          # все подсети
just snapshot-host 192.168.1.152       # один хост
PORTS="8000-9000" just snapshot-host 192.168.1.152
```

Создаёт/обновляет активный overlay (`dashboard_overrides.json` или `dashboard_overrides.<profile>.json` при `PROFILE`) — список найденных хостов и их сервисов. Файл можно править руками: имена, группы, иконки, protocol/url, tags, favicon. На следующем запуске он подмешивается поверх активного конфига.

### Каталог известных портов

`ports_catalog.json` — справочник homelab-портов для `DISCOVER_PORTS=common`. Можно расширять/редактировать. Формат — те же поля что и у `services`.

---

## Scope-фильтры результатов

- **Attention** — probes и машины, требующие внимания: сбои, auth-заглушки, медленные ответы; дашборд открывается здесь, когда есть что проверить;
- **All** — машины, сервисы и ссылки одним списком;
- **Machines** — каждая физическая машина раскрываемой строкой: hostname, IP, MAC, ports, сервисы;
- **Services** — каждый найденный и ручной сервис кликабельной строкой;
- **Links** — bookmarks из конфига.

Поиск работает во всех scope: IP, hostname, MAC, порт, сервис, fingerprint, группа, duplicate group — плюс структурированные токены из раздела Command center.

---

## Docker

Готовые образы лежат в `ghcr.io/dream-x/simple_dash` (`latest` плюс semver-теги вида `1`, `1.0`, `1.0.0` — однострочник `docker run` есть в «Быстром старте»):

```bash
docker pull ghcr.io/dream-x/simple_dash:latest
```

`docker-compose.yml` собирает образ локально и берёт значения из `.env` через `${VAR:-default}`. Чтобы запускать опубликованный образ, замените `build: .` на `image: ghcr.io/dream-x/simple_dash:latest`.

```bash
just docker-up       # build + up -d
just docker-logs     # follow logs
just docker-down     # stop
just docker-restart  # restart
just docker-shell    # sh внутри контейнера
```

Volume `./data:/data` хранит runtime-конфиг. При первом запуске без `PROFILE` контейнер копирует `dashboard_config.json` и `ports_catalog.json` в `/data/`; если есть `/data/dashboard_overrides.json`, он используется как overlay, а результат пишется в `/data/index.html` плюс `/data/data.json`.

Docker также принимает один активный `PROFILE` на контейнер. `PROFILE=homelab just docker-up` читает `/data/configs/homelab.json`, накладывает `/data/dashboard_overrides.homelab.json` и пишет `/data/index.html` плюс `/data/data.json`. Для `PROFILE=internal ...` или `PROFILE=external ...` используйте отдельные порты/контейнеры, если эти дашборды нужны одновременно.

`docker-entrypoint.sh` форвардит env-переменные в `generate_dashboard.py` как CLI-флаги (`PROFILE`, `CONFIG`, `OVERRIDES`, `DISCOVER_PORTS`, `PORTS`, `HOST_DISCOVERY`, concurrency, timeouts, `EXTRA_ARGS`). Структурированные значения остаются едиными аргументами, поэтому пути и списки через запятую могут содержать пробелы; только `EXTRA_ARGS` намеренно разбивается на несколько флагов.

---

## JSON API

Каждый ран генерирует `data.json` рядом с `index.html`:

```text
http://localhost:8080/data.json
```

Содержит подсети, порты, найденные хосты, сервисы, статусы, HTTP-коды, fingerprint, manual services, bookmarks, группы, duplicates.

---

## Postman / Newman

Импортируйте `postman/simple-dash.postman_collection.json` и `postman/local.postman_environment.json` в Postman, выберите окружение **Simple Dash local** и запустите коллекцию. Если дашборд работает не на `http://127.0.0.1:8080`, измените переменную окружения `baseUrl`.

Для воспроизводимого запуска из CLI один раз установите Newman (`npm install -g newman`), запустите дашборд в одном терминале, а коллекцию — в другом:

```bash
just dev

# В другом терминале
just postman-test
POSTMAN_BASE_URL=http://127.0.0.1:8090 just postman-test
```

Коллекция проверяет `/`, `/data.json` и `/assets/simple-dash-logo.svg`: HTTP-статус и Content-Type, верхнеуровневый контракт JSON, поля записей хостов и отсутствие исполняемых URL-схем.

---

## Watch-режим

```bash
just watch                # отдельно
SCAN_INTERVAL=60 just dev # вместе с сервером
```

Если результат не изменился, файлы не переписываются:

```text
No changes: 10 host(s), 17 discovered. Output was not rewritten
```

При ошибках (сеть упала, неверный конфиг) интервал удваивается до `8×nominal`, затем сбрасывается на следующем успешном проходе.

---

## Структура проекта

```text
generate_dashboard.py    основной генератор
serve_dashboard.py       тихий static-сервер без BrokenPipe tracebacks
dashboard_config.json    публичный пример конфига
configs/                 приватные именованные профили, например homelab/internal/external
dashboard_overrides*.json overlay найденных хостов
out/                     локальный output профилей (`out/<profile>/index.html`)
ports_catalog.json       каталог известных homelab-портов
docker-compose.yml       Docker
docker-entrypoint.sh     watcher + serve_dashboard.py внутри контейнера
Dockerfile
Justfile                 task runner, грузит .env
.env.example             template runtime-переменных
tests/                   unit-тесты (unittest из стандартной библиотеки)
postman/                Postman-коллекция и локальное окружение
.github/workflows/       CI и публикация Docker-образа
.pi/skills/              project skills для агентов
AGENTS.md                инструкции агентам
```

Не коммитятся: `.env`, `dashboard_config.local.json`, `configs/*.json`, `dashboard_overrides.json`, `dashboard_overrides.*.json`, `index.html`, `data.json`, `out/`, `*.state.json`, `.pids/`, `__pycache__/`.

---

## Почему не ping

Ping не используется как индикатор статуса в UI. Дашборд проверяет реальные сервисы — TCP connect, HTTP/HTTPS response, HTTP status, TCP banner. ICMP/ARP применяются только для host discovery (опционально), чтобы увидеть машины без открытых сканируемых портов.

---

## Troubleshooting

**`just: command not found`** → `brew install just`.

**Не видно устройств** → проверь подсети в конфиге, что нужные порты в `services` или `PORTS`, что firewall не блокирует.

**`Address already in use`** → `just stop-local` или другой порт: `HTTP_PORT=8090 just dev`.

**Скан долго висит** → уменьши параллелизм: `PORT_CONCURRENCY=128 CONCURRENCY=32 just generate`. Для нескольких `/24` лучше `DISCOVER_PORTS=common`, точечные порты — через `PORTS` на одном IP.

**На машине больше портов чем нашлось** → полный скан конкретного IP: `PORTS="1-65535" just scan-host 192.168.1.152`. Если результат нравится — `just snapshot-host 192.168.1.152`.

**Docker не видит конфиг** → Docker без профиля использует `./data/dashboard_config.json`; `PROFILE=homelab` использует `./data/configs/homelab.json` и всё равно пишет `./data/index.html`. Если no-profile конфиг отсутствует, контейнер копирует дефолт из образа при следующем рестарте; профильные конфиги приватные, создавайте их в `./data/configs/`.

---

## Релизы

Push тэга `v*` (например `v0.1.0`) триггерит `.github/workflows/docker-image.yml`:

1. unit-тесты как гейт;
2. multi-arch образ собирается и публикуется в `ghcr.io/<owner>/<repo>:<tag>` и `:latest`;
3. автоматически создаётся GitHub Release с auto-generated changelog и командой `docker run`.

```bash
git tag v0.1.0
git push origin v0.1.0
```

Ручной `workflow_dispatch` пересобирает образ, но release-шаг пропускается (нет тэга в контексте).

---

## Участие

Вклад приветствуется — см. [CONTRIBUTING.ru.md](CONTRIBUTING.ru.md). Коротко: только стандартная библиотека, Python 3.12+, держите оба README синхронными и запускайте `just validate` и `just test` перед открытием PR.

---

## Лицензия

MIT. См. `LICENSE`.
