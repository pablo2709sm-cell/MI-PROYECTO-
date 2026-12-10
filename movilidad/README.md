# Plataforma de Planillas de Movilidad

Aplicación web **multiusuario** para generar la *Planilla de gastos de movilidad por trabajador*
(DS 159-2007-EF, Art. 37 inc. a1) literal V del LIR), con el mismo diseño del modelo de RRHH.

Cada trabajador entra con su usuario y contraseña, registra sus desplazamientos y descarga su planilla en
**PDF** y **Excel** con su **firma** (imagen) y un **correlativo único propio** (0001, 0002, ...).

## Funciones

**Trabajador**
- **Mi perfil**: apellidos y nombres, DNI, CECO, empresa y **firma** (PNG/JPG; se quita el fondo blanco y se recortan los márgenes automáticamente).
- **Correlativo propio**: cada usuario tiene su propia secuencia. Se asigna al guardar la planilla, nunca se repite y
  **no se reutiliza** aunque la planilla se elimine. Si ya emitías planillas, en *Mi perfil* indica el siguiente número (p. ej. 6 si la última fue 0005).
- **Nueva planilla**: fecha, motivo, origen, destino y monto por viaje. El *total del día* y el *total* se calculan solos.
  Botones *Agregar fila*, *Agregar regreso* (invierte origen y destino) y *Duplicar*.
- **Revisión automática** (criterios de la hoja "INCORRECTO" del modelo):
  - No se puede guardar sin fecha, motivo, origen, destino o importe por viaje.
  - Aviso si el motivo es genérico ("MOVILIDAD", "TAXI", ...).
  - Aviso si el total de un día supera el **tope diario** (4% de la RMV).
  - No se puede descargar sin firma.
- **Descargar PDF / Excel** con logo, CECO, correlativo, datos del trabajador, detalle, total, firma y observación.

**Administrador (RRHH)**: el primer usuario que se registra queda como administrador.
- **Planillas**: ve las de todos, con filtros por trabajador, empresa, CECO y fechas. Descarga cada una y exporta un **consolidado en Excel**.
- **Usuarios**: crea cuentas, cambia datos, contraseñas, rol, activa o desactiva cuentas y ajusta el siguiente correlativo.
- **Empresas**: razón social, RUC y **logo** (aparece en la planilla). Vienen cargadas INTEGRA RETAIL S.A.C. e INTEGRA RETAIL SELVA S.A.C.
- **Tope diario**: por defecto S/ 45.00. Cada planilla guarda el tope vigente al crearla.

## Instalación en tu PC (Windows)

1. Instala Python desde <https://www.python.org/downloads/> y marca **"Add python.exe to PATH"**.
2. Copia la carpeta `movilidad` donde quieras (p. ej. `C:\PlanillasMovilidad`).
3. Doble clic en **`iniciar.bat`**. La primera vez instala lo necesario (1-2 min). Luego se abre el navegador en <http://127.0.0.1:8001>.
4. **Crea la primera cuenta**: será la del administrador (RRHH). Luego ve a *RRHH → Empresas* y sube el logo de cada empresa.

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
