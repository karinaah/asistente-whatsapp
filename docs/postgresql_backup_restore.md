# AURA - Respaldo y restauración PostgreSQL

## 1. Objetivo

Garantizar la recuperación de los datos de AURA ante
fallas de infraestructura, vencimiento de servicios
gratuitos o migraciones entre proveedores PostgreSQL.

La estrategia prioriza herramientas gratuitas,
portabilidad y seguridad de la información.

## 2. Herramientas requeridas

- Windows 11.
- WSL con Ubuntu 24.04.
- PostgreSQL Client 17.
- PostgreSQL Server 17 para pruebas locales.
- GnuPG.
- GNU tar.
- SHA-256.
- OneDrive para almacenamiento de copias cifradas.

## 3. Estrategia de respaldos

Se mantienen dos copias:

1. Respaldo local en Ubuntu WSL.
2. Respaldo cifrado AES-256 en OneDrive.

Directorio local:

    ~/aura-backups

Directorio de copias cifradas:

    OneDrive/AURA_Backups

Los respaldos locales tienen permisos restringidos,
pero no están cifrados en reposo.

Los respaldos y credenciales no deben almacenarse
en GitHub.

## 4. Generación de respaldo PostgreSQL

Desde PowerShell, ubicado en la raíz del proyecto:

```powershell
wsl -d Ubuntu-24.04 -- bash scripts/backup_postgres.sh
```

El script solicita:

- Host PostgreSQL.
- Puerto.
- Nombre de la base de datos.
- Usuario.
- Confirmación de la operación.
- Contraseña PostgreSQL.

La contraseña se solicita interactivamente y no se
almacena en el código.

La conexión utiliza TLS con verify-full.

El script genera un archivo .dump en formato custom
y un archivo .dump.sha256.

También valida la lectura del respaldo mediante
pg_restore y verifica su checksum.

## 5. Cifrado y segunda copia

Ingresar a Ubuntu:

```powershell
wsl -d Ubuntu-24.04
```

Ejecutar desde la raíz del proyecto:

```bash
bash scripts/encrypt_backup.sh
```

Seleccionar el respaldo correspondiente y confirmar.

El script:

1. Verifica el checksum original.
2. Empaqueta el respaldo y su checksum.
3. Cifra el paquete mediante AES-256.
4. Realiza un descifrado de prueba.
5. Compara el contenido recuperado con el original.
6. Verifica nuevamente el checksum.
7. Copia el archivo cifrado a OneDrive.

La contraseña de cifrado debe mantenerse en un
gestor de contraseñas seguro y separado del respaldo.

Verificar manualmente que OneDrive haya sincronizado
el archivo en la nube.

## 6. Recuperación desde copia cifrada

Ingresar a Ubuntu y crear un directorio privado:

```bash
umask 077
RECOVERY_DIR="$(mktemp -d "$HOME/aura-recovery.XXXXXXXX")"
cd "$RECOVERY_DIR"
```

Descifrar el archivo correspondiente:

```bash
gpg --no-symkey-cache \
    --output backup.tar \
    --decrypt /ruta/al/respaldo.tar.gpg
```

Inspeccionar el contenido:

```bash
tar -tf backup.tar
```

Extraer el respaldo generado por AURA:

```bash
tar -xf backup.tar
```

Verificar el checksum:

```bash
sha256sum --check *.dump.sha256
```

Inspeccionar el archivo PostgreSQL:

```bash
pg_restore --list *.dump
```

Continuar únicamente si las verificaciones son exitosas.

## 7. Restauración PostgreSQL local

Eliminar variables de conexión remota:

```bash
unset PGHOST PGPORT PGDATABASE PGUSER
unset PGSSLMODE PGSSLROOTCERT PGCONNECT_TIMEOUT
unset PGPASSWORD PGPASSFILE PGSERVICE PGSERVICEFILE
```

Verificar el servidor local:

```bash
pg_lsclusters
```

Crear una base de datos nueva y vacía:

```bash
sudo -u postgres createdb \
    -h /var/run/postgresql \
    -p 5432 \
    aura_recovery_test
```

Si la base ya existe, detenerse y utilizar otro nombre.
No sobrescribir una base existente.

Restaurar el respaldo:

```bash
sudo -u postgres pg_restore \
    --host=/var/run/postgresql \
    --port=5432 \
    --dbname=aura_recovery_test \
    --no-owner \
    --no-privileges \
    --exit-on-error \
    --single-transaction \
    --verbose < nombre_del_respaldo.dump
```

Reemplazar nombre_del_respaldo.dump por el archivo
correspondiente.

## 8. Validación posterior a la restauración

Verificar:

- Cantidad de tablas.
- Revisión Alembic.
- Cantidad de registros relevantes.
- Claves primarias y foráneas.
- Índices y restricciones.
- Permisos del usuario de aplicación.

Crear un usuario de aplicación con permisos
restringidos para las pruebas funcionales.

Configurar temporalmente AURA_DATABASE_URL
apuntando a la base restaurada.

No utilizar credenciales administrativas para
ejecutar la aplicación.

Pruebas funcionales:

- Inicio y cierre de sesión.
- Consulta de tareas.
- Consulta de rutinas.
- Creación, modificación y eliminación de tareas.
- Persistencia de datos.
- Chat.
- Planificación diaria.

Eliminar las variables temporales al finalizar y
verificar que AURA vuelva a utilizar SQLite local.

Eliminar los archivos temporales descifrados cuando
ya no sean necesarios.

## 9. Validaciones realizadas

Fecha: 2026-12-06

- Respaldo PostgreSQL Render exitoso.
- Restauración PostgreSQL local exitosa.
- 17 tablas recuperadas.
- 48 índices recuperados.
- Sin restricciones ni índices inválidos.
- Revisión Alembic: b588281a5be8.
- 10 de 10 pruebas funcionales exitosas.

Fecha: 2026-12-07

- Script reutilizable de respaldo validado.
- Cancelación segura validada.
- Generación de respaldo real validada.
- Checksum SHA-256 validado.
- Cifrado AES-256 validado.
- Descifrado de prueba exitoso.
- Copia cifrada en directorio OneDrive validada.

## 10. Frecuencia de respaldos

Durante el desarrollo:

- Antes de migraciones de base de datos.
- Antes de cambios de infraestructura.
- Antes del vencimiento de servicios gratuitos.
- Semanalmente cuando existan datos relevantes nuevos.

La ejecución es manual por el momento.

## 11. Infraestructura y costos

AURA prioriza servicios gratuitos y herramientas
de código abierto.

La contratación de PostgreSQL en Render queda
postergada.

Se evaluará una posible migración a Neon antes del
vencimiento de la instancia gratuita de Render.

Fecha de revisión: 2026-12-19.

No contratar servicios de pago sin autorización.

## 12. Limitaciones y pendientes

- Los respaldos locales no están cifrados en reposo.
- La sincronización de OneDrive requiere verificación.
- La pérdida de la contraseña de cifrado impide
  recuperar las copias cifradas.
- Los respaldos contienen información sensible.
- La validación de un archivo no reemplaza una
  restauración funcional.
- No existe todavía una política automática de
  retención de respaldos.
- No existe ejecución programada de los scripts.
- Confirmar revocación de credenciales antiguas.