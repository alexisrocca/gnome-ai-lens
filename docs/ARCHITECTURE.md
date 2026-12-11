# Arquitectura

GNOME AI Lens se compone de dos piezas: una **extensión de GNOME Shell** (GJS), que realiza
las tareas que solo pueden ejecutarse dentro del compositor, y una **aplicación GTK 4**
(Python), que mantiene la conversación con Claude Code o, para ChatGPT, con Codex.

```
 atajo / panel / D-Bus           gnome-ai-lens --image <png>           stdin/stdout
┌──────────────────────┐  spawn  ┌──────────────────────────┐  JSON  ┌─────────────────┐
│ extensión (GJS)      │ ──────▶ │ app (instancia única)    │ ◀────▶ │ claude -p       │
│ capture · windows    │ ◀────── │ controller · ui · history│        │ codex app-server│
│ launcher · indicator │  D-Bus  └──────────────────────────┘        └─────────────────┘
└──────────────────────┘ Capture() · ListWindows() · CaptureWindow() · CaptureScreen()
```

## Aplicación: paquetes y dependencias

Cada paquete tiene una única responsabilidad y depende solo de los paquetes ubicados por
debajo de él. La prueba `tests/test_architecture.py` verifica estas reglas.

```
ui/            widgets de GTK: presentan la información, no toman decisiones
  │
conversation/  la conversación: historial en disco y controlador (sin widgets)
  │
codex/         ChatGPT: traduce Codex a la interfaz de claude/ (sin GTK)
  │
claude/        Claude Code: argumentos, protocolo, proceso y prompts (sin GTK)
  │
config.py      rutas y config.json

rendering/     Markdown, LaTeX y gráficos → markup o PNG (utilizado por los widgets)
desktop/       capturas, atajos e imágenes (utilizado por app, controller y ui)
app.py         Adw.Application: línea de comandos y acciones; ensambla el conjunto
```

| Módulo | Responsabilidad |
|---|---|
| `app.py` | Instancia única (GApplication), opciones `--image/--show/--toggle/--immersive/--new`, acciones y atajos de la ventana, notificaciones. |
| `config.py` | `APP_ID`, rutas, valores predeterminados y lectura y escritura atómica de `config.json`. |
| `claude/command.py` | Ubicación del ejecutable `claude` y argumentos de invocación (los permisos siempre se solicitan por stdio). |
| `claude/protocol.py` | Funciones puras para construir los mensajes stream-json e interpretar los resultados. |
| `claude/session.py` | Ciclo de vida del proceso: inicio, lectura en hilos dedicados, entrega de eventos en el hilo de GTK, `--resume` y cierre por inactividad. |
| `claude/prompts.py` | Prompt de sistema, acciones rápidas, etiquetas de captura y transcripción. |
| `claude/tools.py` | Descripción, nombre legible, ícono, diff, imágenes del resultado, lista de tareas y recorte del uso de herramientas. |
| `claude/usage.py` | Interpretación del uso de contexto (`get_context_usage`), los límites del plan (`rate_limit_event`) y el esfuerzo vigente (`get_settings`). |
| `codex/command.py` | Ubicación del ejecutable `codex` y argumentos (`app-server`). |
| `codex/protocol.py` | Funciones puras: mensajes JSON-RPC de Codex y su traducción a eventos de Claude Code (respuestas, razonamiento, herramientas, plan como lista de tareas, permisos, modelos, contexto y límites). |
| `codex/session.py` | `CodexSession`, subclase de `ClaudeSession`: reutiliza el manejo del proceso, abre el *thread* con el primer mensaje y emite los eventos que espera el controlador. |
| `conversation/providers.py` | Los asistentes disponibles (Claude y ChatGPT): nombre, programa, sesión, niveles de esfuerzo y textos. |
| `conversation/titles.py` | Títulos breves: después de la primera respuesta, una consulta aparte al mismo asistente (`claude -p` sin herramientas ni sesión guardada, o `codex exec` efímero y de solo lectura), en un directorio vacío. |
| `conversation/history.py` | `Conversation` y `History`: un JSON y una carpeta de capturas por conversación, títulos y transcripción. |
| `conversation/controller.py` | `ConversationController`: construye los mensajes, interpreta cada evento, guarda el historial e indica a la vista qué mostrar mediante `ConversationView`. |
| `rendering/markdown.py` | Conversión de Markdown en bloques (texto, código, fórmula, gráfico, imagen) y markup de Pango. |
| `rendering/chart.py` | Lectura y validación de los bloques ` ```chart ` (JSON), su tabla de datos y su dibujo en PNG con matplotlib (opcional), con la paleta categórica para modo claro y oscuro. |
| `rendering/latex_image.py` | Conversión de una fórmula en PNG transparente mediante mathtext (matplotlib es opcional). |
| `rendering/latex_markup.py` | Conversión de una fórmula en markup de Pango con Unicode (fórmulas en línea y alternativa). |
| `desktop/capture.py` | Solicitud de capturas a la extensión por D-Bus (zona, ventana abierta o pantalla completa) o, en su defecto, al portal. |
| `desktop/shortcuts.py` | Acceso a los atajos globales, almacenados en el schema de la extensión. |
| `desktop/images.py` | Lectura y reducción de capturas, y texto que recibe el asistente por cada archivo adjunto. |
| `ui/window.py` | Construcción de la ventana e implementación de `ConversationView`. |
| `ui/chat_view.py` · `composer.py` · `history_panel.py` · `preferences.py` | Componentes de la ventana. `ChatView.set_immersive()` le da al chat el aspecto de la vista inmersiva: el contenido se desvanece en los bordes (`FadeEdges`, una máscara con `Gtk.Snapshot.push_mask`), el botón para ir al final es una pastilla y una conversación vacía muestra una página de inicio con acciones y conversaciones recientes. |
| `ui/commands.py` · `ui/spelling.py` | Comandos «/» del campo de texto (sin GTK) y campo con corrección ortográfica opcional. |
| `ui/window_picker.py` | Lista de ventanas abiertas para adjuntar una como contexto. |
| `ui/immersive.py` | Vista inmersiva: una ventana transparente con un degradado, abierta por el atajo del chat. No duplica el chat: `LensWindow.lend_content()` le presta el contenido completo de la ventana mientras está abierta, y `take_content_back()` lo devuelve. |
| `ui/status_bar.py` | Barra inferior: selectores de asistente y de esfuerzo, anillo de contexto y detalle de los límites de uso. En la vista inmersiva (`minimal`), un solo selector, el uso en números solo cerca de un límite y la pista de Esc. |
| `ui/formatting.py` | Textos de presentación sin GTK (fechas, tokens, porcentajes, niveles de esfuerzo). |
| `ui/widgets/` | Un widget por archivo: mensajes y avisos, fórmulas, gráficos e imágenes (`media.py`), pasos agrupados (`steps.py`), razonamiento (`thinking.py`), lista de tareas (`tasks.py`), tablas (`table.py`), permisos y adjuntos. `common.py` reúne el código resaltado (GtkSourceView, opcional) y los diffs. |

La extensión sigue el mismo criterio: `capture.js` (selección y captura de la zona),
`windows.js` (lista de ventanas abiertas y captura de una ventana o de la pantalla),
`launcher.js` (ejecución de la aplicación con un token de activación), `immersive.js`
(ubicación de la vista inmersiva contra el borde derecho y a la altura de la pantalla, que
una aplicación de Wayland no puede fijar por sí misma, y sus animaciones de entrada y
salida; la
reconoce por el identificador de la aplicación y el título de la ventana), `hotcorner.js`
(la esquina inferior derecha, que abre la vista inmersiva), `indicator.js` (ícono y menú
del panel) y `extension.js`, que únicamente los conecta.

`hotcorner.js` reproduce la esquina activa de GNOME Shell (`ui/layout.js`), en la esquina
que indica la clave `hot-corner-position` (inferior derecha, superior derecha o inferior
izquierda; la superior izquierda es la de GNOME): dos barreras
del puntero (`Meta.Barrier`) a lo largo de los bordes, junto a la esquina, y un
`Layout.PressureBarrier` que la activa cuando el puntero empuja contra ellas lo
suficiente, no cuando solo pasa cerca. Solo crea las esquinas del escritorio completo: no
donde otra pantalla continúa a la derecha o debajo. Se reconstruye cuando cambian las
pantallas o las claves `hot-corner` y `hot-corner-position` de la configuración de la
extensión, que Preferencias presenta como una sola lista (una de las tres esquinas o
ninguna).

En GNOME 51, `immersive.js` fija la posición y el tamaño de la vista inmersiva con la
señal `configure` de `MetaWindow`, antes de que se dibuje el primer cuadro, de modo que la
ventana nace en su lugar; en GNOME 49 y 50 la ubica cuando se muestra. Reemplaza el efecto
de apertura del gestor de ventanas (`Main.wm.skipNextEffect`) por un deslizamiento desde
fuera del borde derecho que dibuja el compositor sobre el actor de la ventana,
independiente de la velocidad de dibujo de la aplicación. Para la salida no omite el efecto
de cierre de GNOME Shell: modifica sus transiciones (sin reducción de escala, con el fundido
al final) y le agrega el deslizamiento hacia el borde, de modo que GNOME Shell lo termina y
libera el actor como de costumbre. Antes de una captura, `settle()` concluye una salida en
curso para que no aparezca en la imagen. Con la reducción de movimiento activada, solo
aplica el fundido. El deslizamiento de entrada llega rápido y se asienta despacio
(`EASE_OUT_EXPO`, 440 ms); el de salida acelera (`EASE_IN_QUAD`, 220 ms).

La aplicación anima el contenido en cascada detrás de la ventana: el campo de texto, los
globos desde el último hacia arriba y el encabezado llegan escalonados, cada uno
desplazándose un poco más que la ventana y con la misma curva, sin cambiar de tamaño
(`pop_in` y `animate` en `ui/immersive.py`, con animaciones CSS). En el estilo de
degradado, este no se desliza con el chat: aparece con un fundido en su lugar. Al
cerrarse con Esc, con un clic fuera del chat o con el atajo, primero se retira el
contenido (clase `leaving`), luego se dibuja su estado final (clase `left`) y la ventana
se oculta en el cuadro siguiente, cuando el compositor ya recibió el cuadro sin
contenido: GNOME Shell desliza hacia afuera ese último cuadro. El estado final se fija en
lugar de depender del último cuadro de la animación, y su opacidad es 0,01 y no 0, porque
GTK 4.24 no vuelve a dibujar un widget cuya opacidad llega a 0 y conserva lo último que
dibujó. Lo que oculta la vista por otros motivos (el paso a la ventana, una captura) lo
hace de inmediato. El degradado es una sola capa del ancho de la ventana, que se
oscurece hasta el chat y es uniforme debajo de él; dos capas contiguas mostrarían una
línea entre ambas con escalado fraccionario. El mismo enfoque utiliza la extensión
ddterm.

La vista no se mueve ni cambia de tamaño. La aplicación impide que los encabezados, tanto
los del chat como los de un diálogo abierto sobre la vista (Preferencias), arrastren la
ventana. Además, `immersive.js` la devuelve a su lugar cada vez que cambia de posición o
de tamaño, o se maximiza o se acopla a un lado (por un atajo de teclado, por ejemplo), y
al terminar un arrastre. Si la pantalla no permite ubicarla exactamente allí, la deja
lo más cerca posible, sin reintentar.

El ancho de la ventana lo fija `immersive.js` según el ancho lógico del área de trabajo
(1000, 800 o 620 px); la aplicación deriva de ese ancho, mediante puntos de quiebre de
libadwaita, el del chat (560, 480 o 400 px), que un `Adw.Clamp` mantiene exacto aunque
el contenido sea más ancho. La vista tiene dos estilos, que se eligen en Preferencias (clave `immersive_style` de la
configuración) y se aplican de inmediato como clases CSS de la ventana: `frosted`, un
panel esmerilado, y `shade`, un degradado sin desenfoque. En el estilo esmerilado, la opacidad del fondo
oscuro del panel es configurable (clave `immersive_opacity`): la vista la aplica con un
proveedor de CSS propio, de mayor prioridad que `style.css`, que se recarga al cambiarla.
El desenfoque de lo que queda detrás del chat es nativo: la regla CSS `backdrop-filter`
del panel sobre el que se apoya el chat hace que GTK (4.24 o posterior) solicite al
compositor, mediante el protocolo de Wayland `ext-background-effect-v1`, que desenfoque esa
zona. GNOME Shell lo admite desde la versión 51 y determina la intensidad. Como el
protocolo aplica un desenfoque uniforme a toda la zona, el chat se presenta como un panel
esmerilado de borde definido. Sin compatibilidad con el protocolo, el panel solo se
oscurece. En el estilo de degradado, este se oscurece de forma gradual hasta el chat y es
más intenso debajo de él, para que el texto se lea sobre cualquier fondo.

## Recorrido de un mensaje

1. Al enviar, `LensWindow.send()` toma el texto y las capturas del `Composer` e invoca
   `ConversationController.send()`.
2. El controlador reduce las capturas, las guarda en la conversación, construye los
   bloques de contenido (`protocol`) y los entrega a `ClaudeSession.send()`.
3. `ClaudeSession` escribe en la entrada estándar de `claude -p`; un hilo lee la salida y
   entrega cada evento en el hilo de GTK.
4. El controlador interpreta cada evento (`stream_event`, `assistant`, `control_request`,
   `result`, entre otros), guarda lo que corresponde en `Conversation` y notifica a la
   vista: `begin_reply`/`append_reply`, `add_tool`, `ask_permission`, `show_status`, etc.
5. La respuesta a un pedido de permiso regresa por `ConversationController.answer_permission()`.
6. Al iniciarse cada proceso (evento propio `_started`) y tras cada `result`, el
   controlador envía pedidos de control (`get_context_usage`, `get_settings`) mediante
   `ClaudeSession.request()`, que entrega cada respuesta a su callback; los
   `rate_limit_event` llegan como eventos. La vista los recibe en `show_context`,
   `show_effort` y `show_limits`. El esfuerzo se cambia en vivo con `apply_flag_settings`.

Con ChatGPT el recorrido es el mismo: `CodexSession` recibe los mismos bloques de
contenido, los envía como `turn/start` y convierte cada notificación de Codex en el
evento equivalente de Claude Code (`item/agentMessage/delta` en `stream_event`,
`commandExecution` en `tool_use`/`tool_result`, `requestApproval` en `control_request`,
`turn/completed` en `result`). Los pedidos de control se responden con lo último que
informó Codex (`thread/tokenUsage/updated`, el esfuerzo del *thread*).

## Decisiones de diseño

- **Claude Code CLI en lugar de la API**: se utiliza la sesión iniciada por el usuario,
  sin claves de API.
- **Permisos siempre en la ventana**: `--permission-mode default` y
  `--permission-prompt-tool stdio`, con independencia de la configuración de Claude Code.
  *Permitir siempre* se limita a la sesión (`destination: session`).
- **Un solo vocabulario de eventos**: el controlador interpreta únicamente eventos de
  Claude Code; Codex se traduce a ellos en `codex/`. Agregar otro asistente consiste en
  escribir otra traducción y registrarla en `conversation/providers.py`.
- **Un asistente por conversación**: cada conversación guarda su `provider` y su sesión
  (`session_id` de Claude Code o id del *thread* de Codex), por lo que no se mezclan
  contextos. El controlador mantiene una sesión por asistente y los límites de uso de
  cada uno por separado.
- **ChatGPT con permisos en la ventana**: cada *thread* se abre con el sandbox
  `read-only` y la política `on-request`, con independencia de la configuración de
  Codex. *Permitir siempre* equivale a `acceptForSession`.
- **Controlador independiente de los widgets**: toda la lógica se prueba sin pantalla
  (`tests/test_controller.py`); la interfaz se prueba por separado en un mutter headless.
- **Sesiones perdidas**: si `--resume` falla, la conversación continúa a partir de la
  transcripción guardada.
- **Capturas sin interacción**: `ListWindows`, `CaptureWindow` y `CaptureScreen` no
  requieren que el usuario seleccione nada, por lo que la extensión solo responde
  mientras la ventana de GNOME AI Lens tiene el foco (GNOME Shell restringe de forma
  similar su propia API de capturas). Las ventanas se capturan con `paint_to_content`,
  de modo que no importa si otras las cubren.
- **Consumo de memoria**: el proceso de Claude Code se cierra tras `idle_minutes` sin uso
  y se retoma con `--resume`.
- **Idiomas**: el código, los comentarios y los mensajes de commit se escriben en inglés;
  la documentación y la interfaz, en español.

## Pruebas

| Comando | Alcance |
|---|---|
| `make unit` | Funciones puras, sesión y controlador frente a `tests/fake_claude.py` y `tests/fake_codex.py`. |
| `make ui` | La aplicación real en `mutter --headless`, con un D-Bus propio. |
| `make shell` | La extensión en un `gnome-shell --headless` aislado. |
| `make lint` | ruff, shellcheck, `node --check`, schema y archivos `.desktop`. |
