--[[
    PL-Checker VLC Extension v2.0
    
    Verifica canales IPTV en paralelo, elimina enlaces rotos y 
    ordena la playlist alfabéticamente.
    
    Características:
    - Verificación paralela con curl (10 conexiones simultáneas)
    - Detección de streams HTTP/HTTPS/HLS
    - Interfaz gráfica con barra de progreso
    - Ordenamiento alfabético de canales válidos
    - Guardado de playlist limpia
    
    Autor: JuanTomoo
    Licencia: MIT
    Repositorio: https://github.com/juantomoo/PL-Checker
    
    Instalación:
    Linux:   ~/.local/share/vlc/lua/extensions/
    macOS:   ~/Library/Application Support/org.videolan.vlc/lua/extensions/
    Windows: %APPDATA%\vlc\lua\extensions\
    
    Uso: VLC → Ver → PL-Checker → Verificar Playlist
--]]

function descriptor()
    return {
        title = "PL-Checker",
        version = "2.0",
        author = "JuanTomoo",
        url = "https://github.com/juantomoo/PL-Checker",
        shortdesc = "Verificador de Playlist IPTV",
        description = "Verifica canales IPTV en paralelo, elimina enlaces rotos "..
                      "y ordena la playlist. Requiere curl instalado.",
        capabilities = {"menu"}
    }
end

-- Variables globales
local dlg = nil
local w_label = nil
local w_bar = nil
local w_status = nil
local w_timeout = nil
local w_parallel = nil
local processing = false

function activate()
    -- Verificar curl
    local handle = io.popen("curl --version 2>&1")
    local result = handle:read("*a")
    handle:close()
    
    if not result or result == "" or result:match("not found") then
        dlg = vlc.dialog("PL-Checker - Error")
        dlg:add_label("<center><b>Error: curl no encontrado</b></center>", 1, 1, 2, 1)
        dlg:add_label("Este plugin requiere 'curl' para funcionar.\n\n"..
                      "Instalación:\n"..
                      "  Fedora: sudo dnf install curl\n"..
                      "  Ubuntu: sudo apt install curl\n"..
                      "  macOS:  brew install curl", 1, 2, 2, 1)
        dlg:add_button("Cerrar", close, 1, 3, 2, 1)
        dlg:show()
        return
    end
    
    create_main_dialog()
end

function deactivate()
    if dlg then dlg:delete() end
    dlg = nil
end

function close()
    vlc.deactivate()
end

function menu()
    return {"Verificar Playlist", "Guardar Playlist Limpia", "Acerca de"}
end

function trigger_menu(id)
    if id == 1 then
        if not processing then
            create_main_dialog()
        end
    elseif id == 2 then
        save_playlist()
    elseif id == 3 then
        show_about()
    end
end

function create_main_dialog()
    if dlg then dlg:delete() end
    
    dlg = vlc.dialog("PL-Checker v2.0")
    
    -- Título
    dlg:add_label("<center><h2>🔍 PL-Checker</h2></center>", 1, 1, 4, 1)
    dlg:add_label("<center>Verificador de Playlist IPTV</center>", 1, 2, 4, 1)
    
    -- Configuración
    dlg:add_label("<b>Configuración:</b>", 1, 3, 4, 1)
    
    dlg:add_label("Timeout por canal (seg):", 1, 4, 2, 1)
    w_timeout = dlg:add_text_input("5", 3, 4, 1, 1)
    
    dlg:add_label("Conexiones paralelas:", 1, 5, 2, 1)
    w_parallel = dlg:add_text_input("10", 3, 5, 1, 1)
    
    -- Estado
    dlg:add_label("", 1, 6, 4, 1) -- Separador
    w_status = dlg:add_label("<center>Listo para verificar</center>", 1, 7, 4, 1)
    w_bar = dlg:add_bar(1, 8, 4, 1)
    w_bar:set_value(0)
    
    -- Info de playlist
    local playlist = vlc.playlist.get("playlist", false)
    local count = 0
    if playlist and playlist.children then
        count = #playlist.children
    end
    w_label = dlg:add_label("<center>Canales en playlist: <b>" .. count .. "</b></center>", 1, 9, 4, 1)
    
    -- Botones
    dlg:add_button("▶ Iniciar Verificación", start_verification, 1, 10, 2, 1)
    dlg:add_button("Cerrar", close, 3, 10, 2, 1)
    
    dlg:show()
end

function start_verification()
    if processing then return end
    processing = true
    
    -- Obtener configuración
    local timeout = tonumber(w_timeout:get_text()) or 5
    local parallel = tonumber(w_parallel:get_text()) or 10
    
    -- Validar
    if timeout < 1 then timeout = 1 end
    if timeout > 30 then timeout = 30 end
    if parallel < 1 then parallel = 1 end
    if parallel > 50 then parallel = 50 end
    
    process_playlist(timeout, parallel)
    processing = false
end

function process_playlist(timeout, parallel)
    -- Obtener elementos
    w_status:set_text("<center>Leyendo playlist...</center>")
    vlc.misc.mwait(vlc.misc.mdate() + 100000)
    
    local playlist = vlc.playlist.get("playlist", false)
    if not playlist or not playlist.children then
        w_status:set_text("<center><span style='color:red'>Error: No se encontró playlist</span></center>")
        return
    end
    
    local items = {}
    for _, item in pairs(playlist.children) do
        if item.path then
            table.insert(items, {
                id = item.id,
                path = item.path,
                name = item.name or item.path,
                duration = item.duration or -1
            })
        end
    end
    
    local total_items = #items
    if total_items == 0 then
        w_status:set_text("<center><span style='color:orange'>La playlist está vacía</span></center>")
        return
    end
    
    w_status:set_text("<center>Verificando " .. total_items .. " canales...</center>")
    w_label:set_text("<center>Iniciando verificación paralela...</center>")
    vlc.misc.mwait(vlc.misc.mdate() + 100000)
    
    -- Archivos temporales
    local user_dir = vlc.config.userdatadir()
    local urls_file = user_dir .. "/pl_checker_urls.txt"
    local results_file = user_dir .. "/pl_checker_results.txt"
    
    -- Limpiar resultados previos
    os.remove(results_file)
    os.execute("touch '" .. results_file .. "'")
    
    -- Escribir URLs
    local f = io.open(urls_file, "w")
    if not f then
        w_status:set_text("<center><span style='color:red'>Error: No se puede escribir en " .. user_dir .. "</span></center>")
        return
    end
    for _, item in ipairs(items) do
        f:write(item.path .. "\n")
    end
    f:close()
    
    -- Ejecutar verificación en paralelo
    -- El comando verifica cada URL y escribe código HTTP + URL al archivo de resultados
    local cmd = string.format(
        [[cat '%s' | xargs -P %d -n 1 -I {} bash -c 'code=$(curl -L -s -o /dev/null -w "%%{http_code}" --connect-timeout %d --max-time %d "{}" 2>/dev/null || echo "000"); echo "$code {}" >> "%s"' &]],
        urls_file, parallel, timeout, timeout + 2, results_file
    )
    
    vlc.msg.info("[PL-Checker] Ejecutando: " .. cmd)
    os.execute(cmd)
    
    -- Polling para monitorear progreso
    local processed_count = 0
    local start_time = os.time()
    local max_wait = total_items * (timeout + 3) / parallel + 10  -- Estimación de tiempo máximo
    
    while processed_count < total_items do
        -- Leer archivo de resultados
        local rf = io.open(results_file, "r")
        if rf then
            local content = rf:read("*a")
            rf:close()
            
            -- Contar líneas procesadas
            local count = 0
            for _ in content:gmatch("[^\r\n]+") do
                count = count + 1
            end
            processed_count = count
            
            -- Actualizar UI
            local percent = processed_count / total_items
            w_bar:set_value(percent)
            w_status:set_text(string.format("<center>Verificando: %d / %d (%.0f%%)</center>", 
                processed_count, total_items, percent * 100))
        end
        
        -- Verificar timeout
        if os.time() - start_time > max_wait then
            w_status:set_text("<center><span style='color:orange'>Timeout - Procesando resultados parciales...</span></center>")
            break
        end
        
        -- Esperar 500ms
        vlc.misc.mwait(vlc.misc.mdate() + 500000)
    end
    
    -- Procesar resultados
    w_status:set_text("<center>Analizando resultados...</center>")
    vlc.misc.mwait(vlc.misc.mdate() + 100000)
    
    local rf = io.open(results_file, "r")
    local valid_items = {}
    local online_count = 0
    local offline_count = 0
    
    if rf then
        -- Crear mapa de URLs a items para búsqueda rápida
        local url_map = {}
        for _, item in ipairs(items) do
            url_map[item.path] = item
        end
        
        for line in rf:lines() do
            local code, url = line:match("^(%d+)%s+(.+)$")
            code = tonumber(code)
            if code then
                if code >= 200 and code < 400 then
                    online_count = online_count + 1
                    local item = url_map[url]
                    if item then
                        table.insert(valid_items, item)
                    end
                else
                    offline_count = offline_count + 1
                end
            end
        end
        rf:close()
    end
    
    -- Ordenar alfabéticamente
    table.sort(valid_items, function(a, b)
        return (a.name or ""):lower() < (b.name or ""):lower()
    end)
    
    -- Actualizar playlist
    w_status:set_text("<center>Actualizando playlist...</center>")
    vlc.misc.mwait(vlc.misc.mdate() + 100000)
    
    vlc.playlist.clear()
    for _, item in ipairs(valid_items) do
        vlc.playlist.add({
            path = item.path,
            name = item.name,
            duration = item.duration
        })
    end
    
    -- Resultado final
    w_bar:set_value(1.0)
    w_status:set_text(string.format(
        "<center><span style='color:green'><b>¡Completado!</b></span></center>"
    ))
    w_label:set_text(string.format(
        "<center>✅ Online: <b>%d</b> | ❌ Offline: <b>%d</b> | Total: %d</center>",
        online_count, offline_count, total_items
    ))
    
    -- Limpieza
    os.remove(urls_file)
    os.remove(results_file)
    
    vlc.msg.info("[PL-Checker] Verificación completada: " .. online_count .. " online, " .. offline_count .. " offline")
end

function save_playlist()
    local playlist = vlc.playlist.get("playlist", false)
    if not playlist or not playlist.children or #playlist.children == 0 then
        local d = vlc.dialog("PL-Checker")
        d:add_label("La playlist está vacía.", 1, 1, 1, 1)
        d:add_button("OK", function() d:delete() end, 1, 2, 1, 1)
        d:show()
        return
    end
    
    -- Guardar en directorio de usuario
    local user_dir = vlc.config.userdatadir()
    local filename = user_dir .. "/playlist_clean_" .. os.date("%Y%m%d_%H%M%S") .. ".m3u8"
    
    local f = io.open(filename, "w")
    if not f then
        vlc.msg.err("[PL-Checker] No se puede escribir en: " .. filename)
        return
    end
    
    f:write("#EXTM3U\n")
    f:write("#PLAYLIST:PL-Checker Clean Export\n\n")
    
    for _, item in pairs(playlist.children) do
        if item.path then
            local name = item.name or "Unknown"
            f:write(string.format('#EXTINF:-1,%s\n', name))
            f:write(item.path .. "\n")
        end
    end
    
    f:close()
    
    local d = vlc.dialog("PL-Checker - Guardado")
    d:add_label("<center><b>Playlist guardada</b></center>", 1, 1, 1, 1)
    d:add_label(filename, 1, 2, 1, 1)
    d:add_button("OK", function() d:delete() end, 1, 3, 1, 1)
    d:show()
    
    vlc.msg.info("[PL-Checker] Playlist guardada en: " .. filename)
end

function show_about()
    local d = vlc.dialog("Acerca de PL-Checker")
    d:add_label("<center><h2>🔍 PL-Checker v2.0</h2></center>", 1, 1, 1, 1)
    d:add_label([[
<center>
Verificador de Playlist IPTV para VLC

<b>Características:</b>
• Verificación paralela de canales
• Elimina enlaces rotos automáticamente
• Ordena canales alfabéticamente
• Exporta playlist limpia

<b>Autor:</b> JuanTomoo
<b>Licencia:</b> MIT

<b>Repositorio:</b>
github.com/juantomoo/PL-Checker

<i>"El acceso libre a la información es una
capacidad fundamental para el florecimiento humano."</i>
— Inspirado en Martha C. Nussbaum
</center>
]], 1, 2, 1, 1)
    d:add_button("Cerrar", function() d:delete() end, 1, 3, 1, 1)
    d:show()
end
