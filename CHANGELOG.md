# Registro de cambios

## Sin publicar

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
