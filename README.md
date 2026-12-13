## Versão 6.0 — sistema de lanchonete (modo escuro)

O sistema registra **o que cada cliente comprou**, controla o pagamento, acompanha a preparação e analisa as vendas. Interface em **CustomTkinter**, com três áreas:

- **Dashboard** (tela à vista): pedidos em preparação (azul, com os produtos de cada pedido para a cozinha) e prontos (verde), em tempo real, e um indicador laranja de pedidos aguardando pagamento.
- **Área de Pedidos** (vendedores e cozinha, botão verde _Pedidos_), com duas abas:
  - **Novo pedido**: cardápio com busca e filtro por categoria. Cada clique em um produto adiciona uma unidade; dá para alterar quantidades e remover itens, e o subtotal e o total são recalculados sozinhos. O **número do pedido é gerado automaticamente** (0001, 0002, ...) e já aparece na tela antes da confirmação.
  - **Pedidos em andamento**: três colunas, _Aguardando pagamento_ (laranja), _Em preparação_ (azul) e _Prontos_ (verde).
- **Área Administrativa** (proprietário, protegido por senha, botão azul _Administração_): Painel, **Cardápio**, Histórico, Caixa, Relatórios e **Produtos vendidos**.

### Numeração automática e horário de funcionamento

- **Numeração**: cada pedido recebe o próximo número de uma sequência de 4 dígitos guardada no banco (`sequencias_pedidos`). O número é reservado **dentro da mesma transação** que grava o pedido (`BEGIN IMMEDIATE`), então dois pedidos nunca recebem o mesmo número, nem com dois programas abertos ao mesmo tempo. A sequência continua depois de reiniciar o programa, e números de pedidos cancelados **não são reutilizados**. Ao chegar em **9999**, novos pedidos são bloqueados com uma mensagem, e o administrador inicia uma nova sequência em _Área Administrativa › Caixa › Numeração dos pedidos_.
- **Horário**: a lanchonete funciona **das 18:00 às 01:30 do dia seguinte** (o sistema entende que o expediente atravessa a meia-noite). É usado o relógio local do Windows, com o fuso horário configurado no computador.
- **Abertura do caixa**: só é permitida dentro do horário. O responsável informa o valor inicial e, se quiser, o seu nome. A data e o horário são registrados automaticamente.
- **Caixa aberto ou fechado**: o sistema funciona normalmente nos dois casos, sem avisos nem bloqueios. Com o caixa aberto, os pedidos e as vendas entram nele. Com o caixa fechado, a venda é gravada **sem caixa**: aparece no histórico e nos relatórios por data, mas não no fechamento de nenhum caixa.
- **Fechamento**: pode ser **manual** (a qualquer momento, com a contagem da gaveta) ou **automático às 01:30**. No automático, o caixa fica _aguardando conferência_ até alguém informar o valor contado (_Caixa › Histórico de fechamentos_). Se o computador estiver desligado às 01:30, o caixa é fechado na próxima vez que o programa abrir, com o horário oficial do encerramento.
- **Pedidos pendentes**: nenhum pedido é apagado no fechamento. Os pagos continuam nas telas para serem preparados e entregues, a quantidade de pendências fica registrada e o responsável recebe um aviso.
- **Relógio do computador**: se a hora do Windows for atrasada para antes do último registro do banco, a abertura do caixa (e, com um caixa aberto, pedidos e pagamentos) é recusada até a hora ser corrigida. Se for adiantada além do fim do expediente, o caixa daquele expediente é fechado, e não reaproveitado.
- **Histórico de fechamentos**: para cada caixa ficam registrados expediente, abertura, fechamento, tipo (manual ou automático), responsáveis, valor inicial, vendas por forma de pagamento, quantidade de pedidos, valor esperado, valor contado, diferença e pedidos pendentes.

### Molhos

O cardápio tem a categoria **Molhos**:

| Molho                                                                         | Preço inicial           |
| ----------------------------------------------------------------------------- | ----------------------- |
| Ketchup, Maionese tradicional, Mostarda                                       | **GRATUITOS** (R$ 0,00) |
| Maionese temperada, Maionese verde, Molho rosé, Molho de alho, Molho de ervas | R$ 3,00                 |
| Molho barbecue, Molho picante                                                 | R$ 3,50                 |
| Molho especial da casa                                                        | R$ 4,00                 |
| Molho cheddar                                                                 | R$ 4,50                 |
| Molho de pimenta                                                              | R$ 2,50                 |

- Os três clássicos aparecem em verde com a etiqueta **GRATUITO**. Podem ser adicionados em qualquer quantidade, **sem mudar o total**, e aparecem como _Grátis_ no carrinho, no pagamento e no histórico da venda.
- Os demais molhos somam o seu preço ao pedido. O administrador altera esses preços em _Área Administrativa › Cardápio_, e a mudança fica no histórico de preços.
- **O sistema nunca cobra pelos três clássicos**: o campo de preço deles fica travado, o programa recusa qualquer preço diferente de R$ 0,00 e o próprio banco tem uma regra (gatilho) que impede cobrá-los ou excluí-los. Eles podem ser desativados se acabarem.
- Um pedido precisa ter pelo menos um produto pago: só molhos gratuitos não formam um pedido.

Para testar o sistema fora do horário real, mude `HORARIO_ABERTURA` e `HORARIO_ENCERRAMENTO` em `app/config.py` e reinicie o programa.

### Fluxo de um pedido

```
aguardando pagamento ──(pagou)──▶ em preparação ──▶ pronto ──▶ finalizado
         └────────────────────────────┴───────────────┴──▶ cancelado
```

1. Com o caixa aberto, o vendedor escolhe os produtos e clica em **Confirmar e receber**: o pedido recebe o número automático e é gravado como _aguardando pagamento_.
2. O diálogo de pagamento pede **obrigatoriamente** a forma: Dinheiro, PIX, Cartão de débito ou Cartão de crédito. No dinheiro, informa-se o valor recebido e o troco é calculado na hora.
3. Confirmado o pagamento, o pedido vai para **Em preparação**. Se o cliente ainda não pagou, o pedido espera na coluna laranja.
4. A cozinha marca como **Pronto** e, na entrega, o pedido é **Finalizado**. Cada mudança fica registrada na linha do tempo do pedido.

### Regras garantidas

- Nenhum pedido é confirmado sem produtos, com total zerado ou sem forma de pagamento.
- O número do pedido é automático, tem exatamente 4 dígitos e nunca se repete (o banco recusa números repetidos e impede que a numeração volte).
- Pedidos nunca são apagados do banco (um gatilho do SQLite impede a exclusão).
- Cada item guarda o **preço praticado na venda**: mudar o preço no cardápio não altera o histórico. As mudanças de preço também ficam registradas.
- Pedidos aguardando pagamento ou cancelados **não contam como venda**, e cada pedido tem no máximo um pagamento (nunca é contado duas vezes).
- Produtos que já foram vendidos não podem ser excluídos, só desativados.
- Ketchup, Maionese tradicional e Mostarda custam sempre R$ 0,00 (regra garantida também pelo banco).
- Tudo fica no banco **SQLite** (`dados/restaurante.db`): nada se perde ao fechar o programa.

### Relatórios

- **Caixa**: total em dinheiro, PIX, débito e crédito, pedidos pagos, total das vendas, produtos vendidos por categoria e conferência do fechamento.
- **Relatórios**: vendas e faturamento por dia, semana ou mês, formas de pagamento e comparativo com o período anterior.
- **Produtos vendidos**: mais e menos vendidos, quantidade de hambúrgueres, refrigerantes e batatas, faturamento por produto e por categoria e a evolução das vendas de cada categoria. Filtros: Hoje, Esta semana, Este mês, 30 dias, Este ano ou um período personalizado.
- **Histórico**: cada pedido com data, horário, produtos, quantidades, preço unitário da época, subtotais, total, forma de pagamento (com troco) e status.

### Instalação e execução (Windows)

```bash
python -m pip install -r requirements.txt
python main.py
```

No primeiro acesso à Área Administrativa, o sistema pede para criar a senha do administrador. Pedidos e pagamentos funcionam com o caixa aberto ou fechado. O caixa é aberto em _Área Administrativa › Caixa_, das 18:00 às 01:30.

Na primeira execução desta versão, o banco é atualizado automaticamente, **sem perder os dados anteriores**, e ganha a categoria **Molhos**. A versão 7 do banco permite gravar vendas sem caixa aberto. Se já existir um produto chamado Ketchup, Maionese tradicional ou Mostarda, ele passa a ser gratuito, e a mudança fica no histórico de preços. Os outros produtos, como o _Molho extra_, não são alterados. Quem vier da versão 4 ou anterior também recebe a numeração automática (começando em 0001), e um caixa que tenha ficado aberto de uma versão anterior é fechado automaticamente (aguardando conferência). Nas versões anteriores, o banco também ganhou um cardápio de exemplo de lanchonete (só se ainda não houver produtos), que pode ser editado, desativado ou excluído. Pedidos de versões anteriores continuam no histórico, sem a lista de produtos.

### Estrutura

```
projetooo/
├── main.py                  # Ponto de entrada: tema escuro, banco e janelas
├── requirements.txt         # Dependências (customtkinter)
├── app/
│   ├── config.py            # Cores, fontes, ícones, tamanhos, caminho do banco
│   ├── banco.py             # SQLite: tabelas, relacionamentos, migrações e transações
│   ├── erros.py             # Erros de regra de negócio
│   ├── observavel.py        # Avisos de mudança entre janelas (padrão Observador)
│   ├── cardapio.py          # Produtos, categorias e histórico de preços
│   ├── carrinho.py          # Pedido em montagem: itens, quantidades, subtotais e total
│   ├── pedidos.py           # Pedidos: numeração automática, itens, status, pagamento, troco
│   ├── expediente.py        # Horário de funcionamento (18:00 às 01:30, atravessando a meia-noite)
│   ├── caixa.py             # Abertura no horário, despesas/retiradas, fechamento manual/automático
│   ├── relatorios.py        # Indicadores, histórico, produtos vendidos e gráficos
│   ├── seguranca.py         # Senha do administrador (hash PBKDF2)
│   ├── servicos.py          # Cria e reúne todos os serviços
│   ├── utilidades.py        # Datas, dinheiro (centavos) e períodos
│   └── ui/
│       ├── componentes.py   # Cards de pedido, colunas, botões, campo de dinheiro, mensagens
│       ├── dialogos.py      # Diálogos escuros (confirmação, pagamento com troco, senha)
│       ├── tabela.py        # Tabela escura (ttk.Treeview estilizado)
│       ├── graficos.py      # Gráficos desenhados no Canvas (barras e rankings)
│       ├── dashboard.py     # Janela de visualização
│       ├── editor.py        # Área de Pedidos (cardápio, novo pedido, pedidos em andamento)
│       └── admin/           # Área Administrativa (janela + 6 páginas)
├── dados/                   # Banco de dados (criado automaticamente; fora do git)
└── legado/
    └── main_original.py     # Código da versão original, preservado para comparação
```

### Banco de dados

```
categorias ──< produtos ──< produto_precos          (histórico de preços)
                  │
                  └──< pedido_itens >── pedidos ──< pedido_eventos   (linha do tempo)
                                           │
                                           ├── vendas >── caixas ──< movimentacoes_caixa
                                           │                │
                                           └────────────────┘   (pedidos.caixa_id)
sequencias_pedidos ──< pedidos                                   (numeração automática)
```

`pedido_itens` guarda a quantidade, o preço unitário e o subtotal de cada produto vendido. `vendas` guarda a forma de pagamento, o valor recebido e o troco (`caixa_id` vazio = venda feita com o caixa fechado). `caixas` guarda cada abertura e fechamento (horários, responsáveis, tipo de fechamento, totais, quantidade de pedidos, valor esperado, valor contado, diferença e pedidos pendentes). `sequencias_pedidos` guarda o último número usado de cada sequência. `produtos.gratuito` marca os molhos gratuitos: o banco só aceita `gratuito = 1` com preço 0 (e preço maior que 0 nos demais).

## Versão original (1º período)

```Python
import tkinter as tk

# Definir as dimensões das janelas:
AUTURA, LARGURA = 700, 600 # para visualização.
AUTURA2,LARGURA2 = 600,500 # para edição.

#denifir as cores: braco, verde e azul
cores = ["white","#0de5a8", "#506ee5"]  # PRONTO, PREPARANDO.

# Dados globais :
itens_preparando = [] # pedidos que estão em preparação.
itens_pronto = [] # pedidos que já estão prontos.

# ========================== Função janela_visualizacao() ==========================

def janela_visualizacao(): # Definir janela
    janela = tk.Tk() # Criar a janela principal do aplicativo Tkinter.
    janela.geometry(f"{AUTURA}x{LARGURA}") # Colocar altura e largura.
    janela.title("Pedidos - Visualização") # Título da janela.
    janela.configure(bg=cores[0]) # Cor de fundo da janela.

    frame_principal = tk.Frame(janela, bg=cores[0]) # Cria um container (frame) dentro da janela janela. Este frame funciona como um organizador para agrupar e posicionar outros widgets, e também define a cor desse frame.
    frame_principal.pack(pady=20) # Posiciona o frame dentro da janela e adiciona um espaço de 20 pixels.

    def criar_coluna(titulo, cor, col):
        frame = tk.Frame(frame_principal, bg=cores[0]) # Criar frame.
        frame.grid(row=0, column=col, padx=40) # Posicionar frame.

        tk.Label(frame, text=titulo, font=("Arial", 30, "bold"), fg=cor, bg=cores[0]).pack()
        #Cria um label no topo do frame com o título, com fonte grande e negrito, cor do texto conforme 'cor', e fundo branco.

        scroll = tk.Scrollbar(frame, orient=tk.VERTICAL) # Cria uma barra de rolagem vertical dentro do frame.
        scroll.pack(side=tk.RIGHT, fill=tk.Y) # Posiciona a barra de rolagem à direita do frame, preenchendo verticalmente.

        lista = tk.Listbox(
            frame, width=20, height=15, font=("Arial", 20), fg=cor,
            borderwidth=0, highlightthickness=0, yscrollcommand=scroll.set
        )
        lista.pack(side=tk.LEFT)
        # Cria uma Listbox para listar os itens, com largura 20, altura 15 linhas, fonte tamanho 20, cor do texto conforme 'cor', sem bordas, e vinculada à scrollbar.

        scroll.config(command=lista.yview) # Configura a scrollbar para controlar a rolagem vertical da Listbox.
        return lista # Retorna a Listbox para que possa ser manipulada fora da função.

    lista_preparando = criar_coluna("PREPARANDO", cores[2], 0) # Texto,cor e coluna 0.
    lista_pronto = criar_coluna("PRONTO", cores[1], 2) # Texto,cor e coluna 1.

    def atualizar_listas():
        lista_preparando.delete(0, tk.END)
        lista_pronto.delete(0, tk.END)
        for item in itens_preparando:
            lista_preparando.insert(tk.END, item)
        for item in itens_pronto:
            lista_pronto.insert(tk.END, item)

    def atualizar_periodico():
        atualizar_listas()
        janela.after(500, atualizar_periodico)

    atualizar_periodico()

    return janela # No final retorna toda a janela de vizualização.

# ============================= Função para a janela_edicao() =============================

def janela_edicao():
    edicao = tk.Toplevel() # Criar a janela principal do aplicativo Tkinter.
    edicao.geometry(f"{AUTURA2}x{LARGURA2}") # Colocar altura e largura.
    edicao.title("Editar Pedidos") # Título da janela.
    edicao.configure(bg=cores[0]) # Cor de fundo da janela.

    tk.Label(edicao, text="Adicionar pedidos:", font=("Arial", 14, "bold"), bg=cores[0]).pack(pady=8) # Cria um texto pra ficar em cima.

    entrada_pedido = tk.Entry(edicao, font=("Arial", 12), width=30)
    entrada_pedido.pack(pady=5) # Cria tipo um "input" para adicionar o números dos pedidos.

    frame_listas = tk.Frame(edicao, bg=cores[0])
    frame_listas.pack(pady=10) # Frame das listas.

    def criar_lista(frame, titulo, cor): # Títulos "PREPARANDO" e "PRONTO".
        f = tk.Frame(frame, bg=cores[0])
        f.pack(side=tk.LEFT, padx=20)
        tk.Label(f, text=titulo, font=("Arial", 14, "bold"), fg=cor, bg=cores[0]).pack()
        lista = tk.Listbox(f, width=25, height=10, font=("Arial", 12), fg=cor)
        lista.pack()
        return lista

    lista_preparando_ed = criar_lista(frame_listas, "PREPARANDO", cores[2])
    lista_pronto_ed = criar_lista(frame_listas, "PRONTO", cores[1])

    def atualizar_listas_edicao():
        lista_preparando_ed.delete(0, tk.END)
        for item in itens_preparando:
            lista_preparando_ed.insert(tk.END, item)

        lista_pronto_ed.delete(0, tk.END)
        for item in itens_pronto:
            lista_pronto_ed.insert(tk.END, item)

    def adicionar_pedido(): # Função de adicionar pedidos.
        pedido = entrada_pedido.get().strip()
        if pedido and pedido not in itens_preparando and pedido not in itens_pronto: # Se o pedido não estiver em itens_preparando ou em itens_pronto ele coloca em itens preparando.
            itens_preparando.append(pedido)
            entrada_pedido.delete(0, tk.END)
            atualizar_listas_edicao()

    def mover_para_pronto():# Função de mover pedidos de preparando para pronto.
        selecionados = lista_preparando_ed.curselection() # O produto precisa ser selecionado.
        for i in reversed(selecionados):
            itens_pronto.append(itens_preparando.pop(i))
        atualizar_listas_edicao()

    def remover_de_pronto(): # Função de remover pedidos de pronto.
        selecionados = lista_pronto_ed.curselection() # O produto precisa ser selecionado.
        for i in reversed(selecionados):
            itens_pronto.pop(i)
        atualizar_listas_edicao()

    # botões:
    tk.Button(edicao, text="Pedido realizado", font=("Arial", 12), command=adicionar_pedido).pack(pady=8)
    tk.Button(edicao, text="Mover para PRONTO →", font=("Arial", 12), command=mover_para_pronto).pack(pady=6)
    tk.Button(edicao, text="← Remover de PRONTO", font=("Arial", 12), command=remover_de_pronto).pack(pady=4)

    atualizar_listas_edicao()

    return edicao # No final retorna toda a janela de edição.

# ============================ Inicialização das Janelas ===========================

if __name__ == "__main__":
    janela_visual = janela_visualizacao()
    janela_edicao1 = janela_edicao()
    janela_visual.mainloop()

```
