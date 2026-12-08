# ComparadorQA Cloud

[![CI](https://github.com/Zeryle/comparadorqa-cloud/actions/workflows/ci.yml/badge.svg)](https://github.com/Zeryle/comparadorqa-cloud/actions/workflows/ci.yml)

Compara un documento de traducción (.docx) con los textos que de verdad publica un juego y
marca cada fila como **Coincide**, **Errata**, **Distinto** o **No está en el juego**.

Es la versión contenerizada de **ComparadorQA**, una herramienta de control de calidad de
traducciones para juegos de casino online. El original es un solo proceso Python con
archivos en disco. Esta versión lo separa en **3 capas, cada una en su contenedor**, y
guarda los datos en PostgreSQL.

Trabajo final de **Servicios Cloud** (UTP, 2026-2), capítulo 3 "Funcionamiento". Grupo 1:
Bruno Levi Alvarado Villacorta y Alexandra Yamilee Villanueva Mendoza.

- Demo pública: https://qacloud.lililimon.vip
- Documentación de la API: https://qacloud.lililimon.vip/docs

> **Datos.** El catálogo y los textos de los juegos salen del CDN del proveedor cuando la
> API tiene `QA_DEMO_URL` y `QA_CDN_URL` (ver [Variables](#variables-de-entorno)); esas
> direcciones y los textos no están en este repositorio, que es público. Sin ellas, la API
> trabaja con los juegos importados en PostgreSQL, y aquí solo hay juegos ficticios
> (`demo/`, G900 y G901) para el CI y para probarlo en local.

## Arquitectura

```
                 ┌──────────────────────── host ─────────────────────────┐
 navegador ──►  :8080 ─► web (nginx + página)  ──/api──►  api (FastAPI)  ──►  db (PostgreSQL 17)
                 │        red "frontend"                    red "backend" (internal)      │
                 │                                              ▲                        │
                 │                                    red "salida" (solo api)             │
                 │                                              │                        │
                 │                                       CDN del proveedor               │
                 └──────────────────────────────────────────────────── volumen pgdata ◄──┘
```

| Capa | Servicio | Imagen | Puerto | Redes |
|---|---|---|---|---|
| Presentación | `web` | nginx 1.29-alpine + página compilada con Vite | 80 (publicado como 8080) | frontend |
| Negocio | `api` | python 3.13-slim + FastAPI + motor de ComparadorQA | 8000 (solo interno) | frontend, backend, salida |
| Datos | `db` | postgres 17-alpine | 5432 (solo interno) | backend |

- Solo `web` publica un puerto. La API y la base de datos no son alcanzables desde fuera.
- La red `backend` es `internal: true`: la base de datos no tiene salida a internet.
- La red **`salida`** existe por la API. `backend` es interna, así que un contenedor que
  solo esté en ella no resuelve ni alcanza nada fuera de Docker, y la API se quedaría sin
  poder bajar el catálogo y los `info.json` del CDN. `salida` es una red puente normal y la
  lleva solo la api: la web sigue sin salida y la db sigue encerrada en `backend`. No
  publica puertos; el único puerto publicado sigue siendo el de `web`.
- Los datos viven en el volumen `pgdata`; `db/init/` crea el esquema y carga la semilla en el
  primer arranque.
- Los tres servicios tienen `healthcheck` y `restart: always`; `depends_on` espera a que la capa
  de abajo esté sana (db, luego api, luego web).

### Qué cambió respecto a ComparadorQA

| | ComparadorQA (despliegue tradicional) | ComparadorQA Cloud |
|---|---|---|
| Procesos | 1 proceso Python (página + API + trabajos) | 3 contenedores, uno por capa |
| Instalación | systemd + venv + nginx del host + `deploy.sh` | `docker compose up --build` |
| Datos | archivos en disco y el CDN del proveedor | PostgreSQL (catálogo, textos e historial) |
| Dependencias | las del servidor (Python 3.12, Chromium…) | fijadas dentro de cada imagen |
| Recuperación | `Restart=` de systemd en un único proceso | `restart: always` y healthcheck por capa |

El motor de comparación (`backend/comparador/motor/`) es el mismo código del original, sin
cambios en su lógica, y compara los mismos textos: el `info.json` del idioma y los textos de
interfaz (messages, techinfo, malfunctiontip). Con los documentos reales, la versión en
contenedores devuelve exactamente las mismas filas que el original.

El alcance de esta versión es el **núcleo fiel** de la página del original:

- Catálogo y textos desde el CDN, con PostgreSQL como caché (lo bajado se guarda con la
  versión del juego y no se vuelve a pedir).
- Selector de juego (input con datalist, nombre o código), "Idioma del documento" (Auto o a
  mano) e "Idiomas a revisar" con chips `.v-multi`.
- Comparativa multi-idioma: cada documento marcado se compara uno tras otro, con Cancelar,
  una pestaña por idioma y el informe del original (número grande de líneas a revisar,
  filtros, hallazgos desplegables con diff tachado y subrayado, conmutador por lados y
  entrelazadas, "Copiar para Jira").
- La misma hoja de estilos y la misma cabecera del original, con "Cloud" discreto y enlace a
  `/docs`.
- Cada comparación se guarda en PostgreSQL y vuelve a abrirse desde **Historial**.

No están en esta versión, y no estaban en el alcance: Drive, la verificación con IA, los
Entregables y el Formato de la ayuda, el recorrido inicial y el Estado del sistema con
instaladores. Sus documentos se eligen en la página (se suben con la petición) en lugar de
llegar de Drive.

## Variables de entorno

En `.env` (Compose lo lee solo) o en el entorno del servidor. Las direcciones del proveedor
no tienen valor por defecto: el repositorio es público.

| Variable | Para qué | Sin ella |
|---|---|---|
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | credenciales de la base | valores de `.env.example` |
| `QA_DEMO_URL` | base del demo (catálogo y `loadgame`) | catálogo de PostgreSQL |
| `QA_CDN_URL` | host del CDN con los textos publicados | textos de PostgreSQL |
| `QA_DEMO_PLAYER` | `playerid` de la página `loadgame` | se arma la ruta sin él |
| `QA_DRIVE_TOKEN_FILE` | ruta **en el servidor** al JSON del token de Drive (`authorized_user` con `refresh_token`); el compose lo monta en `/run/secrets/drive_token.json` en solo lectura | se monta `secretos/vacio.json` (`{}`): Drive apagado |
| `QA_DRIVE_DOCX_FOLDER` | id de la carpeta de Drive con los `.docx` (subcarpetas por juego) | la sección Drive no aparece |
| `QA_DRIVE_TOKEN` | ruta **dentro del contenedor** al JSON del token | `/run/secrets/drive_token.json` |
| `QA_DRIVE_TTL` | segundos que vale la lista de Drive antes de volver a recorrerla | `300` |
| `CHAOS_ENABLED` | 1 habilita `POST /api/caos/caida` | `1` en desarrollo |
| `WEB_BIND` | puerto publicado de la página | `8080` en desarrollo, `127.0.0.1:8095` en producción |
| `TAG`, `REGISTRO` | etiqueta e imagen publicada | `local` / `comparadorqa` |
| `DATABASE_URL` | cadena de conexión de la API | la arma el compose con `POSTGRES_*` |

Con `QA_DEMO_URL` y `QA_CDN_URL` vacías la API no intenta salir a internet: usa los juegos
importados en PostgreSQL. Así corren el CI y las pruebas.

## Arrancar

Requisitos: Docker con Compose v2.

```bash
git clone https://github.com/Zeryle/comparadorqa-cloud.git
cd comparadorqa-cloud
cp .env.example .env        # opcional: cambia la clave de PostgreSQL
docker compose up --build
```

Abre http://localhost:8080, elige **Fortune Dragon · G900** y sube
`demo/G900_Fortune_Dragon___FRENCH_con_errores.docx`: salen 1 errata y 2 textos distintos.
En `..._SPANISH.docx` coincide todo salvo el nombre comercial del juego, que no está entre
los textos publicados (igual que en el original).

### Con el CDN del proveedor

```bash
cat >> .env <<'EOF'
QA_DEMO_URL=<base del demo>
QA_CDN_URL=<host del CDN>
QA_DEMO_PLAYER=<playerid>
EOF
docker compose up -d --build
```

`GET /api/games` pasa a devolver el catálogo del demo (unos 350 juegos) y las comparaciones
bajan los textos de la versión publicada del juego. Lo que se baja queda en PostgreSQL
(`textos_juego` con su `version`, y `descargas_cdn` con lo que ya está completo), y la
segunda comparación del mismo juego, versión e idioma sale de ahí.

### Documentos desde Google Drive (como el original)

```bash
# El JSON del token (authorized_user con refresh_token, scope drive.readonly) va
# FUERA del repo y se monta en solo lectura:
install -m 600 -o 10001 /ruta/al/drive_token.json /root/fiel-secretos/drive_token.json
cat >> .env <<'EOF'
QA_DRIVE_TOKEN_FILE=/root/fiel-secretos/drive_token.json
QA_DRIVE_DOCX_FOLDER=<id de la carpeta con los .docx>
EOF
docker compose up -d --build
```

Con las dos variables, al elegir un juego la página lista sus `.docx` de Drive (subcarpetas
por juego, con `?refresh=1` para volver a recorrerlas) y los compara por id: el documento no
viaja en la petición, lo baja la API. Sin ellas se monta `secretos/vacio.json` (`{}`), la
sección Drive no aparece y los `.docx` se siguen subiendo a mano. El access token se renueva
en memoria y el JSON del token nunca se escribe.

### Cargar juegos reales en PostgreSQL

```bash
# datos/juegos/<CODIGO>/juego.json + info_<lang>.json + textos de interfaz (ver app/importar.py)
docker compose run --rm -v ./datos/juegos:/datos/juegos:ro api python -m app.importar
```

Para apagar: `docker compose down` (conserva los datos) o `docker compose down -v` (los borra).

## API

| Método | Ruta | Qué hace |
|---|---|---|
| GET | `/api/health` | estado de la API y de la BD (503 si la BD no responde) |
| GET | `/api/juegos` | catálogo de PostgreSQL con versión e idiomas publicados |
| GET | `/api/idiomas` | códigos de idioma del motor y su nombre |
| GET | `/api/games` | catálogo como el original (el del demo o, sin CDN, el de PostgreSQL) |
| GET | `/api/langmap` | palabras clave del nombre del archivo hacia el idioma |
| POST | `/api/compare` | compara un .docx (JSON en base64, multipart o `drive_id`) y lo guarda |
| GET | `/api/drive` | los `.docx` de la carpeta de Drive (caché de `QA_DRIVE_TTL`, `?refresh=1`) |
| POST | `/api/lote` | pasada completa: `{juegos: [], forzar: false}`; devuelve el trabajo |
| GET | `/api/lote/{id}` | progreso de la pasada (estado, hechos/total, resumen) |
| POST | `/api/lote/{id}/cancelar` | corta la pasada entre documento y documento |
| GET | `/api/historial/resumen` | totales por estado y último resultado de cada juego → idioma |
| POST | `/api/comparaciones` | `multipart`: `juego`, `lang` (opcional), `documento` (.docx) |
| GET | `/api/comparaciones` | historial |
| GET | `/api/comparaciones/{id}` | una comparación con todas sus filas |
| POST | `/api/caos/caida` | tumba el proceso de la API (solo con `CHAOS_ENABLED=1`) |

```bash
curl -F juego=G900 -F documento=@demo/G900_Fortune_Dragon___FRENCH_con_errores.docx \
     http://localhost:8080/api/comparaciones

curl -s -F game=G900 -F lang= \
     -F documento=@demo/G900_Fortune_Dragon___FRENCH_con_errores.docx \
     http://localhost:8080/api/compare | python3 -m json.tool | head -20
```

`POST /api/compare` acepta `lang` vacío o `auto` y deduce el idioma del nombre del archivo,
como la página del original. Un juego que no está en el catálogo da 404, un idioma que el
juego no publica da 409 (`idioma_no_publicado`) y un CDN que no responde da 503
(`cdn_no_responde`); la página los muestra como "sin revisar" y sigue con los demás idiomas.

## Imágenes

Las dos imágenes propias usan **multi-stage build**:

- `frontend/Dockerfile`: Node 22 compila la página (Vite); la imagen final solo lleva nginx y
  los archivos estáticos.
- `backend/Dockerfile`: una etapa instala las dependencias en un venv; la final copia el venv y el
  código, corre con un usuario sin privilegios y trae `HEALTHCHECK`.
- En las dos, los manifiestos (`package*.json`, `requirements.txt`) se copian antes que el código.
  Cambiar el código no reinstala las dependencias, porque esa capa sale de la caché.

## Integración continua

`.github/workflows/ci.yml` corre en cada push y pull request:

1. **API**: `ruff` y `pytest` contra una PostgreSQL real con el esquema y la semilla, sin
   variables del CDN (así se prueba el camino de PostgreSQL).
2. **Página**: `npm ci` y `npm run build`.
3. **Humo con Compose**: levanta las 3 capas, prueba los endpoints, tumba la API y comprueba que
   `restart: always` la vuelve a levantar.
4. **Publicar** (solo `main`): sube `comparadorqa-cloud-api` y `comparadorqa-cloud-web` a GitHub
   Container Registry, con las etiquetas `latest` y el SHA del commit.

## Despliegue en el servidor

Servidor Ubuntu 24.04 con Docker. nginx del host termina HTTPS (Let's Encrypt) y reenvía a
`127.0.0.1:8095`. El servidor no compila nada: descarga las imágenes del CI.

```bash
cd /opt/comparadorqa-cloud
alias dc='docker compose -f docker-compose.yml -f docker-compose.prod.yml'
dc pull && dc up -d --wait
dc run --rm api python -m app.importar        # juegos reales desde ./datos/juegos
```

En el servidor la base de datos solo recibe el esquema (sin los juegos ficticios),
`CHAOS_ENABLED=0` y nginx pide usuario y contraseña, salvo en `/api/health`. Las variables
`QA_*` van en el `.env` del servidor, nunca en el repositorio.

## Pruebas de tolerancia a fallos

| Prueba | Comando | Resultado esperado |
|---|---|---|
| La API se cae | `curl -X POST localhost:8080/api/caos/caida` | Docker la reinicia en segundos; `RestartCount` sube |
| Parada manual | `docker compose stop api` | **no** se reinicia: Docker respeta una parada manual aunque haya `restart: always` |
| La BD se cae | `docker compose stop db` | `/api/health` responde 503 y la página lo muestra; al volver la BD, todo sigue sin reiniciar la API |
| El CDN no responde | `QA_CDN_URL` a un host que no existe | la comparación devuelve 503 `cdn_no_responde` y el informe lo dice; el resto de la página sigue |
| Persistencia | `docker compose down` y `up` | el historial sigue ahí (volumen `pgdata`) |
| Reinicio de Docker | `sudo systemctl restart docker` | las 3 capas vuelven solas |

```bash
watch -n1 'docker inspect -f "{{.Name}} {{.State.Status}} {{.State.Health.Status}} reinicios={{.RestartCount}}" $(docker compose ps -q)'
```

## Desarrollo sin Docker

```bash
cd backend && python -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/pytest -q                       # las pruebas de la API necesitan DATABASE_URL
cd ../frontend && npm ci && npm run dev    # http://localhost:5173, /api va a localhost:8000
python demo/generar_demo.py                # regenera la semilla y los .docx de demo
```

## Estructura

```
backend/    API (app/) y motor de ComparadorQA (comparador/motor/), pruebas
frontend/   página (Vite), app.css del original y configuración de nginx
db/init/    esquema y semilla de PostgreSQL
demo/       juegos ficticios y documentos de ejemplo
docs/       topología y evidencias
.github/    flujo de CI
```
