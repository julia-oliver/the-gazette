-- Configuração do Jornal da manhã
return {
    -- Endereço onde o seu computador publica a edição (sem barra no final).
    -- O instalador do Windows preenche isto sozinho. Formato:
    -- https://gist.githubusercontent.com/SEU-USUARIO/ID-DO-GIST/raw
    url_base = "https://gist.githubusercontent.com/SEU-USUARIO/ID-DO-GIST/raw",

    -- Fuso horário em horas em relação ao UTC (São Paulo/Brasília: -3)
    fuso_horas = -3,

    -- Antes desta hora o plugin não liga o Wi-Fi sozinho para buscar a edição
    hora_minima = 5,

    -- Pasta das edições. nil = /mnt/us/documents/Jornal no Kindle
    pasta = nil,

    -- Nome dos arquivos: "<prefixo> AAAA-MM-DD.epub"
    prefixo = "The Gazette",

    -- Quantos dias de edições manter (as mais antigas são apagadas)
    manter_dias = 7,

    -- Se o Wi-Fi estiver desligado ao acordar, liga para baixar e desliga depois
    ligar_wifi = true,

    -- Abre a edição automaticamente assim que ela chega (só se você estiver na estante)
    abrir_ao_chegar = false,
}
