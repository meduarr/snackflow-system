"""
config.py — Configurações visuais e constantes do sistema.

Por que este arquivo existe?
    Em vez de espalhar cores, fontes e tamanhos pelo código inteiro (como
    acontecia com a lista `cores = [...]` da versão original), tudo fica
    centralizado aqui. Se você quiser trocar o azul do sistema, por exemplo,
    basta alterar UM valor neste arquivo e todas as telas mudam juntas.

    Este arquivo NÃO importa nada da interface: ele só guarda valores.
"""

from pathlib import Path

# ============================================================================
# Identidade do sistema
# ============================================================================
NOME_SISTEMA = "Sistema da Lanchonete"
SUBTITULO_SISTEMA = "Pedidos, pagamentos e preparo em tempo real"


# ============================================================================
# Paleta de cores (modo escuro exclusivo)
# ============================================================================
# As cores estão no formato hexadecimal "#RRGGBB" (vermelho, verde, azul).
# Os nomes descrevem a FUNÇÃO da cor, e não a cor em si. Assim o código fica
# mais legível: `CORES["card"]` diz mais do que `"#1A2233"`.
CORES = {
    # Fundos
    "fundo": "#0A0F1C",            # Azul-marinho quase preto: fundo das janelas
    "fundo_painel": "#0F1626",     # Um tom acima do fundo: áreas das colunas
    "card": "#1A2233",             # Cinza-escuro azulado: cards de pedidos/indicadores
    "card_hover": "#222C40",       # Card com o mouse em cima (efeito de hover)
    "card_selecionado": "#26324A", # Card selecionado na janela de edição
    "borda": "#273149",            # Bordas sutis que separam os elementos
    "campo": "#121A2B",            # Fundo do campo de digitação

    # Textos
    "texto": "#F5F7FA",            # Branco: textos principais
    "texto_secundario": "#9AA5B8", # Cinza-claro: legendas, horários, dicas
    "texto_apagado": "#5E6A80",    # Cinza médio: placeholders e estados vazios

    # Destaques — azul = EM PREPARAÇÃO
    "azul": "#3B82F6",
    "azul_hover": "#2F6FDB",
    "azul_suave": "#172A4D",       # Fundo translúcido para "pílulas" e ícones azuis

    # Destaques — verde = PRONTO
    "verde": "#10B981",
    "verde_hover": "#0E9F6E",
    "verde_suave": "#0F3A33",

    # Ação destrutiva (remover pedido) e mensagens de erro
    "perigo": "#EF4444",
    "perigo_hover": "#D63A3A",
    "perigo_suave": "#3D1B22",

    # Aviso (usado em mensagens de validação, como pedido duplicado)
    "aviso": "#F5B942",
    "aviso_suave": "#3A2E12",

    # Destaques — laranja = AGUARDANDO PAGAMENTO
    "laranja": "#F59E0B",
    "laranja_hover": "#D98A06",
    "laranja_suave": "#3B2A0E",

    # Botões desativados
    "desativado": "#2A3347",
    "texto_desativado": "#66728A",
}


# ============================================================================
# Tipografia
# ============================================================================
# "Segoe UI" é a fonte padrão do Windows 10/11, moderna e muito legível.
# Se ela não existir (ex.: Linux), o Tkinter escolhe automaticamente outra
# fonte disponível, então o programa continua funcionando.
FONTE = "Segoe UI"

# Cada fonte é uma tupla (família, tamanho, peso). O CustomTkinter aceita
# tuplas diretamente e ainda ajusta o tamanho conforme a escala do Windows
# (ex.: monitores com zoom de 125% ou 150%).
FONTES = {
    "titulo": (FONTE, 26, "bold"),
    "subtitulo": (FONTE, 13),
    "secao": (FONTE, 16, "bold"),
    "indicador_valor": (FONTE, 30, "bold"),
    "indicador_rotulo": (FONTE, 12),
    "pedido_codigo": (FONTE, 22, "bold"),
    "pedido_codigo_compacto": (FONTE, 17, "bold"),  # Janela de edição / códigos longos
    "pedido_info": (FONTE, 11),
    "pilula": (FONTE, 10, "bold"),
    "botao": (FONTE, 13, "bold"),
    "campo": (FONTE, 14),
    "texto": (FONTE, 12),
    "pequeno": (FONTE, 11),
    "relogio": (FONTE, 22, "bold"),
    "icone_grande": (FONTE, 20),
    "icone": (FONTE, 15),
}


# ============================================================================
# Ícones
# ============================================================================
# Usamos símbolos Unicode em vez de arquivos de imagem: não precisam de
# arquivos extras e herdam a cor do texto. Todos foram escolhidos dentro do
# "plano básico" do Unicode (códigos abaixo de U+FFFF), porque o Tkinter no
# Windows não desenha bem emojis fora dessa faixa (como 🍔 ou 🗑).
ICONES = {
    "logo": "✦",
    "total": "☰",
    "preparando": "♨",   # Vapor saindo do prato: pedido no fogo
    "pronto": "✔",
    "adicionar": "✚",
    "mover": "➜",
    "remover": "✖",
    "editar": "✎",
    "relogio": "◷",
    "ao_vivo": "●",
    "info": "ⓘ",
    # Módulo administrativo
    "admin": "⚙",
    "painel": "⌂",
    "historico": "☷",
    "caixa": "$",
    "relatorios": "◕",
    "cancelar": "⊘",
    "pagamento": "$",
    "senha": "✱",
    "buscar": "⌕",
    "subiu": "▲",
    "desceu": "▼",
    "fechar": "✕",
    # Cardápio e vendas
    "cardapio": "▦",
    "aguardando": "$",   # Pedido esperando o pagamento ("a pagar")
    "produtos": "▤",
    "menos": "−",
    "mais": "+",
}


# ============================================================================
# Dimensões, espaçamentos e regras
# ============================================================================
# Tamanho inicial e mínimo das janelas (largura x altura, em pixels).
JANELA_DASHBOARD = {"largura": 1180, "altura": 760, "min_largura": 1000, "min_altura": 600}
# A janela de edição é larga porque mostra o cardápio e o pedido lado a lado.
JANELA_EDICAO = {"largura": 1120, "altura": 800, "min_largura": 960, "min_altura": 640}

RAIO_BORDA = 14          # Arredondamento padrão dos cards
RAIO_BOTAO = 10          # Arredondamento dos botões e campos
ESPACO = 20              # Espaçamento padrão entre blocos (margens)
ESPACO_PEQUENO = 10      # Espaçamento entre elementos próximos

# Largura mínima de um card de pedido no dashboard. É usada para calcular
# quantos cards cabem lado a lado (layout responsivo).
LARGURA_MIN_CARD = 210

# Regra do número do pedido: EXATAMENTE esta quantidade de dígitos (0001 a 9999),
# sempre com zeros à esquerda (ex.: 0042).
DIGITOS_PEDIDO = 4

# A numeração é AUTOMÁTICA e sequencial (0001, 0002, ...), controlada pelo
# banco. O maior número possível com 4 dígitos é 9999: ao chegar nele, a
# sequência termina e o administrador precisa iniciar uma nova.
NUMERO_MAXIMO_PEDIDO = 10 ** DIGITOS_PEDIDO - 1      # 9999
# Quando faltarem estes números (ou menos) para o fim, o sistema avisa.
AVISO_FIM_NUMERACAO = 200

# ============================================================================
# Horário de funcionamento da lanchonete
# ============================================================================
# Formato "HH:MM" (24 horas). O encerramento pode ser na madrugada do dia
# SEGUINTE: como 01:30 é "menor" que 18:00, o sistema entende sozinho que o
# expediente atravessa a meia-noite (ver app/expediente.py).
#   • A abertura do caixa só é permitida dentro deste horário.
#   • No horário de encerramento, o caixa aberto é fechado automaticamente.
# Para testar o sistema em outro horário, basta mudar os dois valores abaixo
# (ex.: "08:00" e "23:00") e reiniciar o programa.
HORARIO_ABERTURA = "18:00"
HORARIO_ENCERRAMENTO = "01:30"

# Tolerância para pequenas correções do relógio do Windows (sincronização
# automática pela internet). Um relógio que "volte" MAIS do que isso em
# relação ao último registro do banco é tratado como alteração indevida.
TOLERANCIA_RELOGIO_MIN = 5

# A cada quantos milissegundos o sistema confere se chegou a hora do
# encerramento automático (30 s: o caixa fecha no máximo 30 s após 01:30).
INTERVALO_EXPEDIENTE_MS = 30_000

# Valor máximo aceito em um campo de dinheiro (R$ 99.999,99), em centavos.
# Protege contra erros de digitação como um zero a mais.
VALOR_MAXIMO_CENTAVOS = 9_999_999

# Quantidade máxima de UM produto em um pedido (o banco também confere: 1 a 99).
QUANTIDADE_MAXIMA_ITEM = 99

# Tamanho da janela do Painel Administrativo.
JANELA_ADMIN = {"largura": 1240, "altura": 780, "min_largura": 980, "min_altura": 620}

# ============================================================================
# Banco de dados
# ============================================================================
# O banco fica na pasta `dados/`, ao lado do main.py. `Path(__file__)` é o
# caminho deste arquivo (app/config.py); `.parent.parent` sobe duas pastas,
# chegando à raiz do projeto. Assim o caminho funciona em qualquer computador,
# não importa de qual pasta o programa seja executado.
PASTA_DADOS = Path(__file__).resolve().parent.parent / "dados"
ARQUIVO_BANCO = PASTA_DADOS / "restaurante.db"

# ============================================================================
# Cores dos gráficos
# ============================================================================
# Cada forma de pagamento tem SEMPRE a mesma cor, em qualquer gráfico ou filtro
# ("a cor acompanha a categoria, nunca a posição"). As três foram validadas
# contra o fundo dos cards: são distinguíveis entre si também por pessoas
# com daltonismo e têm contraste suficiente sobre o fundo escuro.
#
# As chaves são as "modalidades" de pagamento exibidas ao usuário (ver
# MODALIDADES em pedidos.py): débito e crédito aparecem separados. "cartao"
# sobra apenas para vendas antigas, gravadas antes de existir esse detalhe.
CORES_PAGAMENTO = {
    "dinheiro": "#00A888",   # aqua
    "pix": "#E76624",        # laranja-avermelhado
    "debito": "#338CED",     # azul
    "credito": "#B58CF5",    # lilás
    "cartao": "#7A869C",     # cinza (vendas antigas, sem débito/crédito)
}
COR_GRAFICO_PEDIDOS = "#338CED"       # Série única: quantidade de pedidos
COR_GRAFICO_FATURAMENTO = "#10B981"   # Série única: dinheiro (verde do sistema)
COR_GRAFICO_PRODUTOS = "#9B7BEA"      # Quantidades de produtos vendidos (lilás)
COR_GRADE = "#252F44"                 # Linhas de grade: discretas, 1 px

# Intervalos de atualização (em milissegundos — 1000 ms = 1 segundo).
INTERVALO_RELOGIO_MS = 1000          # Relógio do cabeçalho
INTERVALO_TEMPO_PEDIDOS_MS = 15000   # Texto "há X min" dos cards
DURACAO_MENSAGEM_MS = 4000           # Tempo que a mensagem de feedback fica visível
DURACAO_DESTAQUE_MS = 1600           # Brilho na borda de um pedido recém-chegado
