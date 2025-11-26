-- Debug script for PL-Checker logic
-- Mocks VLC API and runs the core logic against a real m3u file

-- Mock VLC API
vlc = {
    msg = {
        info = function(msg) print("[INFO] " .. msg) end,
        err = function(msg) print("[ERR] " .. msg) end,
        warn = function(msg) print("[WARN] " .. msg) end,
        dbg = function(msg) print("[DBG] " .. msg) end
    },
    config = {
        userdatadir = function() return "/tmp" end
    },
    playlist = {
        get = function() return { children = {} } end, -- Mocked below
        clear = function() print("[MOCK] Playlist cleared") end,
        add = function(item) print("[MOCK] Added item: " .. item.name .. " (" .. item.path .. ")") end
    },
    dialog = function(title)
        return {
            add_label = function(self, text) 
                print("[DIALOG] Label: " .. text) 
                return { set_text = function(self, t) print("[DIALOG] Label Update: " .. t) end }
            end,
            add_bar = function(self) 
                return { set_value = function(self, v) print("[DIALOG] Bar: " .. v) end }
            end,
            show = function() print("[DIALOG] Show") end
        }
    end,
    misc = {
        mdate = function() return os.time() * 1000000 end,
        mwait = function(t) os.execute("sleep 0.1") end
    }
}

-- Helper to parse M3U
function parse_m3u(file)
    local items = {}
    local f = io.open(file, "r")
    if not f then return items end
    
    local current_name = nil
    for line in f:lines() do
        line = line:gsub("[\r\n]", "")
        if line:match("^#EXTINF") then
            current_name = line:match(",(.+)$")
        elseif line:match("^http") then
            table.insert(items, {
                id = #items + 1,
                path = line,
                name = current_name or line,
                duration = -1
            })
            current_name = nil
        end
    end
    f:close()
    return items
end

-- Load logic from pl_checker.lua (copy-pasted core logic for testing)
-- We will just redefine process_playlist here with the same logic as the file
function process_playlist()
    -- Crear diálogo de progreso
    local d = vlc.dialog("PL-Checker: Trabajando...")
    local w_label = d:add_label("Preparando...", 1, 1, 4, 1)
    local w_bar = d:add_bar(1, 2, 4, 1)
    w_bar:set_value(0)
    d:show()

    -- 1. Obtener elementos (MOCKED)
    w_label:set_text("Leyendo playlist...")
    
    -- LOAD REAL PLAYLIST HERE
    local items = parse_m3u("/home/juan/Datos/Datos Juan/IPTV/spa.m3u")
    print("Loaded " .. #items .. " items from M3U")

    local total_items = #items
    if total_items == 0 then
        w_label:set_text("La playlist está vacía.")
        return
    end

    w_label:set_text("Iniciando verificación de " .. total_items .. " canales...")

    -- Archivos temporales
    local user_dir = vlc.config.userdatadir()
    local urls_file = user_dir .. "/pl_checker_urls.txt"
    local results_file = user_dir .. "/pl_checker_results.txt"
    
    -- Limpiar resultados previos
    os.remove(results_file)

    -- Escribir URLs
    local f = io.open(urls_file, "w")
    if not f then
        w_label:set_text("Error: No se puede escribir en " .. user_dir)
        return
    end
    for _, item in ipairs(items) do
        f:write(item.path .. "\n")
    end
    f:close()

    -- 3. Ejecutar en SEGUNDO PLANO (Background)
    -- Usamos & al final para que no bloquee Lua
    local cmd = string.format("cat '%s' | xargs -P 10 -n 1 -I {} bash -c 'code=$(curl -L -s -o /dev/null -w \"%%{http_code}\" \"{}\" --max-time 3 || echo \"000\"); echo \"$code {}\" >> \"%s\"' & echo $! > /dev/null", urls_file, results_file)
    
    vlc.msg.info("[PL-Checker] Comando BG: " .. cmd)
    os.execute(cmd)

    -- 4. Bucle de Polling (Espera activa con sleep)
    local processed_count = 0
    local start_time = os.time()
    local timeout = 30 -- Short timeout for debug
    
    while processed_count < total_items do
        -- Leer archivo de resultados
        local rf = io.open(results_file, "r")
        if rf then
            local content = rf:read("*a")
            rf:close()
            
            -- Contar líneas
            local count = 0
            for _ in content:gmatch("[^\r\n]+") do
                count = count + 1
            end
            processed_count = count
            
            -- Actualizar UI
            local percent = math.floor((processed_count / total_items) * 100) / 100
            w_bar:set_value(percent)
            w_label:set_text("Verificando... " .. processed_count .. " / " .. total_items)
        end

        -- Verificar timeout
        if os.time() - start_time > timeout then
            w_label:set_text("Error: Tiempo de espera agotado.")
            break
        end

        -- Esperar
        vlc.misc.mwait(vlc.misc.mdate() + 500000)
    end

    w_label:set_text("Procesando resultados...")

    -- 5. Analizar resultados finales
    local rf = io.open(results_file, "r")
    local valid_items = {}
    if rf then
        for line in rf:lines() do
            local code, url = line:match("^(%d+)%s+(.+)$")
            code = tonumber(code)
            if code and (code >= 200 and code < 400) then
                for _, item in ipairs(items) do
                    if item.path == url then
                        table.insert(valid_items, item)
                        break
                    end
                end
            end
        end
        rf:close()
    end

    -- 6. Ordenar
    table.sort(valid_items, function(a, b)
        return a.name < b.name
    end)

    -- 7. Actualizar Playlist
    vlc.playlist.clear()
    for _, item in ipairs(valid_items) do
        vlc.playlist.add(item)
    end

    w_bar:set_value(1.0)
    w_label:set_text("¡Terminado! " .. #valid_items .. " canales válidos.")
    
    -- Limpieza
    os.remove(urls_file)
    os.remove(results_file)
end

-- Run it
process_playlist()
