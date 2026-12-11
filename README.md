# Tickets API

API REST de tickets de soporte hecha con **FastAPI**, **PostgreSQL** y **SQLAlchemy 2**. Tiene autenticación JWT con tres roles, reglas de acceso validadas en el backend, métricas escritas en SQL, pruebas contra un Postgres real, Docker Compose y CI en GitHub Actions.

[![CI](https://github.com/dansan28/API_tickets/actions/workflows/ci.yml/badge.svg)](https://github.com/dansan28/API_tickets/actions/workflows/ci.yml)

## Stack

| Capa | Herramienta |
| --- | --- |
| API | FastAPI, Pydantic v2 |
| Base de datos | PostgreSQL 17, SQLAlchemy 2, Alembic |
| Auth | JWT (PyJWT), contraseñas con Argon2id (pwdlib) |
| Pruebas | pytest, httpx (TestClient) |
| Calidad | Ruff (lint y formato) |
| Infra | Docker, Docker Compose, GitHub Actions |

## Correrlo

Requisitos: Docker y Docker Compose.

```bash
cp .env.example .env          # cambia contraseñas y JWT_SECRET
docker compose up --build
```

- API: http://localhost:8000
- Documentación interactiva (Swagger): http://localhost:8000/docs
- Alternativa (ReDoc): http://localhost:8000/redoc

Las migraciones se aplican solas al arrancar. Para crear el admin inicial con `ADMIN_EMAIL` y `ADMIN_PASSWORD` del `.env`:

```bash
docker compose exec api python -m scripts.create_admin
```

En `/docs` usa el botón **Authorize** con el email (campo `username`) y la contraseña.

## Roles y permisos

Las reglas viven en el backend (`app/routers/tickets.py`), no en el cliente.

| Acción | Usuario | Técnico | Admin |
| --- | --- | --- | --- |
| Crear ticket | ✅ | ✅ | ✅ |
| Ver tickets | Solo los suyos | Asignados a él + cola sin asignar | Todos |
| Editar título y descripción | Suyos, solo si están `open` | ❌ | ✅ |
| Cambiar estado y prioridad | ❌ | Solo asignados a él | ✅ |
| Tomar ticket de la cola | ❌ | ✅ (`POST /tickets/{id}/claim`) | ❌ |
| Asignar a un técnico | ❌ | ❌ | ✅ |
| Borrar ticket | ❌ | ❌ | ✅ |
| Cambiar roles / ver usuarios | ❌ | ❌ | ✅ |
| Métricas | ❌ | ❌ | ✅ |

Detalles de diseño:

- Un ticket que no puedes ver responde **404**, no 403, para no revelar que existe.
- El registro público ignora cualquier campo `role` (evita *mass assignment*).
- `PATCH` rechaza campos desconocidos y cada rol tiene su lista de campos editables.
- Estados: `open → in_progress → resolved → closed`, con reapertura `resolved → in_progress`. `closed` es final.
- Tomar un ticket usa un `UPDATE ... WHERE assigned_to_id IS NULL` para que dos técnicos no lo tomen a la vez.

## Modelo de datos

```mermaid
erDiagram
    users ||--o{ tickets : "crea (created_by_id)"
    users |o--o{ tickets : "atiende (assigned_to_id)"
    users ||--o{ comments : "escribe"
    tickets ||--o{ comments : "tiene"

    users {
        int id PK
        varchar email UK
        varchar full_name
        varchar hashed_password
        varchar role "user | technician | admin"
        bool is_active
        timestamptz created_at
    }
    tickets {
        int id PK
        varchar title
        text description
        varchar status "open | in_progress | resolved | closed"
        varchar priority "low | medium | high | urgent"
        int created_by_id FK
        int assigned_to_id FK "nullable"
        timestamptz created_at
        timestamptz updated_at
        timestamptz resolved_at "nullable"
    }
    comments {
        int id PK
        int ticket_id FK
        int author_id FK
        text body
        timestamptz created_at
    }
```

Los valores de `role`, `status` y `priority` se validan con `CHECK` en la base, y hay índices en las llaves foráneas y en `(status, priority)`. El esquema está en `alembic/versions/0001_initial_schema.py`.

## SQL escrito a mano

`GET /metrics/tickets` (`app/routers/metrics.py`) usa SQL explícito en lugar del ORM:

```sql
SELECT
    u.id AS technician_id,
    u.full_name,
    COUNT(t.id) FILTER (WHERE t.status IN ('open', 'in_progress')) AS open_tickets,
    COUNT(t.id) FILTER (WHERE t.status IN ('resolved', 'closed'))  AS resolved_tickets,
    ROUND((AVG(EXTRACT(EPOCH FROM (t.resolved_at - t.created_at)) / 3600)
        FILTER (WHERE t.resolved_at IS NOT NULL))::numeric, 2)::float AS avg_resolution_hours
FROM users u
LEFT JOIN tickets t ON t.assigned_to_id = u.id
WHERE u.role = 'technician' AND u.is_active
GROUP BY u.id, u.full_name
ORDER BY open_tickets DESC, u.full_name;
```

Devuelve el conteo de tickets por estado y prioridad (`GROUP BY`) y la carga de cada técnico con su tiempo promedio de resolución (`LEFT JOIN` + `FILTER`), incluyendo técnicos sin tickets.

## Endpoints

| Método | Ruta | Descripción |
| --- | --- | --- |
| POST | `/auth/register` | Registro (siempre rol `user`) |
| POST | `/auth/token` | Login OAuth2, devuelve JWT |
| GET | `/users/me` | Usuario actual |
| GET | `/users` | Lista de usuarios (admin) |
| PATCH | `/users/{id}/role` | Cambiar rol (admin) |
| POST | `/tickets` | Crear ticket |
| GET | `/tickets` | Listar con filtros `status`, `priority` y paginación `limit`/`offset` |
| GET | `/tickets/{id}` | Detalle |
| PATCH | `/tickets/{id}` | Editar según rol |
| POST | `/tickets/{id}/claim` | Técnico toma un ticket de la cola |
| PUT | `/tickets/{id}/assignment` | Admin asigna o desasigna |
| DELETE | `/tickets/{id}` | Borrar (admin) |
| GET/POST | `/tickets/{id}/comments` | Comentarios |
| GET | `/metrics/tickets` | Métricas en SQL (admin) |
| GET | `/health` | Salud de la API y la base |

## Desarrollo local sin Docker

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

export DATABASE_URL=postgresql+psycopg://USUARIO:CONTRASEÑA@localhost:5432/tickets
export JWT_SECRET=$(python -c "import secrets; print(secrets.token_urlsafe(48))")
alembic upgrade head
uvicorn app.main:app --reload
```

## Pruebas

Las pruebas corren contra un PostgreSQL real (no SQLite), aplicando las migraciones de Alembic al inicio. Cubren autenticación, cada regla de permisos, transiciones de estado, paginación y las métricas.

```bash
createdb tickets_test
export TEST_DATABASE_URL=postgresql+psycopg://USUARIO:CONTRASEÑA@localhost:5432/tickets_test
pytest
ruff check . && ruff format --check .
```

## CI

`.github/workflows/ci.yml` corre en cada pull request y en cada push a `main`:

1. **lint**: `ruff check` y `ruff format --check`
2. **test**: `pytest` con un servicio de PostgreSQL 17
3. **docker**: construye la imagen

## Estructura

```
app/
  main.py          # app FastAPI y /health
  config.py        # variables de entorno (pydantic-settings)
  db.py            # engine y sesión
  models.py        # tablas SQLAlchemy
  schemas.py       # modelos Pydantic de entrada y salida
  security.py      # JWT y hash de contraseñas
  deps.py          # usuario actual y verificación de roles
  routers/         # auth, users, tickets, metrics
alembic/           # migraciones
scripts/           # create_admin y start.sh (arranque del contenedor)
render.yaml        # despliegue en Render
tests/             # pytest
```

## Despliegue (gratis)

La API corre en **Render** (plan Free, desde el `Dockerfile`) y la base en **Neon** (Postgres Free). Se usa Neon porque el Postgres gratis de Render expira a los 30 días; el de Neon no.

Lo que ya hace el repo:

- `render.yaml`: Blueprint con el servicio web, `/health` como health check y las variables de entorno.
- `scripts/start.sh`: aplica las migraciones, crea el admin si existen `ADMIN_EMAIL` y `ADMIN_PASSWORD`, y arranca uvicorn en `$PORT`.
- `app/config.py`: acepta la URL de Neon tal cual (`postgresql://...`) y la cambia al driver psycopg.

Pasos:

1. En [Neon](https://neon.com) crea un proyecto (Postgres 17, región AWS US East 1) y copia la cadena de conexión **directa** (sin "pooled").
2. En [Render](https://render.com) elige **New > Blueprint** y conecta este repo. Render lee `render.yaml`.
3. Llena las variables que pide: `DATABASE_URL` (la de Neon), `ADMIN_EMAIL` y `ADMIN_PASSWORD`. `JWT_SECRET` la genera Render.
4. Al terminar el deploy, abre `https://<tu-servicio>.onrender.com/docs`.

Límites del plan Free: la API se duerme tras 15 minutos sin tráfico y la primera petición tarda cerca de un minuto en despertarla. Neon suspende la base tras 5 minutos sin uso y despierta sola.

Con `autoDeployTrigger: checksPass`, cada push a `main` se despliega solo si el CI pasa.

## Siguientes pasos

- Frontend en React + Vite que consuma esta API, desplegado en Vercel.
- Refresh tokens y rate limiting en el login.
