==============================================================
  GUÍA DE INSTALACIÓN - AmausSpaTurnos con Docker (Windows)
==============================================================

Esta guía explica cómo dejar funcionando el proyecto AmausSpaTurnos
(plataforma de turnos para Amaus SpA, Django + PostgreSQL) en otro
PC que ya tenga Docker instalado.

Todos los comandos se escriben en PowerShell.


--------------------------------------------------------------
REQUISITOS PREVIOS
--------------------------------------------------------------

1. Docker Desktop instalado y ABIERTO (la ballena debe aparecer
   en la barra de tareas). Para comprobarlo:

      docker --version
      docker compose version

2. Git instalado. Para comprobarlo:

      git --version

   Si no lo tienes, descárgalo de https://git-scm.com e instálalo
   con las opciones por defecto.

3. Acceso al repositorio en GitHub. Si el repo es privado, el dueño
   (horna212) tiene que agregarte como colaborador en
   Settings > Collaborators, y debes aceptar la invitación que te
   llega por correo.


--------------------------------------------------------------
PASO 1 - Evitar el problema de saltos de línea (solo una vez)
--------------------------------------------------------------

En Windows, Git puede cambiar los saltos de línea de los archivos
.sh, y entonces el contenedor web se cae al iniciar. Para evitarlo,
ANTES de clonar ejecuta:

      git config --global core.autocrlf input


--------------------------------------------------------------
PASO 2 - Descargar (clonar) el proyecto
--------------------------------------------------------------

      cd C:\Users\TU_USUARIO
      git clone https://github.com/horna212/AmausSpaTurnos.git
      cd AmausSpaTurnos

(Cambia TU_USUARIO por tu nombre de usuario de Windows.)

Si el repo es privado, se abrirá una ventana para iniciar sesión
en GitHub. Inicia sesión con tu cuenta.

Para comprobar que se descargó bien:

      dir

Deberías ver, entre otros: docker-compose.yml, Dockerfile,
entrypoint.sh, manage.py, requirements.txt y .env.example


--------------------------------------------------------------
PASO 3 - Crear el archivo de configuración .env
--------------------------------------------------------------

El archivo .env no viene en el repositorio (por seguridad). Se
crea copiando la plantilla:

      Copy-Item .env.example .env
      notepad .env

Rellena los valores. Ejemplo para uso local:

      DB_NAME=amaus
      DB_USER=amaus
      POSTGRES_PASSWORD=amaus123
      SECRET_KEY=(pega aquí la clave generada, ver abajo)
      DEBUG=True

Nota: si en .env.example aparece DEBUG=1 en vez de True, usa el
mismo formato que trae la plantilla.

Para generar una SECRET_KEY aleatoria, ejecuta en PowerShell:

      -join ((48..57)+(65..90)+(97..122) | Get-Random -Count 50 | % {[char]$_})

Copia el resultado y pégalo después de SECRET_KEY= (sin comillas
y sin espacios). Guarda el archivo y cierra el Bloc de notas.

IMPORTANTE: el archivo .env NO se sube a GitHub.


--------------------------------------------------------------
PASO 4 - Construir y levantar los contenedores
--------------------------------------------------------------

      docker compose up -d --build

La primera vez tarda unos minutos, porque descarga PostgreSQL e
instala las dependencias de Python.

Luego comprueba que todo esté corriendo:

      docker compose ps

Deben aparecer DOS contenedores con estado "Up":
   - amaus_db   (base de datos PostgreSQL)
   - amaus_web  (aplicación Django)

Si amaus_web NO aparece, revisa la sección SOLUCIÓN DE PROBLEMAS.


--------------------------------------------------------------
PASO 5 - Preparar la base de datos
--------------------------------------------------------------

Ejecuta estos comandos de uno en uno y en este orden:

      docker compose exec web python manage.py migrate
      docker compose exec web python manage.py createsuperuser

createsuperuser te pedirá un nombre de usuario, un correo (opcional)
y una contraseña (al escribirla no se ve nada en pantalla; es normal).
Ese usuario sirve para entrar al panel de administración.


--------------------------------------------------------------
PASO 6 - Abrir la aplicación
--------------------------------------------------------------

En el navegador entra a:

      http://localhost:8000

Panel de administración de Django:

      http://localhost:8000/admin

(Si cambiaste el puerto como se explica en el Problema 2, usa ese
puerto en vez de 8000.)


--------------------------------------------------------------
USO DIARIO
--------------------------------------------------------------

Iniciar el proyecto (con Docker Desktop abierto):
      cd C:\Users\TU_USUARIO\AmausSpaTurnos
      docker compose up -d

Detener el proyecto:
      docker compose down

Ver si está corriendo:
      docker compose ps

Ver los mensajes o errores de la aplicación:
      docker compose logs web

Después de traer cambios de GitHub (git pull):
      git pull
      docker compose up -d --build
      docker compose exec web python manage.py migrate

Nota: "docker compose down" NO borra la base de datos; los datos se
guardan en un volumen de Docker. Para borrarlo TODO (incluida la
base de datos) se usa "docker compose down -v". Úsalo solo si
quieres empezar de cero.


--------------------------------------------------------------
SOLUCIÓN DE PROBLEMAS
--------------------------------------------------------------

PROBLEMA 1: "env file ...\.env not found" o avisos de que
"DB_NAME variable is not set"
   Causa: falta el archivo .env.
   Solución: hacer el PASO 3.

PROBLEMA 2: "Bind for 0.0.0.0:8000 failed: port is already allocated"
   Causa: otro programa o contenedor ya usa el puerto 8000.
   Solución: abre docker-compose.yml con
         notepad docker-compose.yml
   En el servicio "web", cambia
         - "8000:8000"
   por
         - "8001:8000"
   (cambia solo el número de la izquierda). Guarda y ejecuta:
         docker compose up -d
   Luego entra por http://localhost:8001
   No subas este cambio a GitHub: es solo para tu PC.

PROBLEMA 3: "service web is not running"
   Causa: el contenedor web arrancó, pero se cayó.
   Solución: mira el motivo con
         docker compose logs web
   Si aparece "no such file or directory", "\r: not found" o
   "exec format error", el problema son los saltos de línea de
   entrypoint.sh. Conviértelo con estos dos comandos:
         $t = [IO.File]::ReadAllText("$PWD\entrypoint.sh") -replace "`r`n","`n"
         [IO.File]::WriteAllText("$PWD\entrypoint.sh", $t)
   (También puedes abrirlo en VS Code, hacer clic en "CRLF" abajo a
   la derecha, elegir "LF" y guardar.)
   Después ejecuta:
         docker compose up -d --build

PROBLEMA 4: "error during connect" o "cannot connect to the
Docker daemon"
   Causa: Docker Desktop no está abierto.
   Solución: abre Docker Desktop, espera a que diga "Engine running"
   y repite el comando.

PROBLEMA 5: no puedes clonar el repositorio ("Repository not found")
   Causa: el repo es privado y tu cuenta no tiene acceso.
   Solución: pide al dueño que te agregue como colaborador (ver
   Requisitos previos, punto 3).

==============================================================
