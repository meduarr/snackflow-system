"""
editor.py — ÁREA DE PEDIDOS, usada pelos vendedores e pela cozinha:
registro de pedidos, pagamentos e acompanhamento dos pedidos.

A navegação do sistema tem DUAS áreas (botões no dashboard):
    • Área de Pedidos (este arquivo) — novos pedidos e pedidos em andamento
      (aguardando pagamento, em preparação, prontos).
    • Área Administrativa (ui/admin/) — cardápio, preços, molhos, histórico,
      relatórios e caixa.

Equivale à antiga função `janela_edicao()`, agora com DUAS abas:

    ┌─ Novo pedido ──────────────────────────────────────────────────────────┐
    │  ▦ Cardápio (busca + categoria)        │  Pedido nº 0025 (automático)  │
    │  ┌──────────┐┌──────────┐┌──────────┐  │  1× Hambúrguer art.  − 1 +  ✕ │
    │  │X-Burger  ││X-Salada  ││X-Bacon   │  │  1× Coca-Cola        − 1 +  ✕ │
    │  │R$ 22,90  ││R$ 24,90  ││R$ 27,90  │  │  ─────────────────────────────│
    │  └──────────┘└──────────┘└──────────┘  │  Total           R$ 55,70     │
    │                                        │  [Limpar] [Confirmar e pagar] │
    └────────────────────────────────────────┴───────────────────────────────┘

    ┌─ Pedidos em andamento ─────────────────────────────────────────────────┐
    │  ◔ Aguardando pagamento │  ♨ Em preparação   │  ✔ Prontos              │
    │    (laranja)            │    (azul)          │    (verde)              │
    │  [Receber] [Cancelar]   │  [Pronto] [Cancelar]│  [Finalizar] [Receber] │
    └────────────────────────────────────────────────────────────────────────┘

Fluxo de uma venda:
    1. O vendedor clica nos produtos do cardápio (cada clique soma 1 unidade).
    2. Ajusta quantidades (− / +) ou remove itens (✕); o total é recalculado.
    3. Clica em "Confirmar e receber". O NÚMERO do pedido é gerado pelo
       sistema (0001, 0002...): o vendedor não digita nada.
    4. O pedido é registrado AGUARDANDO PAGAMENTO e o diálogo de pagamento abre.
    5. Confirmado o pagamento, o pedido vai para "Em preparação" (cozinha).
       Se o cliente ainda não pagou, o pedido espera na coluna laranja.

Caixa:
    Pedidos e pagamentos funcionam com o caixa aberto OU fechado. Com o caixa
    aberto, a linha "Caixa aberto — fecha às 01:30" aparece no cabeçalho.

Ela é uma `CTkToplevel`: uma janela SECUNDÁRIA, filha do dashboard.
"""

from __future__ import annotations

import logging
import textwrap
from typing import Optional

import customtkinter as ctk

from app.cardapio import Produto
from app.carrinho import Carrinho
from app.config import (CORES, ESPACO, FONTES, ICONES, INTERVALO_EXPEDIENTE_MS,
                        INTERVALO_TEMPO_PEDIDOS_MS, JANELA_EDICAO, NOME_SISTEMA, RAIO_BORDA,
                        RAIO_BOTAO)
from app.erros import ErroNegocio, NumeracaoEsgotadaError
from app.pedidos import MODALIDADES, Pedido
from app.servicos import Servicos
from app.ui.componentes import (BotaoModerno, ColunaPedidos, MensagemFeedback,
                                posicionar_janela)
from app.ui.dialogos import (DialogoAviso, DialogoConfirmacao, DialogoPagamento,
                             criar_menu_opcoes, criar_seletor)
from app.utilidades import formatar_preco, formatar_reais

log = logging.getLogger(__name__)

PLACEHOLDER_BUSCA = "Buscar produto pelo nome..."
TODAS_CATEGORIAS = "Todas as categorias"
ABA_NOVO, ABA_ANDAMENTO = "Novo pedido", "Pedidos em andamento"
COLUNAS_CARDAPIO = 3          # Produtos por linha na grade do cardápio


class JanelaEdicao(ctk.CTkToplevel):
    """Janela onde o vendedor registra vendas e acompanha os pedidos."""

    def __init__(self, master, servicos: Servicos):
        super().__init__(master, fg_color=CORES["fundo"])

        # Os mesmos serviços usados pelo dashboard e pelo admin. O gerenciador
        # de pedidos é o objeto compartilhado que faz a ponte entre as janelas:
        # a edição altera os dados por ele, e ele avisa todas as janelas.
        self._servicos = servicos
        self._gerenciador = servicos.pedidos
        self._cardapio = servicos.cardapio
        self._carrinho = Carrinho()        # O pedido em montagem (ainda não gravado)

        self._id_tempos: Optional[str] = None
        self._id_busca: Optional[str] = None
        self._id_expediente: Optional[str] = None
        # Botões do cardápio na tela: id do produto → (botão, produto).
        self._botoes_produto: dict[int, tuple[ctk.CTkButton, Produto]] = {}

        self.title(f"{NOME_SISTEMA} — Área de Pedidos")
        posicionar_janela(self, JANELA_EDICAO["largura"], JANELA_EDICAO["altura"],
                          posicao_x=0.92)
        self.minsize(JANELA_EDICAO["min_largura"], JANELA_EDICAO["min_altura"])

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)   # A área das abas estica

        self._montar_cabecalho()
        self._mensagem = MensagemFeedback(self)
        self._mensagem.grid(row=1, column=0, sticky="ew", padx=ESPACO, pady=(0, 8))

        area = ctk.CTkFrame(self, fg_color="transparent")
        area.grid(row=2, column=0, sticky="nsew", padx=ESPACO, pady=(0, ESPACO))
        area.grid_columnconfigure(0, weight=1)
        area.grid_rowconfigure(0, weight=1)
        self._aba_novo = self._montar_aba_novo(area)
        self._aba_andamento = self._montar_aba_andamento(area)
        self._mostrar_aba(ABA_NOVO)

        # Inscreve-se para receber as mudanças. Isso parece redundante (afinal,
        # é esta janela que altera os pedidos), mas garante que TODA janela
        # aberta fique sempre sincronizada, venha a mudança de onde vier.
        self._gerenciador.inscrever(self.atualizar)
        # Também ouvimos o CAIXA (aberto/fechado) e o CARDÁPIO: se o
        # administrador mudar um preço, o cardápio desta tela muda na hora.
        self._servicos.caixa.inscrever(self._atualizar_status_caixa)
        self._cardapio.inscrever(self._cardapio_mudou)
        self._atualizar_categorias()
        self._redesenhar_cardapio()
        self._redesenhar_carrinho()
        self.atualizar()
        self._atualizar_status_caixa()
        self._id_tempos = self.after(INTERVALO_TEMPO_PEDIDOS_MS, self._tick_tempos)
        # O horário passa mesmo sem ninguém clicar: a cada 30 s a tela confere
        # de novo a situação do caixa (ex.: às 18:00 e às 01:30).
        self._id_expediente = self.after(INTERVALO_EXPEDIENTE_MS, self._tick_expediente)

        self.protocol("WM_DELETE_WINDOW", self.fechar)

        # No Windows, uma CTkToplevel recém-criada às vezes abre ATRÁS da
        # janela principal. Esperamos 250 ms (a janela terminar de nascer) e
        # então a trazemos para frente.
        self.after(250, self.trazer_para_frente)

    # ======================================================================
    # Montagem: cabeçalho e navegação entre as abas
    # ======================================================================
    def _montar_cabecalho(self) -> None:
        cabecalho = ctk.CTkFrame(self, fg_color="transparent")
        cabecalho.grid(row=0, column=0, sticky="ew", padx=ESPACO + 4, pady=(ESPACO, 10))
        cabecalho.grid_columnconfigure(1, weight=1)

        # Identidade visual das duas áreas do sistema:
        #   • Área de Pedidos (esta janela) → VERDE;
        #   • Área Administrativa (admin/janela.py) → AZUL.
        ctk.CTkLabel(cabecalho, text=ICONES["editar"], width=48, height=48, corner_radius=14,
                     fg_color=CORES["verde_suave"], text_color=CORES["verde"],
                     font=FONTES["icone_grande"]).grid(row=0, column=0, rowspan=2, padx=(0, 14))
        ctk.CTkLabel(cabecalho, text="Área de Pedidos", font=FONTES["titulo"],
                     text_color=CORES["texto"], anchor="w").grid(row=0, column=1, sticky="sw")
        ctk.CTkLabel(cabecalho, text="Registro de pedidos, pagamentos e acompanhamento do preparo",
                     font=FONTES["subtitulo"], text_color=CORES["texto_secundario"],
                     anchor="w").grid(row=1, column=1, sticky="nw")

        # Resumo rápido (quantos pedidos em cada etapa) + situação do caixa.
        direita = ctk.CTkFrame(cabecalho, fg_color="transparent")
        direita.grid(row=0, column=2, rowspan=2, sticky="e")
        self._resumo = ctk.CTkLabel(direita, text="", font=FONTES["pequeno"],
                                    text_color=CORES["texto_secundario"], anchor="e")
        self._resumo.pack(anchor="e")
        self._status_caixa = ctk.CTkLabel(direita, text="", font=FONTES["pequeno"], anchor="e")
        self._status_caixa.pack(anchor="e")

        # Navegação entre as duas abas (um seletor no lugar de um CTkTabview,
        # para o botão ficar no cabeçalho e economizar altura).
        self._navegacao = criar_seletor(cabecalho, [ABA_NOVO, ABA_ANDAMENTO], CORES["azul"],
                                        comando=self._mostrar_aba, inicial=ABA_NOVO)
        self._navegacao.grid(row=2, column=0, columnspan=3, sticky="w", pady=(12, 0))

    def _mostrar_aba(self, nome: str) -> None:
        """Exibe uma aba e esconde a outra (grid_remove guarda o que foi digitado)."""
        self._navegacao.set(nome)
        if nome == ABA_NOVO:
            self._aba_andamento.grid_remove()
            self._aba_novo.grid(row=0, column=0, sticky="nsew")
        else:
            self._aba_novo.grid_remove()
            self._aba_andamento.grid(row=0, column=0, sticky="nsew")

    # ======================================================================
    # Montagem: aba "Novo pedido" (cardápio + pedido em montagem)
    # ======================================================================
    def _montar_aba_novo(self, master) -> ctk.CTkFrame:
        aba = ctk.CTkFrame(master, fg_color="transparent")
        aba.grid_rowconfigure(0, weight=1)
        # O cardápio ocupa ~60% da largura; o pedido, ~40%.
        aba.grid_columnconfigure(0, weight=3)
        aba.grid_columnconfigure(1, weight=2, minsize=380)

        # --- Cardápio ---------------------------------------------------------
        cardapio = ctk.CTkFrame(aba, fg_color=CORES["fundo_painel"], corner_radius=RAIO_BORDA + 4,
                                border_width=1, border_color=CORES["borda"])
        cardapio.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        cardapio.grid_columnconfigure(1, weight=1)
        cardapio.grid_rowconfigure(1, weight=1)

        ctk.CTkLabel(cardapio, text=f"{ICONES['cardapio']}  Cardápio", font=FONTES["secao"],
                     text_color=CORES["texto"], anchor="w"
                     ).grid(row=0, column=0, sticky="w", padx=(18, 12), pady=14)
        # Busca pelo nome: filtra enquanto se digita (com um pequeno atraso).
        self._busca = ctk.CTkEntry(cardapio, placeholder_text=PLACEHOLDER_BUSCA, height=38,
                                   corner_radius=RAIO_BOTAO, font=FONTES["texto"],
                                   fg_color=CORES["campo"], border_color=CORES["borda"], border_width=1,
                                   text_color=CORES["texto"], placeholder_text_color=CORES["texto_apagado"])
        self._busca.grid(row=0, column=1, sticky="ew", pady=14)
        self._busca.bind("<KeyRelease>", self._agendar_busca)
        # Enter na busca: se sobrou UM produto, ele é adicionado ao pedido.
        self._busca.bind("<Return>", self._adicionar_resultado_unico)
        self._filtro_categoria = criar_menu_opcoes(cardapio, [TODAS_CATEGORIAS],
                                                   comando=lambda _v: self._redesenhar_cardapio(),
                                                   largura=190, inicial=TODAS_CATEGORIAS)
        self._filtro_categoria.grid(row=0, column=2, padx=(8, 16), pady=14)

        self._grade_produtos = ctk.CTkScrollableFrame(
            cardapio, fg_color="transparent", scrollbar_button_color=CORES["borda"],
            scrollbar_button_hover_color=CORES["azul"])
        self._grade_produtos.grid(row=1, column=0, columnspan=3, sticky="nsew", padx=8, pady=(0, 10))
        for coluna in range(COLUNAS_CARDAPIO):
            self._grade_produtos.grid_columnconfigure(coluna, weight=1, uniform="produtos")

        # --- Pedido em montagem -------------------------------------------------
        pedido = ctk.CTkFrame(aba, fg_color=CORES["card"], corner_radius=RAIO_BORDA + 4,
                              border_width=1, border_color=CORES["borda"])
        pedido.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        pedido.grid_columnconfigure(0, weight=1)
        pedido.grid_rowconfigure(2, weight=1)

        # Cabeçalho do pedido: o NÚMERO aparece automaticamente. É a prévia do
        # próximo número da sequência; o número definitivo é reservado no banco
        # no instante da confirmação (ver GerenciadorPedidos._gerar_numero).
        topo = ctk.CTkFrame(pedido, fg_color="transparent")
        topo.grid(row=0, column=0, sticky="ew", padx=18, pady=(14, 4))
        topo.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(topo, text=f"{ICONES['adicionar']}  Novo pedido", font=FONTES["secao"],
                     text_color=CORES["texto"], anchor="w").grid(row=0, column=0, sticky="w")
        ctk.CTkLabel(topo, text="Número gerado automaticamente", font=FONTES["pequeno"],
                     text_color=CORES["texto_apagado"], anchor="w").grid(row=1, column=0, sticky="w")

        numero = ctk.CTkFrame(pedido, fg_color=CORES["fundo_painel"], corner_radius=RAIO_BOTAO,
                              border_width=1, border_color=CORES["borda"])
        numero.grid(row=1, column=0, sticky="ew", padx=14, pady=(6, 8))
        numero.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(numero, text="PEDIDO Nº", font=FONTES["pilula"], text_color=CORES["texto_secundario"]
                     ).grid(row=0, column=0, sticky="w", padx=(14, 10), pady=12)
        self._numero = ctk.CTkLabel(numero, text="----", font=(FONTES["titulo"][0], 28, "bold"),
                                    text_color=CORES["azul"], anchor="w")
        self._numero.grid(row=0, column=1, sticky="w", pady=6)
        self._info_numero = ctk.CTkLabel(numero, text="", font=FONTES["pequeno"],
                                         text_color=CORES["texto_apagado"], anchor="e", justify="right")
        self._info_numero.grid(row=0, column=2, sticky="e", padx=(8, 14))

        # Lista dos itens escolhidos (rolável: o pedido pode ter muitos produtos).
        self._lista_itens = ctk.CTkScrollableFrame(
            pedido, fg_color=CORES["fundo_painel"], corner_radius=RAIO_BOTAO,
            scrollbar_button_color=CORES["borda"], scrollbar_button_hover_color=CORES["azul"])
        self._lista_itens.grid(row=2, column=0, sticky="nsew", padx=14)
        self._lista_itens.grid_columnconfigure(0, weight=1)

        # Totais.
        totais = ctk.CTkFrame(pedido, fg_color="transparent")
        totais.grid(row=3, column=0, sticky="ew", padx=18, pady=(10, 0))
        totais.grid_columnconfigure(0, weight=1)
        self._qtd_itens = ctk.CTkLabel(totais, text="", font=FONTES["pequeno"],
                                       text_color=CORES["texto_secundario"], anchor="w")
        self._qtd_itens.grid(row=0, column=0, sticky="w")
        ctk.CTkLabel(totais, text="Total do pedido", font=FONTES["texto"],
                     text_color=CORES["texto_secundario"], anchor="w").grid(row=1, column=0, sticky="w")
        self._total = ctk.CTkLabel(totais, text=formatar_reais(0), font=(FONTES["titulo"][0], 26, "bold"),
                                   text_color=CORES["texto"], anchor="e")
        self._total.grid(row=0, column=1, rowspan=2, sticky="e")

        botoes = ctk.CTkFrame(pedido, fg_color="transparent")
        botoes.grid(row=4, column=0, sticky="ew", padx=18, pady=(12, 18))
        botoes.grid_columnconfigure(1, weight=1)
        self._btn_limpar = BotaoModerno(botoes, "Limpar", ICONES["fechar"], self._limpar_pedido,
                                        cor=CORES["texto_secundario"], variante="contorno", width=110)
        self._btn_limpar.grid(row=0, column=0, padx=(0, 8))
        self._btn_confirmar = BotaoModerno(botoes, "Confirmar e receber", ICONES["pronto"],
                                           self._confirmar_pedido, cor=CORES["verde"],
                                           cor_hover=CORES["verde_hover"])
        self._btn_confirmar.grid(row=0, column=1, sticky="ew")

        return aba

    # ======================================================================
    # Montagem: aba "Pedidos em andamento" (três colunas)
    # ======================================================================
    def _montar_aba_andamento(self, master) -> ctk.CTkFrame:
        aba = ctk.CTkFrame(master, fg_color="transparent")
        aba.grid_rowconfigure(0, weight=1)
        aba.grid_columnconfigure((0, 1, 2), weight=1, uniform="colunas")

        # Coluna laranja: pedidos registrados que ainda não foram pagos.
        self._col_aguardando = ColunaPedidos(
            aba, "Aguardando pagamento", "Receba para enviar à cozinha",
            ICONES["aguardando"], CORES["laranja"], CORES["laranja_suave"],
            texto_vazio="Nenhum pedido aguardando pagamento.",
            max_colunas=1, compacto=True, selecionavel=True,
            ao_mudar_selecao=self._atualizar_botoes,
            ao_duplo_clique=lambda codigo: self._receber_pagamento(codigo))
        self._col_aguardando.grid(row=0, column=0, sticky="nsew", padx=(0, 6))

        # Coluna azul: selecionável; duplo clique = marcar pronto.
        self._col_preparando = ColunaPedidos(
            aba, "Em preparação", "Pagos · sendo preparados",
            ICONES["preparando"], CORES["azul"], CORES["azul_suave"],
            texto_vazio="Nenhum pedido em preparação.",
            max_colunas=1, compacto=True, selecionavel=True,
            ao_mudar_selecao=self._atualizar_botoes,
            ao_duplo_clique=self._marcar_pronto)
        self._col_preparando.grid(row=0, column=1, sticky="nsew", padx=6)

        # Coluna verde: selecionável; duplo clique = finalizar (entregue).
        self._col_prontos = ColunaPedidos(
            aba, "Prontos", "Aguardando retirada no balcão",
            ICONES["pronto"], CORES["verde"], CORES["verde_suave"],
            texto_vazio="Nenhum pedido pronto.",
            max_colunas=1, compacto=True, selecionavel=True,
            ao_mudar_selecao=self._atualizar_botoes,
            ao_duplo_clique=self._finalizar)
        self._col_prontos.grid(row=0, column=2, sticky="nsew", padx=(6, 0))

        # Cada coluna tem uma linha com 2 botões: a ação principal (larga) e
        # uma ação secundária (contorno). `command=lambda: ...` é necessário
        # porque o botão chama a função SEM argumentos.
        def linha_botoes(coluna: int) -> ctk.CTkFrame:
            frame = ctk.CTkFrame(aba, fg_color="transparent")
            frame.grid(row=1, column=coluna, sticky="ew", padx=6, pady=(10, 0))
            frame.grid_columnconfigure(0, weight=1)
            return frame

        f = linha_botoes(0)
        self._btn_receber = BotaoModerno(f, "Receber pagamento", ICONES["pagamento"],
                                         lambda: self._receber_pagamento(), cor=CORES["laranja"],
                                         cor_hover=CORES["laranja_hover"])
        self._btn_receber.grid(row=0, column=0, sticky="ew")
        self._btn_cancelar_aguardando = BotaoModerno(
            f, "Cancelar", ICONES["cancelar"], lambda: self._cancelar(self._col_aguardando),
            cor=CORES["perigo"], variante="contorno", width=110)
        self._btn_cancelar_aguardando.grid(row=0, column=1, padx=(8, 0))

        f = linha_botoes(1)
        self._btn_pronto = BotaoModerno(f, "Marcar como pronto", ICONES["mover"],
                                        lambda: self._marcar_pronto(), cor=CORES["verde"],
                                        cor_hover=CORES["verde_hover"])
        self._btn_pronto.grid(row=0, column=0, sticky="ew")
        self._btn_cancelar_preparando = BotaoModerno(
            f, "Cancelar", ICONES["cancelar"], lambda: self._cancelar(self._col_preparando),
            cor=CORES["perigo"], variante="contorno", width=110)
        self._btn_cancelar_preparando.grid(row=0, column=1, padx=(8, 0))

        f = linha_botoes(2)
        self._btn_finalizar = BotaoModerno(f, "Finalizar (entregue)", ICONES["pronto"],
                                           lambda: self._finalizar(), cor=CORES["azul"])
        self._btn_finalizar.grid(row=0, column=0, sticky="ew")
        # Só para pedidos ANTIGOS que ficaram prontos sem pagamento.
        self._btn_receber_pronto = BotaoModerno(
            f, "Receber", ICONES["pagamento"], lambda: self._receber_pagamento(coluna=self._col_prontos),
            cor=CORES["verde"], variante="contorno", width=110)
        self._btn_receber_pronto.grid(row=0, column=1, padx=(8, 0))

        ctk.CTkLabel(aba, font=FONTES["pequeno"], text_color=CORES["texto_apagado"],
                     text=(f"{ICONES['info']}  Clique para selecionar  ·  Duplo clique executa a "
                           "ação principal da coluna")
                     ).grid(row=2, column=0, columnspan=3, sticky="w", padx=6, pady=(10, 0))
        return aba

    # ======================================================================
    # Cardápio (lado esquerdo da aba "Novo pedido")
    # ======================================================================
    def _atualizar_categorias(self) -> None:
        """Preenche o filtro com as categorias que têm produtos ativos."""
        com_produtos = {p.categoria_id for p in self._cardapio.produtos()}
        self._categorias = {c.nome: c.id for c in self._cardapio.categorias() if c.id in com_produtos}
        opcoes = [TODAS_CATEGORIAS] + list(self._categorias)
        self._filtro_categoria.configure(values=opcoes)
        if self._filtro_categoria.get() not in opcoes:
            self._filtro_categoria.set(TODAS_CATEGORIAS)

    def _agendar_busca(self, _evento=None) -> None:
        # "Debounce": cada tecla cancela a busca anterior e agenda uma nova
        # para daqui a 200 ms. A lista só é redesenhada quando a pessoa para de digitar.
        if self._id_busca:
            self.after_cancel(self._id_busca)
        self._id_busca = self.after(200, self._redesenhar_cardapio)

    def _produtos_filtrados(self) -> list[Produto]:
        categoria = self._categorias.get(self._filtro_categoria.get())   # None = todas
        busca = self._busca.get().strip()
        return self._cardapio.produtos(busca=busca, categoria_id=categoria)

    def _redesenhar_cardapio(self) -> None:
        """Recria a grade de produtos, agrupada por categoria (com um título
        para cada categoria). Cada produto é um botão: um clique adiciona
        1 unidade ao pedido."""
        self._id_busca = None
        for widget in self._grade_produtos.winfo_children():
            widget.destroy()
        self._botoes_produto.clear()

        produtos = self._produtos_filtrados()
        if not produtos:
            texto = ("Nenhum produto encontrado.\nConfira a busca ou o filtro de categoria."
                     if self._busca.get().strip() or self._categorias.get(self._filtro_categoria.get())
                     else "O cardápio está vazio.\nO administrador cadastra os produtos em "
                          "Área Administrativa › Cardápio.")
            ctk.CTkLabel(self._grade_produtos, text=f"{ICONES['cardapio']}\n\n{texto}",
                         font=FONTES["texto"], text_color=CORES["texto_apagado"], justify="center"
                         ).grid(row=0, column=0, columnspan=COLUNAS_CARDAPIO, pady=60)
            return

        linha, categoria_atual = 0, None
        posicao = 0
        for produto in produtos:
            # Os produtos já vêm ordenados por categoria: quando a categoria
            # muda, começa uma linha nova com o título da categoria.
            if produto.categoria != categoria_atual:
                categoria_atual = produto.categoria
                if posicao:
                    linha += 1
                ctk.CTkLabel(self._grade_produtos, text=categoria_atual.upper(), font=FONTES["pilula"],
                             text_color=CORES["texto_secundario"], anchor="w"
                             ).grid(row=linha, column=0, columnspan=COLUNAS_CARDAPIO, sticky="w",
                                    padx=8, pady=(10 if linha else 2, 2))
                linha += 1
                posicao = 0
            # O CTkButton não quebra linhas sozinho: textwrap.fill divide o
            # nome em linhas de até 22 caracteres, para o botão não alargar.
            botao = ctk.CTkButton(
                self._grade_produtos, text="", height=66, corner_radius=RAIO_BOTAO,
                font=FONTES["texto"], anchor="w",
                # Molhos GRATUITOS ganham fundo esverdeado, para se destacarem.
                fg_color=CORES["verde_suave"] if produto.gratuito else CORES["card"],
                hover_color=CORES["card_hover"], border_width=1, border_color=CORES["borda"],
                text_color=CORES["texto"],
                # `p=produto` "congela" o produto deste botão (sem isso, todos
                # os botões usariam o ÚLTIMO produto do laço).
                command=lambda p=produto: self._adicionar_produto(p))
            botao.grid(row=linha, column=posicao, sticky="ew", padx=4, pady=4)
            self._botoes_produto[produto.id] = (botao, produto)
            self._atualizar_botao_produto(produto.id)
            posicao += 1
            if posicao == COLUNAS_CARDAPIO:
                linha, posicao = linha + 1, 0

    def _atualizar_botao_produto(self, produto_id: int) -> None:
        """Texto e borda do botão de um produto: mostra quantas unidades já
        estão no pedido e acende a borda verde quando ele foi escolhido."""
        if produto_id not in self._botoes_produto:
            return
        botao, produto = self._botoes_produto[produto_id]
        qtd = self._carrinho.quantidade_de(produto_id)
        nome = textwrap.fill(produto.nome, width=22, max_lines=2, placeholder="…")
        # Os molhos clássicos aparecem identificados como GRATUITOS.
        preco = "GRATUITO" if produto.gratuito else formatar_reais(produto.preco_centavos)
        sufixo = f"   ·   {qtd} no pedido" if qtd else ""
        botao.configure(text=f"{nome}\n{preco}{sufixo}",
                        border_color=CORES["verde"] if qtd else CORES["borda"])
        # O CTkButton centraliza cada linha do texto, o que desalinha nome e
        # preço. Ele não oferece essa opção diretamente, então ajustamos o
        # rótulo interno (se existir nesta versão do CustomTkinter).
        rotulo = getattr(botao, "_text_label", None)
        if rotulo is not None:
            rotulo.configure(justify="left")

    def _adicionar_resultado_unico(self, _evento=None) -> str:
        """Enter na busca: adiciona o produto se a busca encontrou só um."""
        produtos = self._produtos_filtrados()
        if len(produtos) == 1:
            self._adicionar_produto(produtos[0])
            self._busca.delete(0, "end")
            self._redesenhar_cardapio()
        elif produtos:
            self._mensagem.mostrar(f"{len(produtos)} produtos encontrados: clique no desejado.", "info")
        return "break"

    def _cardapio_mudou(self) -> None:
        """Ouvinte do cardápio: o administrador alterou produtos ou preços.
        Redesenha o cardápio e atualiza o pedido em montagem."""
        self._atualizar_categorias()
        ativos = {p.id: p for p in self._cardapio.produtos()}
        retirados = self._carrinho.sincronizar_com_cardapio(ativos)
        self._redesenhar_cardapio()
        self._redesenhar_carrinho()
        if retirados:
            self._mensagem.mostrar("Retirado(s) do pedido por ter(em) sido desativado(s): "
                                   + ", ".join(retirados), "aviso")

    # ======================================================================
    # Pedido em montagem (lado direito da aba "Novo pedido")
    # ======================================================================
    def _adicionar_produto(self, produto: Produto) -> None:
        try:
            self._carrinho.adicionar(produto)
        except ErroNegocio as erro:
            self._mensagem.mostrar(str(erro), "aviso")
            return
        self._atualizar_botao_produto(produto.id)
        self._redesenhar_carrinho()

    def _alterar_quantidade(self, produto_id: int, variacao: int) -> None:
        """Botões − e +. Chegar a zero remove o item."""
        try:
            self._carrinho.alterar_quantidade(produto_id,
                                              self._carrinho.quantidade_de(produto_id) + variacao)
        except ErroNegocio as erro:
            self._mensagem.mostrar(str(erro), "aviso")
            return
        self._atualizar_botao_produto(produto_id)
        self._redesenhar_carrinho()

    def _remover_item(self, produto_id: int) -> None:
        self._carrinho.remover(produto_id)
        self._atualizar_botao_produto(produto_id)
        self._redesenhar_carrinho()

    def _limpar_pedido(self) -> None:
        ids = [item.produto_id for item in self._carrinho.itens]
        self._carrinho.limpar()
        for produto_id in ids:
            self._atualizar_botao_produto(produto_id)
        self._redesenhar_carrinho()

    def _redesenhar_carrinho(self) -> None:
        """Recria a lista de itens do pedido e atualiza os totais.
        (São poucos itens, então recriar tudo é simples e rápido.)"""
        for widget in self._lista_itens.winfo_children():
            widget.destroy()

        if self._carrinho.vazio:
            ctk.CTkLabel(self._lista_itens, text="Nenhum produto escolhido.\n\nClique nos produtos "
                                                  "do cardápio\npara adicioná-los ao pedido.",
                         font=FONTES["texto"], text_color=CORES["texto_apagado"], justify="center"
                         ).grid(row=0, column=0, pady=50)
        for linha, item in enumerate(self._carrinho.itens):
            self._criar_linha_item(linha, item)

        qtd = self._carrinho.quantidade_total
        self._qtd_itens.configure(text=f"{qtd} {'produto' if qtd == 1 else 'produtos'}")
        self._total.configure(text=formatar_reais(self._carrinho.total))
        # Sem produtos, não há o que confirmar (regra 1): o botão fica cinza.
        self._btn_confirmar.definir_ativo(not self._carrinho.vazio)
        self._btn_limpar.definir_ativo(not self._carrinho.vazio)

    def _criar_linha_item(self, linha: int, item) -> None:
        """Uma linha do pedido: nome e preço unitário, − quantidade +,
        subtotal e o botão ✕ para remover."""
        cartao = ctk.CTkFrame(self._lista_itens, fg_color=CORES["card"], corner_radius=RAIO_BOTAO)
        cartao.grid(row=linha, column=0, sticky="ew", padx=4, pady=3)
        cartao.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(cartao, text=item.nome, font=FONTES["texto"], text_color=CORES["texto"],
                     anchor="w", justify="left", wraplength=170
                     ).grid(row=0, column=0, sticky="w", padx=(12, 6), pady=(8, 0))
        # Item gratuito (preço 0): "Grátis" em verde, deixando claro que não é cobrado.
        gratis = item.preco_centavos == 0
        ctk.CTkLabel(cartao, text="Molho gratuito" if gratis else f"{formatar_reais(item.preco_centavos)} cada",
                     font=FONTES["pequeno"], anchor="w",
                     text_color=CORES["verde"] if gratis else CORES["texto_secundario"]
                     ).grid(row=1, column=0, sticky="w", padx=(12, 6), pady=(0, 8))

        estilo = dict(width=30, height=30, corner_radius=8, font=FONTES["botao"],
                      fg_color=CORES["campo"], hover_color=CORES["card_hover"],
                      text_color=CORES["texto"])
        ctk.CTkButton(cartao, text=ICONES["menos"], **estilo,
                      command=lambda: self._alterar_quantidade(item.produto_id, -1)
                      ).grid(row=0, column=1, rowspan=2)
        ctk.CTkLabel(cartao, text=str(item.quantidade), width=30, font=FONTES["botao"],
                     text_color=CORES["texto"]).grid(row=0, column=2, rowspan=2)
        ctk.CTkButton(cartao, text=ICONES["mais"], **estilo,
                      command=lambda: self._alterar_quantidade(item.produto_id, +1)
                      ).grid(row=0, column=3, rowspan=2)
        ctk.CTkLabel(cartao, text=formatar_preco(item.subtotal), width=86, font=FONTES["botao"],
                     text_color=CORES["verde"] if gratis else CORES["texto"], anchor="e").grid(row=0, column=4, rowspan=2, padx=(6, 4))
        ctk.CTkButton(cartao, text=ICONES["fechar"], width=30, height=30, corner_radius=8,
                      font=FONTES["texto"], fg_color="transparent", hover_color=CORES["perigo_suave"],
                      text_color=CORES["perigo"], command=lambda: self._remover_item(item.produto_id)
                      ).grid(row=0, column=5, rowspan=2, padx=(0, 8))

    def _confirmar_pedido(self, _evento=None):
        """Botão "Confirmar e receber".

        1) grava o pedido com os itens (status "aguardando pagamento") — o
           NÚMERO é gerado nesse momento, pelo banco;
        2) abre o diálogo de pagamento, que é obrigatório para seguir à cozinha.
        Se o cliente desistir de pagar agora, o pedido espera na coluna laranja."""
        try:
            pedido = self._gerenciador.criar_pedido(self._carrinho.para_pedido())
        except NumeracaoEsgotadaError as erro:
            DialogoAviso(self, "NUMERAÇÃO ESGOTADA", str(erro), icone="#").exibir()
            return "break"
        except ErroNegocio as erro:
            # Ex.: pedido sem produtos, produto desativado no meio da venda.
            self._mensagem.mostrar(str(erro), "erro")
            return "break"
        except Exception:
            # Qualquer erro inesperado é registrado no terminal com detalhes,
            # e o vendedor vê uma mensagem amigável em vez de um travamento.
            log.exception("Erro inesperado ao registrar pedido.")
            self._mensagem.mostrar("Erro inesperado ao registrar o pedido.", "erro")
            return "break"

        # O pedido foi gravado: o carrinho é liberado para o próximo cliente.
        self._limpar_pedido()
        self._mensagem.mostrar(f"Pedido {pedido.codigo} registrado.", "sucesso")
        self._abrir_pagamento(pedido)
        return "break"      # Impede que o Tkinter repasse o Enter a outros widgets

    # ======================================================================
    # Ações da aba "Pedidos em andamento"
    # ======================================================================
    def _abrir_pagamento(self, pedido: Pedido) -> None:
        """Abre o diálogo de pagamento e registra o resultado.
        O diálogo PAUSA o código aqui até o vendedor responder."""
        resposta = DialogoPagamento(self, pedido.codigo, pedido.valor_centavos, pedido.itens,
                                    valor_editavel=not pedido.itens).exibir()
        if resposta is None:
            self._mensagem.mostrar(
                f"Pedido {pedido.codigo} está AGUARDANDO PAGAMENTO (coluna laranja em "
                "\"Pedidos em andamento\").", "aviso")
            return
        modalidade, recebido, valor = resposta
        try:
            resultado = self._gerenciador.registrar_pagamento(pedido.id, modalidade, recebido, valor)
        except ErroNegocio as erro:
            self._mensagem.mostrar(f"Pedido {pedido.codigo} não foi pago: {erro}", "erro")
        except Exception:
            log.exception("Erro inesperado ao registrar pagamento.")
            self._mensagem.mostrar("Erro inesperado ao registrar o pagamento.", "erro")
        else:
            texto = (f"Pedido {resultado.numero} pago ({MODALIDADES[modalidade]}, "
                     f"{formatar_reais(resultado.valor)}) e enviado para preparação.")
            if resultado.troco:
                texto += f"  TROCO: {formatar_reais(resultado.troco)}"
            self._mensagem.mostrar(texto, "sucesso")

    def _receber_pagamento(self, codigo: Optional[str] = None,
                           coluna: Optional[ColunaPedidos] = None) -> None:
        """Botão "Receber pagamento" e duplo clique na coluna laranja."""
        coluna = coluna or self._col_aguardando
        codigo = codigo or coluna.selecionado
        pedido = self._gerenciador.buscar_ativo(codigo) if codigo else None
        if pedido is None:
            self._mensagem.mostrar("Selecione um pedido aguardando pagamento.", "info")
            return
        if pedido.pago:
            self._mensagem.mostrar(f"O pedido {codigo} já está pago.", "info")
            return
        self._abrir_pagamento(pedido)

    def _marcar_pronto(self, codigo: Optional[str] = None) -> None:
        """Botão "Marcar como pronto" e duplo clique em um pedido em preparação."""
        codigo = codigo or self._col_preparando.selecionado
        if not codigo:
            self._mensagem.mostrar("Selecione um pedido em preparação primeiro.", "info")
            return
        if self._executar(lambda: self._gerenciador.marcar_como_pronto(codigo)):
            self._mensagem.mostrar(f"Pedido {codigo} está pronto para retirada!", "sucesso")

    def _finalizar(self, codigo: Optional[str] = None) -> None:
        """Botão "Finalizar (entregue)": o pedido sai da tela e fica no histórico."""
        codigo = codigo or self._col_prontos.selecionado
        if not codigo:
            self._mensagem.mostrar("Selecione um pedido pronto para finalizar.", "info")
            return
        if self._executar(lambda: self._gerenciador.finalizar(codigo)):
            self._mensagem.mostrar(f"Pedido {codigo} finalizado (continua no histórico).", "info")

    def _cancelar(self, coluna: ColunaPedidos) -> None:
        """Botões "Cancelar": pedem confirmação (a ação não pode ser desfeita)."""
        codigo = coluna.selecionado
        pedido = self._gerenciador.buscar_ativo(codigo) if codigo else None
        if pedido is None:
            self._mensagem.mostrar("Selecione o pedido que deseja cancelar.", "info")
            return
        aviso = (f"\n\nEste pedido já foi pago ({formatar_reais(pedido.valor_centavos)}). "
                 "A venda será estornada e deixará de contar no caixa." if pedido.pago else "")
        confirmado = DialogoConfirmacao(
            self, "Cancelar pedido",
            f"Deseja cancelar o pedido {codigo}? Ele sairá da tela e ficará no histórico "
            f"como cancelado.{aviso}", texto_confirmar="Cancelar pedido", perigo=True).exibir()
        if confirmado and self._executar(lambda: self._gerenciador.cancelar(codigo)):
            self._mensagem.mostrar(f"Pedido {codigo} cancelado.", "aviso")

    def _executar(self, acao) -> bool:
        """Roda uma ação do gerenciador mostrando os erros na faixa de mensagem.
        Devolve True se deu certo."""
        try:
            acao()
        except ErroNegocio as erro:
            self._mensagem.mostrar(str(erro), "erro")
        except Exception:
            log.exception("Erro inesperado ao atualizar pedido.")
            self._mensagem.mostrar("Erro inesperado ao atualizar o pedido.", "erro")
        else:
            return True
        return False

    # ======================================================================
    # Atualização da tela
    # ======================================================================
    def atualizar(self) -> None:
        """Ouvinte do gerenciador: redesenha as colunas e o resumo."""
        g = self._gerenciador
        self._col_aguardando.sincronizar(g.aguardando)
        self._col_preparando.sincronizar(g.preparando)
        self._col_prontos.sincronizar(g.prontos)
        self._resumo.configure(text=f"{len(g.aguardando)} a pagar  ·  {len(g.preparando)} em preparação"
                                    f"  ·  {len(g.prontos)} prontos")
        self._atualizar_botoes()
        self._atualizar_numero()

    def _atualizar_numero(self) -> None:
        """Mostra o número que o próximo pedido vai receber e avisa quando a
        sequência estiver perto do fim (ou esgotada)."""
        numeracao = self._gerenciador.numeracao()
        proximo = self._gerenciador.previsao_proximo_numero()
        if proximo is None:
            self._numero.configure(text="----", text_color=CORES["perigo"])
            self._info_numero.configure(text="Numeração esgotada\n(fale com o administrador)",
                                        text_color=CORES["perigo"])
        elif numeracao.perto_do_fim:
            self._numero.configure(text=proximo, text_color=CORES["laranja"])
            self._info_numero.configure(text=f"Restam {numeracao.restantes}\nnúmeros na sequência",
                                        text_color=CORES["laranja"])
        else:
            self._numero.configure(text=proximo, text_color=CORES["azul"])
            ultimo = numeracao.ultimo_codigo
            self._info_numero.configure(text=f"Último: {ultimo}" if ultimo else "Primeiro pedido",
                                        text_color=CORES["texto_apagado"])

    def _atualizar_botoes(self, _codigo: Optional[str] = None) -> None:
        """Ativa cada botão só quando há um pedido selecionado na coluna dele.
        É chamada pelas colunas sempre que a seleção muda."""
        tem_aguardando = self._col_aguardando.selecionado is not None
        self._btn_receber.definir_ativo(tem_aguardando)
        self._btn_cancelar_aguardando.definir_ativo(tem_aguardando)

        tem_preparando = self._col_preparando.selecionado is not None
        self._btn_pronto.definir_ativo(tem_preparando)
        self._btn_cancelar_preparando.definir_ativo(tem_preparando)

        selecionado = self._col_prontos.selecionado
        pronto = self._gerenciador.buscar_ativo(selecionado) if selecionado else None
        self._btn_finalizar.definir_ativo(pronto is not None)
        # "Receber" na coluna verde: só pedidos antigos que ficaram sem pagamento.
        self._btn_receber_pronto.definir_ativo(pronto is not None and not pronto.pago)

    def _atualizar_status_caixa(self) -> None:
        """Mostra "Caixa aberto — fecha às 01:30" no cabeçalho enquanto houver
        caixa aberto. Com o caixa fechado a linha fica vazia: o sistema
        funciona normalmente e não há aviso de estabelecimento fechado.

        É o ouvinte do GerenciadorCaixa (abertura, fechamento manual ou
        automático) e também roda a cada 30 s, porque o HORÁRIO muda sozinho."""
        situacao = self._servicos.caixa.situacao()
        texto = f"{ICONES['ao_vivo']}  {situacao.motivo}" if situacao.pode_vender else ""
        self._status_caixa.configure(text=texto, text_color=CORES["verde"])

    def _tick_expediente(self) -> None:
        self._atualizar_status_caixa()
        self._id_expediente = self.after(INTERVALO_EXPEDIENTE_MS, self._tick_expediente)

    def _tick_tempos(self) -> None:
        for coluna in (self._col_aguardando, self._col_preparando, self._col_prontos):
            coluna.atualizar_tempos()
        self._id_tempos = self.after(INTERVALO_TEMPO_PEDIDOS_MS, self._tick_tempos)

    # ======================================================================
    # Controle da janela
    # ======================================================================
    def trazer_para_frente(self) -> None:
        """Mostra a janela (se minimizada), coloca-a na frente e foca o campo."""
        if not self.winfo_exists():
            return
        self.deiconify()
        self.lift()
        self.focus_force()
        self._busca.focus_set()

    def fechar(self) -> None:
        """Fecha só a janela de edição; o dashboard continua funcionando e
        pode reabri-la pelo botão "Pedidos"."""
        for agendamento in (self._id_tempos, self._id_busca, self._id_expediente):
            if agendamento:
                self.after_cancel(agendamento)
        self._id_tempos = self._id_busca = self._id_expediente = None
        # Importante: deixa de ouvir os gerenciadores. Sem isso, eles tentariam
        # atualizar uma janela que não existe mais.
        self._gerenciador.cancelar_inscricao(self.atualizar)
        self._servicos.caixa.cancelar_inscricao(self._atualizar_status_caixa)
        self._cardapio.cancelar_inscricao(self._cardapio_mudou)
        self.destroy()
