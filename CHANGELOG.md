# Registro de cambios

## Sin publicar

- **Vista inmersiva más pulida:**
  - El contenido se desvanece al pasar por debajo del encabezado y por encima del campo de
    texto, en lugar de cortarse en seco.
  - *Ir al final* es una pastilla clara a un costado, sobre la zona desvanecida, que ya no
    tapa el texto.
  - El mensaje propio usa un tono más oscuro del color de acento, con texto blanco
    legible (contraste superior a 4,5:1); la hora va debajo del globo.
  - El título de la conversación va a la izquierda, sin negrita, y una conversación
    vacía no muestra título.
  - Encabezado, globos, campo de texto y barra inferior comparten los mismos bordes.
  - La barra inferior reúne asistente, modelo y esfuerzo en un solo selector («Opus ·
    medio»), muestra el uso en números solo cerca de un límite y recuerda que Esc cierra.
  - Una conversación vacía muestra, junto al campo de texto, las formas de empezar (marcar
    una zona, con su atajo; una ventana; archivos) y las últimas tres conversaciones.
  - El campo de texto muestra un anillo del color de acento al escribir, y en el
    degradado dos velos suaves dan base al encabezado y al campo sobre fondos claros.
  - Más margen entre el contenido y los bordes de la pantalla (24 px).
- **Clic fuera de la vista inmersiva:** la cierra también cuando es sobre el escritorio, la
  barra superior u otra ventana, más allá del ancho de la vista. Antes solo la cerraba un
  clic sobre su propio degradado. Un diálogo de la vista (el selector de archivos) no la
  cierra.
- **Títulos breves:** después de la primera respuesta, el asistente escribe un título corto
  para la conversación, con una consulta aparte sin herramientas ni historial (el modelo
  más chico en Claude; esfuerzo bajo en ChatGPT). Se desactiva en Preferencias → Historial.
- **Respuestas más compactas:** menos interlineado y media línea entre párrafos.
- **Razonamiento:** una línea discreta con el tiempo que llevó («Razonó 14 s»), que se
  despliega como antes.
- **Campo de texto:** el texto de ejemplo es más corto, la pista indica que **/** muestra
  las acciones y un botón junto al **+** marca una zona de la pantalla. La hora de cada
  mensaje propio va debajo del globo.

- **Animaciones de la vista inmersiva, en cascada:** la vista entra con una curva que
  llega rápido y se asienta despacio, y el contenido llega detrás, escalonado: el campo de
  texto, los globos desde el último hacia arriba y el encabezado, cada uno con un
  desplazamiento propio y sin cambiar de tamaño (antes, los globos aparecían con un
  pequeño rebote de escala que desenfocaba el texto). Al cerrarse, primero se retira el
  contenido y luego la vista sale por el borde.

- **Captura en la vista inmersiva:** una captura hecha con Super+Shift+A (o desde el
  ícono del panel) se adjunta en la vista inmersiva, salvo que el chat ya esté abierto en
  su ventana. Una captura pedida desde el chat vuelve, como antes, adonde se pidió.
- **Encabezado de la vista inmersiva:** sin el botón de cerrar ni el menú; solo quedan
  nueva conversación, historial y *Abrir en una ventana*. La vista se cierra con Esc, con
  un clic fuera del chat o con el mismo atajo, y el menú está en la ventana.

- **Esquina activa:** llevar el puntero a la esquina inferior derecha de la pantalla y
  empujarlo contra ella abre la vista inmersiva, como la esquina superior izquierda abre
  la vista de actividades. Funciona como la esquina de GNOME Shell (con barreras de
  presión, de modo que pasar cerca no la activa) y no actúa sobre una ventana a pantalla
  completa ni mientras se arrastra algo. En Preferencias → Atajos se elige otra esquina
  (superior derecha o inferior izquierda) o se desactiva.
- **Opacidad del panel esmerilado:** en Preferencias → Apariencia se ajusta la opacidad del
  fondo oscuro del panel, sobre el desenfoque (de 0 a 95 %; 58 % por omisión). Se aplica
  de inmediato.

## 0.8.0

- **Vista inmersiva** (Super+Shift+C): el chat completo en el borde derecho de la
  pantalla, con cada parte de la conversación en un globo. En Preferencias → Apariencia se
  elige su estilo: un panel esmerilado que desenfoca lo que queda detrás (desenfoque
  nativo de Wayland, GNOME 51 o posterior), o un degradado oscuro y suave, sin desenfoque,
  más intenso debajo del chat para que el texto se lea sobre cualquier fondo. Entra
  deslizándose desde fuera del borde derecho y sale de la misma forma; el degradado no se
  desliza, sino que aparece con un fundido en su lugar; los globos aparecen uno tras otro,
  desde el último mensaje hacia arriba. El historial y los botones de historial y de nueva
  conversación están a la derecha. El chat tiene un ancho fijo según el ancho lógico de la
  pantalla: 560 px desde 1600 px, 480 px desde 1200 px y 400 px en pantallas más chicas o
  con escalado. Conserva todas las funciones de la ventana. No se puede arrastrar,
  maximizar ni acoplar, ni siquiera desde el encabezado de un diálogo como Preferencias,
  que además no oscurece la pantalla alrededor del chat: siempre vuelve al borde. Continúa
  la conversación abierta o cerrada hace menos de 30 minutos; en caso contrario, empieza
  una nueva. Con el chat al frente, el atajo lo oculta, como antes.
- **Campo de texto:** su altura se recalcula cuando el texto termina de distribuirse en
  líneas. Antes podía conservar una altura desactualizada, con la primera línea cortada
  arriba o espacio de más debajo del texto.
- **Tamaño mínimo:** ningún elemento del chat pide más ancho que la ventana más angosta
  (360 px). Antes, una captura en un mensaje, un pedido de permiso o los botones de un
  gráfico podían exceder ese ancho, y el contenido, incluida la barra de título, se
  recortaba a la derecha. Las miniaturas se achican, y los botones de los permisos y de
  los gráficos pasan a otra línea.
- Diseño renovado, con referencias de Moose:
  - Burbuja del usuario en gris neutro, con la hora de envío.
  - Texto con más interlineado.
  - Debajo de cada respuesta, el modelo que respondió y la duración, con botones para
    copiar y, en la última, para volver a responder.
  - Campo de texto en dos filas: el texto arriba; el botón **+**, la ayuda de teclado y
    el envío debajo.
  - Código y tablas en tarjetas con una franja que indica el lenguaje y el botón de copiar.
  - Los pasos se agrupan en una tarjeta.
  - El historial se divide por período (Hoy, Ayer, Últimos 7 días…) e indica el
    asistente de cada conversación.
  - Los mensajes nuevos aparecen con una animación breve.

## 0.7.0

- **Reintentar** desde el aviso de error: envía de nuevo el último mensaje con sus adjuntos.
- **Razonamiento** visible (Claude y ChatGPT), plegado en una línea sobre la respuesta.
- **Mensajes en cola** mientras el asistente responde, con *Enviar ahora* para detenerlo.
- **Tablas** de Markdown como tablas, y código con su lenguaje y **resaltado de sintaxis**
  (GtkSourceView 5, opcional). Las ediciones de archivos se muestran como **diff** en los
  pasos y en los permisos.
- **Lista de tareas** como checklist (TodoWrite de Claude y plan de ChatGPT); las imágenes
  que devuelven las herramientas se muestran en el paso.
- Permisos con el teclado: Enter con el campo vacío permite y Esc deniega.
- **Archivos adjuntos** que no son imágenes, con un botón, arrastrándolos o pegándolos.
- **Búsqueda en la conversación** (Ctrl+F) y **exportación a Markdown**.
- **Selector de modelo** junto al del asistente; los modelos de ChatGPT se consultan a Codex.
- Las conversaciones largas se cargan a medida que se desplazan, y el **desplazamiento es
  suave** (al seguir la respuesta, al ir al final, en la búsqueda y con la rueda del mouse).
- **Gráficos** en las respuestas: el asistente describe los datos en un bloque
  ` ```chart ` (JSON) y la ventana los dibuja con los colores del tema, sin ejecutar
  código ni pedir permisos. Barras, líneas, áreas, dispersión y torta; cada gráfico se
  puede ver como tabla, copiar o guardar como PNG.
- **Imágenes** en las respuestas (`![descripción](ruta)`): los archivos locales se
  muestran de inmediato; las de internet, solo tras un clic, para evitar fugas de datos.
- **Pasos** más claros: cada herramienta se muestra con un nombre legible («Ejecutar un
  comando») y su ícono; los pasos consecutivos se agrupan en una línea que indica el paso
  en curso y se despliega en la lista completa, con el detalle y el resultado de cada uno.
- Mensajes: la respuesta en curso se actualiza solo en el bloque que cambia (las fórmulas
  y el código ya mostrados no se vuelven a dibujar); copiar y editar aparecen al pasar el
  puntero; las notas y los errores se muestran como avisos con ícono; el indicador de
  actividad muestra el tiempo transcurrido.
- Campo de texto: un solo botón **+** reúne marcar una zona, agregar una ventana y adjuntar
  archivos, y deja más espacio para escribir; **comandos** con «/» (acciones rápidas, marcar zona, nueva
  conversación, buscar y exportar); ↑ y ↓ recorren los mensajes enviados; los textos
  pegados largos y los archivos copiados en el gestor de archivos se adjuntan; corrección
  **ortográfica** opcional (libspelling); al escribir con el foco en otro lugar, el texto
  va al campo; al arrastrar archivos se indica dónde soltarlos; las imágenes adjuntas se
  amplían con un clic.
- Las fórmulas con `\boxed{…}` se dibujan con el recuadro (antes mostraban «boxed»).
- Envío: el botón se desactiva cuando no hay nada que enviar, el campo se resalta al
  tener el foco, Ctrl+V adjunta imágenes del portapapeles y ↑ recupera el último mensaje.
- Ventana: tamaño mínimo de 360 × 420 px en el que todo entra; recuerda su tamaño; el
  campo de texto, la barra inferior y los mensajes quedan alineados en ventanas anchas;
  en ventanas angostas la barra inferior se compacta y en ventanas bajas el campo crece
  menos.

## 0.6.0

- Integración con **ChatGPT** mediante Codex CLI (`codex app-server`), con la cuenta de
  ChatGPT del usuario y sin clave de API. Un selector en la barra inferior elige el
  asistente; cada conversación conserva el suyo, y el historial lo recuerda al reabrirla.
- Con ChatGPT funcionan las respuestas en streaming, las capturas, los pedidos de
  permiso (los comandos se ejecutan en un sandbox de solo lectura y lo demás se
  consulta en la ventana), la interrupción, la reanudación de conversaciones, el uso de
  contexto, los límites del plan (visibles desde el inicio) y el esfuerzo, que se guarda
  aparte del de Claude.
- Los avisos, las notificaciones y las tarjetas de permiso indican qué asistente
  responde.

## 0.5.1

- `install.sh` permite aplicar una versión nueva de la extensión sin cerrar sesión, con
  una línea para Looking Glass. Para que sea posible, el ícono del panel deja de ser una
  clase GObject registrada.
- El menú de ventanas ya no deja un espacio vacío sobre los mensajes.

## 0.5.0

- Nuevo nombre: **GNOME AI Lens** (antes Claude Lens). Cambian el comando
  (`gnome-ai-lens`), el identificador de la aplicación (`local.arocca.GnomeAILens`) y el de
  la extensión (`gnome-ai-lens@arocca.local`). `install.sh` traslada la configuración, el
  historial y los atajos de la instalación anterior y la elimina.
- Nuevo ícono de la aplicación.
- Botón para adjuntar como contexto cualquier ventana abierta, aunque esté cubierta por
  otras, o toda la pantalla sin el chat. Solo funciona mientras el chat tiene el foco.
- Barra de estado bajo el campo de texto: selector de esfuerzo (se aplica sin reiniciar
  Claude Code y se conserva en la configuración), uso de la ventana de contexto y límites
  de uso del plan (sesión de 5 horas y semana) con su horario de renovación.
- Reorganización del código por responsabilidad: paquetes `claude/` (comando, protocolo y
  proceso), `conversation/` (historial y controlador), `rendering/` y `desktop/`, y un
  widget por archivo en `ui/widgets/`. La extensión se divide en `capture.js`,
  `launcher.js` e `indicator.js`. El diseño se describe en `docs/ARCHITECTURE.md`.
- La lógica de la conversación se traslada de la ventana a `ConversationController`, con
  pruebas propias que no requieren pantalla.
- Prueba de arquitectura que impide dependencias entre capas no permitidas.
- Código, comentarios y mensajes de desarrollo en inglés; documentación en español neutro.
- Reglas de lint más estrictas (orden de imports, modernización y simplificaciones);
  integración continua corregida.
- Cierre de Claude Code tras 10 minutos sin uso (configurable), con reanudación mediante
  `--resume`.

## 0.4.0

- Fórmulas LaTeX dibujadas con mathtext: sin recortes en los bordes, con soporte para
  modo claro y oscuro y para pantallas HiDPI.
- Interfaz: indicador de estado en el chat, botón para volver al final, ficha para la
  captura adjunta, atajo configurado visible en la pantalla inicial y acciones
  secundarias que aparecen al pasar el puntero.

## 0.3.0

- Primera versión: extensión de GNOME Shell y aplicación GTK 4 sobre Claude Code, con
  historial, permisos en la ventana, preferencias y paquete para Arch Linux.
