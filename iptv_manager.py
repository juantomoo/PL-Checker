import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import urllib.request
import threading
import concurrent.futures
import subprocess
import os
import io
import ssl
import queue
import logging
import re
import shutil
import urllib.parse
import xml.etree.ElementTree as ET
import json
from collections import defaultdict

# Optional import for fetching logos from web APIs
try:
    import requests
    HAS_REQUESTS = True
except ImportError:
    HAS_REQUESTS = False
    logging.warning('requests library not found – logo fallback disabled')

# Intentar importar tkinterdnd2
HAS_DND = False
TkinterDnD = None
DND_FILES = None
try:
    from tkinterdnd2 import DND_FILES as _DND_FILES, TkinterDnD as _TkinterDnD
    # Test if the library actually works
    _test_root = _TkinterDnD.Tk()
    _test_root.destroy()
    TkinterDnD = _TkinterDnD
    DND_FILES = _DND_FILES
    HAS_DND = True
except Exception as e:
    HAS_DND = False
    logging.warning(f"tkinterdnd2 no disponible: {e}. Drag & Drop desactivado.")

# Configuración de Logging
logging.basicConfig(
    filename='iptv_manager.log',
    level=logging.DEBUG,
    format='%(asctime)s - %(levelname)s - %(message)s'
)

try:
    SSL_CONTEXT = ssl._create_unverified_context()
except AttributeError:
    SSL_CONTEXT = None

try:
    from PIL import Image, ImageTk
    HAS_PREVIEW = True
except ImportError:
    HAS_PREVIEW = False
    logging.warning("PIL.ImageTk no encontrado")

class IPTVManager:
    def __init__(self, root):
        self.root = root
        self.root.title("IPTV Manager - Depurador de Listas Pro")
        self.root.geometry("1100x750")
        
        self.playlist_items = []
        self.is_checking = False
        self.check_paused = False
        self.check_stopped = False
        self.result_queue = queue.Queue()
        self.executor = None  # ThreadPoolExecutor para poder cancelarlo
        
        # Cache de logos desde EPG
        self.epg_logos = {}  # channel_id -> logo_url
        self.epg_names = {}  # channel_id -> display_name
        
        # No placeholder logo - use text only to avoid image reference issues
        self._placeholder_logo = None
        
        self.setup_ui()
        
        # Configurar Drag & Drop
        if HAS_DND:
            try:
                self.root.drop_target_register(DND_FILES)
                self.root.dnd_bind('<<Drop>>', self.on_drop)
                logging.info("Drag & Drop configurado correctamente")
            except Exception as e:
                logging.error(f"Error configuring Drag & Drop: {e}")
        else:
            logging.info("Drag & Drop no disponible - usando solo botones")
            
        logging.info("Aplicación iniciada")
        
    def setup_ui(self):
        # Top Frame: Controls
        control_frame = ttk.Frame(self.root, padding="10")
        control_frame.pack(fill=tk.X)
        
        # Botones con tooltips descriptivos
        btn_load = ttk.Button(control_frame, text="📂 Cargar Lista", command=self.load_playlist)
        btn_load.pack(side=tk.LEFT, padx=5)
        self._create_tooltip(btn_load, "Cargar playlist M3U/M3U8\n(Reemplaza la lista actual)")
        
        btn_add = ttk.Button(control_frame, text="➕ Agregar Lista", command=self.add_playlist)
        btn_add.pack(side=tk.LEFT, padx=5)
        self._create_tooltip(btn_add, "Añadir otra playlist\n(Combina con la lista actual)")
        
        btn_epg = ttk.Button(control_frame, text="📺 Cargar EPG", command=self.load_epg)
        btn_epg.pack(side=tk.LEFT, padx=5)
        self._create_tooltip(btn_epg, "Cargar guía EPG (XML)\nActualiza logos de canales existentes\no carga canales si no hay playlist")
        self.btn_check = ttk.Button(control_frame, text="▶ Verificar", command=self.start_check, state=tk.DISABLED)
        self.btn_check.pack(side=tk.LEFT, padx=5)
        self._create_tooltip(self.btn_check, "Verificar estado de canales\n(Online/Offline)")
        
        self.btn_pause = ttk.Button(control_frame, text="⏸ Pausar", command=self.toggle_pause, state=tk.DISABLED)
        self.btn_pause.pack(side=tk.LEFT, padx=5)
        self._create_tooltip(self.btn_pause, "Pausar/Reanudar verificación")
        
        self.btn_stop = ttk.Button(control_frame, text="⏹ Detener", command=self.stop_check, state=tk.DISABLED)
        self.btn_stop.pack(side=tk.LEFT, padx=5)
        self._create_tooltip(self.btn_stop, "Detener verificación\n(mantiene resultados parciales)")
        
        self.btn_duplicates = ttk.Button(control_frame, text="🔍 Duplicados", command=self.detect_duplicates, state=tk.DISABLED)
        self.btn_duplicates.pack(side=tk.LEFT, padx=5)
        self._create_tooltip(self.btn_duplicates, "Detectar canales duplicados\n(por URL idéntica)")
        
        self.btn_clean = ttk.Button(control_frame, text="🧹 Limpiar", command=self.clean_playlist, state=tk.DISABLED)
        self.btn_clean.pack(side=tk.LEFT, padx=5)
        self._create_tooltip(self.btn_clean, "Eliminar canales offline\ny duplicados marcados")
        
        btn_save = ttk.Button(control_frame, text="💾 Guardar", command=self.save_playlist)
        btn_save.pack(side=tk.LEFT, padx=5)
        self._create_tooltip(btn_save, "Guardar playlist M3U/M3U8")
        
        self.lbl_status = ttk.Label(control_frame, text="Listo")
        self.lbl_status.pack(side=tk.RIGHT, padx=5)
        
        # Progress Bar
        self.progress = ttk.Progressbar(self.root, orient=tk.HORIZONTAL, mode='determinate')
        self.progress.pack(fill=tk.X, padx=10, pady=5)
        
        # Main Content: Split Pane
        paned = ttk.PanedWindow(self.root, orient=tk.HORIZONTAL)
        paned.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)
        
        # Left: Treeview
        tree_frame = ttk.Frame(paned)
        paned.add(tree_frame, weight=4)
        
        # Columnas extendidas con origen
        columns = ("status", "res", "name", "url", "category")
        self.tree = ttk.Treeview(tree_frame, columns=columns, show="headings")
        self.tree.heading("status", text="Estado")
        self.tree.heading("res", text="Resolución")
        self.tree.heading("name", text="Nombre")
        self.tree.heading("url", text="URL")
        self.tree.heading("category", text="Categoría")
        
        self.tree.column("status", width=80, anchor=tk.CENTER)
        self.tree.column("res", width=80, anchor=tk.CENTER)
        self.tree.column("name", width=250)
        self.tree.column("url", width=300)
        self.tree.column("category", width=130)
        
        scrollbar = ttk.Scrollbar(tree_frame, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscroll=scrollbar.set)
        
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        
        self.tree.bind("<<TreeviewSelect>>", self.on_select)
        
        # Right: Preview & Info
        preview_frame = ttk.Frame(paned, padding="10")
        paned.add(preview_frame, weight=1)
        
        ttk.Label(preview_frame, text="Logo del Canal").pack(pady=5)
        self.lbl_logo = ttk.Label(preview_frame, text="(Sin Logo)")
        self.lbl_logo.pack(pady=5)
        
        ttk.Separator(preview_frame, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=10)
        
        ttk.Label(preview_frame, text="Vista Previa en Vivo").pack(pady=5)
        self.lbl_preview = ttk.Label(preview_frame, text="Selecciona un canal")
        self.lbl_preview.pack(fill=tk.BOTH, expand=True)
        
        # Tags
        self.tree.tag_configure("online", background="#d4edda")
        self.tree.tag_configure("offline", background="#f8d7da")
        self.tree.tag_configure("checking", background="#fff3cd")
        self.tree.tag_configure("duplicate", background="#fff3cd", foreground="#856404")
    
    def _create_tooltip(self, widget, text):
        """Crear tooltip para un widget"""
        def show_tooltip(event):
            tooltip = tk.Toplevel(widget)
            tooltip.wm_overrideredirect(True)
            tooltip.wm_geometry(f"+{event.x_root+10}+{event.y_root+10}")
            label = ttk.Label(tooltip, text=text, background="#ffffe0", relief="solid", borderwidth=1, padding=5)
            label.pack()
            widget._tooltip = tooltip
            # Auto-cerrar después de 3 segundos
            widget.after(3000, lambda: tooltip.destroy() if tooltip.winfo_exists() else None)
        
        def hide_tooltip(event):
            if hasattr(widget, '_tooltip') and widget._tooltip:
                try:
                    widget._tooltip.destroy()
                except:
                    pass
                widget._tooltip = None
        
        widget.bind("<Enter>", show_tooltip)
        widget.bind("<Leave>", hide_tooltip)

    def on_drop(self, event):
        """Handle drag and drop events"""
        filepath = event.data
        logging.info(f"Drag & Drop recibido: {filepath}")
        
        # TkinterDnD puede devolver rutas con llaves {} si tienen espacios
        if filepath.startswith('{') and filepath.endswith('}'):
            filepath = filepath[1:-1]
        
        # También puede tener comillas
        filepath = filepath.strip('"').strip("'")
        
        # En Linux puede venir como file:// URI
        if filepath.startswith('file://'):
            filepath = urllib.parse.unquote(filepath[7:])
        
        logging.info(f"Archivo procesado: {filepath}")
        
        if not os.path.exists(filepath):
            messagebox.showerror("Error", f"Archivo no encontrado: {filepath}")
            return
            
        # Detectar tipo de archivo
        ext = os.path.splitext(filepath)[1].lower()
        if ext in ['.m3u', '.m3u8']:
            self.load_playlist_file(filepath)
        elif ext == '.xml':
            self.load_epg_file(filepath)
        else:
            messagebox.showwarning("Advertencia", f"Formato no soportado: {ext}\nSoportados: .m3u, .m3u8, .xml")

    def load_epg(self):
        """Cargar archivo EPG XML"""
        filename = filedialog.askopenfilename(
            filetypes=[("EPG XML Files", "*.xml"), ("All Files", "*.*")],
            title="Seleccionar archivo EPG"
        )
        if filename:
            self.load_epg_file(filename)
    
    def load_epg_file(self, filename):
        """Parsear archivo EPG XML y extraer logos de canales"""
        logging.info(f"Cargando EPG: {filename}")
        self.lbl_status.config(text="Cargando EPG...")
        self.root.update_idletasks()
        
        try:
            # Intentar parsear el XML
            tree = ET.parse(filename)
            root = tree.getroot()
            
            count = 0
            for channel in root.findall('.//channel'):
                channel_id = channel.get('id', '')
                
                # Buscar icono
                icon = channel.find('icon')
                logo_url = icon.get('src') if icon is not None else None
                
                # Buscar nombre
                display_name = channel.find('display-name')
                name = display_name.text if display_name is not None else channel_id
                
                if channel_id:
                    self.epg_logos[channel_id] = logo_url
                    self.epg_names[channel_id] = name
                    count += 1
            
            logging.info(f"EPG cargado: {count} canales")
            self.lbl_status.config(text=f"EPG cargado: {count} canales")
            
            # Si no hay playlist cargada, preguntar si desea crear canales desde EPG
            if not self.playlist_items:
                result = messagebox.askyesno(
                    "EPG Cargado", 
                    f"Se encontraron {count} canales en el EPG.\n\n"
                    f"No hay playlist cargada actualmente.\n\n"
                    f"NOTA: El EPG solo contiene información de canales (nombre, logo),\n"
                    f"pero NO contiene URLs de streaming.\n\n"
                    f"Para verificar canales, primero cargue una playlist M3U/M3U8\n"
                    f"que contenga las URLs de los streams."
                )
                return
            
            # Actualizar logos de canales existentes que coincidan
            updated = self.update_logos_from_epg()
            if updated > 0:
                messagebox.showinfo("EPG Cargado", f"Se cargaron {count} canales del EPG.\n{updated} logos actualizados en la playlist actual.")
            else:
                messagebox.showinfo(
                    "EPG Cargado", 
                    f"Se cargaron {count} canales del EPG.\n\n"
                    f"No se actualizaron logos porque:\n"
                    f"- Los canales ya tienen logo, o\n"
                    f"- Los tvg-id no coinciden con el EPG\n\n"
                    f"El EPG está disponible para futuras playlists."
                )
                
        except ET.ParseError as e:
            logging.error(f"Error parseando EPG: {e}")
            messagebox.showerror("Error", f"Error al parsear el archivo XML:\n{e}")
        except Exception as e:
            logging.error(f"Error cargando EPG: {e}")
            messagebox.showerror("Error", f"Error al cargar EPG:\n{e}")
    
    def update_logos_from_epg(self):
        """Actualizar logos de canales existentes usando datos del EPG"""
        updated = 0
        for item in self.playlist_items:
            if not item.get('logo'):
                # Intentar encontrar por tvg-id
                tvg_id = item.get('tvg_id', '')
                if tvg_id and tvg_id in self.epg_logos:
                    item['logo'] = self.epg_logos[tvg_id]
                    updated += 1
                else:
                    # Intentar por nombre similar
                    name_lower = item['name'].lower()
                    for epg_id, epg_name in self.epg_names.items():
                        if epg_name and name_lower in epg_name.lower() or epg_name.lower() in name_lower:
                            if epg_id in self.epg_logos and self.epg_logos[epg_id]:
                                item['logo'] = self.epg_logos[epg_id]
                                updated += 1
                                break
        return updated

    def load_playlist(self):
        filename = filedialog.askopenfilename(
            filetypes=[("M3U/M3U8 Files", "*.m3u *.m3u8"), ("M3U Files", "*.m3u"), ("M3U8 Files", "*.m3u8"), ("All Files", "*.*")],
            title="Seleccionar playlist"
        )
        if filename:
            self.load_playlist_file(filename)

    def add_playlist(self):
        """Añade una playlist adicional sin borrar las existentes"""
        filename = filedialog.askopenfilename(
            filetypes=[("M3U/M3U8 Files", "*.m3u *.m3u8"), ("M3U Files", "*.m3u"), ("M3U8 Files", "*.m3u8"), ("All Files", "*.*")],
            title="Agregar playlist (se combinará con la actual)"
        )
        if not filename:
            return
        
        prev_count = len(self.playlist_items)
        added = self._add_playlist_content(filename)
        
        if added > 0:
            self.lbl_status.config(text=f"Agregados {added} canales (Total: {len(self.playlist_items)})")
            self.btn_check.config(state=tk.NORMAL)
            self.btn_duplicates.config(state=tk.NORMAL)
            messagebox.showinfo("Playlist Agregada", f"Se agregaron {added} canales.\nTotal actual: {len(self.playlist_items)} canales.")
    
    def _parse_extinf_line(self, line):
        """Parsear línea EXTINF y extraer TODOS los metadatos estándar IPTV"""
        info = {
            "logo": None,
            "name": "Desconocido",
            "tvg_id": None,
            "tvg_name": None,
            "group": None,
            # Nuevos atributos estándar IPTV
            "tvg_country": None,
            "tvg_language": None,
            "tvg_chno": None,
            "tvg_shift": None,
            "tvg_url": None,
        }
        
        # Extraer tvg-id
        tvg_id_match = re.search(r'tvg-id\s*=\s*["\']?([^"\'>\s,]+)["\']?', line, re.I)
        if tvg_id_match:
            info["tvg_id"] = tvg_id_match.group(1)
        
        # Extraer tvg-name
        tvg_name_match = re.search(r'tvg-name\s*=\s*["\']([^"\']+)["\']', line, re.I)
        if tvg_name_match:
            info["tvg_name"] = tvg_name_match.group(1)
        
        # Extraer logo (tvg-logo, logo, icon) - mejorado
        logo_match = re.search(r'(?:tvg-logo|logo|icon)\s*=\s*["\']([^"\']+)["\']', line, re.I)
        if logo_match:
            info["logo"] = logo_match.group(1)
        else:
            logo_match = re.search(r'(?:tvg-logo|logo|icon)\s*=\s*([^\s,"\'][^\s,]*)', line, re.I)
            if logo_match:
                info["logo"] = logo_match.group(1)
        
        # Extraer group-title
        group_match = re.search(r'group-title\s*=\s*["\']([^"\']+)["\']', line, re.I)
        if group_match:
            info["group"] = group_match.group(1)
        
        # Extraer tvg-country (código ISO del país)
        country_match = re.search(r'tvg-country\s*=\s*["\']?([^"\'>\s,]+)["\']?', line, re.I)
        if country_match:
            info["tvg_country"] = country_match.group(1)
        
        # Extraer tvg-language (idioma)
        language_match = re.search(r'tvg-language\s*=\s*["\']?([^"\'>\s,]+)["\']?', line, re.I)
        if language_match:
            info["tvg_language"] = language_match.group(1)
        
        # Extraer tvg-chno (número de canal)
        chno_match = re.search(r'tvg-chno\s*=\s*["\']?([^"\'>\s,]+)["\']?', line, re.I)
        if chno_match:
            info["tvg_chno"] = chno_match.group(1)
        
        # Extraer tvg-shift (desplazamiento EPG)
        shift_match = re.search(r'tvg-shift\s*=\s*["\']?([^"\'>\s,]+)["\']?', line, re.I)
        if shift_match:
            info["tvg_shift"] = shift_match.group(1)
        
        # Extraer tvg-url (URL del EPG)
        url_match = re.search(r'tvg-url\s*=\s*["\']([^"\']+)["\']', line, re.I)
        if url_match:
            info["tvg_url"] = url_match.group(1)
        
        # Extraer nombre (lo que está después de la última coma)
        parts = line.rsplit(",", 1)
        if len(parts) > 1:
            info["name"] = parts[1].strip()
        elif info["tvg_name"]:
            info["name"] = info["tvg_name"]
        
        return info
    
    def _add_playlist_content(self, filename):
        """Procesar contenido de una playlist"""
        logging.info(f"Agregando playlist: {filename}")
        
        content = ""
        for encoding in ['utf-8', 'latin-1', 'cp1252']:
            try:
                with open(filename, 'r', encoding=encoding) as f:
                    content = f.read()
                logging.info(f"Archivo leído con encoding: {encoding}")
                break
            except UnicodeDecodeError:
                continue
        
        if not content:
            messagebox.showerror("Error", "No se pudo leer el archivo.")
            return 0

        lines = content.splitlines()
        current_info = {}
        added_count = 0
        
        for line in lines:
            line = line.strip()
            if line.startswith("#EXTINF"):
                current_info = self._parse_extinf_line(line)
            elif line and not line.startswith("#"):
                name = current_info.get("name", "Sin Nombre")
                logo = current_info.get("logo")
                tvg_id = current_info.get("tvg_id")
                
                # Intentar obtener logo desde EPG si no hay
                if not logo and tvg_id and tvg_id in self.epg_logos:
                    logo = self.epg_logos[tvg_id]
                
                # NOTA: No hacer fetch_logo aquí porque es muy lento (HTTP por cada canal)
                # Los logos se obtienen bajo demanda al seleccionar un canal
                
                item_id = str(len(self.playlist_items))
                item = {
                    "id": item_id,
                    "name": name,
                    "url": line,
                    "logo": logo,
                    "tvg_id": tvg_id,
                    "tvg_name": current_info.get("tvg_name"),
                    "group": current_info.get("group"),
                    "status": "Pendiente",
                    "res": "-",
                    "source_file": os.path.basename(filename),
                    "is_duplicate": False,
                    "duplicate_of": None,
                    "category": current_info.get("group"),  # Inicialmente usar grupo como categoría
                    # Atributos estándar IPTV preservados
                    "tvg_country": current_info.get("tvg_country"),
                    "tvg_language": current_info.get("tvg_language"),
                    "tvg_chno": current_info.get("tvg_chno"),
                    "tvg_shift": current_info.get("tvg_shift"),
                    "tvg_url": current_info.get("tvg_url"),
                }
                
                self.playlist_items.append(item)
                # Mostrar grupo/categoría en la columna de categoría
                category_display = current_info.get("group") or "-"
                self.tree.insert("", tk.END, iid=item_id, values=("Pendiente", "-", name, line, category_display))
                added_count += 1
                current_info = {}

        return added_count

    def detect_duplicates(self):
        """Detecta y marca canales duplicados SOLO por URL (idéntica o normalizada)"""
        if self.is_checking:
            messagebox.showwarning("Aviso", "Espere a que termine la verificación actual.")
            return
        
        # Iniciar detección en thread para no congelar GUI
        self.is_checking = True
        self.check_stopped = False
        self.btn_duplicates.config(state=tk.DISABLED)
        self.btn_check.config(state=tk.DISABLED)
        self.btn_clean.config(state=tk.DISABLED)
        self.btn_stop.config(state=tk.NORMAL)
        
        self.progress["maximum"] = len(self.playlist_items)
        self.progress["value"] = 0
        
        threading.Thread(target=self._detect_duplicates_thread, daemon=True).start()
    
    def _normalize_url(self, url):
        """Normaliza una URL para comparación de duplicados"""
        url = url.lower().strip()
        
        # Remover parámetros de tracking comunes que no afectan el stream
        # pero mantener parámetros que identifican el canal
        parsed = urllib.parse.urlparse(url)
        
        # Normalizar el path (quitar trailing slash)
        path = parsed.path.rstrip('/')
        
        # Reconstruir URL sin fragmentos
        normalized = f"{parsed.scheme}://{parsed.netloc}{path}"
        
        # Incluir query si existe (puede ser importante para identificar el stream)
        if parsed.query:
            # Ordenar parámetros para comparación consistente
            params = urllib.parse.parse_qsl(parsed.query)
            params.sort()
            normalized += "?" + urllib.parse.urlencode(params)
        
        return normalized
    
    def _detect_duplicates_thread(self):
        """Thread para detectar duplicados sin congelar la GUI"""
        duplicates_found = 0
        url_map = {}  # url_normalizada -> primer item_id
        
        # Reset duplicate flags
        for item in self.playlist_items:
            item["is_duplicate"] = False
            item["duplicate_of"] = None
            item["duplicate_original_name"] = None
        
        total = len(self.playlist_items)
        
        # Detectar duplicados SOLO por URL (normalizada)
        for i, item in enumerate(self.playlist_items):
            if self.check_stopped:
                break
            
            url_normalized = self._normalize_url(item["url"])
            
            if url_normalized in url_map:
                # Este es un duplicado
                original_id = url_map[url_normalized]
                original_item = next((x for x in self.playlist_items if x["id"] == original_id), None)
                
                item["is_duplicate"] = True
                item["duplicate_of"] = original_id
                item["duplicate_original_name"] = original_item["name"] if original_item else "?"
                duplicates_found += 1
                
                # Actualizar UI en thread principal
                self.root.after(0, lambda iid=item["id"]: self._mark_duplicate_ui(iid))
            else:
                url_map[url_normalized] = item["id"]
            
            # Actualizar progreso
            self.root.after(0, lambda idx=i+1, dups=duplicates_found: self._update_duplicate_progress(idx, total, dups))
        
        # Finalizar
        self.root.after(0, lambda d=duplicates_found: self._finish_duplicate_detection(d))
    
    def _mark_duplicate_ui(self, item_id):
        """Marcar un item como duplicado en la UI"""
        try:
            self.tree.item(item_id, tags=("duplicate",))
        except:
            pass
    
    def _update_duplicate_progress(self, current, total, duplicates):
        """Actualizar progreso de detección de duplicados"""
        self.progress["value"] = current
        self.lbl_status.config(text=f"Buscando duplicados... {current}/{total} ({duplicates} encontrados)")
    
    def _finish_duplicate_detection(self, duplicates_found):
        """Finalizar detección de duplicados"""
        self.is_checking = False
        self.check_stopped = False
        
        self.btn_duplicates.config(state=tk.NORMAL)
        self.btn_check.config(state=tk.NORMAL)
        self.btn_clean.config(state=tk.NORMAL)
        self.btn_stop.config(state=tk.DISABLED)
        
        self.lbl_status.config(text=f"Detectados {duplicates_found} duplicados (por URL)")
        
        if duplicates_found > 0:
            # Mostrar detalles de duplicados
            details = []
            for item in self.playlist_items:
                if item.get("is_duplicate"):
                    details.append(f"• {item['name']}\n  (duplicado de: {item.get('duplicate_original_name', '?')})")
            
            detail_text = "\n".join(details[:20])  # Máximo 20 para no saturar
            if len(details) > 20:
                detail_text += f"\n\n... y {len(details) - 20} más"
            
            messagebox.showinfo(
                "Duplicados Encontrados", 
                f"Se encontraron {duplicates_found} canales duplicados (por URL idéntica).\n\n"
                f"Marcados en amarillo.\n\n"
                f"Use 'Limpiar' para eliminarlos o 'Guardar' para excluirlos.\n\n"
                f"Duplicados:\n{detail_text}"
            )
        else:
            messagebox.showinfo("Sin Duplicados", "No se encontraron canales duplicados.")
        
        logging.info(f"Duplicados detectados (por URL): {duplicates_found}")

    def _disable_buttons_for_process(self):
        """Deshabilitar botones durante un proceso"""
        self.btn_check.config(state=tk.DISABLED)
        self.btn_duplicates.config(state=tk.DISABLED)
        self.btn_clean.config(state=tk.DISABLED)
        self.btn_stop.config(state=tk.NORMAL)
    
    def _enable_buttons_after_process(self):
        """Rehabilitar botones después de un proceso"""
        self.btn_check.config(state=tk.NORMAL)
        self.btn_duplicates.config(state=tk.NORMAL)
        self.btn_clean.config(state=tk.NORMAL)
        self.btn_stop.config(state=tk.DISABLED)

    def load_playlist_file(self, filename):
        """Cargar una playlist (reemplaza la actual)"""
        self.playlist_items = []
        self.tree.delete(*self.tree.get_children())
        logging.info(f"Cargando playlist: {filename}")
        
        added_count = self._add_playlist_content(filename)
        
        if added_count > 0:
            self.lbl_status.config(text=f"Cargados {len(self.playlist_items)} canales")
            self.btn_check.config(state=tk.NORMAL)
            self.btn_duplicates.config(state=tk.NORMAL)
            messagebox.showinfo("Éxito", f"Se cargaron {added_count} canales de {os.path.basename(filename)}")
        else:
            self.lbl_status.config(text="Error al cargar playlist")

    # TODO: Implementar fetch_logo en futura versión
    # def fetch_logo(self, channel_name):
    #     """Fetch channel logo using TVMaze API as a fallback."""
    #     pass

    def start_check(self):
        if self.is_checking: return
        self.is_checking = True
        self.check_paused = False
        self.check_stopped = False
        
        # Actualizar botones
        self.btn_check.config(state=tk.DISABLED)
        self.btn_pause.config(state=tk.NORMAL, text="⏸ Pausar")
        self.btn_stop.config(state=tk.NORMAL)
        self.btn_clean.config(state=tk.DISABLED)
        self.btn_duplicates.config(state=tk.DISABLED)
        
        self.progress["maximum"] = len(self.playlist_items)
        self.progress["value"] = 0
        self.checked_count = 0
        self.online_count = 0
        self.offline_count = 0
        
        threading.Thread(target=self.producer_thread, daemon=True).start()
        self.root.after(100, self.consumer_loop)
    
    def toggle_pause(self):
        """Pausar o reanudar la verificación"""
        if not self.is_checking:
            return
        
        self.check_paused = not self.check_paused
        
        if self.check_paused:
            self.btn_pause.config(text="▶ Reanudar")
            self.lbl_status.config(text=f"PAUSADO - {self.checked_count}/{len(self.playlist_items)} verificados ({self.online_count} online, {self.offline_count} offline)")
            logging.info("Verificación pausada")
        else:
            self.btn_pause.config(text="⏸ Pausar")
            self.lbl_status.config(text=f"Verificando... {self.checked_count}/{len(self.playlist_items)}")
            logging.info("Verificación reanudada")
    
    def stop_check(self):
        """Detener la verificación y mantener resultados parciales"""
        if not self.is_checking:
            return
        
        self.check_stopped = True
        self.check_paused = False
        logging.info(f"Verificación detenida manualmente. Verificados: {self.checked_count}/{len(self.playlist_items)}")
        
        # Forzar finalización
        self.result_queue.put({"type": "stopped"})

    def producer_thread(self):
        # 10 workers para verificación HTTP + Resolución
        with concurrent.futures.ThreadPoolExecutor(max_workers=10) as executor:
            self.executor = executor
            futures = {}
            
            for item in self.playlist_items:
                # Verificar si se detuvo
                if self.check_stopped:
                    break
                
                # Esperar si está pausado
                while self.check_paused and not self.check_stopped:
                    import time
                    time.sleep(0.1)
                
                if self.check_stopped:
                    break
                    
                futures[executor.submit(self.check_channel_full, item)] = item
            
            for future in concurrent.futures.as_completed(futures):
                if self.check_stopped:
                    break
                    
                item = futures[future]
                try:
                    result = future.result(timeout=0.1)
                    self.result_queue.put(result)
                except concurrent.futures.TimeoutError:
                    pass
                except Exception as e:
                    logging.error(f"Error checking {item['url']}: {e}")
            
            self.executor = None
        
        if self.check_stopped:
            self.result_queue.put({"type": "stopped"})
        else:
            self.result_queue.put({"type": "done"})

    def check_channel_full(self, item):
        # 1. Check HTTP básico (rápido)
        is_online = self.check_url_http(item["url"])
        resolution = "-"
        
        # 2. Si está online, intentar sacar resolución con ffprobe (más lento, pero útil)
        if is_online:
            resolution = self.get_resolution(item["url"])
            
        return {
            "type": "result",
            "id": item["id"],
            "online": is_online,
            "res": resolution
        }

    def check_url_http(self, url):
        try:
            req = urllib.request.Request(
                url, method="HEAD", 
                headers={'User-Agent': 'VLC/3.0.0-git LibVLC/3.0.0-git'}
            )
            kwargs = {"timeout": 5}
            if SSL_CONTEXT: kwargs["context"] = SSL_CONTEXT
            with urllib.request.urlopen(req, **kwargs) as response:
                return response.status == 200
        except:
            return False

    def get_resolution(self, url):
        try:
            # ffprobe para obtener width x height
            cmd = [
                "ffprobe", "-v", "error", "-select_streams", "v:0",
                "-show_entries", "stream=width,height", "-of", "csv=s=x:p=0",
                "-timeout", "5000000", url
            ]
            # Timeout corto para no bloquear
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=7)
            res = result.stdout.strip()
            if res and "x" in res:
                return res
            return "?"
        except:
            return "?"

    def consumer_loop(self):
        try:
            while True:
                msg = self.result_queue.get_nowait()
                if msg["type"] == "result":
                    self.update_ui_item(msg)
                elif msg["type"] == "done":
                    self.finish_check(completed=True)
                    return
                elif msg["type"] == "stopped":
                    self.finish_check(completed=False)
                    return
        except queue.Empty:
            pass
        if self.is_checking:
            self.root.after(100, self.consumer_loop)

    def update_ui_item(self, msg):
        item_id = msg["id"]
        is_online = msg["online"]
        res = msg.get("res", "-")
        
        status = "ONLINE" if is_online else "OFFLINE"
        tag = "online" if is_online else "offline"
        
        # Actualizar contadores
        self.checked_count += 1
        if is_online:
            self.online_count += 1
        else:
            self.offline_count += 1
        
        # Actualizar item en playlist_items
        for item in self.playlist_items:
            if item["id"] == item_id:
                item["status"] = status
                item["res"] = res
                break
        
        try:
            vals = self.tree.item(item_id)["values"]
            if vals:
                # Update status and resolution, keep name, url, and source
                self.tree.item(item_id, values=(status, res, vals[2], vals[3], vals[4] if len(vals) > 4 else "-"), tags=(tag,))
                
            self.progress["value"] = self.checked_count
            if not self.check_paused:
                self.lbl_status.config(text=f"Verificando... {self.checked_count}/{len(self.playlist_items)} ({self.online_count} online, {self.offline_count} offline)")
        except:
            pass

    def finish_check(self, completed=True):
        self.is_checking = False
        self.check_paused = False
        self.check_stopped = False
        
        # Restaurar botones
        self.btn_check.config(state=tk.NORMAL)
        self.btn_pause.config(state=tk.DISABLED, text="⏸ Pausar")
        self.btn_stop.config(state=tk.DISABLED)
        self.btn_clean.config(state=tk.NORMAL)
        self.btn_duplicates.config(state=tk.NORMAL)
        
        # Mostrar resumen
        checked = getattr(self, 'checked_count', 0)
        online = getattr(self, 'online_count', 0)
        offline = getattr(self, 'offline_count', 0)
        total = len(self.playlist_items)
        pending = total - checked
        
        if completed:
            self.lbl_status.config(text=f"Completado: {online} online, {offline} offline")
            msg = f"Verificación completada.\n\n" \
                  f"Total: {total} canales\n" \
                  f"Online: {online}\n" \
                  f"Offline: {offline}"
        else:
            self.lbl_status.config(text=f"Detenido: {checked}/{total} verificados ({online} online, {offline} offline)")
            msg = f"Verificación detenida.\n\n" \
                  f"Verificados: {checked} de {total}\n" \
                  f"Online: {online}\n" \
                  f"Offline: {offline}\n" \
                  f"Pendientes: {pending}\n\n" \
                  f"Puede guardar los resultados parciales o continuar verificando."
        
        logging.info(f"Verificación {'completada' if completed else 'detenida'}: {checked}/{total}, online={online}, offline={offline}")
        
        try:
            if self.root.winfo_exists():
                messagebox.showinfo("Verificación", msg)
        except Exception as e:
            logging.error(f"Error showing finish messagebox: {e}")

    def clean_playlist(self):
        """Elimina canales offline y duplicados"""
        offline_count = 0
        duplicate_count = 0
        
        # Contar cuántos hay de cada tipo
        for item in self.playlist_items:
            if item.get("is_duplicate"):
                duplicate_count += 1
            vals = self.tree.item(item["id"])["values"]
            if vals and vals[0] == "OFFLINE":
                offline_count += 1
        
        if offline_count == 0 and duplicate_count == 0:
            messagebox.showinfo("Limpiar", "No hay canales offline ni duplicados para eliminar.")
            return
        
        # Preguntar qué limpiar
        msg = "Se encontraron:\n"
        if offline_count > 0:
            msg += f"• {offline_count} canales OFFLINE\n"
        if duplicate_count > 0:
            msg += f"• {duplicate_count} canales duplicados\n"
        msg += "\n¿Qué desea eliminar?"
        
        # Crear diálogo personalizado
        dialog = tk.Toplevel(self.root)
        dialog.title("Limpiar Playlist")
        dialog.geometry("350x200")
        dialog.transient(self.root)
        dialog.grab_set()
        
        ttk.Label(dialog, text=msg, justify=tk.LEFT).pack(pady=10, padx=10)
        
        clean_offline = tk.BooleanVar(value=offline_count > 0)
        clean_duplicates = tk.BooleanVar(value=duplicate_count > 0)
        
        if offline_count > 0:
            ttk.Checkbutton(dialog, text=f"Eliminar {offline_count} canales OFFLINE", variable=clean_offline).pack(anchor=tk.W, padx=20)
        if duplicate_count > 0:
            ttk.Checkbutton(dialog, text=f"Eliminar {duplicate_count} duplicados", variable=clean_duplicates).pack(anchor=tk.W, padx=20)
        
        result = {"confirmed": False}
        
        def on_confirm():
            result["confirmed"] = True
            dialog.destroy()
        
        def on_cancel():
            dialog.destroy()
        
        btn_frame = ttk.Frame(dialog)
        btn_frame.pack(pady=20)
        ttk.Button(btn_frame, text="Limpiar", command=on_confirm).pack(side=tk.LEFT, padx=5)
        ttk.Button(btn_frame, text="Cancelar", command=on_cancel).pack(side=tk.LEFT, padx=5)
        
        dialog.wait_window()
        
        if not result["confirmed"]:
            return
        
        # Realizar limpieza
        new_items = []
        removed_offline = 0
        removed_duplicates = 0
        
        for item in self.playlist_items:
            vals = self.tree.item(item["id"])["values"]
            is_offline = vals and vals[0] == "OFFLINE"
            is_duplicate = item.get("is_duplicate", False)
            
            should_remove = False
            if clean_offline.get() and is_offline:
                should_remove = True
                removed_offline += 1
            elif clean_duplicates.get() and is_duplicate:
                should_remove = True
                removed_duplicates += 1
            
            if not should_remove:
                # Actualizar item con la resolución encontrada si la hay
                if vals:
                    item["res"] = vals[1]
                new_items.append(item)
        
        # Reconstruir árbol
        self.tree.delete(*self.tree.get_children())
        self.playlist_items = []
        
        for i, old in enumerate(new_items):
            old["id"] = str(i)
            old["is_duplicate"] = False  # Reset duplicate flag
            old["duplicate_of"] = None
            self.playlist_items.append(old)
            
            # Determinar tag según estado
            tag = ""
            status = old.get("status", "Pendiente")
            if status == "ONLINE":
                tag = "online"
            elif status == "OFFLINE":
                tag = "offline"
            
            category_display = old.get("category") or old.get("group") or "-"
            self.tree.insert("", tk.END, iid=old["id"], 
                             values=(status, old.get("res", "-"), old["name"], old["url"], category_display), 
                             tags=(tag,) if tag else ())
        
        msg = f"Limpieza completada:\n"
        if removed_offline > 0:
            msg += f"• {removed_offline} canales offline eliminados\n"
        if removed_duplicates > 0:
            msg += f"• {removed_duplicates} duplicados eliminados\n"
        msg += f"\nQuedan {len(self.playlist_items)} canales."
        
        self.lbl_status.config(text=f"Quedan {len(self.playlist_items)} canales")
        messagebox.showinfo("Limpieza Completada", msg)
        logging.info(f"Limpieza: {removed_offline} offline, {removed_duplicates} duplicados eliminados")

    def save_playlist(self):
        filename = filedialog.asksaveasfilename(
            defaultextension=".m3u8",  # M3U8 (UTF-8) como formato preferido
            filetypes=[
                ("M3U8 Files (UTF-8)", "*.m3u8"),  # Formato preferido primero
                ("M3U Files", "*.m3u"), 
                ("JSON (categorizado)", "*.json"),
                ("All Files", "*.*")
            ],
            title="Guardar playlist"
        )
        if not filename: 
            return
        
        # Detectar formato por extensión
        ext = os.path.splitext(filename)[1].lower()
        
        if ext == '.json':
            self._save_playlist_json(filename)
        else:
            self._save_playlist_m3u(filename)
    
    def _save_playlist_json(self, filename):
        """Guardar playlist en formato JSON enriquecido (con categorías)"""
        # Agrupar por categoría
        categories = defaultdict(list)
        
        for item in self.playlist_items:
            if item.get("is_duplicate", False):
                continue  # Excluir duplicados
            
            category = item.get("category", item.get("group", "Sin Categoría"))
            channel_data = {
                "name": item["name"],
                "url": item["url"],
                "logo": item.get("logo"),
                "language": item.get("language", "Desconocido"),
                "country": item.get("country"),
                "category": category,
                "subcategory": item.get("subcategory"),
                "status": item.get("status", "Pendiente"),
                "resolution": item.get("res", "-"),
                "tvg_id": item.get("tvg_id"),
                "group": item.get("group")
            }
            categories[category].append(channel_data)
        
        output = {
            "playlist_info": {
                "total_channels": len(self.playlist_items),
                "categories": list(categories.keys()),
                "exported_at": __import__('datetime').datetime.now().isoformat()
            },
            "categories": dict(categories)
        }
        
        try:
            with open(filename, 'w', encoding='utf-8') as f:
                json.dump(output, f, indent=2, ensure_ascii=False)
            
            messagebox.showinfo("Éxito", f"Playlist guardada en JSON.\n{len(categories)} categorías exportadas.")
            logging.info(f"Playlist JSON guardada: {filename}")
        except Exception as e:
            messagebox.showerror("Error", str(e))
            logging.error(f"Error guardando JSON: {e}")
    
    def _save_playlist_m3u(self, filename):
        
        # Ask user if they want to exclude duplicates
        exclude_duplicates = False
        if any(item.get("is_duplicate", False) for item in self.playlist_items):
            result = messagebox.askyesno(
                "Duplicados", 
                "¿Desea excluir los canales duplicados de la playlist guardada?"
            )
            exclude_duplicates = result
        
        try:
            with open(filename, 'w', encoding='utf-8') as f:
                f.write("#EXTM3U\n")
                
                saved_count = 0
                skipped_count = 0
                
                for item in self.playlist_items:
                    # Skip duplicates if requested
                    if exclude_duplicates and item.get("is_duplicate", False):
                        skipped_count += 1
                        continue
                    
                    # Add source file comment
                    if item.get("source_file"):
                        f.write(f"# Origen: {item['source_file']}\n")
                    
                    # Reconstruir EXTINF con TODOS los atributos estándar IPTV
                    attrs = []
                    if item.get("tvg_id"):
                        attrs.append(f'tvg-id="{item["tvg_id"]}"')
                    if item.get("tvg_name"):
                        attrs.append(f'tvg-name="{item["tvg_name"]}"')
                    if item.get("logo"):
                        attrs.append(f'tvg-logo="{item["logo"]}"')
                    if item.get("tvg_country"):
                        attrs.append(f'tvg-country="{item["tvg_country"]}"')
                    if item.get("tvg_language"):
                        attrs.append(f'tvg-language="{item["tvg_language"]}"')
                    if item.get("tvg_chno"):
                        attrs.append(f'tvg-chno="{item["tvg_chno"]}"')
                    if item.get("tvg_shift"):
                        attrs.append(f'tvg-shift="{item["tvg_shift"]}"')
                    if item.get("group"):
                        attrs.append(f'group-title="{item["group"]}"')
                    
                    attrs_str = " ".join(attrs)
                    if attrs_str:
                        attrs_str = " " + attrs_str
                    
                    f.write(f'#EXTINF:-1{attrs_str},{item["name"]}\n')
                    f.write(f"{item['url']}\n")
                    saved_count += 1
            
            msg = f"Lista guardada con {saved_count} canales."
            if skipped_count > 0:
                msg += f"\n{skipped_count} duplicados excluidos."
            messagebox.showinfo("Éxito", msg)
            logging.info(f"Playlist guardada: {saved_count} canales, {skipped_count} duplicados excluidos")
        except Exception as e:
            messagebox.showerror("Error", str(e))
            logging.error(f"Error guardando playlist: {e}")

    def on_select(self, event):
        sel = self.tree.selection()
        if not sel: return
        item_id = sel[0]
        item = next((x for x in self.playlist_items if x["id"] == item_id), None)
        if not item: return
        
        # Cargar Logo (solo si ya viene en la playlist o EPG)
        logo = item.get("logo")
        if logo:
            logging.info(f"Cargando logo: {logo}")
            threading.Thread(target=self.load_logo, args=(logo,), daemon=True).start()
        else:
            # Sin logo disponible
            self.root.after(0, lambda: self.show_logo(None, text="(Sin Logo)"))
            
        # Cargar Preview
        if HAS_PREVIEW:
            url = item["url"]
            logging.info(f"Generando preview para: {url}")
            threading.Thread(target=self.generate_preview, args=(url,), daemon=True).start()
        else:
            self.root.after(0, lambda: self.lbl_preview.config(text="Preview no disponible\n(Instalar PIL/Pillow)", image=""))

    def load_logo(self, logo_url):
        """Cargar logo desde URL o archivo local"""
        if not HAS_PREVIEW:
            self.root.after(0, lambda: self.lbl_logo.config(image="", text="(Preview no disponible)"))
            return
        
        try:
            data = None
            
            # URL web
            if logo_url and logo_url.startswith(('http://', 'https://')):
                logging.info(f"Descargando logo desde: {logo_url}")
                req = urllib.request.Request(logo_url, headers={
                    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
                })
                kwargs = {"timeout": 10}
                if SSL_CONTEXT:
                    kwargs["context"] = SSL_CONTEXT
                with urllib.request.urlopen(req, **kwargs) as resp:
                    data = resp.read()
            # Archivo local
            elif logo_url and os.path.exists(logo_url):
                logging.info(f"Cargando logo local: {logo_url}")
                with open(logo_url, 'rb') as f:
                    data = f.read()
            
            if data:
                img = Image.open(io.BytesIO(data))
                img.thumbnail((100, 100))
                photo = ImageTk.PhotoImage(img)
                self.root.after(0, lambda p=photo: self.show_logo(p))
            else:
                self.root.after(0, lambda: self.show_logo(None, text="(Sin Logo)"))
                
        except Exception as e:
            logging.error(f"Error loading logo {logo_url}: {e}")
            self.root.after(0, lambda: self.show_logo(None, text="(Error Logo)"))

    def show_logo(self, photo, text=""):
        """Mostrar logo en la UI"""
        if photo is None or not HAS_PREVIEW:
            # Show only text placeholder
            self.lbl_logo.config(image="", text=text or "(Sin Logo)")
            self.lbl_logo.image = None
            return
        try:
            self.lbl_logo.config(image=photo, text="")
            self.lbl_logo.image = photo  # Keep reference to avoid garbage collection
        except Exception as e:
            logging.error(f"Error showing logo: {e}")
            self.lbl_logo.config(image="", text="(Error)")
            self.lbl_logo.image = None
        

    def generate_preview(self, url):
        """Generar vista previa de un stream usando ffmpeg"""
        self.root.after(0, lambda: self.lbl_preview.config(text="Cargando...", image=""))
        
        if not HAS_PREVIEW:
            logging.warning("Preview disabled (PIL.ImageTk not available)")
            self.root.after(0, lambda: self.lbl_preview.config(text="Preview no disponible\n(Instalar PIL/Pillow)"))
            return
        
        # Verificar si ffmpeg está disponible
        if not shutil.which("ffmpeg"):
            logging.error("ffmpeg not found in PATH")
            self.root.after(0, lambda: self.lbl_preview.config(text="Preview no disponible\n(Instalar ffmpeg)"))
            return
            
        try:
            # Usar ffmpeg con configuración optimizada para streams HLS
            # -reconnect para manejar reconexiones
            # -analyzeduration y -probesize para análisis rápido
            cmd = [
                "ffmpeg",
                "-y",
                "-reconnect", "1",
                "-reconnect_streamed", "1", 
                "-reconnect_delay_max", "2",
                "-analyzeduration", "2000000",  # 2 segundos
                "-probesize", "1000000",  # 1MB
                "-i", url,
                "-vframes", "1",
                "-f", "image2pipe",
                "-vcodec", "png",
                "-s", "320x180",
                "-"
            ]
            
            logging.info(f"Ejecutando ffmpeg para preview: {url}")
            
            proc = subprocess.Popen(
                cmd, 
                stdout=subprocess.PIPE, 
                stderr=subprocess.PIPE
            )
            out, err = proc.communicate(timeout=15)
            
            if out:
                img = Image.open(io.BytesIO(out))
                photo = ImageTk.PhotoImage(img)
                def update_preview(p=photo):
                    self.lbl_preview.config(image=p, text="")
                    self.lbl_preview.image = p  # Keep reference
                self.root.after(0, update_preview)
                logging.info(f"Preview generado exitosamente para: {url}")
            else:
                error_msg = err.decode('utf-8', errors='ignore').strip()
                logging.warning(f"FFmpeg preview empty for {url}: {error_msg[:200]}")
                self.root.after(0, lambda: self.lbl_preview.config(text="Vista previa\nno disponible"))
                
        except subprocess.TimeoutExpired:
            logging.error(f"FFmpeg timeout for {url}")
            self.root.after(0, lambda: self.lbl_preview.config(text="Timeout\n(stream lento)"))
        except Exception as e:
            logging.error(f"FFmpeg preview error for {url}: {e}")
            self.root.after(0, lambda: self.lbl_preview.config(text=f"Error:\n{str(e)[:50]}"))

    def show_preview(self, photo):
        if not HAS_PREVIEW:
            return
        self.lbl_preview.config(image=photo, text="")
        self.lbl_preview.image = photo

if __name__ == "__main__":
    # Intentar crear ventana con Drag & Drop si está disponible
    root = None
    dnd_available = False
    
    if HAS_DND and TkinterDnD is not None:
        try:
            root = TkinterDnD.Tk()
            dnd_available = True
            logging.info("Ventana creada con soporte Drag & Drop")
        except Exception as e:
            logging.error(f"Error inicializando Drag & Drop: {e}")
            print(f"Advertencia: Drag & Drop no disponible ({e})")
            root = None
    
    if root is None:
        root = tk.Tk()
        logging.info("Ventana creada sin soporte Drag & Drop")
        print("Info: Drag & Drop no disponible - use los botones para cargar archivos")
    
    app = IPTVManager(root)
    
    # Mostrar mensaje si DND no está disponible
    if not dnd_available:
        app.lbl_status.config(text="Listo (Drag & Drop no disponible)")
    
    root.mainloop()
