# Consultorios Médicos - Salto de las Rosas 🏥

[![Python](https://img.shields.io/badge/Python-3.13+-3776ab?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![Django](https://img.shields.io/badge/Django-5.2+-092E20?style=flat-square&logo=django&logoColor=white)](https://www.djangoproject.com/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16+-336791?style=flat-square&logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![Docker](https://img.shields.io/badge/Docker-Enabled-2496ED?style=flat-square&logo=docker&logoColor=white)](https://www.docker.com/)
[![Security](https://img.shields.io/badge/Security-Hardened-green?style=flat-square)](https://github.com/Tomas-Ojeda/Centro-Medico-Integral)

Sistema de gestión de pacientes, historias clínicas, profesionales y turnos para centros médicos en Argentina.

## Características

- **Gestión de pacientes** con datos protegidos (Ley 25326)
- **Historias clínicas digitales** con archivos adjuntos validados
- **Agenda de turnos** con calendario mensual y exportación CSV
- **Profesionales** con especialidades y matrículas
- **Importación masiva** desde Excel, CSV o fotos de planillas (IA)
- **Generación de PDF** con historia clínica completa
- **Auditoría de accesos** — registro de quién vio qué, cuándo y desde qué IP
- **Bloqueo de fuerza bruta** (django-axes) — 8 intentos fallidos por usuario+IP = 15 min de bloqueo
- **Archivos adjuntos protegidos** — solo accesibles por usuarios autenticados
- **Respaldo de adjuntos** — ZIP en streaming, solo para superusuarios
- **Validación de archivos** — extensión, tipo MIME real y tamaño máximo (10 MB)
- **Nombres aleatorios** para archivos subidos (UUID)
- **Buzón interno** — sugerencias y consultas del equipo con respuestas, capturas protegidas y aviso opcional por email
- **Avisos del Administrador** — comunicados globales, por rol o por persona, con confirmación de lectura y respuestas

## Stack

- **Backend:** Django 5.2 + PostgreSQL 16
- **Contenedores:** Docker + Nginx
- **IA:** Anthropic API (Claude Vision) para importación de planillas
- **Seguridad:** HSTS, cookies seguras, django-axes, auditoría de accesos
- **Static files:** WhiteNoise

## Seguridad

| Medida | Descripción |
|--------|-------------|
| Secretos fuera del código | `SECRET_KEY` y `ANTHROPIC_API_KEY` se leen de variables de entorno |
| Media protegida | Archivos adjuntos solo servidos por vistas autenticadas |
| Validación de archivos | Extensión + MIME real + tamaño máximo |
| HSTS | HTTP Strict Transport Security (1 año) |
| Cookies seguras | HttpOnly, Secure, SameSite=Lax |
| Bloqueo de fuerza bruta | django-axes (8 intentos por usuario+IP = 15 min) |
| Auditoría | Registro de accesos (ver, crear, editar, borrar, descargar, exportar, importar, login) |
| Path traversal | Validación de rutas resuletas dentro de MEDIA_ROOT |

## Roles y permisos

El sistema usa tres roles:

| Rol | Cómo se asigna | Alcance |
|-----|----------------|---------|
| **Administrador** | Superusuario de Django | Acceso total, incluido `/admin` y eliminación de derivaciones |
| **Recepción** | Grupo `Recepcion` | Pacientes, turnos, profesionales e historias |
| **Profesional** | Grupo `Profesional` + vínculo con un `Profesional` | Solo sus pacientes, sus turnos y sus consultas |

La migración de roles agrega automáticamente al grupo `Recepcion` a todos los
usuarios existentes que no sean superusuarios, para no quitarles acceso al
desplegar. Un usuario sin ninguno de los dos grupos recibe una página de
acceso denegado.

### Crear un usuario profesional

1. Ingresar a `/admin` con un superusuario.
2. Ir a **Autenticación y autorización → Usuarios → Agregar usuario**.
3. Crear el usuario con su nombre de usuario y contraseña.
4. En la ficha del usuario, asignarle el grupo **`Profesional`**.
5. Ir a **Profesionales**, abrir la ficha del profesional correspondiente y
   seleccionar ese usuario en el campo **Usuario de acceso**. Guardar.
6. Si el usuario profesional no está vinculado a un profesional, al iniciar
   sesión verá el mensaje: *"Tu usuario no está vinculado a un profesional,
   contactá a recepción."*

Para un usuario de recepción, alcanza con asignarle el grupo **`Recepcion`**;
no hace falta vincularlo a un profesional.

> La vinculación `Profesional ↔ Usuario` se administra únicamente desde el
> admin de Django. No se expone en los formularios de recepción.

### Derivaciones de pacientes

Las derivaciones las crea **Recepción o Administración** desde la ficha del
paciente. El profesional de origen se elige en el formulario y Recepción agenda
el turno con el profesional de destino. Los usuarios del grupo `Profesional`
pueden ver las derivaciones que reciben o que les enviaron, pero no tienen el
botón **Derivar paciente** ni acceso a la pantalla de creación.

### Buzón interno

El **Buzón** es un canal interno para que Recepción y los Profesionales envíen
sugerencias, preguntas o problemas a la Administración. No es un canal de
atención a pacientes.

| Rol | Menú | Alcance |
|-----|------|---------|
| **Recepción / Profesional** | **Buzón** (`fa-inbox`) | Crear mensajes y ver solo sus propios hilos |
| **Administrador** | **Bandeja** | Ver todos los mensajes, responder y cambiar el estado |

Reglas principales:

- Cada usuario ve únicamente sus propios mensajes. Abrir el hilo de otra
  persona devuelve **404**, y un usuario sin rol recibe **403**.
- Los estados posibles son **Nueva**, **En revisión**, **Resuelta** y
  **Descartada**. La Administración puede cambiarlos desde la Bandeja.
- Se pueden adjuntar hasta **5 MB** en **JPEG, PNG o WebP**. El contenido se
  valida con Pillow (no se aceptan SVG ni archivos que solo tengan extensión de
  imagen), se reduce el lado más largo a **1600 px** y se eliminan los
  metadatos EXIF. El archivo se guarda con un nombre aleatorio en
  `MEDIA_ROOT/buzon/` y solo se sirve mediante una vista autenticada para el
  autor o la Administración.
- El texto se escapa siempre en las plantillas y se muestran los enlaces y
  saltos de línea de forma segura (nunca con `|safe`).
- Límite de **10 mensajes nuevos por usuario por hora**, con un mensaje claro
  al alcanzarlo.
- Se registra en Auditoría la creación, la respuesta, el cambio de estado y la
  eliminación, sin guardar el texto del mensaje.
- Los contadores de no leídos aparecen en el menú: **Buzón** para Recepción y
  Profesionales (suma respuestas sin leer y avisos sin leer) y **Bandeja** para
  la Administración cuando hay mensajes nuevos. El panel del Admin muestra
  además la tarjeta **Buzón: N sin leer**.
- El aviso por email es **opcional y está apagado por defecto**. Solo se envía
  si `BUZON_EMAIL_AVISO` está definido y la configuración de correo
  (`EMAIL_HOST`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_PORT`,
  `EMAIL_USE_TLS`, `DEFAULT_FROM_EMAIL`) está completa. Si el envío falla, se
  registra en el log y la vista sigue funcionando normalmente.

### Avisos del Administrador

La Administración puede enviar **avisos internos** a todo el equipo, a un rol o
a personas específicas desde **Bandeja → Avisos enviados → Nuevo aviso**. Los
destinatarios se fijan al enviar: si después se crea un usuario nuevo, no
recibe los avisos anteriores.

- **Alcances**: todos (Recepción y Profesionales), solo Recepción, solo
  Profesionales o personas específicas (selector con búsqueda que muestra
  usuario, rol y profesional vinculado). Se excluyen usuarios inactivos, sin
  rol y al propio Administrador.
- Cada aviso tiene título, texto, importancia (**Normal** o **Importante**),
  permiso de respuesta y vencimiento opcional. El botón **Usar plantilla de
  bienvenida del buzón** precarga un texto editable.
- Recepción y Profesionales ven **Buzón → Avisos**, con los avisos importantes
  sin leer primero y resaltados. Al abrirlo se registra la lectura. Solo se ven
  los avisos propios, no archivados y no vencidos; cualquier otro devuelve
  **404**.
- Si el aviso permite respuestas, el botón **Responder al administrador** abre
  el formulario normal de mensaje con categoría **Pregunta**, asunto
  `Re: <título>` y el aviso de origen vinculado. La Bandeja muestra
  **En respuesta al aviso: <título>**.
- **Avisos enviados** muestra el progreso **Leído por X de Y**, el detalle por
  destinatario con hora de lectura, un filtro **Sin leer**, y permite
  **Archivar** (deja de verse para los usuarios) o **Eliminar** con
  confirmación. Los avisos no se editan una vez enviados.
- Se audita el envío (alcance y cantidad de destinatarios, sin el texto
  completo), el archivado y la eliminación. La lectura no se audita.
- El Dashboard muestra un aviso destacado **Tenés N avisos sin leer** con el
  título del último, solo para Recepción y Profesionales.

## Bloqueos de acceso

El inicio de sesión usa **django-axes** con estas reglas:

- **8 intentos fallidos** por **combinación de IP + usuario** (no por IP sola).
  Así, los fallos de una persona no bloquean a todo el consultorio cuando
  comparte la IP pública.
- **15 minutos** de bloqueo, con respuesta **HTTP 429** y una página en español.
- Un inicio de sesión exitoso **reinicia** los fallos de ese usuario.
- La página de bloqueo no confirma si el usuario existe.

El límite se puede cambiar con la variable de entorno `AXES_FAILURE_LIMIT`
(default `8`).

### Operación desde la Shell de Render

Todos los comandos se ejecutan desde **Render → Shell** del servicio web:

```bash
# Ver intentos fallidos registrados (usuario, IP, fecha)
python manage.py axes_list_attempts

# Desbloquear absolutamente todos los intentos
python manage.py axes_reset

# Desbloquear una IP concreta
python manage.py axes_reset_ip <ip>

# Desbloquear un usuario concreto
python manage.py axes_reset_username <usuario>

# Restablecer la contraseña de un usuario
python manage.py changepassword <usuario>

# Verificar que no haya usuarios ambiguos por mayúsculas/minúsculas
python manage.py verificar_usernames
```

Después de restablecer una contraseña, pedile a la persona que vuelva a
ingresar. Si el bloqueo persiste, revisá con `axes_list_attempts` qué IP y qué
usuario quedaron registrados y usá el comando de desbloqueo correspondiente.

### Detección de IP detrás de Cloudflare

Render recibe el tráfico a través de Cloudflare. Por defecto se usan los
encabezados `HTTP_X_FORWARDED_FOR` y `REMOTE_ADDR`, con
`AXES_IPWARE_PROXY_COUNT=1`. **No cambies este comportamiento sin verificar
primero**: `X-Forwarded-For` puede venir como `cliente, cloudflare` y Render no
limpia un valor enviado por el cliente, por lo que es falsificable.

Para comprobar qué IP está registrando axes:

1. Desde un celular con **datos móviles** (no Wi-Fi del consultorio), fallá una
   vez a propósito en el login.
2. Anotá la IP pública real del celular (por ejemplo, buscando "mi IP").
3. En la Shell de Render ejecutá `python manage.py axes_list_attempts` y
   compará la IP registrada con la real.

Si `axes_list_attempts` muestra una IP compartida o una IP de Cloudflare,
probá configurando la variable de entorno:

```text
AXES_IP_HEADERS=HTTP_TRUE_CLIENT_IP,HTTP_CF_CONNECTING_IP,HTTP_X_FORWARDED_FOR,REMOTE_ADDR
```

Reiniciá el servicio y repetí la prueba. Si la IP sigue sin coincidir, volvé al
valor anterior (`HTTP_X_FORWARDED_FOR,REMOTE_ADDR`) y documentá el resultado
antes de cambiar la configuración en producción.

## Requisitos legales

- Ley 25326 (Protección de Datos Personales)
- Ley 26388 (Delitos Informáticos)
- Los datos de salud son sensibles — se requiere consentimiento del paciente

## Instalación local

### Requisitos
- Docker & Docker Compose
- Python 3.13+
- Git

### Pasos

```bash
git clone https://github.com/Tomas-Ojeda/Centro-Medico-Integral.git
cd Centro-Medico-Integral

# Crear .env desde el template
cp .env.example .env
# ← Editar .env con tus valores

docker-compose up -d
docker-compose exec web python manage.py migrate
docker-compose exec web python manage.py createsuperuser
```

Acceder en `http://localhost`

## Variables de entorno

| Variable | Obligatoria | Descripción |
|----------|-------------|-------------|
| `DJANGO_SECRET_KEY` | Sí | Clave secreta de Django |
| `DJANGO_SETTINGS_MODULE` | Producción | `consultorio_salto.settings_prod` (el `Dockerfile` ya lo define) |
| `DJANGO_DEBUG` | No | `False` en producción (default: `True`) |
| `DJANGO_ALLOWED_HOSTS` | Sí | Hosts permitidos, separados por coma |
| `DATABASE_URL` | Producción | Render la inyecta automáticamente. En local se usa SQLite |
| `MEDIA_ROOT` | Producción | Ruta de los adjuntos. En Render: `/var/data/media` (default local: `BASE_DIR/media`) |
| `ANTHROPIC_API_KEY` | Para IA | API key de Anthropic (importación de planillas) |
| `SESSION_COOKIE_SECURE` | No | Cookies seguras (`True` en producción con HTTPS) |
| `CSRF_COOKIE_SECURE` | No | CSRF cookie segura (`True` en producción con HTTPS) |
| `SECURE_SSL_REDIRECT` | No | Redirigir HTTP a HTTPS (`True` en producción) |
| `SESSION_COOKIE_AGE` | No | Duración de sesión en segundos (default: 3600) |
| `ADMIN_URL` | No | Ruta del admin (default: `admin/`) |
| `NOTAS_VISIBLES_PARA_RECEPCION` | No | `True`/`False` (default: `True`) |
| `PAGOS_VISIBLES_PARA_PROFESIONAL` | No | `True`/`False` (default: `False`) |
| `PROFESIONAL_PUEDE_LLAMAR_PACIENTE` | No | `True`/`False` (default: `True`). Permite al profesional marcar que su paciente pasó a consultorio |
| `BUZON_EMAIL_AVISO` | No | Aviso por email de mensajes nuevos del buzón. Vacío = apagado (default). Acepta una dirección o `True` para enviar a los emails de los superusuarios |
| `ERRORES_EMAIL_ADMIN` | No | Correo que recibe avisos de errores 500. Vacío = apagado. Reutiliza `EMAIL_HOST`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_PORT`, `EMAIL_USE_TLS` y `DEFAULT_FROM_EMAIL`; limita a un correo cada 5 minutos por tipo de error |
| `EMAIL_HOST` | Solo si hay aviso | Servidor SMTP para el aviso del buzón |
| `EMAIL_HOST_USER` | Solo si hay aviso | Usuario SMTP |
| `EMAIL_HOST_PASSWORD` | Solo si hay aviso | Contraseña o clave de aplicación SMTP (nunca se documenta en el repositorio) |
| `EMAIL_PORT` | No | Puerto SMTP (default: `587`) |
| `EMAIL_USE_TLS` | No | `True`/`False` para usar TLS (default: `True`) |
| `DEFAULT_FROM_EMAIL` | No | Remitente de los avisos (default: `webmaster@localhost`) |
| `AXES_FAILURE_LIMIT` | No | Intentos fallidos antes de bloquear (default: `8`) |
| `AXES_IP_HEADERS` | No | Encabezados para detectar la IP, separados por coma (default: `HTTP_X_FORWARDED_FOR,REMOTE_ADDR`) |
| `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST` | Solo Docker local | Conexión a PostgreSQL del `docker-compose.yml` |
| `PGADMIN_EMAIL`, `PGADMIN_PASSWORD` | Solo desarrollo | Acceso a pgAdmin local |

## Despliegue en Render

El servicio real es un **Web Service Docker** (no usa el runtime Python nativo):

- **Runtime:** Docker, construido con `Dockerfile`; el arranque lo maneja
  `docker/entrypoint.sh`.
- **Plan:** Starter / 0.5 CPU / 512 MB RAM, **1 instancia**.
- **Disco persistente:** 1 GB montado en `/var/data/media`.
  `MEDIA_ROOT=/var/data/media`. No se guarda nada fuera de esa ruta.
- **Base de datos:** PostgreSQL de Render (0.1 CPU / 256 MB RAM, 1 GB de disco).
- **Migraciones:** en **cada arranque** el entrypoint ejecuta
  `python manage.py migrate --noinput` y
  `python manage.py collectstatic --noinput --clear` antes de iniciar Gunicorn
  con 3 workers. No hay que correr migraciones a mano después de un deploy.
- **Variables obligatorias:** `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=False`,
  `DJANGO_ALLOWED_HOSTS`, `DATABASE_URL` (la inyecta Render) y
  `MEDIA_ROOT=/var/data/media`. `DJANGO_SETTINGS_MODULE` ya viene definida en
  el `Dockerfile`.
- `render.yaml` queda como **archivo de referencia**: la configuración vigente
  se administra desde el dashboard. No sincronices el Blueprint sin comparar
  antes planes, disco y variables.

### Respaldo de adjuntos

Los adjuntos de historia clínica viven en el disco persistente. Para descargar
un respaldo completo:

1. Ingresar como **superusuario**.
2. Abrir `/admin-tools/respaldo-adjuntos/`.
3. Se descarga `respaldo_adjuntos_AAAAMMDD_HHMMSS.zip` con todo el contenido de
   `MEDIA_ROOT` (las carpetas `historias_clinicas/` y `buzon/`, y lo que haya
   dentro).
4. Guardar el `.zip` fuera de Render (pendrive, disco externo o nube privada).

La vista arma el ZIP en un archivo temporal y lo envía en streaming, así no
carga los adjuntos en memoria. El temporal se escribe en `/tmp` del contenedor
(disco efímero), no en el disco persistente. Cada descarga queda registrada en
Auditoría con la acción `descargar` y el modelo `RespaldoAdjuntos`.

El disco es de **1 GB**: verificá el espacio disponible antes de generar
respaldos muy grandes. Para la base de datos, usá los backups automáticos del
plan de Render si están disponibles y además descargá un dump periódico con
`pg_dump` desde una máquina con acceso a la base. Guardá base y adjuntos juntos,
con la misma fecha.

## Estructura del proyecto

```
centro_medico_v2/
├── consultorio_salto/          # Configuración principal
│   ├── settings.py             # Settings de desarrollo
│   ├── settings_prod.py        # Settings de producción
│   └── urls.py
├── dashboard/                  # Panel principal
├── pacientes/                  # Gestión de pacientes
├── profesionales/              # Gestión de profesionales
├── turnos/                     # Agenda de turnos
├── historias/                  # Historias clínicas
├── auditoria/                  # Auditoría de accesos
├── buzon/                      # Buzón interno de sugerencias y consultas
├── admin_tools/                # Herramientas de administración (respaldos)
├── docker/                     # Configuración Docker
├── templates/                  # Templates HTML
├── static/                     # Archivos estáticos
└── media/                      # Archivos subidos (protegidos)
```

## Licencia

Propiedad intelectual reservada. Uso autorizado únicamente.
