"""
pagina_produtos.py — 11.8 Relatório de produtos vendidos.

Responde perguntas como "quantos hambúrgueres, refrigerantes e batatas foram
vendidos hoje / nesta semana / neste mês?" e "quais produtos saem mais?".

Filtros: período (Hoje, Esta semana, Este mês, 30 dias, Este ano ou
personalizado) e, no gráfico de evolução, o agrupamento (dia/semana/mês) e a
categoria.

Conteúdo (de cima para baixo):
    1. Cards: total de itens vendidos + hambúrgueres, refrigerantes e batatas.
    2. Produtos mais vendidos       ×  Produtos menos vendidos.
    3. Faturamento por produto      ×  Vendas por categoria.
    4. Gráfico: itens vendidos por dia/semana/mês (todas ou uma categoria).
    5. Tabela com TODOS os produtos (quantidade, faturamento e participação).

Só contam pedidos PAGOS (vendas não estornadas), pela data do pagamento.
"""

from __future__ import annotations

import customtkinter as ctk

from app.config import COR_GRAFICO_FATURAMENTO, COR_GRAFICO_PRODUTOS, CORES, FONTES, ICONES
from app.ui.admin.comum import CardKPI, PaginaAdmin, SeletorPeriodo
from app.ui.componentes import MensagemFeedback
from app.ui.dialogos import criar_menu_opcoes, criar_seletor
from app.ui.graficos import GraficoBarras, GraficoRanking, LinhaRanking
from app.ui.tabela import TabelaEscura
from app.utilidades import formatar_reais

TAMANHO_RANKING = 8      # Quantos produtos aparecem em cada ranking
# Categorias com card próprio no topo (os produtos-símbolo de uma lanchonete).
CATEGORIAS_DESTAQUE = [
    ("Hambúrgueres", "Hambúrgueres vendidos", ICONES["produtos"]),
    ("Refrigerantes", "Refrigerantes vendidos", ICONES["produtos"]),
    ("Batatas fritas", "Batatas fritas vendidas", ICONES["produtos"]),
]
AGRUPAMENTOS = {"Por dia": "dia", "Por semana": "semana", "Por mês": "mes"}
TODAS = "Todas as categorias"


def unidades(qtd: int) -> str:
    return f"{qtd} {'unidade' if qtd == 1 else 'unidades'}"


class PaginaProdutos(PaginaAdmin):
    def __init__(self, master, servicos):
        super().__init__(master, servicos)
        self.grid_rowconfigure(2, weight=1)

        filtros = self.montar_cabecalho("Produtos vendidos", "O que mais sai na lanchonete",
                                        ICONES["produtos"])
        self._seletor = SeletorPeriodo(filtros, ao_mudar=lambda _p: self.atualizar(),
                                       ao_erro=lambda m: self._mensagem.mostrar(m, "erro"),
                                       personalizado=True, inicial="Hoje")
        self._seletor.pack()
        self._mensagem = MensagemFeedback(self, recolher=True)
        self._mensagem.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        self._mensagem.ocultar()

        rolagem = ctk.CTkScrollableFrame(self, fg_color="transparent",
                                         scrollbar_button_color=CORES["borda"])
        rolagem.grid(row=2, column=0, sticky="nsew")
        rolagem.grid_columnconfigure((0, 1), weight=1, uniform="metade")

        # 1) Cards de quantidade.
        cards = ctk.CTkFrame(rolagem, fg_color="transparent")
        cards.grid(row=0, column=0, columnspan=2, sticky="ew")
        for coluna in range(4):
            cards.grid_columnconfigure(coluna, weight=1, uniform="kpi")
        self._kpi_total = CardKPI(cards, "Itens vendidos", ICONES["total"], COR_GRAFICO_PRODUTOS,
                                  CORES["card_selecionado"])
        self._kpi_total.grid(row=0, column=0, sticky="nsew", padx=5, pady=5)
        self._kpi_categorias: dict[str, CardKPI] = {}
        for coluna, (categoria, titulo, icone) in enumerate(CATEGORIAS_DESTAQUE, start=1):
            card = CardKPI(cards, titulo, icone, CORES["laranja"], CORES["laranja_suave"])
            card.grid(row=0, column=coluna, sticky="nsew", padx=5, pady=5)
            self._kpi_categorias[categoria] = card

        # 2 e 3) Rankings, dois por linha.
        self._mais = GraficoRanking(rolagem, "Produtos mais vendidos", "Por quantidade")
        self._menos = GraficoRanking(rolagem, "Produtos menos vendidos",
                                     "Produtos ativos com menor saída (inclui os que não venderam)",
                                     texto_vazio="Nenhum produto ativo no cardápio.")
        self._fat_produto = GraficoRanking(rolagem, "Faturamento por produto", "Maiores receitas")
        self._fat_categoria = GraficoRanking(rolagem, "Vendas por categoria",
                                             "Quantidade e faturamento de cada categoria",
                                             texto_vazio="Nenhuma categoria cadastrada.")
        self._mais.grid(row=1, column=0, sticky="nsew", padx=5, pady=(10, 5))
        self._menos.grid(row=1, column=1, sticky="nsew", padx=5, pady=(10, 5))
        self._fat_produto.grid(row=2, column=0, sticky="nsew", padx=5, pady=5)
        self._fat_categoria.grid(row=2, column=1, sticky="nsew", padx=5, pady=5)

        # 4) Evolução dos itens vendidos, com filtros próprios.
        barra = ctk.CTkFrame(rolagem, fg_color="transparent")
        barra.grid(row=3, column=0, columnspan=2, sticky="ew", padx=5, pady=(14, 4))
        ctk.CTkLabel(barra, text="Evolução das vendas de produtos", font=FONTES["secao"],
                     text_color=CORES["texto"]).pack(side="left")
        self._categoria = criar_menu_opcoes(barra, [TODAS], comando=lambda _v: self._atualizar_serie(),
                                            largura=190, inicial=TODAS)
        self._categoria.pack(side="right")
        self._agrupamento = criar_seletor(barra, list(AGRUPAMENTOS), comando=lambda _v: self._atualizar_serie(),
                                          inicial="Por dia")
        self._agrupamento.pack(side="right", padx=(0, 10))
        self._grafico = GraficoBarras(
            rolagem, "Itens vendidos", "", COR_GRAFICO_PRODUTOS,
            formatar_valor=unidades, formatar_eixo=lambda v: f"{v:.0f}", altura=220,
            nome_valor="Itens vendidos")
        self._grafico.grid(row=4, column=0, columnspan=2, sticky="ew", padx=5, pady=5)

        # 5) Tabela completa.
        ctk.CTkLabel(rolagem, text="Todos os produtos", font=FONTES["secao"], text_color=CORES["texto"],
                     anchor="w").grid(row=5, column=0, columnspan=2, sticky="w", padx=5, pady=(14, 4))
        self._tabela = TabelaEscura(rolagem, [
            ("produto", "Produto", 240, "w"), ("categoria", "Categoria", 130, "w"),
            ("qtd", "Quantidade", 90, "e"), ("faturamento", "Faturamento", 110, "e"),
            ("participacao", "% do faturamento", 120, "e")], altura_linhas=12)
        self._tabela.grid(row=6, column=0, columnspan=2, sticky="ew", padx=5, pady=(0, 12))

    # ======================================================================
    def atualizar(self) -> None:
        periodo = self._seletor.periodo
        rel = self.servicos.relatorios
        produtos = rel.produtos_vendidos(periodo)          # Do mais ao menos vendido
        categorias = rel.categorias_vendidas(periodo)
        descricao = periodo.descricao()

        # 1) Cards.
        total_itens = sum(p.quantidade for p in produtos)
        self._kpi_total.definir(str(total_itens), f"Em {descricao}")
        por_categoria = {c.categoria: c for c in categorias}
        for nome, card in self._kpi_categorias.items():
            c = por_categoria.get(nome)
            if c is None:
                card.definir("—", "Categoria não cadastrada")
            else:
                card.definir(str(c.quantidade), f"Faturamento: {formatar_reais(c.total)}")

        # 2) Mais e menos vendidos.
        vendidos = [p for p in produtos if p.quantidade > 0]
        self._mais.definir([LinhaRanking(p.nome, p.quantidade,
                                         f"{unidades(p.quantidade)} · {formatar_reais(p.faturamento)}",
                                         COR_GRAFICO_PRODUTOS) for p in vendidos[:TAMANHO_RANKING]],
                           subtitulo=f"Por quantidade · {descricao}")
        ativos = sorted((p for p in produtos if p.ativo), key=lambda p: (p.quantidade, p.faturamento))
        self._menos.definir([LinhaRanking(p.nome, p.quantidade, unidades(p.quantidade), CORES["aviso"])
                             for p in ativos[:TAMANHO_RANKING]])

        # 3) Faturamento por produto e por categoria.
        por_receita = sorted(vendidos, key=lambda p: p.faturamento, reverse=True)
        self._fat_produto.definir([LinhaRanking(p.nome, p.faturamento, formatar_reais(p.faturamento),
                                                COR_GRAFICO_FATURAMENTO)
                                   for p in por_receita[:TAMANHO_RANKING]],
                                  subtitulo=f"Maiores receitas · {descricao}")
        self._fat_categoria.definir([LinhaRanking(c.categoria, c.total,
                                                  f"{c.quantidade} un. · {formatar_reais(c.total)}",
                                                  COR_GRAFICO_FATURAMENTO) for c in categorias])

        # 4) Opções de categoria do gráfico (as categorias podem ter mudado).
        self._ids_categoria = {c.nome: c.id for c in self.servicos.cardapio.categorias()}
        self._categoria.configure(values=[TODAS] + list(self._ids_categoria))
        if self._categoria.get() not in self._ids_categoria:
            self._categoria.set(TODAS)
        self._atualizar_serie()

        # 5) Tabela.
        faturamento_total = sum(p.faturamento for p in produtos)
        self._tabela.definir_linhas([
            (str(p.produto_id), (p.nome + ("" if p.ativo else "  (desativado)"), p.categoria,
                                 str(p.quantidade), formatar_reais(p.faturamento),
                                 f"{p.faturamento / faturamento_total:.1%}".replace(".", ",")
                                 if faturamento_total else "—"),
             () if p.quantidade else ("apagado",))
            for p in produtos])

    def _atualizar_serie(self) -> None:
        periodo = self._seletor.periodo
        agrupamento = AGRUPAMENTOS[self._agrupamento.get()]
        categoria = self._categoria.get()
        pontos = self.servicos.relatorios.serie_itens(periodo, agrupamento,
                                                      self._ids_categoria.get(categoria))
        nome = "Itens vendidos" if categoria == TODAS else f"Itens vendidos — {categoria}"
        self._grafico.definir(pontos, titulo=f"{nome} ({self._agrupamento.get().lower()})",
                              subtitulo=f"{periodo.descricao()} · só pedidos pagos")
