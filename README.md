<div align="center">

<img src="data/icons/local.arocca.GnomeAILens.svg" width="96" alt="">

# GNOME AI Lens

**Seleccione una zona de la pantalla en GNOME y consulte a Claude o a ChatGPT sobre su contenido.**

[![CI](https://github.com/alexisrocca/gnome-ai-lens/actions/workflows/ci.yml/badge.svg)](https://github.com/alexisrocca/gnome-ai-lens/actions/workflows/ci.yml)
[![Licencia: MIT](https://img.shields.io/badge/licencia-MIT-blue.svg)](LICENSE)
![GNOME 49–51](https://img.shields.io/badge/GNOME-49%E2%80%9351-4a86cf?logo=gnome&logoColor=white)
![GTK 4 + libadwaita](https://img.shields.io/badge/GTK%204-libadwaita-4a86cf)
![Claude Code](https://img.shields.io/badge/Claude%20Code-CLI-d97757)
![Codex](https://img.shields.io/badge/Codex-CLI-10a37f)
![Arch Linux](https://img.shields.io/badge/Arch%20Linux-1793D1?logo=archlinux&logoColor=white)

</div>

GNOME AI Lens funciona sobre la sesión de Claude Code del usuario (`claude -p`) y, para
conversar con ChatGPT, sobre la de Codex CLI (`codex app-server`). No requiere claves de
API: utiliza el plan contratado de Claude o de ChatGPT.

## Uso

| Atajo global | Acción |
|---|---|
| Super+Shift+A | Seleccionar una zona. Arrastrar define un rectángulo; un clic envía la ventana completa. Esc cancela. La captura se adjunta en la vista inmersiva, salvo que el chat ya esté abierto en su ventana. |
| Super+Shift+C | Abrir la vista inmersiva: el chat en el borde derecho de la pantalla. Si el chat está al frente, lo oculta. |

El ícono del panel ofrece las mismas acciones y la opción de iniciar una conversación nueva.

La vista inmersiva también se abre al llevar el puntero a la **esquina inferior derecha** de
la pantalla y empujarlo contra ella, del mismo modo que la esquina superior izquierda abre
la vista de actividades; volver a hacerlo la cierra. Pasar cerca de la esquina no la
activa. En Preferencias → Atajos se elige otra esquina (superior derecha o inferior
izquierda) o se desactiva.

La **vista inmersiva** muestra el chat completo sobre el borde derecho de la pantalla,
con cada parte de la conversación en un globo. Su estilo se elige en Preferencias →
Apariencia: un panel esmerilado que desenfoca lo que queda detrás (en GNOME 51 o
posterior), con la opacidad de su fondo ajustable, o un degradado que se oscurece hacia el borde, sin desenfoque. Su ancho se adapta al ancho lógico de la
pantalla, de modo que en pantallas chicas o con escalado no cubre la mayor parte. Entra deslizándose desde fuera del borde, con el contenido en cascada detrás: el campo
de texto, los globos desde el último mensaje y el encabezado (el degradado, en cambio,
aparece con un fundido en su lugar). Al cerrarse, primero se retira el contenido y luego
la vista sale por el borde. Ofrece las funciones de la ventana: historial (que se
abre desde la derecha, también en globos), búsqueda, adjuntos, permisos, modelo y
esfuerzo. Su encabezado solo tiene los botones de nueva conversación, historial y *Abrir
en una ventana*, con el título de la conversación a la izquierda; el menú (exportar,
Preferencias, salir) está en la ventana. El contenido se desvanece al pasar por debajo del
encabezado y por encima del campo de texto, y el botón *Ir al final* aparece a un costado,
sin tapar el texto. La barra inferior reúne asistente, modelo y esfuerzo en un solo
selector, muestra el uso en números solo cuando se acerca a un límite y recuerda que Esc
cierra la vista. Una conversación vacía muestra, junto al campo de texto, las formas de
empezar (marcar una zona, con su atajo; una ventana; archivos) y las últimas
conversaciones, para retomarlas. No se puede arrastrar, maximizar ni acoplar como una
ventana: siempre vuelve al borde. Si hay una conversación
abierta, o cerrada hace menos de 30 minutos, la continúa; en caso contrario, empieza una
nueva. Esc, un clic fuera del chat (sobre el degradado, el escritorio, la barra superior u
otra ventana) o el mismo atajo la cierran, y el botón
*Abrir en una ventana* pasa el chat a la ventana habitual.

- Es posible adjuntar varias capturas antes de enviar, arrastrar imágenes a la ventana o
  pegarlas con Ctrl+V (por ejemplo, una imagen copiada en el navegador). Los archivos
  copiados en el gestor de archivos también se adjuntan al pegarlos, y un texto pegado
  de más de 40 líneas o 2000 caracteres se adjunta como archivo en lugar de ocupar el campo.
- También se pueden adjuntar **archivos** (con el botón **+** del campo de texto o arrastrándolos): los archivos de
  texto de hasta 200 KB se envían con su contenido; los demás (PDF, archivos grandes o
  binarios) se indican por su ruta para que el asistente los lea con sus herramientas.
- Debajo de cada respuesta se indican el modelo que respondió y cuánto tardó, con
  botones para copiar la respuesta y, en la última, para volver a responderla. El
  historial agrupa las conversaciones por período (Hoy, Ayer, Últimos 7 días…).
- Después de la primera respuesta, el asistente le pone a la conversación un **título
  breve** (con una consulta aparte, sin herramientas, que usa unos pocos tokens del plan);
  hasta entonces, o si se desactiva en Preferencias → Historial, el título es el primer
  mensaje.
- El botón de **marcar zona**, junto al **+** del campo de texto, inicia una captura.
- Enter envía y Mayús+Enter agrega una línea. Con el campo vacío, ↑ y ↓ recorren los
  mensajes enviados en la conversación; el botón *Editar* de cada mensaje lo copia al
  campo para corregirlo. Al escribir con el foco en otro lugar de la ventana, el texto va
  al campo.
- Al escribir **/** aparecen los **comandos**: las acciones rápidas (`/explicar`,
  `/traducir`, `/extraer`, `/resolver`) colocan su pedido en el campo, y `/zona`,
  `/nueva`, `/buscar` y `/exportar` ejecutan la acción. ↑ y ↓ eligen; Enter o Tab
  confirman; Esc cierra la lista.
- Con `libspelling` y un diccionario instalados (por ejemplo, `hunspell-es_ar`), el campo
  marca los errores de **ortografía** y el menú contextual ofrece correcciones.
- Un mensaje escrito mientras el asistente responde queda **en cola** y se envía al
  terminar la respuesta. *Enviar ahora* detiene la respuesta y lo envía; el botón de
  edición lo devuelve al campo de texto.
- Si una respuesta falla, el aviso de error ofrece **Reintentar**, que envía de nuevo el
  último mensaje con sus adjuntos.
- El **razonamiento** del asistente (cuando lo informa) se muestra plegado en una línea
  discreta sobre la respuesta, con el tiempo que llevó («Razonó 14 s»); al pulsarla se
  despliega completo. La **lista de tareas** que arma
  para trabajos largos se muestra como checklist, y la más reciente pliega las anteriores.
- Las ediciones de archivos se muestran como **diff**, con las líneas quitadas en rojo y
  las agregadas en verde, tanto en los pasos como en los pedidos de permiso. Si una
  herramienta devuelve imágenes (por ejemplo, al leer un PNG), se muestran en el paso.
- Las **tablas** de Markdown se muestran como tablas, y los bloques de código indican su
  lenguaje y, con GtkSourceView, se resaltan con los colores del tema.
- Ctrl+F **busca en la conversación** (Enter y Mayús+Enter recorren los resultados). Al
  abrir una conversación encontrada desde la búsqueda del historial, se muestra dónde
  aparece el texto.
- El menú principal permite **exportar** la conversación a Markdown, con sus capturas en
  una carpeta junto al archivo.
- El selector del asistente incluye el **modelo** (Opus, Sonnet y Haiku en Claude; los
  que ofrezca la cuenta en ChatGPT). El cambio reinicia el asistente en la misma
  conversación.
- Las conversaciones largas se abren con sus últimos mensajes; los anteriores se cargan
  al desplazarse hacia arriba. El desplazamiento es suave: al seguir la respuesta, al ir
  al final, al saltar a un resultado de búsqueda y con la rueda del mouse.
- Los **pasos** del asistente (leer un archivo, ejecutar un comando, buscar en la web) se
  muestran con su nombre y el dato principal. Los pasos consecutivos se agrupan en una
  sola línea («3 pasos») que indica el paso en curso; al pulsarla se despliega la lista,
  y cada paso muestra el detalle completo y su resultado.
- La ventana recuerda su tamaño. En ventanas angostas la barra inferior se compacta y el
  historial se superpone al chat; en ventanas bajas el campo de texto crece menos.
- La opción *Una ventana o la pantalla* del botón **+** adjunta como contexto cualquier ventana
  abierta (aunque esté tapada por otras) o **toda la pantalla** tal como se ve, sin el
  chat. Las ventanas se listan de la más reciente a la más antigua, con su aplicación y
  su título. Por seguridad, la extensión solo entrega estas capturas mientras la ventana
  de GNOME AI Lens tiene el foco: ningún otro programa puede obtenerlas en segundo plano.
- Las acciones rápidas *Explicar*, *Traducir*, *Extraer texto* y *Resolver* envían la
  captura con la consulta correspondiente.
- Cerrar la ventana solo la oculta: la aplicación permanece en segundo plano y se inicia
  junto con la sesión.
- Debajo del campo de texto se encuentran el selector de **asistente** (Claude o
  ChatGPT; véase [ChatGPT](#chatgpt)), el de **esfuerzo** (cuánto razona el modelo antes
  de responder: de bajo a máximo, o ultra en ChatGPT; el cambio se aplica de inmediato y
  se conserva) y el uso de la **ventana de contexto**. Al pulsar sobre este último se
  muestra el detalle: tokens ocupados y **límites de uso del plan** (sesión de 5 horas y
  semana), con el horario en que se renuevan. Los límites se actualizan con cada mensaje
  enviado.
- El asistente se inicia por anticipado para que la primera respuesta no demore. Tras 10
  minutos sin uso (valor configurable en Preferencias) se cierra para liberar memoria; el
  mensaje siguiente lo vuelve a abrir y conserva el contexto.

| Atajo en la ventana | Acción |
|---|---|
| Ctrl+N | Nueva conversación |
| F9 | Historial |
| Ctrl+, | Preferencias |
| Ctrl+F | Buscar en la conversación (Ctrl+G: siguiente) |
| Enter | Con el campo vacío, permitir el pedido de permiso pendiente |
| ↑ / ↓ | Con el campo vacío, recorrer los mensajes enviados |
| / | Al comienzo del campo, mostrar los comandos |
| Ctrl+Shift+A | Seleccionar una zona |
| Esc | Cerrar la búsqueda; si no, denegar el pedido de permiso pendiente; si no, ocultar la ventana |

## Fórmulas

Las fórmulas LaTeX en una línea propia (`$$…$$`, `\[…\]`, `\begin{aligned}…`) se dibujan
con la tipografía de LaTeX y el color del tema cuando `python-matplotlib` está instalado
(se utiliza su motor mathtext; no se requiere una instalación de TeX). Las fórmulas dentro
del texto (`$…$`, `\(…\)`) se muestran como texto con subíndices y símbolos:
*x*<sub>f</sub>, Δ*t*, √2. Cada fórmula incluye un botón para copiar su código LaTeX.

## Gráficos e imágenes

El asistente puede mostrar **gráficos** sin ejecutar código ni crear archivos: describe
los datos en un bloque ` ```chart ` con JSON y la ventana los dibuja con los colores del
tema (requiere `python-matplotlib`; sin él se muestran los datos como tabla). Se admiten
barras (verticales u horizontales), líneas, áreas, dispersión y torta:

```json
{"type": "bar", "title": "Ventas por mes", "x": ["ene", "feb", "mar"],
 "series": [{"name": "2025", "values": [3, 5, 4]}], "ylabel": "millones"}
```

Cada gráfico permite ver sus datos como tabla, copiarlos y guardarlo como PNG. La paleta
sigue un orden fijo apto para daltonismo, con tonos propios para el modo oscuro.

Las **imágenes** que el asistente incluye en una línea propia (`![descripción](ruta)`) se
muestran en el chat; un clic las abre con el visor predeterminado. Los archivos locales
se cargan de inmediato. Las imágenes de internet se cargan solo al pulsar *Cargar
imagen*: cargar automáticamente una dirección escrita por el asistente podría enviar
datos a terceros si una captura contuviera instrucciones maliciosas.

## ChatGPT

El selector de asistente, en la barra inferior, permite conversar con ChatGPT mediante
Codex CLI, con la cuenta de ChatGPT del usuario (`codex login`). Cada conversación
conserva el asistente con el que comenzó: elegir otro inicia una conversación nueva, y
al reabrir una conversación del historial se vuelve a su asistente. La elección se
recuerda para las conversaciones nuevas.

- Los comandos se ejecutan en el sandbox de solo lectura de Codex; todo lo que requiera
  más (escribir archivos, acceder a la red) se presenta como un pedido de permiso en la
  ventana, con independencia de la configuración de Codex.
- Se utiliza el modelo configurado en Codex (`~/.codex/config.toml`), salvo que
  `codex_model` indique otro en `config.json`. El esfuerzo elegido se guarda en
  `codex_effort`, de forma independiente del de Claude.
- Los límites de uso del plan se muestran en cuanto Codex se inicia.
- Codex utiliza sus propios servidores MCP. Las opciones *Servidores MCP* y *Sin pedir
  permiso* de las Preferencias se aplican solo a Claude.

## Permisos

Claude y ChatGPT pueden leer archivos, buscar en la web y ejecutar comandos. Toda acción que
modifique el sistema (ejecutar comandos, editar o crear archivos) se presenta como una
tarjeta con las opciones **Permitir**, **Permitir siempre** y **Denegar**; si la ventana
está oculta, se envía una notificación. *Permitir siempre* tiene efecto únicamente durante
la conversación en curso. En **Preferencias → Sin pedir permiso** se definen las
herramientas que se ejecutan sin confirmación.

## Historial

Cada conversación se guarda automáticamente, junto con sus capturas, en
`~/.local/share/gnome-ai-lens/history/`. **F9** abre el historial, donde es posible buscar,
reabrir o eliminar conversaciones.

Al reabrir una conversación, el asistente retoma el contexto completo (`claude --resume`
o `thread/resume` de Codex). Si ya no dispone de esa sesión (porque fue eliminada o
porque cambió la carpeta de trabajo), la conversación continúa en una sesión nueva a
partir de la transcripción guardada, que incluye solo texto.

## Instalación

Requisitos: GNOME 49 a 51, Claude Code o Codex CLI (o ambos) instalados y con la sesión
iniciada,
`python-gobject`, `gtk4` y `libadwaita`. Opcionales: `python-matplotlib`, para dibujar las
fórmulas LaTeX y los gráficos; `gtksourceview5`, para resaltar la sintaxis del código, y
`libspelling` con un diccionario de `hunspell` (por ejemplo, `hunspell-es_ar`), para la
corrección ortográfica.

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
partir del mensaje siguiente. El modelo de ChatGPT (`codex_model`) se define solo en ese
archivo.

La variable `GNOME_AI_LENS_DEBUG=1` habilita el registro detallado de la comunicación con
Claude Code y con Codex.

## Desarrollo

```
src/gnome_ai_lens/
  app.py          instancia única, línea de comandos y acciones
  config.py       rutas y config.json
  claude/         Claude Code: comando, protocolo stream-json, proceso y prompts
  codex/          ChatGPT mediante `codex app-server`: protocolo JSON-RPC y sesión
  conversation/   historial en disco y controlador de la conversación
  rendering/      Markdown, LaTeX y gráficos
  desktop/        capturas, atajos e imágenes
  ui/             ventana y widgets (GTK 4 + libadwaita)
extension/        extensión de GNOME Shell: capture.js, windows.js, launcher.js, immersive.js, indicator.js
tests/            pruebas unitarias y pruebas headless
docs/             ARCHITECTURE.md: diseño y responsabilidades de cada módulo
```

```sh
make test     # pruebas unitarias, de interfaz y de la extensión, todas headless
make lint     # ruff, shellcheck, JavaScript, schema y archivos .desktop
make check    # ambas
```

Las pruebas utilizan `tests/fake_claude.py` y `tests/fake_codex.py`, imitaciones de los
protocolos de Claude Code y de Codex: no consumen el plan ni modifican la configuración o
el historial del usuario. La prueba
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
- `codex app-server` está marcado como experimental: una versión nueva de Codex podría
  modificar su protocolo (se verificó con codex-cli 0.174).

## Licencia

MIT
