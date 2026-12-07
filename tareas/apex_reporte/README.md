# Tarea: reporte de APEX → carpeta de red

Descarga un reporte de Oracle APEX y lo guarda en una unidad de red con la fecha en el nombre.

```
GitHub (código, horario, claves) ──► runner en el servidor de la empresa ──► APEX (red interna)
                                                                       └──► \\servidor\carpeta
```

- El **código** vive solo en este repositorio.
- El **horario** está en `.github/workflows/apex_reporte.yml` (por defecto, de lunes a viernes a las 7:00 a. m., hora de Lima).
- El **usuario y la clave** de APEX se guardan como secretos de GitHub, nunca en el código.
- Lo **ejecuta** un servidor de la empresa que siempre está encendido (un "runner autoalojado"). No hace falta tu PC.
  La nube de GitHub no puede llegar a un APEX interno (192.168.x.x) ni a una unidad de red; por eso el servidor hace ese trabajo.

## 1. Instalar el runner en el servidor (una sola vez)

En el servidor (Windows) instala **Python 3.10+** marcando *Add python.exe to PATH*.

En GitHub: **Settings → Actions → Runners → New self-hosted runner → Windows**. Copia y pega en PowerShell (como
administrador) los comandos que muestra la página. Cuando `config.cmd` pregunte:

| Pregunta | Respuesta |
|---|---|
| Labels (etiquetas adicionales) | `apex` |
| Run as service? | `Y` |
| Usuario del servicio | una cuenta del dominio **con permiso de escritura en la carpeta de red** |

> Usa la ruta UNC (`\\servidor\compartido\...`), no la letra `Z:`. Las unidades mapeadas no existen para un servicio.

## 2. Cargar la configuración en GitHub

**Settings → Secrets and variables → Actions**

Pestaña *Secrets*:

| Nombre | Valor |
|---|---|
| `APEX_USUARIO` | usuario de APEX |
| `APEX_CLAVE` | clave de APEX |

Pestaña *Variables*:

| Nombre | Ejemplo |
|---|---|
| `APEX_LOGIN_URL` | `http://IP:8080/apex/r/APLICACION/login` (sin `?session=`) |
| `APEX_REPORTE_URL` | `http://IP:8080/apex/r/APLICACION/PAGINA` (sin `?session=`) |
| `CARPETA_RED` | `\\servidor\compartido\Reportes APEX` |
| `FORMATO` | `XLSX` o `CSV` |
| `NOMBRE_ARCHIVO` | `Reporte_{fecha}` (marcadores: `{fecha}` `{fechahora}` `{anio}` `{mes}` `{dia}`) |
| `SUBCARPETA` | `{anio}\{mes}` (opcional) |

Opcionales, si el login o el botón no son los estándar de APEX: `SEL_USUARIO`, `SEL_CLAVE`, `SEL_INGRESAR`,
`SEL_BOTON_DESCARGA` (selector CSS de un botón propio de descarga).

## 3. Probar

**Actions → Reporte APEX a carpeta de red → Run workflow**. Si falla, abre la ejecución y descarga el artefacto
`log-apex-N`: trae el log y una captura de pantalla del momento del error.

## Cambiar el horario

Edita la línea `cron` del workflow. La hora está en UTC (Lima = UTC−5): `0 12 * * 1-5` es 7:00 a. m. de lunes a viernes.

## Seguridad

Este repositorio es **público**. Con un runner autoalojado eso es un riesgo: código ajeno podría llegar a ejecutarse en
el servidor de la empresa. Antes de instalar el runner, haz el repositorio **privado**
(**Settings → General → Danger Zone → Change visibility**). El workflow además nunca se dispara con pull requests.
