 ------------------------------------------
  GUÍA DE INSTALACIÓN - AmausSpaTurnos con Docker (Windows)
 ------------------------------------------
Esta guía explica cómo dejar funcionando el proyecto AmausSpaTurnos
(plataforma de turnos para Amaus SpA, Django + PostgreSQL) en otro
PC que ya tenga Docker instalado.

Todos los comandos se escriben en PowerShell, dentro de la carpeta
del proyecto (salvo que se indique otra cosa).

Resumen rápido (si ya lo hiciste antes):

      git clone https://github.com/horna212/AmausSpaTurnos.git
      cd AmausSpaTurnos
      Copy-Item .env.example .env      (y rellenar el .env, PASO 3)
      docker compose up -d --build
      docker compose exec web python manage.py migrate
      docker compose exec web python manage.py cargar_demo
      Abrir http://localhost:8000  (usuario admin / Amaus.2026!)


------------------------------------------
REQUISITOS PREVIOS
------------------------------------------

1. Docker Desktop instalado y ABIERTO (la ballena debe aparecer
   en la barra de tareas y abajo debe decir "Engine running").
   Para comprobarlo:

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

4. Que los puertos 8000 (aplicación) y 5432 (base de datos) estén
   libres. Si tienes otros proyectos en Docker, revisa con:

      docker ps

   Si otro contenedor ya usa 0.0.0.0:8000, ver PROBLEMA 2.


------------------------------------------
PASO 1 - Evitar el problema de saltos de línea (solo una vez)
------------------------------------------

En Windows, Git puede cambiar los saltos de línea de los archivos
.sh, y entonces el contenedor web se cae al iniciar. Para evitarlo,
ANTES de clonar ejecuta:

      git config --global core.autocrlf input


------------------------------------------
PASO 2 - Descargar (clonar) el proyecto
------------------------------------------

      cd C:\Users\TU_USUARIO
      git clone https://github.com/horna212/AmausSpaTurnos.git
      cd AmausSpaTurnos

(Cambia TU_USUARIO por tu nombre de usuario de Windows.)

Si el repo es privado, se abrirá una ventana para iniciar sesión
en GitHub. Inicia sesión con tu cuenta.

Para comprobar que se descargó bien:

      dir -Force

Deberías ver, entre otros: docker-compose.yml, Dockerfile,
entrypoint.sh, manage.py, requirements.txt y .env.example

Recomendado: usa "git clone" y no "Download ZIP". El ZIP crea una
carpeta dentro de otra (AmausSpaTurnos-main\...) y es fácil dejar
el .env en la carpeta equivocada (ver PROBLEMA 6).


------------------------------------------
PASO 3 - Crear el archivo de configuración .env
------------------------------------------

El archivo .env no viene en el repositorio (por seguridad). Se
crea copiando la plantilla:

      Copy-Item .env.example .env
      notepad .env

¡OJO! La plantilla trae POSTGRES_PASSWORD y SECRET_KEY VACÍOS.
Si los dejas así, la base de datos NO arranca (ver PROBLEMA 6).

Deja el archivo así (ejemplo para uso local):

      DB_NAME=amaus_db
      DB_USER=amaus
      POSTGRES_PASSWORD=amaus123
      SECRET_KEY=(pega aquí la clave generada, ver abajo)
      DEBUG=True
      ALLOWED_HOSTS=localhost,127.0.0.1
      CSRF_TRUSTED_ORIGINS=http://localhost:8000,http://localhost:8001

Para generar una SECRET_KEY aleatoria, ejecuta en PowerShell:

      -join ((48..57)+(65..90)+(97..122) | Get-Random -Count 50 | % {[char]$_})

Copia el resultado y pégalo después de SECRET_KEY= (sin comillas
y sin espacios). Guarda el archivo y cierra el Bloc de notas.

Comprueba que el archivo se llama exactamente ".env" (y no
".env.txt", que es lo que a veces hace el Bloc de notas):

      dir -Force .env*

Deben aparecer ".env" y ".env.example". Si aparece ".env.txt",
renómbralo:

      Rename-Item .env.txt .env

Para confirmar que Docker SÍ está leyendo el .env:

      docker compose config

En la parte del servicio "db" debe aparecer
POSTGRES_PASSWORD: amaus123. Si aparece vacío, Docker no está
leyendo tu .env (revisa el nombre y que esté en la misma carpeta
que docker-compose.yml).

IMPORTANTE: el archivo .env NO se sube a GitHub.


------------------------------------------
PASO 4 - Construir y levantar los contenedores
------------------------------------------

      docker compose up -d --build

La primera vez tarda unos minutos, porque descarga PostgreSQL e
instala las dependencias de Python.

Luego comprueba que todo esté corriendo:

      docker compose ps

Deben aparecer DOS contenedores con estado "Up":
   - amaus_db   (base de datos PostgreSQL)  0.0.0.0:5432->5432/tcp
   - amaus_web  (aplicación Django)         0.0.0.0:8000->8000/tcp

Si amaus_web muestra solo "8000/tcp" (sin 0.0.0.0:8000->), el
puerto no quedó publicado y no podrás abrir la app: ver PROBLEMA 2.
Si falta alguno de los dos, revisa SOLUCIÓN DE PROBLEMAS.


------------------------------------------
PASO 5 - Preparar la base de datos y cargar datos de prueba
------------------------------------------

Al clonar el repo se copia el CÓDIGO, pero no los DATOS: en un PC
nuevo la base de datos está vacía y no existe ningún usuario.
Ejecuta estos comandos de uno en uno y en este orden:

      docker compose exec web python manage.py migrate
      docker compose exec web python manage.py cargar_demo

"migrate" crea las tablas. "cargar_demo" prepara 12 colaboradores,
los turnos de 4 semanas (publica las dos primeras) y los usuarios de prueba. Al terminar
muestra un mensaje como:

      Listo: 12 colaboradores, 200 turnos creados, ...
      Usuarios: admin / supervisor / 20000001-3 - clave: Amaus.2026!

Si los turnos de una demostración anterior quedaron en el pasado,
ejecuta cargar_demo de nuevo para preparar el período actual.

Opcional: si además quieres un superusuario propio para el panel
de administración:

      docker compose exec web python manage.py createsuperuser


------------------------------------------
PASO 6 - Abrir la aplicación
------------------------------------------

En el navegador entra a:

      http://localhost:8000

Usuarios de prueba (todos con la clave Amaus.2026!):

      admin        administrador
      supervisor   supervisor
      20000001-3   colaborador (trabajador)

Panel de administración de Django:

      http://localhost:8000/admin

(Si cambiaste el puerto como se explica en el PROBLEMA 2, usa ese
puerto en vez de 8000.)


------------------------------------------
USO DIARIO
------------------------------------------

Iniciar el proyecto (con Docker Desktop abierto):
      cd C:\Users\TU_USUARIO\AmausSpaTurnos
      docker compose up -d

Detener el proyecto:
      docker compose down

Ver si está corriendo:
      docker compose ps

Ver los mensajes o errores de la aplicación / base de datos:
      docker compose logs web
      docker compose logs db

Después de traer cambios de GitHub (git pull):
      git pull
      docker compose up -d --build
      docker compose exec web python manage.py migrate

Después de modificar el .env (un "restart" NO basta):
      docker compose up -d --force-recreate

Nota: "docker compose down" NO borra la base de datos; los datos se
guardan en un volumen de Docker. Para borrarlo TODO (incluida la
base de datos) se usa "docker compose down -v". Úsalo solo si
quieres empezar de cero; después hay que repetir el PASO 5.


------------------------------------------
REINSTALACIÓN LIMPIA (empezar de cero)
------------------------------------------

Si algo quedó mal configurado y quieres partir de nuevo:

   1. docker compose down -v
      (borra contenedores y el volumen de la base de datos)
   2. Revisa el .env según el PASO 3 (contraseña y SECRET_KEY
      rellenadas, nombre exacto ".env").
   3. docker compose up -d --build
   4. docker compose ps        (los dos contenedores en "Up")
   5. docker compose exec web python manage.py migrate
   6. docker compose exec web python manage.py cargar_demo
      (si falla con TypeError, ejecútalo otra vez)
   7. Entra a http://localhost:8000 con admin / Amaus.2026!


--------------------------------------------------------------
PROBAR DESDE EL TELÉFONO O LA TABLETA
--------------------------------------------------------------

El proyecto NO se instala en el teléfono: corre en el PC con Docker
y el teléfono lo abre en su navegador. El teléfono ve lo que esté
corriendo en el PC en ese momento (no hace falta subir nada a Git).

OPCIÓN A - Misma red Wi-Fi (la más simple)

   1. Averigua la IP del PC. En PowerShell:

         ipconfig

      Anota la "Dirección IPv4" del adaptador Wi-Fi o Ethernet,
      por ejemplo 192.168.1.45.

   2. Agrega esa IP al .env (sin borrar lo que ya tiene):

         ALLOWED_HOSTS=localhost,127.0.0.1,192.168.1.45
         CSRF_TRUSTED_ORIGINS=http://localhost:8000,http://localhost:8001,http://192.168.1.45:8000

      Sin esto Django responde "Bad Request (400)" o rechaza el
      inicio de sesión (ver PROBLEMA 10 y PROBLEMA 12).

   3. Recrea los contenedores (un "restart" NO basta):

         docker compose up -d --force-recreate

   4. En el teléfono, conectado al MISMO Wi-Fi, abre:

         http://192.168.1.45:8000

   5. Opcional: en el menú del navegador elige "Agregar a pantalla
      de inicio" para tener un ícono como si fuera una app.

   Limitación: con http:// y una IP el navegador no activa todo lo
   de la app instalable (por ejemplo, ver los turnos sin conexión),
   porque eso exige HTTPS. Para eso usa la OPCIÓN B.

   En otra red (por ejemplo la de la universidad) la IP cambia:
   repite los pasos 1 a 3. Si esa red bloquea la conexión entre
   equipos, comparte internet desde el teléfono y conecta el PC a
   esa red.

OPCIÓN B - Con HTTPS, desde cualquier red (túnel temporal)

   1. Instala cloudflared (Cloudflare Tunnel):

         winget install --id Cloudflare.cloudflared

   2. Con Amaus corriendo, ejecuta:

         cloudflared tunnel --url http://localhost:8000

      Al final de los mensajes aparece una dirección como
      https://algo-aleatorio.trycloudflare.com

   3. Agrega ese dominio al .env:

         ALLOWED_HOSTS=localhost,127.0.0.1,algo-aleatorio.trycloudflare.com
         CSRF_TRUSTED_ORIGINS=http://localhost:8000,http://localhost:8001,https://algo-aleatorio.trycloudflare.com

      y recrea los contenedores:

         docker compose up -d --force-recreate

   4. Abre esa dirección en el teléfono (sirve también con datos
      móviles). Con HTTPS, Chrome ofrece "Instalar app".

   ¡CUIDADO! Esa dirección es pública y los usuarios de prueba
   tienen una clave conocida (Amaus.2026!). Úsala solo mientras
   pruebas y cierra el túnel con Ctrl+C al terminar. La dirección
   cambia cada vez que inicias el túnel: actualiza el .env.

Para revisar cómo se ve en celular o tableta sin un teléfono, en
Chrome del PC presiona F12 y luego Ctrl+Shift+M (modo dispositivo).


--------------------------------------------------------------
CORREO PARA LAS INVITACIONES (opcional)
--------------------------------------------------------------

Al registrar un colaborador se puede enviar una invitación por
correo para que cree su propia contraseña. Mientras no configures
un servidor de correo, los correos NO salen: se escriben en los
mensajes del contenedor (docker compose logs web) y, con DEBUG=True,
el panel de administración muestra el enlace para probarlo.

Para enviarlos de verdad, completa en el .env los datos EMAIL_* de
la plantilla .env.example (por ejemplo, los de una cuenta de Gmail
con "contraseña de aplicación") y recrea los contenedores.


--------------------------------------------------------------
IMPORTAR MUCHOS COLABORADORES A LA VEZ
--------------------------------------------------------------

En Colaboradores, botón "Importar":

   1. "Descargar plantilla (.xlsx)" y completar una fila por persona:
      RUT, Nombre completo, Sucursal, Cargo, Jornada (FT, PT30 o PT20),
      Correo y Rol (Operario o Supervisor; vacío = Operario).
      También sirve un CSV con esas columnas (separado por ; o ,).
   2. Cargar la planilla y presionar "Revisar planilla". Se muestra
      qué filas se crearán y cuáles tienen errores (RUT inválido o
      repetido, jornada desconocida, etc.). Todavía no se guarda nada.
   3. "Importar N colaboradores". Con correo, cada persona recibe su
      invitación; sin correo, se muestra su contraseña temporal UNA
      sola vez en pantalla (anótela antes de salir).

Si el correo falla, la cuenta igual se crea y la pantalla muestra el
enlace de activación para entregarlo por otro medio.

Después de actualizar el código con esta función hay que reconstruir
la imagen, porque se agregó la librería openpyxl:

      docker compose up -d --build


--------------------------------------------------------------
PRUEBA REAL CON PERSONAS (por ejemplo, 10 participantes)
--------------------------------------------------------------

A) ANTES DEL DÍA DE LA PRUEBA

   1. Partir con una base limpia (se borran los datos de demostración):
         docker compose down -v
         docker compose up -d --build
         docker compose exec web python manage.py migrate
      NO ejecutar cargar_demo.

   2. Crear su propio administrador (con una clave que solo usted
      conozca):
         docker compose exec web python manage.py createsuperuser

   3. Configurar el correo en el .env (ver CORREO PARA LAS
      INVITACIONES) y recrear los contenedores:
         docker compose up -d --force-recreate

   4. Elegir cómo se conectarán las personas (ver PROBAR DESDE EL
      TELÉFONO O LA TABLETA):
      - Todos en el mismo Wi-Fi  -> opción A, con la IP del PC.
      - Cada uno desde su casa    -> opción B (túnel HTTPS). Mantenga
        el túnel abierto durante toda la prueba: si se reinicia, la
        dirección cambia y los enlaces de invitación ya enviados dejan
        de servir.
      - Prueba de varios días     -> desplegar en un servidor (manual
        de instalación, sección 3.5).
      Agregue esa dirección a ALLOWED_HOSTS y CSRF_TRUSTED_ORIGINS, y
      si es pública ponga DEBUG=False.

   4b. Indicar en el .env la dirección que usarán los participantes,
      para que los enlaces de los correos y de WhatsApp abran en sus
      teléfonos aunque usted trabaje desde localhost:
         URL_PUBLICA=http://192.168.1.45:8000   (o el dominio del túnel)
      y recrear los contenedores (docker compose up -d --force-recreate).

   5. Revisar que todo esté listo (y enviarse un correo de prueba):
         docker compose exec web python manage.py revisar_prueba --correo su@correo.cl
      Debe terminar con "Todo listo para la prueba".

B) PREPARAR A LOS PARTICIPANTES

   6. Ingresar a la plataforma POR LA MISMA DIRECCIÓN que usarán los
      participantes (IP o túnel, no localhost): el enlace de los
      correos se arma con esa dirección.
   7. En Turnos y reglas, revisar el catálogo de turnos y las reglas.
   8. En Colaboradores > Importar, cargar la planilla con los 10
      participantes (1 o 2 como Supervisor, el resto Operario) y
      confirmar. Cada uno recibe su invitación (vence en 72 horas).

C) DURANTE LA PRUEBA

   9. Cada participante abre el correo, crea su contraseña y agrega la
      plataforma a la pantalla de inicio del teléfono.
  10. El supervisor arma y publica la semana; los operarios revisan
      sus turnos, piden una permuta y responden las que reciben; el
      supervisor aprueba o rechaza.
  11. Seguir el avance en Historial de auditoría (quién activó su
      cuenta, qué se publicó, qué permutas se resolvieron).
  12. Si alguien no recibió el correo o venció el enlace: en
      Colaboradores, "Restablecer acceso" de esa persona -> nueva invitación o
      contraseña temporal.

D) AL TERMINAR

  13. Pedir a los participantes que respondan una encuesta breve
      (facilidad de uso de 1 a 5, qué les costó, qué cambiarían).
  14. Exportar la malla (Planificación > Acciones > Exportar CSV) y
      revisar la auditoría para el informe.
  15. Cerrar el túnel (Ctrl+C) y, si los datos ya no se necesitan,
      desactivar a los participantes en Colaboradores.


--------------------------------------------------------------
SOLUCIÓN DE PROBLEMAS
------------------------------------------

PROBLEMA 1: "env file ...\.env not found" o avisos de que
"DB_NAME variable is not set"
   Causa: falta el archivo .env, o se llama ".env.txt".
   Solución: hacer el PASO 3 y comprobar el nombre con
         dir -Force .env*

PROBLEMA 2: "Bind for 0.0.0.0:8000 failed: port is already allocated"
   Causa: otro programa o contenedor ya usa el puerto 8000. Pasa
   seguido si tienes otros proyectos en Docker (por ejemplo, un
   agente de IA local u otro servidor web).
   Paso 1: averigua quién lo usa:
         docker ps
      Busca en la columna PORTS el que diga 0.0.0.0:8000->...
      Si no es un contenedor, revisa los programas de Windows:
         netstat -ano | findstr :8000
   Paso 2, opción A (recomendada si el otro es un contenedor
      tuyo): cambia el puerto del OTRO proyecto en su propio
      docker-compose.yml (por ejemplo "18000:8000", cambiando solo
      el número de la izquierda) y ejecuta en la carpeta de ese
      proyecto:
         docker compose up -d
   Paso 2, opción B: cambia el puerto de Amaus. Abre
         notepad docker-compose.yml
      En el servicio "web", cambia
         - "8000:8000"
      por
         - "8001:8000"
      (cambia solo el número de la izquierda). Guarda y luego
      entra por http://localhost:8001
      No subas este cambio a GitHub: es solo para tu PC.
   Paso 3: recrea los contenedores de Amaus y comprueba el puerto:
         docker compose up -d --force-recreate
         docker compose ps
      amaus_web debe mostrar 0.0.0.0:8000->8000/tcp (o 8001).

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
   Si en cambio aparece "failed to resolve host 'db'", ver
   PROBLEMA 7.

PROBLEMA 4: "error during connect" o "cannot connect to the
Docker daemon"
   Causa: Docker Desktop no está abierto.
   Solución: abre Docker Desktop, espera a que diga "Engine running"
   y repite el comando.

PROBLEMA 5: no puedes clonar el repositorio ("Repository not found")
   Causa: el repo es privado y tu cuenta no tiene acceso.
   Solución: pide al dueño que te agregue como colaborador (ver
   Requisitos previos, punto 3).

PROBLEMA 6: amaus_db no inicia y en sus logs aparece
"Database is uninitialized and superuser password is not specified.
 You must specify POSTGRES_PASSWORD to a non-empty value"
   Causa: PostgreSQL recibió la contraseña VACÍA. Pasa cuando:
      a) el .env se copió de .env.example y no se rellenó
         POSTGRES_PASSWORD, o
      b) el .env SÍ tiene la contraseña, pero Docker no lo lee:
         se llama ".env.txt", está en otra carpeta (típico al
         descargar como ZIP), o se guardó con codificación
         "Unicode"/UTF-16 en vez de UTF-8.
   Solución paso a paso:
      1. Ver el error exacto:
            docker compose logs db
      2. Revisar el nombre del archivo:
            dir -Force .env*
         Si aparece ".env.txt":  Rename-Item .env.txt .env
      3. Abrir el .env (notepad .env) y comprobar que
         POSTGRES_PASSWORD=amaus123 y SECRET_KEY=... tengan valor.
         Al guardar, en "Codificación" elegir UTF-8.
      4. Confirmar que Docker lo lee:
            docker compose config
         (POSTGRES_PASSWORD debe aparecer con valor)
      5. Partir de cero:
            docker compose down -v
            docker compose up -d --build
            docker compose ps
      6. Continuar con el PASO 5 (migrate + cargar_demo).

PROBLEMA 7: "django.db.utils.OperationalError: failed to resolve
host 'db': [Errno -5] No address associated with hostname"
   Causa: la aplicación no encuentra la base de datos porque el
   contenedor amaus_db NO está corriendo (casi siempre es
   consecuencia del PROBLEMA 6). No es un error del código.
   Solución:
      1. docker compose ps
         Si amaus_db no aparece en "Up", revisa
            docker compose logs db
         y resuelve ese error primero (normalmente el PROBLEMA 6).
      2. Luego:
            docker compose down
            docker compose up -d --build --force-recreate
            docker compose exec web python manage.py migrate

PROBLEMA 8: la semana actual aparece sin turnos de demostración
   Abre Planificación y selecciona Local Centro si usaste los
   12 colaboradores predeterminados. Si la carga anterior corresponde
   a otra semana, vuelve a ejecutar:
         docker compose exec web python manage.py cargar_demo

PROBLEMA 9: no puedo iniciar sesión con admin / Amaus.2026!
("usuario o contraseña incorrectos" en un PC nuevo)
   Causa: la base de datos está vacía. Clonar el repo copia el
   código, pero no los usuarios.
   Solución: hacer el PASO 5 (migrate + cargar_demo).

PROBLEMA 10: al iniciar sesión aparece "Prohibido (403)" o
"CSRF verification failed"
   Causa: la dirección con que entras (por ejemplo
   http://localhost:8000) no está en CSRF_TRUSTED_ORIGINS.
   Solución: en el .env deja
         CSRF_TRUSTED_ORIGINS=http://localhost:8000,http://localhost:8001
   y recrea los contenedores (un "restart" no basta):
         docker compose up -d --force-recreate

PROBLEMA 11: cambié POSTGRES_PASSWORD en el .env y ahora la app no
se conecta ("password authentication failed for user amaus")
   Causa: PostgreSQL guarda la contraseña la PRIMERA vez que crea la
   base de datos; después ignora los cambios en el .env.
   Solución: vuelve a poner la contraseña anterior, o parte de cero
   (se borran los datos):
         docker compose down -v
         docker compose up -d --build
   y repite el PASO 5.

PROBLEMA 12: desde el teléfono aparece "Bad Request (400)" o la
página no carga
   Causas y soluciones:
   - "Bad Request (400)": la IP o el dominio con que entras no está
     en ALLOWED_HOSTS. Agrégalo al .env y recrea los contenedores
     (ver PROBAR DESDE EL TELÉFONO O LA TABLETA).
   - La página no carga (se queda esperando): el teléfono no está en
     el mismo Wi-Fi, o el Firewall de Windows bloquea el puerto 8000.
     En Windows marca la red Wi-Fi como "Privada" y permite el
     puerto 8000 (o acepta el aviso de Docker Desktop si aparece).
   - Se ve el diseño antiguo: recarga con Ctrl+F5 en el PC, o borra
     los datos del sitio en el navegador del teléfono.

=======================================================