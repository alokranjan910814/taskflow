# TaskFlow

AI-powered task management platform built with FastAPI, SQLAlchemy, and vanilla JavaScript.

---

## Project structure

```
taskflow/
├── backend/
│   ├── main.py            # FastAPI app entry point — registers routers + auth
│   ├── database.py        # SQLAlchemy engine, SessionLocal, Base, create_tables()
│   ├── models.py          # ORM models: User, Project, ProjectMember, Task, Comment
│   ├── schemas.py         # Pydantic request/response models + validators
│   ├── crud.py            # All database operations incl. SQL-aggregate stats
│   ├── dependencies.py    # Reusable FastAPI Depends: get_db, JWT auth, guards
│   ├── middleware.py      # RequestLoggingMiddleware, RateLimitMiddleware, CORS
│   ├── algorithms.py      # Priority scoring, workload balancing, velocity
│   ├── ai_parser.py       # OpenAI helpers: summarise, parse, suggest
│   └── routes/
│       ├── __init__.py
│       ├── users.py       # /users
│       ├── projects.py    # /projects  (incl. /stats SQL-aggregate endpoint)
│       ├── tasks.py       # /projects/{id}/tasks, /tasks
│       └── quick_add.py   # /quick-add  (AI-powered one-shot task creation)
├── frontend/
│   ├── index.html         # Single-page app shell
│   ├── styles.css         # Dark theme, box model, sticky header, breakpoints
│   └── script.js          # Fetch API wiring, createElement rendering, cache
├── requirements.txt
└── README.md
```

---

## Running locally (two-process, recommended)

This is the documented run method. One terminal runs the backend; a second serves
the frontend statically. Both must be running at the same time.

### Prerequisites

- Python 3.11 or newer
- A terminal (PowerShell on Windows is fine)
- VS Code with the **Live Server** extension (port 5500) — or any static file
  server of your choice on port 5500

---

### Step 1 — clone and create a virtual environment

```powershell
git clone <repo-url>
cd taskflow

python -m venv .venv
.venv\Scripts\Activate.ps1      # PowerShell
# or:  source .venv/bin/activate  # bash / macOS / Linux
```

---

### Step 2 — install dependencies

```powershell
pip install -r requirements.txt
```

---

### Step 3 — create a `.env` file

Create `backend/.env` (or copy the example below). All fields are required for a
working installation; `OPENAI_API_KEY` is only needed for the AI endpoints.

```env
# backend/.env
SECRET_KEY=replace-with-a-long-random-string
ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=60
DATABASE_URL=sqlite:///./taskflow.db
OPENAI_API_KEY=sk-...        # optional — only needed for AI summarise / parse
OPENAI_MODEL=gpt-4o-mini     # optional — defaults to gpt-4o-mini
HOST=0.0.0.0
PORT=8000
```

---

### Step 4 — start the backend

Open **Terminal 1** and run:

```powershell
cd taskflow/backend
uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

Expected output on first run:

```
INFO  taskflow  Starting TaskFlow — creating database tables…
INFO  taskflow  Database ready.
INFO  uvicorn   Application startup complete.
```

The API is now live at `http://127.0.0.1:8000`.  
Interactive docs: `http://127.0.0.1:8000/docs`

---

### Step 5 — serve the frontend

Open **Terminal 2** and serve `frontend/` on port 5500.

**Option A — VS Code Live Server (recommended)**

1. Open the `taskflow` folder in VS Code.
2. Right-click `frontend/index.html` → **Open with Live Server**.
   Live Server starts on `http://127.0.0.1:5500` by default.

**Option B — Python built-in HTTP server**

```powershell
cd taskflow/frontend
python -m http.server 5500
```

Then open `http://127.0.0.1:5500` in your browser.

**Option C — Node `serve`**

```powershell
npx serve frontend -l 5500
```

---

### Step 6 — open the dashboard

Navigate to `http://127.0.0.1:5500` in your browser.

The frontend's Fetch API calls target `http://127.0.0.1:8000` (set in
`frontend/script.js` as `const API = 'http://127.0.0.1:8000'`).  
The backend's CORS configuration explicitly allows `http://127.0.0.1:5500`
(configured in `backend/middleware.py` → `add_cors_middleware()`).

---

## Database schema

Three core tables with the foreign-key chain:

```
users  ──(1:N)──  projects  ──(1:N)──  tasks
```

### Table: `users`

| Column            | Type           | Constraints                        |
|-------------------|----------------|------------------------------------|
| `id`              | INTEGER        | PRIMARY KEY, AUTO INCREMENT        |
| `username`        | VARCHAR(50)    | NOT NULL, UNIQUE, INDEX            |
| `email`           | VARCHAR(120)   | NOT NULL, UNIQUE, INDEX            |
| `hashed_password` | VARCHAR(255)   | NOT NULL                           |
| `full_name`       | VARCHAR(100)   | NULL                               |
| `is_active`       | BOOLEAN        | NOT NULL, DEFAULT true             |
| `is_superuser`    | BOOLEAN        | NOT NULL, DEFAULT false            |
| `created_at`      | DATETIME       | server default NOW()               |
| `updated_at`      | DATETIME       | auto-updated on row change         |

### Table: `projects`

| Column        | Type         | Constraints                                   |
|---------------|--------------|-----------------------------------------------|
| `id`          | INTEGER      | PRIMARY KEY, AUTO INCREMENT                   |
| `title`       | VARCHAR(200) | NOT NULL                                      |
| `description` | TEXT         | NULL                                          |
| `is_active`   | BOOLEAN      | NOT NULL, DEFAULT true                        |
| `owner_id`    | INTEGER      | NOT NULL, FOREIGN KEY → `users.id`            |
| `created_at`  | DATETIME     | server default NOW()                          |
| `updated_at`  | DATETIME     | auto-updated on row change                    |

### Table: `tasks`

| Column            | Type                          | Constraints                                         |
|-------------------|-------------------------------|-----------------------------------------------------|
| `id`              | INTEGER                       | PRIMARY KEY, AUTO INCREMENT                         |
| `title`           | VARCHAR(300)                  | NOT NULL                                            |
| `description`     | TEXT                          | NULL                                                |
| `status`          | ENUM(todo,in_progress,review,done) | NOT NULL, DEFAULT 'todo'                       |
| `priority`        | ENUM(low,medium,high)         | NOT NULL, DEFAULT 'medium' — exactly 3 values       |
| `priority_score`  | FLOAT                         | DEFAULT 0.0 — computed by algorithms.py             |
| `due_date`        | VARCHAR(100)                  | NULL — plain text; accepts "2025-08-15" or "next friday" |
| `estimated_hours` | FLOAT                         | NULL                                                |
| `actual_hours`    | FLOAT                         | NULL                                                |
| `tags`            | VARCHAR(500)                  | NULL — comma-separated                              |
| `ai_summary`      | TEXT                          | NULL — written by AI summarise endpoint             |
| `project_id`      | INTEGER                       | NOT NULL, FOREIGN KEY → `projects.id`               |
| `creator_id`      | INTEGER                       | NOT NULL, FOREIGN KEY → `users.id`                  |
| `assignee_id`     | INTEGER                       | NULL, FOREIGN KEY → `users.id`                      |
| `parent_task_id`  | INTEGER                       | NULL, FOREIGN KEY → `tasks.id` (self-referential)   |
| `created_at`      | DATETIME                      | server default NOW()                                |
| `updated_at`      | DATETIME                      | auto-updated on row change                          |
| `completed_at`    | DATETIME                      | NULL — written when status → done                   |

### Supporting tables

**`project_members`** — join table linking users to projects with a role
(`owner` / `admin` / `member`). Has FK → `projects.id` and FK → `users.id`.

**`comments`** — belongs to a task (FK → `tasks.id`) and an author (FK → `users.id`).

### SQLAlchemy relationship summary

```python
User.owned_projects   ←back_populates→  Project.owner
Project.tasks         ←back_populates→  Task.project
Project.members       ←back_populates→  ProjectMember.project
User.memberships      ←back_populates→  ProjectMember.user
User.assigned_tasks   ←back_populates→  Task.assignee
User.created_tasks    ←back_populates→  Task.creator
Task.comments         ←back_populates→  Comment.task
Task.subtasks         (self-referential via parent_task_id)
```

---

## API endpoints

### Auth

| Method | Path              | Description                      | Success | Failure     |
|--------|-------------------|----------------------------------|---------|-------------|
| POST   | `/auth/register`  | Register new user                | 201     | 400 (dup)   |
| POST   | `/auth/login`     | Login → JWT bearer token         | 200     | 401         |

### Users

| Method | Path            | Description               | Success | Failure     |
|--------|-----------------|---------------------------|---------|-------------|
| GET    | `/users/me`     | Current user profile      | 200     | 401         |
| PATCH  | `/users/me`     | Update own profile        | 200     | 422         |
| GET    | `/users`        | List all users (admin)    | 200     | 403         |
| GET    | `/users/{id}`   | Get user by ID            | 200     | 404         |

### Projects

| Method | Path                          | Description                        | Success | Failure     |
|--------|-------------------------------|------------------------------------|---------|-------------|
| GET    | `/projects`                   | List my projects                   | 200     | 401         |
| POST   | `/projects`                   | Create project                     | 201     | 422         |
| GET    | `/projects/{id}`              | Project detail                     | 200     | 404         |
| PATCH  | `/projects/{id}`              | Update project                     | 200     | 403 / 422   |
| DELETE | `/projects/{id}`              | Delete project                     | 204     | 403 / 404   |
| GET    | `/projects/{id}/stats`        | SQL-aggregate task stats           | 200     | 404         |
| GET    | `/projects/{id}/analytics`    | Cycle-time / velocity              | 200     | 404         |
| GET    | `/projects/{id}/members`      | List members                       | 200     | 404         |
| POST   | `/projects/{id}/members`      | Add member                         | 201     | 404 / 403   |
| DELETE | `/projects/{id}/members/{uid}`| Remove member                      | 204     | 404 / 403   |

### Tasks (full CRUD)

| Method | Path                             | Description                    | Success | Failure       |
|--------|----------------------------------|--------------------------------|---------|---------------|
| GET    | `/projects/{id}/tasks`           | List tasks (paginated+filtered)| 200     | 404 / 422     |
| POST   | `/projects/{id}/tasks`           | Create task                    | 201     | 422 / 404     |
| GET    | `/tasks/{id}`                    | Task detail                    | 200     | 404           |
| PATCH  | `/tasks/{id}`                    | Update task                    | 200     | 404 / 422     |
| DELETE | `/tasks/{id}`                    | Delete task                    | 204     | 404           |
| POST   | `/tasks/{id}/summarise`          | AI: generate summary           | 200     | 404           |
| GET    | `/tasks/{id}/subtasks/suggest`   | AI: suggest subtasks           | 200     | 404           |
| POST   | `/tasks/{id}/subtasks`           | Create subtask                 | 201     | 404 / 422     |
| GET    | `/tasks/{id}/priority-explanation`| AI: explain score             | 200     | 404           |

### Comments

| Method | Path                                  | Description      | Success | Failure   |
|--------|---------------------------------------|------------------|---------|-----------|
| GET    | `/tasks/{id}/comments`                | List comments    | 200     | 404       |
| POST   | `/tasks/{id}/comments`                | Add comment      | 201     | 422 / 404 |
| DELETE | `/tasks/{id}/comments/{cid}`          | Delete comment   | 204     | 404 / 403 |

### Quick Add (AI)

| Method | Path                        | Description                    | Success | Failure |
|--------|-----------------------------|--------------------------------|---------|---------|
| POST   | `/quick-add/parse`          | Parse text → fields (no write) | 200     | 422     |
| POST   | `/quick-add/create`         | Parse + create in one shot     | 201     | 404     |
| POST   | `/quick-add/bulk-create`    | Bulk create from text list     | 201     | 422     |
| GET    | `/quick-add/suggest-priority`| AI priority recommendation    | 200     | —       |

---

## Testing the API with curl

Register and log in:

```bash
# Register
curl -X POST http://127.0.0.1:8000/auth/register \
  -H "Content-Type: application/json" \
  -d '{"username":"alice","email":"alice@example.com","password":"secret123"}'

# Login — get a token
curl -X POST http://127.0.0.1:8000/auth/login \
  -d "username=alice&password=secret123"
# → {"access_token":"<TOKEN>","token_type":"bearer"}

export TOKEN=<paste token here>
```

Create a project and two tasks (shows different task counts for the stats endpoint):

```bash
# Create project
curl -X POST http://127.0.0.1:8000/projects \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"title":"Alpha","description":"First project"}'
# → {"id":1, ...}

# Create tasks
curl -X POST "http://127.0.0.1:8000/projects/1/tasks" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"title":"Task one","priority":"high","project_id":1}'

curl -X POST "http://127.0.0.1:8000/projects/1/tasks" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"title":"Task two","priority":"low","project_id":1}'

# Stats — aggregated in SQL, not Python
curl http://127.0.0.1:8000/projects/1/stats \
  -H "Authorization: Bearer $TOKEN"
# → {"project_id":1,"total_tasks":2,"by_status":[{"status":"todo","count":2}]}
```

Failure cases:

```bash
# 422 — blank title (Pydantic validator)
curl -X POST "http://127.0.0.1:8000/projects/1/tasks" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"title":"   ","priority":"medium","project_id":1}'
# → 422 Unprocessable Entity

# 404 — task does not exist
curl http://127.0.0.1:8000/tasks/99999 \
  -H "Authorization: Bearer $TOKEN"
# → {"detail":"Task not found"}

# 401 — no token
curl http://127.0.0.1:8000/projects
# → {"detail":"Not authenticated"}
```

---

## Design decisions

### `due_date` as plain text

`tasks.due_date` is `VARCHAR(100)` rather than a `DATETIME` column. This
intentionally allows both ISO dates (`"2025-08-15"`) and natural-language phrases
(`"next friday"`, `"end of sprint"`) to be stored without coercion. The AI parser
accepts either form; the frontend displays the raw string when it cannot be parsed
as a date.

### Priority restricted to `low / medium / high`

The database column uses `SAEnum("low", "medium", "high")` — exactly three values.
The Pydantic schema uses `Literal["low", "medium", "high"]`, which means any other
value is rejected with HTTP 422 before the query runs.

### localStorage as a real-data cache

`script.js` calls `JSON.stringify(tasks)` into `localStorage` every time the task
list changes (add / edit / delete / fresh fetch). On page load, `JSON.parse` reads
the cached copy and renders it immediately, so the list is never blank while the
backend request is in flight. The live fetch then overwrites the cache with fresh
data. localStorage is a cache of real backend data — it is never the source of truth.

### Reused dependency function

`get_db` (in `dependencies.py`) is a FastAPI `Depends` generator that opens and
closes a SQLAlchemy session. It appears in the signatures of every endpoint that
touches the database — across `routes/tasks.py`, `routes/projects.py`,
`routes/users.py`, `routes/quick_add.py`, and `main.py`. The logic is written once.

### Request logging middleware

`RequestLoggingMiddleware` (in `middleware.py`) logs every request to the console:

```
2026-08-02 12:34:56  INFO  taskflow  [a1b2c3d4] POST /projects/1/tasks → 201  (12.3 ms)
```

The log line includes a short request ID, the HTTP method, the path, the response
status code, and the processing time in milliseconds.

### CORS

`add_cors_middleware()` (in `middleware.py`) explicitly lists 8 allowed origins
covering `localhost` and `127.0.0.1` on ports 5500 (Live Server), 5173 (Vite),
3000 (CRA), and 8080. Methods and headers are also listed explicitly — no wildcard.

---

## Acceptance criteria

| # | Criterion | Where to verify |
|---|-----------|-----------------|
| 1 | Running `uvicorn main:app --reload` from `backend/` starts with no errors | Terminal 1 output |
| 2 | Three tables exist with stated PKs, FKs, and constraints | Schema table above; `models.py` |
| 3 | All task CRUD + project/user create+list return correct status codes | curl examples above; `/docs` |
| 4 | Stats endpoint reflects current row counts across two projects | `GET /projects/{id}/stats` |
| 5 | `get_db` appears in ≥ 2 endpoint signatures | `dependencies.py`; all route files |
| 6 | Middleware log line visible on every request | Terminal 1 while making requests |
| 7 | CORS names explicit origin matching frontend's actual origin | `middleware.py` → `add_cors_middleware()` |
| 8 | Dashboard loads tasks from backend; add/edit/delete update DB without page reload | Open `http://127.0.0.1:5500` |
| 9 | Submitting empty title shows validation message; no task created | Add-task form in project detail view |
| 10 | Reloading page shows same tasks as in backend database | Reload `http://127.0.0.1:5500` |
| 11 | Git history has ≥1 feature branch, ≥2 commits on it, merged to main | `git log --oneline --graph` |

---

## Environment variables reference

| Variable                    | Default                          | Required |
|-----------------------------|----------------------------------|----------|
| `SECRET_KEY`                | `changeme-super-secret-key`      | Yes — change for production |
| `ALGORITHM`                 | `HS256`                          | No       |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `60`                           | No       |
| `DATABASE_URL`              | `sqlite:///./taskflow.db`        | No       |
| `OPENAI_API_KEY`            | —                                | Only for AI endpoints |
| `OPENAI_MODEL`              | `gpt-4o-mini`                    | No       |
| `HOST`                      | `0.0.0.0`                        | No       |
| `PORT`                      | `8000`                           | No       |
