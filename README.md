# PL-Checker / IPTV Manager

Gestor de listas de reproducción IPTV con verificación de canales, detección de duplicados, vista previa y soporte de logos. Incluye extensión para VLC Media Player.

![Python](https://img.shields.io/badge/Python-3.10+-blue.svg)
![VLC](https://img.shields.io/badge/VLC-Extension-orange.svg)
![License](https://img.shields.io/badge/License-MIT-green.svg)

## 🎯 Características

- **Carga de playlists**: Soporta formatos M3U, M3U8 y XML (XMLTV)
- **Drag & Drop**: Arrastra archivos directamente a la ventana
- **Verificación de canales**: Comprueba qué canales están en línea (con pausa/detener)
- **Detección de duplicados**: Detecta canales duplicados por URL idéntica (proceso asíncrono)
- **Vista previa**: Muestra un frame del stream en vivo
- **Logos de canales**: Extrae logos del playlist o los busca en EPG
- **Limpieza**: Elimina canales offline y/o duplicados
- **Guardado**: Exporta a M3U o JSON

> 💡 **¿Necesitas categorizar canales?** Usa [PL-Categorize](../PL-Categorize/), una herramienta CLI especializada con mejor retroalimentación visual.

## Requisitos

### Dependencias del sistema

```bash
# Fedora/RHEL
sudo dnf install python3-tkinter ffmpeg

# Ubuntu/Debian
sudo apt install python3-tk ffmpeg
```

### Dependencias de Python

```bash
pip install requests pillow tkinterdnd2
```

### Instalación rápida

```bash
# Crear entorno virtual (recomendado)
python3 -m venv .venv
source .venv/bin/activate

# Instalar dependencias
pip install requests pillow tkinterdnd2
```

## Uso

### Iniciar la aplicación

```bash
python iptv_manager.py
```

### Interfaz

```text
┌─────────────────────────────────────────────────────────────────────────────┐
│  IPTV Manager                                                               │
├─────────────────────────────────────────────────────────────────────────────┤
│  [📂 Cargar] [➕ Agregar] [📺 EPG] [▶ Verificar] [🔍 Duplicados]            │
│  [🧹 Limpiar] [💾 Guardar]                                                  │
│                                                                             │
│  ┌─────────────────────────────────────────────┐  ┌───────────────────────┐ │
│  │ Estado │ Res  │ Nombre      │ URL │ Grupo  │  │      [Logo]           │ │
│  │ ONLINE │1080p │ ESPN        │ ... │Deportes│  │                       │ │
│  │ OFFLINE│  -   │ CNN         │ ... │Noticias│  │   [Vista Previa]      │ │
│  │ Pending│  -   │ HBO         │ ... │General │  │                       │ │
│  └─────────────────────────────────────────────┘  └───────────────────────┘ │
│                                                                             │
│  [Estado: 150/300 verificados (120 online, 30 offline)]    [████████░░] 50% │
│                                                                             │
│  [⏸ Pausar]  [⏹ Detener]                                                    │
└─────────────────────────────────────────────────────────────────────────────┘
```

### Funciones principales

#### 📂 Cargar Lista

Abre un diálogo para seleccionar archivos `.m3u`, `.m3u8` o `.xml`. También puedes **arrastrar y soltar** archivos directamente en la ventana.

#### ➕ Agregar Lista

Añade canales de otra playlist sin borrar los existentes. Útil para combinar múltiples fuentes.

#### 📺 Cargar EPG (Guía de Programación)

Carga un archivo XMLTV (EPG) para obtener logos de canales. **Nota**: El EPG solo proporciona logos, no canales adicionales.

#### ▶ Verificar Canales

Comprueba el estado de cada canal:

- **ONLINE** (verde): El stream responde correctamente
- **OFFLINE** (rojo): El stream no responde o da error
- **Pending** (gris): Aún no verificado

Durante la verificación puedes:

- **⏸ Pausar**: Pausa la verificación (botón cambia a "▶ Reanudar")
- **⏹ Detener**: Detiene completamente y muestra resultados parciales

#### 🔍 Detectar Duplicados

Busca canales con **URL idéntica** (normalizada). El proceso:

- Se ejecuta en segundo plano (no congela la GUI)
- Muestra progreso en tiempo real
- Marca duplicados en amarillo
- NO detecta por nombre similar (canales pueden tener nombres iguales pero URLs diferentes)

#### 🧹 Limpiar

Elimina canales según selección:

- Canales marcados como OFFLINE
- Canales marcados como duplicados

Muestra diálogo con opciones para elegir qué limpiar.

#### 💾 Guardar

Exporta la playlist a:

- **M3U/M3U8**: Formato estándar de playlist
- **JSON**: Formato con metadatos

## Formatos soportados

### M3U/M3U8

```m3u
#EXTM3U
#EXTINF:-1 tvg-id="canal1" tvg-logo="http://example.com/logo.png" group-title="Deportes",Canal 1
http://example.com/stream1.m3u8
#EXTINF:-1,Canal 2
http://example.com/stream2.m3u8
```

### XML (XMLTV)

```xml
<?xml version="1.0" encoding="UTF-8"?>
<tv>
  <channel id="canal1">
    <display-name>Canal 1</display-name>
    <icon src="http://example.com/logo.png"/>
  </channel>
</tv>
```

### JSON (exportación)

```json
{
  "playlist_info": {
    "total_channels": 150,
    "exported_at": "2025-11-26T00:30:00"
  },
  "channels": [
    {"name": "ESPN", "url": "...", "group": "Deportes", "status": "ONLINE"}
  ]
}
```

## Detección de duplicados

La detección de duplicados funciona **SOLO por URL**:

1. Se normaliza cada URL (lowercase, ordena parámetros query)
2. Se compara contra URLs ya procesadas
3. Si hay coincidencia exacta → duplicado

**NO se usa el nombre** porque:

- Canales diferentes pueden tener el mismo nombre
- El mismo canal puede tener múltiples fuentes con URLs diferentes

## Categorización de canales

> 💡 **La categorización de canales se ha movido a una herramienta independiente.**
>
> Use [PL-Categorize](../PL-Categorize/) para categorizar playlists con:
> - Interfaz CLI interactiva con barras de progreso
> - Procesamiento paralelo de alto rendimiento
> - Detección de categoría, idioma y país
> - Modo de revisión manual

## Ejecutar tests

```bash
# Tests unitarios completos
pytest test_iptv_full.py -v

# Tests funcionales
pytest test_functional.py -v

# Todos los tests
pytest -v
```

## Estructura del proyecto

```text
PL-Checker/
├── iptv_manager.py           # Aplicación GUI principal
├── vlc-extensions/
│   └── pl_checker.lua        # Extensión VLC v2.0
├── README.md                 # Esta documentación
├── LICENSE                   # Licencia MIT
├── requirements.txt          # Dependencias Python
└── .gitignore
```

## Solución de problemas

### "No se puede cargar tkinterdnd2"

```bash
pip install tkinterdnd2
```

### "ffmpeg no encontrado"

```bash
# Fedora
sudo dnf install ffmpeg
# Ubuntu
sudo apt install ffmpeg
```

### La vista previa no funciona

- Verifica que ffmpeg esté instalado: `ffmpeg -version`
- Algunos streams requieren más tiempo para responder
- Streams HLS pueden necesitar headers especiales

### Los logos no se muestran

- Verifica conexión a internet para logos remotos
- Carga un EPG para más opciones de logos
- Algunos logos pueden estar en formatos no soportados

### La GUI se congela

Si la GUI se congela durante alguna operación, es un bug. Todas las operaciones pesadas (verificación, duplicados, categorización) deberían ejecutarse en segundo plano.

---

## 🔌 Extensión VLC Media Player

PL-Checker incluye una extensión nativa para VLC que permite verificar playlists directamente desde el reproductor.

### Instalación de la extensión VLC

```bash
# Linux
cp vlc-extensions/pl_checker.lua ~/.local/share/vlc/lua/extensions/

# macOS
cp vlc-extensions/pl_checker.lua ~/Library/Application\ Support/org.videolan.vlc/lua/extensions/

# Windows
copy vlc-extensions\pl_checker.lua %APPDATA%\vlc\lua\extensions\
```

### Uso en VLC

1. Abre VLC Media Player
2. Carga una playlist (Archivo → Abrir lista de reproducción)
3. Ve a **Ver → PL-Checker**
4. Configura el timeout y conexiones paralelas
5. Haz clic en **"▶ Iniciar Verificación"**

### Funciones de la extensión

| Función | Descripción |
|---------|-------------|
| **Verificar Playlist** | Comprueba todos los canales en paralelo usando curl |
| **Guardar Playlist Limpia** | Exporta solo los canales válidos a un archivo M3U8 |
| **Configuración** | Ajusta timeout (1-30s) y conexiones paralelas (1-50) |

### Requisitos de la extensión

- VLC Media Player 3.0+
- `curl` instalado en el sistema

```bash
# Verificar curl
curl --version

# Instalar si no está disponible
# Fedora: sudo dnf install curl
# Ubuntu: sudo apt install curl
```

---

## Licencia

MIT License - Ver archivo LICENSE para detalles.

## Contribuir

1. Fork el repositorio
2. Crea una rama para tu feature (`git checkout -b feature/nueva-funcion`)
3. Commit tus cambios (`git commit -am 'Agrega nueva función'`)
4. Push a la rama (`git push origin feature/nueva-funcion`)
5. Abre un Pull Request
