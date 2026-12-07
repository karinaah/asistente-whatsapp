#!/usr/bin/env bash

set -Eeuo pipefail
umask 077

# ==================================================
# AURA - Encrypted PostgreSQL Backup
# ==================================================

BACKUP_DIR="$HOME/aura-backups"
DESTINATION_DIR="${1:-/mnt/c/Users/USUARIO/OneDrive/AURA_Backups}"

TEMP_DIR=""
PUBLISH_TEMP=""

cleanup() {
    if [[ -n "$TEMP_DIR" && -d "$TEMP_DIR" ]]; then
        rm -rf -- "$TEMP_DIR"
    fi

    if [[ -n "$PUBLISH_TEMP" ]]; then
        rm -f -- "$PUBLISH_TEMP"
    fi
}

trap cleanup EXIT
trap 'echo "ERROR: El cifrado no se completo correctamente." >&2' ERR
trap 'exit 130' INT
trap 'exit 143' TERM

echo "=========================================="
echo " AURA - Cifrado de respaldo PostgreSQL"
echo "=========================================="

# 1. Validate required tools

for tool in gpg tar sha256sum mktemp cmp; do
    if ! command -v "$tool" >/dev/null 2>&1; then
        echo "ERROR: Herramienta no instalada: $tool"
        exit 1
    fi
done

if [[ ! -d "$BACKUP_DIR" ]]; then
    echo "ERROR: Directorio de respaldos no encontrado."
    exit 1
fi

if [[ ! -d "$DESTINATION_DIR" ]]; then
    echo "ERROR: Directorio de destino no encontrado."
    exit 1
fi

# 2. Select available backup

shopt -s nullglob

BACKUPS=("$BACKUP_DIR"/*.dump)

if (( ${#BACKUPS[@]} == 0 )); then
    echo "ERROR: No existen respaldos disponibles."
    exit 1
fi

echo ""
echo "Respaldos disponibles:"
echo ""

for i in "${!BACKUPS[@]}"; do
    echo "$((i + 1)). $(basename "${BACKUPS[$i]}")"
done

echo ""
read -rp "Selecciona el numero del respaldo: " SELECTION

if [[ ! "$SELECTION" =~ ^[1-9][0-9]{0,5}$ ]]; then
    echo "ERROR: Seleccion invalida."
    exit 1
fi

if (( SELECTION > ${#BACKUPS[@]} )); then
    echo "ERROR: Respaldo inexistente."
    exit 1
fi

BACKUP_FILE="${BACKUPS[$((SELECTION - 1))]}"
BACKUP_NAME="$(basename "$BACKUP_FILE")"
CHECKSUM_NAME="${BACKUP_NAME}.sha256"

ENCRYPTED_NAME="${BACKUP_NAME%.dump}.tar.gpg"

if [[ ! -f "$BACKUP_DIR/$CHECKSUM_NAME" ]]; then
    echo "ERROR: El respaldo no tiene checksum."
    exit 1
fi

if [[ -e "$DESTINATION_DIR/$ENCRYPTED_NAME" ]]; then
    echo "ERROR: Ya existe una copia cifrada."
    exit 1
fi

echo ""
echo "Respaldo: $BACKUP_NAME"
echo "Destino: $DESTINATION_DIR"
echo ""

read -rp "Escribe CONFIRMAR para continuar: " CONFIRMATION

if [[ "$CONFIRMATION" != "CONFIRMAR" ]]; then
    echo "Operacion cancelada."
    exit 0
fi

# 3. Verify original backup

echo ""
echo "[1/5] Verificando checksum original..."

(
    cd "$BACKUP_DIR"
    sha256sum --check "$CHECKSUM_NAME"
)

# 4. Package backup and checksum

TEMP_DIR="$(mktemp -d "$BACKUP_DIR/.encrypt.XXXXXXXX")"

echo ""
echo "[2/5] Empaquetando respaldo..."

tar \
    -cf "$TEMP_DIR/backup.tar" \
    -C "$BACKUP_DIR" \
    "$BACKUP_NAME" \
    "$CHECKSUM_NAME"

# 5. Encrypt package

echo ""
echo "[3/5] Cifrando respaldo con AES-256..."

export GPG_TTY="$(tty)"

gpg \
    --no-symkey-cache \
    --symmetric \
    --cipher-algo AES256 \
    --output "$TEMP_DIR/$ENCRYPTED_NAME" \
    "$TEMP_DIR/backup.tar"

test -s "$TEMP_DIR/$ENCRYPTED_NAME"

# 6. Verify decryption

echo ""
echo "[4/5] Verificando descifrado..."

gpg \
    --no-symkey-cache \
    --decrypt \
    --output "$TEMP_DIR/verified.tar" \
    "$TEMP_DIR/$ENCRYPTED_NAME"

cmp "$TEMP_DIR/backup.tar" "$TEMP_DIR/verified.tar"

mkdir "$TEMP_DIR/verified"

tar \
    -xf "$TEMP_DIR/verified.tar" \
    -C "$TEMP_DIR/verified"

(
    cd "$TEMP_DIR/verified"
    sha256sum --check "$CHECKSUM_NAME"
)

# 7. Publish encrypted backup

echo ""
echo "[5/5] Copiando respaldo cifrado a OneDrive..."

PUBLISH_TEMP="$(mktemp "$DESTINATION_DIR/.pending.XXXXXXXX")"

cp -- "$TEMP_DIR/$ENCRYPTED_NAME" "$PUBLISH_TEMP"

cmp "$TEMP_DIR/$ENCRYPTED_NAME" "$PUBLISH_TEMP"

mv -n -- "$PUBLISH_TEMP" "$DESTINATION_DIR/$ENCRYPTED_NAME"

if [[ -e "$PUBLISH_TEMP" ]]; then
    echo "ERROR: No se pudo publicar el respaldo."
    exit 1
fi

PUBLISH_TEMP=""

echo ""
echo "=========================================="
echo " CIFRADO COMPLETADO CORRECTAMENTE"
echo "=========================================="

ls -lh "$DESTINATION_DIR/$ENCRYPTED_NAME"

echo ""
echo "OK: Cifrado AES-256 validado."
echo "OK: Descifrado de prueba exitoso."
echo "OK: Integridad del respaldo confirmada."
echo "OK: Copia cifrada guardada en OneDrive."
echo ""
echo "Recuerda verificar la sincronizacion de OneDrive."