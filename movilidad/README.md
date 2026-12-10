# Plataforma de Planillas de Movilidad

Aplicación web **multiusuario** para generar la *Planilla de gastos de movilidad por trabajador*
(DS 159-2007-EF, Art. 37 inc. a1) literal V del LIR), con el mismo diseño del modelo de RRHH.

Cada trabajador entra con su usuario y contraseña, registra sus desplazamientos y descarga su planilla en
**PDF** y **Excel** (formato ejecutivo) con su **firma** (imagen) y un **número de planilla único**:

```
DNI - número de 6 dígitos      →      42014716-000001
```

## Programa para Windows (`PlanillasMovilidad.exe`)

Versión **individual**: una sola persona la usa en su PC, **sin instalar Python** y sin inicio de sesión.
Solo se abre en ese equipo (nadie más de la red puede entrar).

**Descargar:** en GitHub → **Releases** → *Planillas de Movilidad para Windows* → `PlanillasMovilidad.exe`. También en la pestaña **Actions** → *Generar PlanillasMovilidad.exe* → la ejecución más reciente
(en verde) → sección **Artifacts** → `PlanillasMovilidad-Windows` (un .zip con el `.exe` y `LEEME.txt`).
Se genera solo cada vez que cambia la carpeta `movilidad/`.

**Usar:** copia `PlanillasMovilidad.exe` a una carpeta (p. ej. `C:\PlanillasMovilidad`) y dale doble clic. Si Windows muestra
"Windows protegió su PC": *Más información* → *Ejecutar de todas formas*. Los datos quedan en la carpeta `data` junto
al `.exe`; para actualizar el programa reemplaza solo el `.exe`.

**Generarlo a mano** (en una PC con Windows y Python): `pip install -r requirements-exe.txt` y `pyinstaller PlanillasMovilidad.spec`
(queda en `dist/`).

La versión **multiusuario** (con inicio de sesión y panel de RRHH) sigue disponible con `iniciar.bat`, descrita abajo.

## Funciones

**Trabajador**
- **Autocompletado por DNI**: al escribir un DNI (al registrarse, en *Mi perfil*, en la planilla o en RRHH → Usuarios) se traen
  de la **base de trabajadores** los apellidos y nombres, tipo de planilla, cargo, empresa, CECO y centro de costo.
  Todos los datos se pueden **editar** después; si el DNI no está en la base, se ingresan **a mano**.
- **Mi perfil**: datos del trabajador y **firma** (PNG/JPG; se quita el fondo blanco y se recortan los márgenes automáticamente).
- **N° de planilla**: `DNI-000001`. El número es una secuencia propia de cada DNI, se asigna al guardar, nunca se repite
  y **no se reutiliza** aunque la planilla se elimine. El DNI no se puede cambiar después de creada la planilla
  (para eso se elimina y se crea otra). Si ya emitías planillas, en *Mi perfil* indica el siguiente número.
- **Nueva planilla**: fecha, motivo, origen, destino y monto por viaje. El *total del día* y el *total* se calculan solos.
  Botones *Agregar fila*, *Agregar regreso* (invierte origen y destino) y *Duplicar*.
- **Revisión automática** (criterios de la hoja "INCORRECTO" del modelo):
  - No se puede guardar sin fecha, motivo, origen, destino o importe por viaje.
  - Aviso si el motivo es genérico ("MOVILIDAD", "TAXI", ...).
  - Si el total de un día supera el **tope diario (S/ 49.20)** se muestra un **aviso**, pero se puede guardar y descargar normalmente.
  - No se puede descargar sin firma.
- **Descargar PDF / Excel** en formato ejecutivo: encabezado con logo y N° de planilla, bloque de datos del trabajador
  (cargo, CECO, periodo), detalle numerado, días que exceden el tope en rojo, total en letras ("SON: ..."), firmas del
  trabajador y de Gerencia, observación legal y pie de página con N° y "Página x de y".

**Administrador (RRHH)**: el primer usuario que se registra queda como administrador.
- **Planillas**: ve las de todos, con filtros por trabajador, N° de planilla, tipo, empresa, CECO y fechas. Descarga cada una y exporta un **consolidado en Excel**.
- **Base de trabajadores**: sube el Excel de RRHH (columnas `D.N.I.`, `APELLIDOS Y NOMBRES`, `TIPO PLANILLA`, `EMP ACTUAL`,
  `CODIGO CECO`, `DESCRIPCIÓN CENTRO DE COSTO`, `CARGO EN IR`, `SEDE`, `FECHA CESE`). Cada carga reemplaza la base completa;
  los cesados se marcan con un aviso. `EMP ACTUAL` se asocia a la empresa registrada con el mismo nombre.
  > La base contiene datos personales: se guarda solo en `data/` y **no** debe subirse al repositorio.
- **Usuarios**: crea cuentas, cambia datos, contraseñas, rol, activa o desactiva cuentas y ajusta el siguiente correlativo.
- **Empresas**: razón social, RUC y **logo** (aparece en la planilla). Vienen cargadas INTEGRA RETAIL S.A.C. e INTEGRA RETAIL SELVA S.A.C.
- **Tope diario**: por defecto S/ 49.20. Cada planilla guarda el tope vigente al crearla.

## Instalación en tu PC (Windows)

1. Instala Python desde <https://www.python.org/downloads/> y marca **"Add python.exe to PATH"**.
2. Copia la carpeta `movilidad` donde quieras (p. ej. `C:\PlanillasMovilidad`).
3. Doble clic en **`iniciar.bat`**. La primera vez instala lo necesario (1-2 min). Luego se abre el navegador en <http://127.0.0.1:8001>.
4. **Crea la primera cuenta**: será la del administrador (RRHH).
5. Ve a *RRHH → Base de trabajadores* y sube el Excel de trabajadores; luego a *RRHH → Empresas* y sube el logo de cada empresa.

La ventana negra muestra la dirección que deben usar **los demás usuarios de la oficina**
(p. ej. `http://192.168.1.50:8001`). Tu PC debe estar encendida y con la ventana abierta.
Si Windows pregunta por el Firewall, permite el acceso en **Redes privadas**.

Para usar otro puerto: `iniciar.bat 8080`.

### Manual (cualquier sistema)

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate     Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn planilla.main:app --host 0.0.0.0 --port 8001
```

## Configuración (`.env`)

| Variable | Descripción | Por defecto |
|---|---|---|
| `DATA_DIR` | Carpeta con la base de datos (usuarios, planillas, firmas y logos) | `./data` |
| `DATABASE_URL` | Vacío = SQLite en `DATA_DIR`. Para PostgreSQL: `postgresql+psycopg://usuario:clave@host:5432/movilidad` | — |
| `REGISTRO_ABIERTO` | `si`: cualquiera crea su cuenta. `no`: solo RRHH crea usuarios | `si` |
| `SESION_HORAS` | Duración de la sesión | `12` |
| `COOKIE_SEGURA` | `si` solo cuando se use **HTTPS**. Con http, `no` | `no` |

> **Si instalaste la versión anterior** (correlativo 0001 por usuario): esa base de datos no es compatible.
> Renombra `data/movilidad.db` (p. ej. a `movilidad_v1.db`) y vuelve a iniciar; la aplicación te lo indicará si lo olvidas.

## Migrar a tu servidor

Todos los datos están en la carpeta **`data/`** (archivo `movilidad.db`).

1. Detén la aplicación en tu PC (Ctrl+C).
2. Copia al servidor la carpeta `movilidad` completa, **incluida `data/`** y tu `.env`.
3. En el servidor:
   - **Windows**: doble clic en `iniciar.bat`.
   - **Linux**:
     ```bash
     cd /opt/movilidad
     python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
     .venv/bin/uvicorn planilla.main:app --host 0.0.0.0 --port 8001
     ```
     Para que arranque sola, crea `/etc/systemd/system/movilidad.service`:
     ```ini
     [Unit]
     Description=Planillas de Movilidad
     After=network.target

     [Service]
     WorkingDirectory=/opt/movilidad
     ExecStart=/opt/movilidad/.venv/bin/uvicorn planilla.main:app --host 0.0.0.0 --port 8001
     Restart=always

     [Install]
     WantedBy=multi-user.target
     ```
     y luego `sudo systemctl enable --now movilidad`.

Usuarios, planillas, firmas y correlativos quedan igual.

**Copias de seguridad**: copia periódicamente la carpeta `data/`, con la aplicación detenida.

### ¿Http o https?

La plataforma funciona con **http** normal, y es suficiente dentro de la red de la oficina o por VPN.
Si la publicas en **internet**, ponle HTTPS para que las contraseñas y firmas viajen cifradas. Por ejemplo, con
[Caddy](https://caddyserver.com) delante (`movilidad.tudominio.com { reverse_proxy 127.0.0.1:8001 }`) y
`COOKIE_SEGURA=si` en `.env`.

## Seguridad

- Contraseñas guardadas con **scrypt**, nunca en texto plano.
- Sesión en una cookie `HttpOnly`.
- Bloqueo de 5 minutos tras 5 intentos fallidos.
- Protección contra peticiones de otros sitios (CSRF).
- Cada trabajador solo ve y edita sus planillas. RRHH puede verlas todas, pero no modificarlas.

## Estructura

```
planilla/
  main.py        API REST y servidor de la interfaz
  models.py      Usuarios, empresas, planillas, líneas y ajustes
  seguridad.py   Contraseñas, sesiones y bloqueo por intentos
  calculos.py    Total por día y validaciones
  correlativos.py  N° de planilla (TIPO+DNI-AA-NNNN) y contadores por DNI y año
  empleados.py   Importa la base de trabajadores (Excel) y consulta por DNI
  exportar.py    PDF (reportlab), Excel (openpyxl) y consolidado
  imagenes.py    Procesa firma y logos
  static/        Interfaz web (HTML/CSS/JS sin dependencias)
tests/           Pruebas (pytest)
```

## Pruebas

```bash
pip install -r requirements-dev.txt
pytest
```
