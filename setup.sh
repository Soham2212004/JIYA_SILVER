#!/usr/bin/env bash
# ============================================================================
# Jiya Silver Jewels — one-shot project setup
#   Frontend: React   Backend: Django + DRF   DB: PostgreSQL
#   Each service runs in its own Docker container, wired with docker-compose.
#
# Usage:
#   chmod +x setup.sh
#   ./setup.sh
#
# Run it from the project root (e.g. ~/Desktop/JIYA_SILVER/JIYA_SILVER)
# ============================================================================

set -euo pipefail

PROJECT_ROOT="$(pwd)"
BACKEND_DIR="$PROJECT_ROOT/backend"
FRONTEND_DIR="$PROJECT_ROOT/frontend"

echo "==> Setting up Jiya Silver Jewels in: $PROJECT_ROOT"

# ---------------------------------------------------------------------------
# 0. Sanity checks
# ---------------------------------------------------------------------------
if ! command -v docker &> /dev/null; then
  echo "ERROR: Docker is not installed or not on PATH. Install Docker first."
  exit 1
fi

if docker compose version &> /dev/null; then
  DC="docker compose"
elif command -v docker-compose &> /dev/null; then
  DC="docker-compose"
else
  echo "ERROR: Neither 'docker compose' nor 'docker-compose' found."
  exit 1
fi

mkdir -p "$BACKEND_DIR" "$FRONTEND_DIR"

# ---------------------------------------------------------------------------
# 1. .env (shared secrets/config for docker-compose)
# ---------------------------------------------------------------------------
if [ ! -f "$PROJECT_ROOT/.env" ]; then
  cat > "$PROJECT_ROOT/.env" <<'EOF'
POSTGRES_DB=jiya_silver
POSTGRES_USER=jiya_user
POSTGRES_PASSWORD=jiya_pass
POSTGRES_HOST=db
POSTGRES_PORT=5432

DJANGO_SECRET_KEY=change-me-in-production
DJANGO_DEBUG=1
EOF
  echo "==> Created .env"
fi

# ---------------------------------------------------------------------------
# 2. Scaffold Django backend (only if empty)
# ---------------------------------------------------------------------------
if [ ! -f "$BACKEND_DIR/manage.py" ]; then
  echo "==> Scaffolding Django project (this runs once, inside a temp container)..."
  docker run --rm -v "$BACKEND_DIR:/app" -w /app python:3.11-slim bash -c "
    pip install --quiet django djangorestframework psycopg2-binary django-cors-headers &&
    django-admin startproject jiya_silver . &&
    python manage.py startapp jewels
  "

  # Files above were created as root (docker default) — hand them back to you
  docker run --rm -v "$BACKEND_DIR:/app" alpine chown -R "$(id -u):$(id -g)" /app
else
  echo "==> backend/manage.py already exists, skipping Django scaffold."
fi

# Always (re)write requirements.txt so it's current even on a re-run
cat > "$BACKEND_DIR/requirements.txt" <<'EOF'
Django>=4.2,<5.0
djangorestframework
psycopg2-binary
django-cors-headers
gunicorn
Pillow
reportlab
EOF

# Patch settings.py (Postgres DB, installed apps, CORS, allowed hosts) — only once
SETTINGS_FILE="$BACKEND_DIR/jiya_silver/settings.py"
if [ -f "$SETTINGS_FILE" ] && ! grep -q "corsheaders" "$SETTINGS_FILE"; then
  python3 - "$SETTINGS_FILE" <<'PYEOF'
import re, sys
path = sys.argv[1]
s = open(path).read()

s = s.replace(
    "INSTALLED_APPS = [",
    "INSTALLED_APPS = [\n    'rest_framework',\n    'corsheaders',\n    'jewels',"
)

s = s.replace(
    "MIDDLEWARE = [",
    "MIDDLEWARE = [\n    'corsheaders.middleware.CorsMiddleware',"
)

s = re.sub(
    r"DATABASES = \{.*?\n\}\n",
    (
        "DATABASES = {\n"
        "    'default': {\n"
        "        'ENGINE': 'django.db.backends.postgresql',\n"
        "        'NAME': os.environ.get('POSTGRES_DB', 'jiya_silver'),\n"
        "        'USER': os.environ.get('POSTGRES_USER', 'jiya_user'),\n"
        "        'PASSWORD': os.environ.get('POSTGRES_PASSWORD', 'jiya_pass'),\n"
        "        'HOST': os.environ.get('POSTGRES_HOST', 'db'),\n"
        "        'PORT': os.environ.get('POSTGRES_PORT', '5432'),\n"
        "    }\n"
        "}\n"
    ),
    s,
    flags=re.DOTALL,
)

s = s.replace("ALLOWED_HOSTS = []", "ALLOWED_HOSTS = ['*']")

if "import os" not in s:
    s = "import os\n" + s

if "CORS_ALLOW_ALL_ORIGINS" not in s:
    s += "\nCORS_ALLOW_ALL_ORIGINS = True\n"

open(path, "w").write(s)
PYEOF
  echo "==> Patched settings.py for Postgres/DRF/CORS."
fi

# Always (re)write the backend Dockerfile so it exists even after a partial prior run
cat > "$BACKEND_DIR/Dockerfile" <<'EOF'
FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq-dev gcc && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 8000

CMD ["python", "manage.py", "runserver", "0.0.0.0:8000"]
EOF

echo "==> Django backend ready."

# ---------------------------------------------------------------------------
# 3. Scaffold React frontend (only if empty)
# ---------------------------------------------------------------------------
if [ ! -f "$FRONTEND_DIR/package.json" ]; then
  echo "==> Scaffolding React app (this runs once, inside a temp container — may take a few minutes)..."
  docker run --rm -v "$FRONTEND_DIR:/app" -w /app node:20 bash -c "
    npx --yes create-react-app . --template cra-template
  "

  # Files above were created as root (docker default) — hand them back to you
  docker run --rm -v "$FRONTEND_DIR:/app" alpine chown -R "$(id -u):$(id -g)" /app
else
  echo "==> frontend/package.json already exists, skipping React scaffold."
fi

# Always (re)write the frontend Dockerfile so it exists even after a partial prior run
cat > "$FRONTEND_DIR/Dockerfile" <<'EOF'
FROM node:20

WORKDIR /app

COPY package*.json ./
RUN npm install

COPY . .

EXPOSE 3000

ENV CHOKIDAR_USEPOLLING=true
ENV WDS_SOCKET_PORT=0

CMD ["npm", "start"]
EOF

echo "==> React frontend ready."

# ---------------------------------------------------------------------------
# 4. docker-compose.yml
# ---------------------------------------------------------------------------
cat > "$PROJECT_ROOT/docker-compose.yml" <<'EOF'
services:
  db:
    image: postgres:15
    container_name: jiya_silver_db
    restart: unless-stopped
    env_file: .env
    environment:
      POSTGRES_DB: ${POSTGRES_DB}
      POSTGRES_USER: ${POSTGRES_USER}
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD}
    volumes:
      - jiya_silver_pgdata:/var/lib/postgresql/data
    ports:
      - "5434:5432"   # host:container — 5434 avoids clashing with other Postgres instances on this machine
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U ${POSTGRES_USER} -d ${POSTGRES_DB}"]
      interval: 5s
      timeout: 5s
      retries: 10

  backend:
    build: ./backend
    container_name: jiya_silver_backend
    restart: unless-stopped
    env_file: .env
    volumes:
      - ./backend:/app
    ports:
      - "8010:8000"   # host:container — 8010 avoids clashing with other backends on this machine
    depends_on:
      db:
        condition: service_healthy

  frontend:
    build: ./frontend
    container_name: jiya_silver_frontend
    restart: unless-stopped
    volumes:
      - ./frontend:/app
      - /app/node_modules
    ports:
      - "3001:3000"
    depends_on:
      - backend

volumes:
  jiya_silver_pgdata:
EOF

echo "==> docker-compose.yml written."

# ---------------------------------------------------------------------------
# 5. Build and start everything
# ---------------------------------------------------------------------------
echo "==> Building images (first run can take a while)..."
$DC up -d --build

echo "==> Waiting for the database to be ready..."
until $DC exec -T db pg_isready -U "$(grep POSTGRES_USER .env | cut -d= -f2)" &> /dev/null; do
  sleep 2
done

echo "==> Running Django migrations..."
$DC exec -T backend python manage.py migrate

echo "==> Ensuring default admin user exists..."
cat <<'PYEOF' | $DC exec -T backend python manage.py shell
from django.contrib.auth import get_user_model
User = get_user_model()
email = "admin@jiya.com"
password = "1234"
if User.objects.filter(email=email).exists():
    print("Admin user already exists, skipping.")
else:
    User.objects.create_superuser(username="admin", email=email, password=password)
    print("Admin user created.")
PYEOF

echo ""
echo "============================================================"
echo " Jiya Silver Jewels is up!"
echo "   Frontend : http://localhost:3001"
echo "   Backend  : http://localhost:8010"
echo "   Postgres : localhost:5434 (db: jiya_silver)   # container's internal ports stay 8000/5432"
echo "   Admin    : http://localhost:8010/admin  (admin@jiya.com / 1234)"
echo ""
echo " Useful commands:"
echo "   $DC logs -f              # tail all logs"
echo "   $DC exec backend bash    # shell into Django container"
echo "   $DC down                 # stop everything"
echo "============================================================"