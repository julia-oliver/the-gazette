--[[
Jornal da manhã — plugin do KOReader

Baixa a edição mais recente (EPUB) publicada pelo seu computador:
  • quando o Kindle acorda (evento Resume)
  • quando o Wi-Fi conecta (evento NetworkConnected)
  • ao abrir o KOReader
  • ou na hora, pelo menu Ferramentas → Jornal da manhã

Configuração em config.lua, na mesma pasta.
--]]

local DataStorage = require("datastorage")
local Device = require("device")
local InfoMessage = require("ui/widget/infomessage")
local NetworkMgr = require("ui/network/manager")
local Notification = require("ui/widget/notification")
local UIManager = require("ui/uimanager")
local WidgetContainer = require("ui/widget/container/widgetcontainer")
local http = require("socket.http")
local lfs = require("libs/libkoreader-lfs")
local logger = require("logger")
local ltn12 = require("ltn12")
local socket = require("socket")
local socketutil = require("socketutil")
local _ = require("gettext")

-- Estado compartilhado entre as instâncias (estante e leitor)
local estado = {
    baixando = false,
    ultima_auto = 0,
    status = "Nenhuma tentativa ainda.",
}

local Jornal = WidgetContainer:extend{
    name = "jornal",
    is_doc_only = false,
}

-- ───────────────────────── utilidades ─────────────────────────

local function carregar_config(dir)
    local ok, cfg = pcall(dofile, dir .. "/config.lua")
    if not ok or type(cfg) ~= "table" then
        logger.warn("jornal: config.lua inválido:", cfg)
        cfg = {}
    end
    cfg.fuso_horas = cfg.fuso_horas or -3
    cfg.hora_minima = cfg.hora_minima or 5
    cfg.prefixo = cfg.prefixo or "Jornal"
    cfg.manter_dias = cfg.manter_dias or 7
    if cfg.ligar_wifi == nil then cfg.ligar_wifi = true end
    if not cfg.pasta then
        if Device:isKindle() then
            cfg.pasta = "/mnt/us/documents/Jornal"
        else
            cfg.pasta = (G_reader_settings:readSetting("home_dir") or DataStorage:getDataDir()) .. "/Jornal"
        end
    end
    cfg.url_base = (cfg.url_base or ""):gsub("/+$", "")
    return cfg
end

-- O relógio do sistema do Kindle costuma estar em UTC; calculamos a hora local pelo fuso.
local function agora_local(cfg) return os.time() + cfg.fuso_horas * 3600 end
local function hoje(cfg) return os.date("!%Y-%m-%d", agora_local(cfg)) end
local function hora(cfg) return tonumber(os.date("!%H", agora_local(cfg))) end
local function hora_min(cfg) return os.date("!%H:%M", agora_local(cfg)) end
local function existe(p) return lfs.attributes(p, "mode") == "file" end

local function baixar_texto(url)
    local t = {}
    socketutil:set_timeout(10, 30)
    local code, _h, status = socket.skip(1, http.request{
        url = url, method = "GET", sink = ltn12.sink.table(t),
    })
    socketutil:reset_timeout()
    if code == 200 then return table.concat(t) end
    return nil, status or code
end

local function baixar_arquivo(url, destino)
    local tmp = destino .. ".part"
    local fh, err = io.open(tmp, "wb")
    if not fh then return false, err end
    socketutil:set_timeout(socketutil.FILE_BLOCK_TIMEOUT, 300)
    local code, _h, status = socket.skip(1, http.request{
        url = url, method = "GET", sink = socketutil.file_sink(fh),
    })
    socketutil:reset_timeout()
    pcall(fh.close, fh)  -- o sink já fecha; garante em caso de erro
    if code ~= 200 then
        os.remove(tmp)
        return false, status or code
    end
    if (lfs.attributes(tmp, "size") or 0) < 1024 then
        os.remove(tmp)
        return false, "arquivo vazio"
    end
    os.remove(destino)
    local ok, err2 = os.rename(tmp, destino)
    if not ok then return false, err2 end
    return true
end

-- ───────────────────────── plugin ─────────────────────────

function Jornal:init()
    self.cfg = carregar_config(self.path)
    self.ui.menu:registerToMainMenu(self)
    UIManager:scheduleIn(8, function() self:verificar(false) end)
end

function Jornal:arquivo(edicao)
    return string.format("%s/%s %s.epub", self.cfg.pasta, self.cfg.prefixo, edicao)
end

-- Data (AAAA-MM-DD) da última edição baixada, se o arquivo ainda existir
function Jornal:ultimaEdicao()
    local e = G_reader_settings:readSetting("jornal_ultima_edicao")
    if e and existe(self:arquivo(e)) then return e end
    return nil
end

-- Faz o download (já online). Retorna ok, mensagem, nova (houve edição nova?).
function Jornal:_executar(forcar)
    local cfg = self.cfg
    if cfg.url_base == "" or cfg.url_base:find("SEU%-USUARIO") then
        return false, "Configure url_base no config.lua do plugin."
    end
    if lfs.attributes(cfg.pasta, "mode") ~= "directory" then
        lfs.mkdir(cfg.pasta)
    end
    local edicao, err = baixar_texto(cfg.url_base .. "/edicao.txt?t=" .. os.time())
    if not edicao then
        return false, "Não consegui falar com o servidor (" .. tostring(err) .. ")."
    end
    edicao = edicao:gsub("%s", "")
    if not edicao:match("^%d%d%d%d%-%d%d%-%d%d$") then
        return false, "Resposta inesperada do servidor."
    end
    G_reader_settings:saveSetting("jornal_ultima_checagem", os.time())
    if not forcar and edicao == self:ultimaEdicao() then
        return true, "Você já tem a edição mais recente (" .. edicao .. ").", false
    end
    -- cache-buster: o servidor de arquivos do GitHub guarda cópias por alguns minutos
    local ok, err2 = baixar_arquivo(cfg.url_base .. "/latest.epub?e=" .. edicao, self:arquivo(edicao))
    if not ok then
        return false, "Falha no download (" .. tostring(err2) .. ")."
    end
    G_reader_settings:saveSetting("jornal_ultima_edicao", edicao)
    self:limparAntigas()
    return true, "Edição de " .. edicao .. " entregue.", true
end

function Jornal:baixar(interativo, desligar_wifi)
    -- interativo: pedido pelo menu (mostra mensagens e baixa de novo mesmo se já tiver)
    if estado.baixando then return end
    estado.baixando = true
    local aviso
    if interativo then
        aviso = InfoMessage:new{ text = _("Baixando o jornal…") }
        UIManager:show(aviso)
        UIManager:forceRePaint()
    end

    local okp, ok, msg, nova = pcall(self._executar, self, interativo)
    if not okp then ok, msg, nova = false, "Erro: " .. tostring(ok), false end

    if aviso then UIManager:close(aviso) end
    estado.baixando = false
    estado.status = hora_min(self.cfg) .. " · " .. msg
    logger.info("jornal:", msg)

    if ok and nova then
        Notification:notify(_("O jornal chegou"), Notification.SOURCE_ALWAYS_SHOW)
        self:atualizarEstante()
        if self.cfg.abrir_ao_chegar and not interativo and not self.ui.document then
            self:abrir()
        end
    elseif interativo then
        UIManager:show(InfoMessage:new{ text = msg })
    end

    if desligar_wifi then
        UIManager:scheduleIn(2, function() NetworkMgr:turnOffWifi() end)
    end
end

-- interativo = pedido pelo menu (força novo download e mostra mensagens)
function Jornal:verificar(interativo)
    local cfg = self.cfg
    if not interativo then
        if not G_reader_settings:nilOrTrue("jornal_automatico") then return end
        if estado.baixando then return end
        if self:ultimaEdicao() == hoje(cfg) then return end  -- já tem a de hoje
        local t = os.time()
        if t - estado.ultima_auto < 15 * 60 then return end  -- no máximo a cada 15 min
        estado.ultima_auto = t
    end

    if NetworkMgr:isOnline() then
        self:baixar(interativo, false)
    elseif interativo then
        NetworkMgr:runWhenOnline(function() self:baixar(true, false) end)
    elseif cfg.ligar_wifi and not NetworkMgr:isWifiOn() and hora(cfg) >= cfg.hora_minima then
        -- só liga o Wi-Fi por conta própria de manhã em diante, e no máximo a cada 3 h
        local ult = G_reader_settings:readSetting("jornal_ultima_checagem") or 0
        if os.time() - ult >= 3 * 3600 then
            NetworkMgr:turnOnWifiAndWaitForConnection(function() self:baixar(false, true) end)
        end
    end
    -- Caso contrário, tenta de novo quando o Wi-Fi conectar (onNetworkConnected).
end

function Jornal:onResume()
    UIManager:scheduleIn(5, function() self:verificar(false) end)
end

function Jornal:onNetworkConnected()
    UIManager:scheduleIn(3, function() self:verificar(false) end)
end

function Jornal:limparAntigas()
    local cfg = self.cfg
    local limite = os.date("!%Y-%m-%d", agora_local(cfg) - cfg.manter_dias * 86400)
    local padrao = "^" .. cfg.prefixo:gsub("%p", "%%%0") .. " (%d%d%d%d%-%d%d%-%d%d)%.epub$"
    local ok_dir, iter, dir_obj = pcall(lfs.dir, cfg.pasta)
    if not ok_dir then return end
    local antigos = {}
    for nome in iter, dir_obj do
        local data = nome:match(padrao)
        if data and data < limite and data ~= G_reader_settings:readSetting("jornal_ultima_edicao") then
            table.insert(antigos, cfg.pasta .. "/" .. nome)
        end
    end
    local DocSettings = require("docsettings")
    for _i, p in ipairs(antigos) do
        pcall(function() DocSettings:open(p):purge() end)  -- apaga a pasta .sdr (progresso, destaques)
        os.remove(p)
        logger.info("jornal: removida edição antiga", p)
    end
end

function Jornal:atualizarEstante()
    local FileManager = require("apps/filemanager/filemanager")
    if FileManager.instance and FileManager.instance.file_chooser then
        pcall(function() FileManager.instance.file_chooser:refreshPath() end)
    end
end

function Jornal:abrir()
    local e = self:ultimaEdicao()
    if not e then
        UIManager:show(InfoMessage:new{ text = _("Nenhuma edição baixada ainda.") })
        return
    end
    local p = self:arquivo(e)
    local ReaderUI = require("apps/reader/readerui")
    ReaderUI:showReader(p)
end

function Jornal:addToMainMenu(menu_items)
    menu_items.jornal_da_manha = {
        text = _("Jornal da manhã"),
        sorting_hint = "tools",
        sub_item_table = {
            {
                text = _("Abrir a edição mais recente"),
                callback = function() self:abrir() end,
            },
            {
                text = _("Baixar agora"),
                callback = function() self:verificar(true) end,
            },
            {
                text = _("Entrega automática"),
                checked_func = function() return G_reader_settings:nilOrTrue("jornal_automatico") end,
                callback = function() G_reader_settings:flipNilOrTrue("jornal_automatico") end,
            },
            {
                text_func = function() return _("Último status: ") .. estado.status end,
                keep_menu_open = true,
                callback = function()
                    UIManager:show(InfoMessage:new{ text = estado.status })
                end,
            },
        },
    }
end

return Jornal
