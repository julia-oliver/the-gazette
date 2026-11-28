-- Configuração do Jornal da manhã
return {
    -- Endereço onde o GitHub publica a edição (sem barra no final).
    -- Formato: https://SEU-USUARIO.github.io/SEU-REPO/SEU-SEGREDO
    url_base = "https://SEU-USUARIO.github.io/jornal/troque-este-segredo",

    -- Fuso horário em horas em relação ao UTC (São Paulo/Brasília: -3)
    fuso_horas = -3,

    -- Não tenta baixar antes desta hora (a edição fica pronta por volta das 5h)
    hora_minima = 5,

    -- Pasta das edições. nil = /mnt/us/documents/Jornal no Kindle
    pasta = nil,

    -- Nome dos arquivos: "<prefixo> AAAA-MM-DD.epub"
    prefixo = "Jornal",

    -- Quantos dias de edições manter (as mais antigas são apagadas)
    manter_dias = 7,

    -- Se o Wi-Fi estiver desligado ao acordar, liga para baixar e desliga depois
    ligar_wifi = true,

    -- Abre a edição automaticamente assim que ela chega (só se você estiver na estante)
    abrir_ao_chegar = false,
}
