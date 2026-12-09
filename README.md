# Claude Lens

Marcás una zona de la pantalla y le preguntás a Claude, desde GNOME. Funciona
sobre tu sesión de Claude Code (`claude -p`): no hace falta una API key, usa tu plan.

- **Super+Shift+A**: marcar una zona. Arrastrá para elegir un rectángulo, o hacé
  un clic para mandar la ventana entera. Esc cancela.
- **Super+Shift+C**: mostrar u ocultar el chat.
- Ícono en el panel: marcar zona, abrir chat, nueva conversación.

Podés juntar varias capturas antes de enviar o arrastrar imágenes a la ventana.
*Explicar / Traducir / Extraer texto / Resolver* mandan la captura con ese pedido.
Cerrar la ventana solo la oculta: la app queda en segundo plano y arranca con la sesión.
Claude Code se precarga para que la primera respuesta no espere, y se cierra solo después
de 10 minutos sin uso (configurable en Preferencias) para no ocupar memoria; el mensaje
siguiente lo vuelve a abrir con `--resume`, con el mismo contexto.

| Atajo en la ventana | |
|---|---|
| Ctrl+N | conversación nueva |
| F9 | historial |
| Ctrl+, | preferencias |
| Ctrl+Shift+A | marcar zona |
| Esc | ocultar |

## Fórmulas

Las fórmulas LaTeX en su propia línea (`$$…$$`, `\[…\]`, `\begin{aligned}…`) se
dibujan como en LaTeX, con el color del tema, si está `python-matplotlib`
(usa su mathtext: no hace falta TeX). Dentro del texto (`$…$`, `\(…\)`) se muestran
como texto con subíndices y símbolos: *x*<sub>f</sub>, Δ*t*, √2. El botón de cada
fórmula copia su LaTeX.

## Qué puede hacer Claude

Lee archivos, busca en la web y ejecuta comandos. Lo que modifica algo (comandos,
editar o crear archivos) aparece como una tarjeta con **Permitir / Permitir
siempre / Denegar**; si la ventana está oculta, llega una notificación.
*Permitir siempre* vale solo para esa conversación. En **Preferencias → Sin pedir
permiso** elegís qué corre sin preguntar.

## Historial

Cada conversación se guarda sola, con sus capturas, en
`~/.local/share/claude-lens/history/`. **F9** abre el historial: buscar, reabrir o borrar.

Al reabrir una conversación Claude retoma el contexto completo (`claude --resume`).
Si Claude Code ya no tiene esa sesión (la borraste o cambiaste la carpeta de trabajo),
sigue en una nueva con la transcripción guardada, solo texto.

## Instalar

Requisitos: GNOME 49–51, Claude Code instalado y logueado, `python-gobject`, `gtk4`
y `libadwaita`. Opcional: `python-matplotlib`, para dibujar las fórmulas LaTeX.

```sh
./install.sh               # en tu usuario (~/.local), sin sudo
./install.sh --uninstall   # quedan la configuración y el historial
```

En Wayland, GNOME Shell carga una extensión nueva recién al volver a iniciar sesión.

**Arch / CachyOS:** `packaging/arch/PKGBUILD` arma el paquete del sistema (después
cada usuario activa la extensión con `gnome-extensions enable claude-lens@arocca.local`).
No mezcles las dos instalaciones: la de usuario tiene prioridad.

## Preferencias

Menú ⋮ → Preferencias (Ctrl+,): modelo, carpeta de trabajo, servidores MCP, tamaño
de las capturas, qué corre sin pedir permiso, atajos globales y el historial. Se
guardan en `~/.config/claude-lens/config.json` y se aplican desde el próximo mensaje.

`CLAUDE_LENS_DEBUG=1 claude-lens` muestra el detalle de lo que pasa con Claude Code.

## Desarrollo

```
src/claude_lens/      la app (Python, GTK 4 + libadwaita)
  app.py              instancia única, línea de comandos, acciones, notificaciones
  claude.py           el proceso `claude -p` y su protocolo stream-json
  history.py          conversaciones en disco
  config.py           rutas y config.json · prompts.py textos para Claude
  markdown.py latex.py tools.py images.py capture.py shortcuts.py
  ui/                 window, chat_view, composer, history_panel, preferences, widgets
extension/            extensión de GNOME Shell (GJS): atajos, panel y captura
tests/                unittest + pruebas headless
packaging/arch/       PKGBUILD
```

```sh
make test     # unitarias + interfaz + extensión, todo headless (mutter y gnome-shell aislados)
make lint     # compilación, schema, JS, .desktop; ruff y shellcheck si están
make check    # las dos
```

Las pruebas usan `tests/fake_claude.py`, una imitación del protocolo de Claude Code:
no gastan tu plan ni tocan tu configuración o tu historial. `make ui` también puede
guardar capturas: `SCREENSHOTS=/tmp/shots make ui`.

Cómo encaja: la extensión captura la zona (en Wayland una app común no puede) y
ejecuta `claude-lens --image <png>`; GApplication se lo pasa a la instancia que ya
corre. El botón de captura de la app le pide la captura a la extensión por D-Bus
(`local.arocca.ClaudeLensShell.Capture`) y, si no está, usa el portal de GNOME.

### Límites conocidos

- La selección de zona usa `SelectArea` de GNOME Shell, que no es API pública: una
  versión nueva de GNOME puede romperla (por eso `shell-version` es 49–51).
- Los permisos usan `--permission-prompt-tool stdio`, el protocolo que usa el SDK de
  agentes de Claude Code; no está documentado como interfaz estable.

## Licencia

MIT
