# Plataforma de Gestión de Facturas

> En la carpeta [`movilidad/`](movilidad/README.md) está la **Plataforma de Planillas de Movilidad** (multiusuario, con firma y correlativo por usuario), que es independiente de esta.

Aplicación web para llevar el control de tus **facturas emitidas**. Lee automáticamente los
PDF / XML / ZIP que se guardan en tu carpeta **"Facturas Repositorio" de OneDrive** y mantiene
actualizado un panel con lo facturado, cobrado, por cobrar y vencido.

```
Correo con factura ──► Power Automate ──► OneDrive / Facturas Repositorio ──► Plataforma (sincroniza cada 15 min)
```

## Qué hace

- **Sincronización automática** con la carpeta de OneDrive (incluye subcarpetas), cada `SYNC_INTERVAL_MINUTES` o con el botón *Sincronizar*.
  Solo procesa archivos nuevos o modificados.
- **Lee los datos de cada comprobante**:
  - **XML UBL 2.1 (SUNAT)** → lectura exacta: serie-número, fechas, RUC y razón social de emisor y cliente, moneda, subtotal, IGV y total.
  - **ZIP** (como los envía SUNAT / el OSE) → extrae el XML de dentro.
  - **PDF** → lectura por texto, ajustada a la **representación impresa de SUNAT (SEE-SOL)**: serie-número, fechas,
    RUC y razón social, subtotal, IGV, total, **detracción**, **monto neto pendiente de pago**, vencimiento de la cuota y orden de compra.
    Para otros diseños de PDF la lectura es aproximada. Si falta algún dato clave, la factura queda marcada **"revisar"** para que la completes.
  - Si una factura llega en PDF y XML, **se unen en un solo registro** (el XML tiene prioridad).
- **Detracciones**: si la factura tiene detracción, la plataforma separa el total facturado del **neto a cobrar**
  (lo que te paga el cliente). "Por cobrar" y "Vencido" usan el neto; las detracciones se muestran aparte.
- **Gestión de cobranza**: estados *pendiente / pagada / anulada*, **vencida** automática según la fecha de vencimiento
  (si no viene, se usa `DIAS_CREDITO_DEFECTO`), fecha de pago y notas.
- **Ediciones manuales protegidas**: lo que corrijas a mano no se sobrescribe en la siguiente sincronización.
- Panel con indicadores en S/ y US$, facturación por mes, principales clientes, búsqueda y filtros.
- **Exportar a Excel** (CSV con `;` y coma decimal), ver el PDF original, subir archivos manualmente y crear facturas a mano.

## Instalación

### Windows (lo más fácil)

1. Instala Python desde <https://www.python.org/downloads/> marcando **"Add python.exe to PATH"**.
2. Haz doble clic en **`iniciar.bat`**. La primera vez instala lo necesario (1-2 min) y abre `.env` en el
   Bloc de notas para que pongas tu carpeta y tu RUC. Luego se abre el navegador en <http://localhost:8000>.
3. Las siguientes veces, doble clic en `iniciar.bat` y listo. Deja la ventana negra abierta mientras la uses.

> Guarda la carpeta del programa **fuera** de "Facturas Repositorio" (por ejemplo en `C:\PlataformaFacturas`).

### Manual (cualquier sistema)

Requiere Python 3.10 o superior.

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate     macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # en Windows: copy .env.example .env
```

Edita `.env` (ver abajo) y arranca:

```bash
uvicorn app.main:app --port 8000
```

Abre <http://localhost:8000>.

> ¿Quieres probarla antes con datos ficticios? `pip install reportlab && python scripts/generar_ejemplos.py`
> y deja `LOCAL_FOLDER=./data/ejemplo_facturas`.

## Conectar tu carpeta de OneDrive

Hay dos formas. **La opción A es la más simple.**

### Opción A — Carpeta sincronizada en tu PC (recomendada)

Si tienes la app de OneDrive instalada, la carpeta ya existe en tu disco. Solo indica su ruta:

```ini
SOURCE_MODE=local
LOCAL_FOLDER=C:\Users\TU_USUARIO\OneDrive\Facturas Repositorio
MI_RUC=20XXXXXXXXX        # si emites con varias empresas: 20XXXXXXXXX,20YYYYYYYYY
```

> En OneDrive, haz clic derecho en la carpeta → **"Mantener siempre en este dispositivo"** para que los
> archivos se descarguen y la app pueda leerlos.

### Opción B — Directo desde la nube (Microsoft Graph)

Útil si la app corre en un servidor sin OneDrive instalado.

1. Entra a <https://entra.microsoft.com> → **Registros de aplicaciones** → **Nuevo registro**.
   - Nombre: `Plataforma Facturas`.
   - Tipos de cuenta: *Cuentas en cualquier directorio organizativo y cuentas Microsoft personales*.
2. En **Autenticación** → *Configuración avanzada* → activa **Permitir flujos de clientes públicos** → Guardar.
3. En **Permisos de API** → Agregar → Microsoft Graph → *Permisos delegados* → `Files.Read`.
4. Copia el **Id. de aplicación (cliente)** en `.env`:

```ini
SOURCE_MODE=onedrive
ONEDRIVE_FOLDER=Facturas Repositorio
MS_CLIENT_ID=xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx
MS_TENANT=common          # "consumers" si es OneDrive personal
```

5. En la app pulsa **Conectar OneDrive**, ingresa el código en la página de Microsoft y listo.
   El acceso se guarda en `data/msal_token_cache.json` y se renueva solo (solo lectura: la app nunca modifica tus archivos).

## Guardar automáticamente los adjuntos del correo en OneDrive

Si aún no tienes este paso configurado, hazlo con **Power Automate** (<https://make.powerautomate.com>):

1. **Crear** → *Flujo de nube automatizado* → desencadenador **"Cuando llega un correo electrónico nuevo (V3)"** (Outlook).
   - *Solo con datos adjuntos*: **Sí** · *Incluir datos adjuntos*: **Sí**.
   - Opcional: filtra por *Carpeta*, *De* o *Filtro de asunto* (p. ej. `Factura`).
2. Agrega **"Aplicar a cada uno"** sobre *Datos adjuntos*.
3. Dentro, agrega una **Condición**: *Nombre de datos adjuntos* termina en `.pdf` **o** `.xml` **o** `.zip`.
4. En *Sí*: **"Crear archivo"** (OneDrive para la Empresa / OneDrive):
   - Ruta: `/Facturas Repositorio` (puedes usar subcarpetas por año/mes, la app las recorre todas)
   - Nombre: *Nombre de datos adjuntos* · Contenido: *Contenido de datos adjuntos*.
5. Guarda y envíate un correo de prueba.

Desde ese momento: llega el correo → el PDF/XML se guarda en OneDrive → la plataforma lo lee en la siguiente sincronización.

## Configuración (`.env`)

| Variable | Descripción | Por defecto |
|---|---|---|
| `SOURCE_MODE` | `local` u `onedrive` | `local` |
| `LOCAL_FOLDER` | Carpeta a leer en modo local | `./data/ejemplo_facturas` |
| `ONEDRIVE_FOLDER` | Ruta en OneDrive en modo nube | `Facturas Repositorio` |
| `MS_CLIENT_ID`, `MS_TENANT` | App registrada en Entra ID (modo nube) | — / `common` |
| `MI_RUC` | Tu RUC (o varios separados por coma); mejora la lectura de PDF (emisor vs. cliente) | — |
| `SYNC_INTERVAL_MINUTES` | Frecuencia de sincronización (0 = solo manual) | `15` |
| `DIAS_CREDITO_DEFECTO` | Días para calcular el vencimiento si no viene en la factura | `30` |
| `DATA_DIR` | Base de datos SQLite y copia de los archivos | `./data` |

## Estructura

```
app/
  main.py            API REST + servidor de la interfaz
  sync.py            Sincronización: detecta cambios, lee y une datos en la BD
  models.py          Facturas, archivos y registro de sincronizaciones (SQLite)
  parsers/           Lectores de XML UBL (SUNAT), ZIP y PDF
  sources/           Origen de archivos: carpeta local u OneDrive (Graph)
  static/            Interfaz web (HTML/CSS/JS sin dependencias)
scripts/generar_ejemplos.py   Crea facturas de prueba
tests/               Pruebas (pytest)
```

### API

| Método | Ruta | Uso |
|---|---|---|
| GET | `/api/facturas?q=&estado=&moneda=&desde=&hasta=` | Listar / filtrar (`estado`: pendiente, vencida, pagada, anulada, revisar) |
| GET/PATCH/DELETE | `/api/facturas/{id}` | Ver / editar / eliminar |
| POST | `/api/facturas` | Crear a mano |
| POST | `/api/subir` | Subir PDF/XML/ZIP |
| GET | `/api/resumen` | Indicadores |
| GET | `/api/exportar.csv` | Exportar |
| POST | `/api/sync` · GET `/api/sync/estado` | Sincronizar / estado |

Documentación interactiva en <http://localhost:8000/docs>.

## Pruebas

```bash
pip install -r requirements-dev.txt
pytest
```
