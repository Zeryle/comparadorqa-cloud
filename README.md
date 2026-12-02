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

> Los juegos y documentos de este repositorio son **ficticios** (`demo/`). No incluye textos,
> direcciones ni credenciales del proveedor.

## Arquitectura

```
                 ┌──────────────────────── host ─────────────────────────┐
 navegador ──►  :8080 ─► web (nginx + página)  ──/api──►  api (FastAPI)  ──►  db (PostgreSQL 17)
                 │        red "frontend"                    red "backend" (internal)      │
                 └──────────────────────────────────────────────────── volumen pgdata ◄──┘
```

| Capa | Servicio | Imagen | Puerto | Redes |
|---|---|---|---|---|
| Presentación | `web` | nginx 1.29-alpine + página compilada con Vite | 80 (publicado como 8080) | frontend |
| Negocio | `api` | python 3.13-slim + FastAPI + motor de ComparadorQA | 8000 (solo interno) | frontend, backend |
| Datos | `db` | postgres 17-alpine | 5432 (solo interno) | backend |

- Solo `web` publica un puerto. La API y la base de datos no son alcanzables desde fuera.
- La red `backend` es `internal: true`: la base de datos no tiene salida a internet.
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
cambios en su lógica. Se quitaron Drive, IA, capturas e informes Word.

## Arrancar

Requisitos: Docker con Compose v2.

```bash
git clone https://github.com/Zeryle/comparadorqa-cloud.git
cd comparadorqa-cloud
cp .env.example .env        # opcional: cambia la clave de PostgreSQL
docker compose up --build
```

Abre http://localhost:8080, elige **G900 · Fortune Dragon** y sube
`demo/G900_Fortune_Dragon___FRENCH_con_errores.docx`: salen 1 errata y 2 textos distintos.
El documento `..._SPANISH.docx` coincide entero.

Para apagar: `docker compose down` (conserva los datos) o `docker compose down -v` (los borra).

## API

| Método | Ruta | Qué hace |
|---|---|---|
| GET | `/api/health` | estado de la API y de la BD (503 si la BD no responde) |
| GET | `/api/juegos` | catálogo con los idiomas publicados |
| POST | `/api/comparaciones` | `multipart`: `juego`, `lang` (opcional), `documento` (.docx) |
| GET | `/api/comparaciones` | historial |
| GET | `/api/comparaciones/{id}` | una comparación con todas sus filas |
| POST | `/api/caos/caida` | tumba el proceso de la API (solo con `CHAOS_ENABLED=1`) |

```bash
curl -F juego=G900 -F documento=@demo/G900_Fortune_Dragon___FRENCH_con_errores.docx \
     http://localhost:8080/api/comparaciones
```

## Imágenes

Las dos imágenes propias usan **multi-stage build**:

- `frontend/Dockerfile`: Node 22 compila la página; la imagen final solo lleva nginx y los
  archivos estáticos.
- `backend/Dockerfile`: una etapa instala las dependencias en un venv; la final copia el venv y el
  código, corre con un usuario sin privilegios y trae `HEALTHCHECK`.
- En las dos, los manifiestos (`package*.json`, `requirements.txt`) se copian antes que el código.
  Cambiar el código no reinstala las dependencias, porque esa capa sale de la caché.

## Integración continua

`.github/workflows/ci.yml` corre en cada push y pull request:

1. **API**: `ruff` y `pytest` contra una PostgreSQL real con el esquema y la semilla.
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
docker compose -f docker-compose.yml -f docker-compose.prod.yml pull
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d
```

En el servidor público `CHAOS_ENABLED=0`.

## Pruebas de tolerancia a fallos

| Prueba | Comando | Resultado esperado |
|---|---|---|
| La API se cae | `curl -X POST localhost:8080/api/caos/caida` | Docker la reinicia en segundos; `RestartCount` sube |
| Parada manual | `docker compose stop api` | **no** se reinicia: Docker respeta una parada manual aunque haya `restart: always` |
| La BD se cae | `docker compose stop db` | `/api/health` responde 503 y la página lo muestra; al volver la BD, todo sigue sin reiniciar la API |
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
frontend/   página (Vite) y configuración de nginx
db/init/    esquema y semilla de PostgreSQL
demo/       juegos ficticios y documentos de ejemplo
docs/       topología y evidencias
.github/    flujo de CI
```
