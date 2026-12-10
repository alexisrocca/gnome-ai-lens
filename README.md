<div align="center">

<img src="data/icons/local.arocca.GnomeAILens.svg" width="96" alt="">

# GNOME AI Lens

**Seleccione una zona de la pantalla en GNOME y consulte a Claude sobre su contenido.**

[![CI](https://github.com/alexisrocca/gnome-ai-lens/actions/workflows/ci.yml/badge.svg)](https://github.com/alexisrocca/gnome-ai-lens/actions/workflows/ci.yml)
[![Licencia: MIT](https://img.shields.io/badge/licencia-MIT-blue.svg)](LICENSE)
![GNOME 49–51](https://img.shields.io/badge/GNOME-49%E2%80%9351-4a86cf?logo=gnome&logoColor=white)
![GTK 4 + libadwaita](https://img.shields.io/badge/GTK%204-libadwaita-4a86cf)
![Claude Code](https://img.shields.io/badge/Claude%20Code-CLI-d97757)
![Arch Linux](https://img.shields.io/badge/Arch%20Linux-1793D1?logo=archlinux&logoColor=white)

</div>

GNOME AI Lens funciona sobre la sesión de Claude Code del usuario (`claude -p`), por lo que
no requiere una clave de API: utiliza el plan contratado.

## Uso

| Atajo global | Acción |
|---|---|
| Super+Shift+A | Seleccionar una zona. Arrastrar define un rectángulo; un clic envía la ventana completa. Esc cancela. |
| Super+Shift+C | Mostrar u ocultar el chat. |

El ícono del panel ofrece las mismas acciones y la opción de iniciar una conversación nueva.

- Es posible adjuntar varias capturas antes de enviar, o arrastrar imágenes a la ventana.
- El botón de ventanas, junto al campo de texto, adjunta como contexto cualquier ventana
  abierta (aunque esté tapada por otras) o **toda la pantalla** tal como se ve, sin el
  chat. Las ventanas se listan de la más reciente a la más antigua, con su aplicación y
  su título. Por seguridad, la extensión solo entrega estas capturas mientras la ventana
  de GNOME AI Lens tiene el foco: ningún otro programa puede obtenerlas en segundo plano.
- Las acciones rápidas *Explicar*, *Traducir*, *Extraer texto* y *Resolver* envían la
  captura con la consulta correspondiente.
- Cerrar la ventana solo la oculta: la aplicación permanece en segundo plano y se inicia
  junto con la sesión.
- Debajo del campo de texto se encuentran el selector de **esfuerzo** (cuánto razona
  Claude antes de responder: bajo, medio, alto, muy alto o máximo; el cambio se aplica
  de inmediato y se conserva) y el uso de la **ventana de contexto**. Al pulsar sobre
  este último se muestra el detalle: tokens ocupados y **límites de uso del plan**
  (sesión de 5 horas y semana), con el horario en que se renuevan. Los límites se
  actualizan con cada mensaje enviado.
- Claude Code se inicia por anticipado para que la primera respuesta no demore. Tras 10
  minutos sin uso (valor configurable en Preferencias) se cierra para liberar memoria; el
  mensaje siguiente lo vuelve a abrir con `--resume` y conserva el contexto.

| Atajo en la ventana | Acción |
|---|---|
| Ctrl+N | Nueva conversación |
| F9 | Historial |
| Ctrl+, | Preferencias |
| Ctrl+Shift+A | Seleccionar una zona |
| Esc | Ocultar la ventana |

## Fórmulas

Las fórmulas LaTeX en una línea propia (`$$…$$`, `\[…\]`, `\begin{aligned}…`) se dibujan
con la tipografía de LaTeX y el color del tema cuando `python-matplotlib` está instalado
(se utiliza su motor mathtext; no se requiere una instalación de TeX). Las fórmulas dentro
del texto (`$…$`, `\(…\)`) se muestran como texto con subíndices y símbolos:
*x*<sub>f</sub>, Δ*t*, √2. Cada fórmula incluye un botón para copiar su código LaTeX.

## Permisos

Claude puede leer archivos, buscar en la web y ejecutar comandos. Toda acción que
modifique el sistema (ejecutar comandos, editar o crear archivos) se presenta como una
tarjeta con las opciones **Permitir**, **Permitir siempre** y **Denegar**; si la ventana
está oculta, se envía una notificación. *Permitir siempre* tiene efecto únicamente durante
la conversación en curso. En **Preferencias → Sin pedir permiso** se definen las
herramientas que se ejecutan sin confirmación.

## Historial

Cada conversación se guarda automáticamente, junto con sus capturas, en
`~/.local/share/gnome-ai-lens/history/`. **F9** abre el historial, donde es posible buscar,
reabrir o eliminar conversaciones.

Al reabrir una conversación, Claude retoma el contexto completo (`claude --resume`). Si
Claude Code ya no dispone de esa sesión (porque fue eliminada o porque cambió la carpeta
de trabajo), la conversación continúa en una sesión nueva a partir de la transcripción
guardada, que incluye solo texto.

## Instalación

Requisitos: GNOME 49 a 51, Claude Code instalado y con la sesión iniciada,
`python-gobject`, `gtk4` y `libadwaita`. Opcional: `python-matplotlib`, para dibujar las
fórmulas LaTeX.

```sh
./install.sh               # instalación para el usuario actual (~/.local), sin sudo
./install.sh --uninstall   # desinstalación; se conservan la configuración y el historial
```

En Wayland, GNOME Shell carga una extensión nueva recién al iniciar sesión nuevamente.
Al actualizar una instalación existente, `install.sh` ofrece además una alternativa sin
cerrar sesión: copia la extensión a un directorio nuevo y muestra una línea para pegar en
Looking Glass (Alt+F2 → `lg`), que reemplaza la versión en ejecución por la nueva. Se
basa en funciones internas de GNOME Shell; si fallara, la extensión queda inactiva hasta
el próximo inicio de sesión.

**Arch / CachyOS:** `packaging/arch/PKGBUILD` genera el paquete del sistema. Luego, cada
usuario debe activar la extensión con `gnome-extensions enable gnome-ai-lens@arocca.local`.
No se recomienda combinar ambas instalaciones: la instalación de usuario tiene prioridad.

## Preferencias

Menú ⋮ → Preferencias (Ctrl+,): modelo, carpeta de trabajo, servidores MCP, tamaño de las
capturas, cierre por inactividad, herramientas que no requieren permiso, atajos globales e
historial. La configuración se guarda en `~/.config/gnome-ai-lens/config.json` y se aplica a
partir del mensaje siguiente.

La variable `GNOME_AI_LENS_DEBUG=1` habilita el registro detallado de la comunicación con
Claude Code.

## Desarrollo

```
src/gnome_ai_lens/
  app.py          instancia única, línea de comandos y acciones
  config.py       rutas y config.json
  claude/         Claude Code: comando, protocolo stream-json, proceso y prompts
  conversation/   historial en disco y controlador de la conversación
  rendering/      Markdown y LaTeX
  desktop/        capturas, atajos e imágenes
  ui/             ventana y widgets (GTK 4 + libadwaita)
extension/        extensión de GNOME Shell: capture.js, windows.js, launcher.js, indicator.js
tests/            pruebas unitarias y pruebas headless
docs/             ARCHITECTURE.md: diseño y responsabilidades de cada módulo
```

```sh
make test     # pruebas unitarias, de interfaz y de la extensión, todas headless
make lint     # ruff, shellcheck, JavaScript, schema y archivos .desktop
make check    # ambas
```

Las pruebas utilizan `tests/fake_claude.py`, una imitación del protocolo de Claude Code:
no consumen el plan ni modifican la configuración o el historial del usuario. La prueba
de interfaz puede guardar capturas de pantalla: `SCREENSHOTS=/tmp/shots make ui`.

El código, los comentarios y los mensajes de commit se escriben en inglés; la
documentación y la interfaz, en español. El diseño completo, con el diagrama de módulos y
el recorrido de un mensaje, se describe en [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
Los cambios de cada versión se registran en [CHANGELOG.md](CHANGELOG.md).

### Limitaciones conocidas

- La selección de zona utiliza `SelectArea` de GNOME Shell, que no es una API pública:
  una versión nueva de GNOME podría modificarla (por ese motivo `shell-version` se limita
  a 49–51).
- No es posible capturar una ventana minimizada: GNOME Shell no la dibuja.
- Los permisos utilizan `--permission-prompt-tool stdio`, el protocolo del SDK de agentes
  de Claude Code, que no está documentado como interfaz estable.

## Licencia

MIT
