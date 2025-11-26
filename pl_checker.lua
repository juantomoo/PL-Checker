-- PL-Checker: Inspector de Playlist Paralelo para VLC
-- Revisa elementos de la lista de reproducción en paralelo usando curl, elimina enlaces rotos y ordena los válidos.

function descriptor()
    return {
        title = "PL-Checker",
        version = "1.1",
        author = "Antigravity",
        url = "http://github.com/videolan/vlc",
        shortdesc = "PL-Checker",
        description = "Inspecciona elementos de la playlist en paralelo, elimina enlaces muertos y ordena el resto.",
        capabilities = {"menu"}
    }
end

function activate()
    -- Check for curl availability
    local handle = io.popen("curl --version")
    local result = handle:read("*a")
    handle:close()
    
    if not result or result == "" then
        local d = vlc.dialog("PL-Checker - Error")
        d:add_label("Error: 'curl' no fue encontrado en el sistema.\nEste plugin requiere curl para funcionar.", 1, 1, 1, 1)
        d:show()
        return
    end

    create_dialog()
end

function deactivate()
end

function close()
    vlc.deactivate()
end

function menu()
    return {"Verificar Playlist", "Acerca de"}
end

function trigger_menu(id)
    if id == 1 then
        process_playlist()
    elseif id == 2 then
        vlc.msg.info("PL-Checker v1.0 por Antigravity")
        local d = vlc.dialog("Acerca de PL-Checker")
        d:add_label("PL-Checker v1.0\n\nRevisa elementos de la playlist en paralelo usando curl.\nElimina enlaces rotos y ordena los válidos alfabéticamente.", 1, 1, 1, 1)
        d:show()
    end
end

function create_dialog()
    local d = vlc.dialog("PL-Checker")
    d:add_label("Haga clic en 'Iniciar Verificación' para inspeccionar la playlist actual.", 1, 1, 1, 1)
    d:add_button("Iniciar Verificación", process_playlist, 1, 2, 1, 1)
    d:show()
end

-- Función principal de procesamiento
function process_playlist()
    -- Crear diálogo de progreso
    local d = vlc.dialog("PL-Checker: Trabajando...")
    local w_label = d:add_label("Preparando...", 1, 1, 4, 1)
    local w_bar = d:add_bar(1, 2, 4, 1)
    w_bar:set_value(0)
    d:show()

    -- 1. Obtener elementos
    w_label:set_text("Leyendo playlist...")
    -- Forzar actualización UI
    vlc.misc.mwait(vlc.misc.mdate() + 100000)

    local playlist = vlc.playlist.get("playlist", false)
    if not playlist or not playlist.children then
        w_label:set_text("Error: No se encontró playlist.")
        return
    end

    local items = {}
    for _, item in pairs(playlist.children) do
        if item.path then
            table.insert(items, {
                id = item.id,
                path = item.path,
                name = item.name or item.path,
                duration = item.duration
            })
        end
    end

    local total_items = #items
    if total_items == 0 then
        w_label:set_text("La playlist está vacía.")
        return
    end

    w_label:set_text("Iniciando verificación de " .. total_items .. " canales...")
    vlc.misc.mwait(vlc.misc.mdate() + 100000)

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
    -- Añadimos un marcador "DONE" al final
    local cmd = string.format("cat '%s' | xargs -P 10 -n 1 -I {} bash -c 'code=$(curl -L -s -o /dev/null -w \"%%{http_code}\" \"{}\" --max-time 3 || echo \"000\"); echo \"$code {}\" >> \"%s\"' & echo $! > /dev/null", urls_file, results_file)
    
    vlc.msg.info("[PL-Checker] Comando BG: " .. cmd)
    os.execute(cmd)

    -- 4. Bucle de Polling (Espera activa con sleep)
    local processed_count = 0
    local start_time = os.time()
    local timeout = total_items * 4 -- Timeout de seguridad (4s por item promedio en el peor caso serial, pero es paralelo)
    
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

        -- Esperar 0.5s antes de volver a chequear
        vlc.misc.mwait(vlc.misc.mdate() + 500000)
    end

    w_label:set_text("Procesando resultados...")
    vlc.misc.mwait(vlc.misc.mdate() + 100000)

    -- 5. Analizar resultados finales
    local rf = io.open(results_file, "r")
    local valid_items = {}
    if rf then
        for line in rf:lines() do
            local code, url = line:match("^(%d+)%s+(.+)$")
            code = tonumber(code)
            if code and (code >= 200 and code < 400) then
                -- Buscar item original (ineficiente O(N^2) pero seguro)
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
        vlc.playlist.add({
            path = item.path,
            name = item.name,
            duration = item.duration
        })
    end

    w_bar:set_value(1.0)
    w_label:set_text("¡Terminado! " .. #valid_items .. " canales válidos.")
    
    -- Limpieza
    os.remove(urls_file)
    os.remove(results_file)
end
