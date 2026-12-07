#!/usr/bin/env bash

set -Eeuo pipefail
umask 077

# ==================================================
# AURA - PostgreSQL Backup
# Compatible with Render, Neon and PostgreSQL servers
# ==================================================

BACKUP_DIR="$HOME/aura-backups"
TEMP_DIR=""

cleanup() {
    if [[ -n "$TEMP_DIR" && -d "$TEMP_DIR" ]]; then
        rm -rf -- "$TEMP_DIR"
    fi
}

trap cleanup EXIT
trap 'echo "ERROR: El respaldo no se completo correctamente." >&2' ERR
trap 'exit 130' INT
trap 'exit 143' TERM

echo "=========================================="
echo " AURA - Respaldo PostgreSQL"
echo "=========================================="

# 1. Validate required tools

for tool in pg_dump pg_restore sha256sum mktemp; do
    if ! command -v "$tool" >/dev/null 2>&1; then
        echo "ERROR: Herramienta no instalada: $tool"
        exit 1
    fi
done

# 2. Prepare private backup directory

mkdir -p "$BACKUP_DIR"
chmod 700 "$BACKUP_DIR"

# 3. Request connection information

read -rp "Host PostgreSQL: " DB_HOST
read -rp "Puerto [5432]: " DB_PORT
read -rp "Nombre de la base de datos: " DB_NAME
read -rp "Usuario PostgreSQL: " DB_USER

DB_PORT="${DB_PORT:-5432}"

if [[ -z "$DB_HOST" || -z "$DB_NAME" || -z "$DB_USER" ]]; then
    echo "ERROR: Host, base de datos y usuario son obligatorios."
    exit 1
fi

if [[ ! "$DB_PORT" =~ ^[0-9]{1,5}$ ]] ||
   (( 10#$DB_PORT < 1 || 10#$DB_PORT > 65535 )); then
    echo "ERROR: Puerto invalido."
    exit 1
fi

# 4. Configure secure PostgreSQL connection

unset PGPASSWORD PGPASSFILE PGSERVICE PGSERVICEFILE

export PGHOST="$DB_HOST"
export PGPORT="$DB_PORT"
export PGDATABASE="$DB_NAME"
export PGUSER="$DB_USER"
export PGSSLMODE="verify-full"
export PGSSLROOTCERT="/etc/ssl/certs/ca-certificates.crt"
export PGCONNECT_TIMEOUT="15"

if [[ ! -r "$PGSSLROOTCERT" ]]; then
    echo "ERROR: No se encontraron los certificados TLS."
    exit 1
fi

# 5. Prepare temporary backup files

TIMESTAMP="$(date +%Y%m%d_%H%M%S)"
TEMP_DIR="$(mktemp -d "$BACKUP_DIR/.pending.XXXXXXXX")"
BACKUP_NAME="aura_postgres_${TIMESTAMP}_${TEMP_DIR##*.}.dump"

echo ""
echo "Servidor: $DB_HOST"
echo "Base de datos: $DB_NAME"
echo "Usuario: $DB_USER"
echo "Directorio destino: $BACKUP_DIR"
echo ""

read -rp "Escribe CONFIRMAR para iniciar: " CONFIRMATION

if [[ "$CONFIRMATION" != "CONFIRMAR" ]]; then
    echo "Operacion cancelada."
    exit 0
fi

# 6. Generate PostgreSQL backup

echo ""
echo "[1/4] Generando respaldo PostgreSQL..."

pg_dump \
    --password \
    --format=custom \
    --no-owner \
    --no-privileges \
    --verbose \
    --file="$TEMP_DIR/$BACKUP_NAME"

test -s "$TEMP_DIR/$BACKUP_NAME"

# 7. Validate archive readability

echo ""
echo "[2/4] Validando contenido del respaldo..."

pg_restore --list "$TEMP_DIR/$BACKUP_NAME" \
    > "$TEMP_DIR/archive.list"

pg_restore \
    --no-owner \
    --no-privileges \
    --file=/dev/null \
    "$TEMP_DIR/$BACKUP_NAME"

# 8. Generate and verify SHA-256 checksum

echo ""
echo "[3/4] Generando y verificando checksum..."

(
    cd "$TEMP_DIR"

    sha256sum "$BACKUP_NAME" > "$BACKUP_NAME.sha256"

    sha256sum --check "$BACKUP_NAME.sha256"
)

# 9. Publish verified backup

echo ""
echo "[4/4] Guardando respaldo verificado..."

mv -- "$TEMP_DIR/$BACKUP_NAME" "$BACKUP_DIR/"
mv -- "$TEMP_DIR/$BACKUP_NAME.sha256" "$BACKUP_DIR/"

chmod 600 "$BACKUP_DIR/$BACKUP_NAME"
chmod 600 "$BACKUP_DIR/$BACKUP_NAME.sha256"

echo ""
echo "=========================================="
echo " RESPALDO COMPLETADO CORRECTAMENTE"
echo "=========================================="

ls -lh \
    "$BACKUP_DIR/$BACKUP_NAME" \
    "$BACKUP_DIR/$BACKUP_NAME.sha256"

echo ""
echo "Archivo: $BACKUP_DIR/$BACKUP_NAME"
echo "Checksum: $BACKUP_DIR/$BACKUP_NAME.sha256"
echo ""
echo "OK: Respaldo PostgreSQL generado y verificado."