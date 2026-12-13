"""
pagina_relatorios.py — 10.4 Relatórios e gráficos.

Filtros (no topo, em uma única linha):
    • Período: Hoje, Esta semana, Este mês, 30 dias, Este ano ou Personalizado.
    • Agrupamento: por dia, por semana ou por mês.

Conteúdo:
    1. Comparativo entre períodos: o período escolhido × o período anterior de
       mesmo tamanho (ex.: estes 7 dias × os 7 dias antes deles).
    2. Gráfico de vendas — quantidade de pedidos PAGOS (dia/semana/mês).
    3. Gráfico de faturamento (dia/semana/mês).
    4. Formas de pagamento mais utilizadas (dinheiro, PIX, débito, crédito).

Os relatórios de PRODUTOS (mais vendidos, por categoria...) ficam na página
"Produtos vendidos" (pagina_produtos.py).

Cada gráfico tem só UMA série, nomeada no título — por isso não há legenda.
"""

from __future__ import annotations

import customtkinter as ctk

from app.config import (COR_GRAFICO_FATURAMENTO, COR_GRAFICO_PEDIDOS, CORES, CORES_PAGAMENTO,
                        FONTES, ICONES, RAIO_BORDA)
from app.pedidos import MODALIDADES
from app.relatorios import ItemComparativo
from app.ui.admin.comum import PaginaAdmin, SeletorPeriodo
from app.ui.componentes import MensagemFeedback
from app.ui.dialogos import criar_seletor
from app.ui.graficos import GraficoBarras, GraficoFormasPagamento
from app.utilidades import formatar_reais

# Opção exibida → valor usado no serviço de relatórios.
AGRUPAMENTOS = {"Por dia": "dia", "Por semana": "semana", "Por mês": "mes"}
NOMES_AGRUPAMENTO = {"dia": "diário", "semana": "semanal", "mes": "mensal"}


def eixo_reais(centavos: float) -> str:
    """Rótulo curto do eixo de dinheiro: 150000 centavos → "R$ 1,5 mil"."""
    reais = centavos / 100
    if reais >= 1000:
        return f"R$ {reais / 1000:.1f} mil".replace(".", ",")
    return f"R$ {reais:.0f}"


class CardComparativo(ctk.CTkFrame):
    """Um indicador do comparativo: valor atual, anterior e a variação (▲/▼)."""

    def __init__(self, master, item: ItemComparativo):
        super().__init__(master, fg_color=CORES["card"], corner_radius=RAIO_BORDA,
                         border_width=1, border_color=CORES["borda"])
        formatar = formatar_reais if item.em_reais else (lambda v: "—" if v is None else str(v))
        ctk.CTkLabel(self, text=item.nome, font=FONTES["indicador_rotulo"],
                     text_color=CORES["texto_secundario"], anchor="w").pack(fill="x", padx=16, pady=(12, 0))
        ctk.CTkLabel(self, text=formatar(item.atual), font=(FONTES["titulo"][0], 20, "bold"),
                     text_color=CORES["texto"], anchor="w").pack(fill="x", padx=16)

        # Variação: verde quando melhorou, vermelho quando piorou. "Melhorar"
        # depende do indicador: mais faturamento é bom; mais cancelamentos não.
        variacao = item.variacao
        if variacao is None:
            texto, cor = "sem comparação", CORES["texto_apagado"]
        else:
            seta = ICONES["subiu"] if variacao > 0 else ICONES["desceu"] if variacao < 0 else "="
            melhorou = (variacao > 0) == item.maior_e_melhor
            cor = CORES["texto_secundario"] if variacao == 0 else (CORES["verde"] if melhorou else CORES["perigo"])
            # Variações pequenas ganham uma casa decimal (ex.: 0,4% em vez de 0%).
            formato = ".1%" if abs(variacao) < 0.1 else ".0%"
            texto = f"{seta} {abs(variacao):{formato}}".replace(".", ",")
        ctk.CTkLabel(self, text=texto, font=FONTES["botao"], text_color=cor, anchor="w"
                     ).pack(fill="x", padx=16)
        # A seta e a cor nunca aparecem sozinhas: o texto do valor anterior
        # explica a comparação (a informação não depende só da cor).
        ctk.CTkLabel(self, text=f"anterior: {formatar(item.anterior)}", font=FONTES["pequeno"],
                     text_color=CORES["texto_apagado"], anchor="w").pack(fill="x", padx=16, pady=(0, 12))


class PaginaRelatorios(PaginaAdmin):
    def __init__(self, master, servicos):
        super().__init__(master, servicos)
        self.grid_rowconfigure(2, weight=1)

        filtros = self.montar_cabecalho("Relatórios", "Vendas, faturamento e pagamentos",
                                        ICONES["relatorios"])
        # Filtros em UMA linha, acima de todos os gráficos.
        self._agrupamento = criar_seletor(filtros, list(AGRUPAMENTOS), comando=lambda _v: self.atualizar(),
                                          inicial="Por dia")
        self._agrupamento.grid(row=0, column=0, sticky="ne", padx=(0, 10))
        self._seletor = SeletorPeriodo(filtros, ao_mudar=lambda _p: self.atualizar(),
                                       ao_erro=lambda m: self._mensagem.mostrar(m, "erro"),
                                       personalizado=True, inicial="30 dias")
        self._seletor.grid(row=0, column=1, sticky="ne")

        self._mensagem = MensagemFeedback(self, recolher=True)
        self._mensagem.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        self._mensagem.ocultar()   # Começa recolhida (sem espaço vazio)

        # Conteúdo rolável: os gráficos juntos passam da altura da janela.
        rolagem = ctk.CTkScrollableFrame(self, fg_color="transparent",
                                         scrollbar_button_color=CORES["borda"])
        rolagem.grid(row=2, column=0, sticky="nsew")
        rolagem.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(rolagem, text="Comparativo entre períodos", font=FONTES["secao"],
                     text_color=CORES["texto"], anchor="w").grid(row=0, column=0, sticky="w", padx=6)
        self._legenda_comparativo = ctk.CTkLabel(rolagem, text="", font=FONTES["pequeno"],
                                                 text_color=CORES["texto_secundario"], anchor="w")
        self._legenda_comparativo.grid(row=1, column=0, sticky="w", padx=6, pady=(0, 6))
        self._area_comparativo = ctk.CTkFrame(rolagem, fg_color="transparent")
        self._area_comparativo.grid(row=2, column=0, sticky="ew")
        for c in range(5):
            self._area_comparativo.grid_columnconfigure(c, weight=1, uniform="cmp")

        self._graf_pedidos = GraficoBarras(
            rolagem, "Vendas", "", COR_GRAFICO_PEDIDOS,
            formatar_valor=lambda v: f"{v} venda{'s' if v != 1 else ''}",
            formatar_eixo=lambda v: f"{v:.0f}", nome_valor="Vendas")
        self._graf_pedidos.grid(row=3, column=0, sticky="ew", padx=6, pady=(16, 6))

        self._graf_faturamento = GraficoBarras(
            rolagem, "Faturamento", "", COR_GRAFICO_FATURAMENTO,
            formatar_valor=formatar_reais, formatar_eixo=eixo_reais,
            nome_valor="Faturamento", passo_minimo=100)
        self._graf_faturamento.grid(row=4, column=0, sticky="ew", padx=6, pady=6)

        # 4 formas + "cartão sem detalhe" (vendas antigas), que só aparece se existir.
        nomes = {**MODALIDADES, "cartao": "Cartão (antigo)"}
        self._graf_formas = GraficoFormasPagamento(rolagem, nomes, CORES_PAGAMENTO, opcionais=["cartao"])
        self._graf_formas.grid(row=5, column=0, sticky="ew", padx=6, pady=(6, 12))

    def atualizar(self) -> None:
        periodo = self._seletor.periodo
        agrupamento = AGRUPAMENTOS[self._agrupamento.get()]
        rel = self.servicos.relatorios

        # 1) Comparativo: recria os cards (são só 5).
        for widget in self._area_comparativo.winfo_children():
            widget.destroy()
        for coluna, item in enumerate(rel.comparativo(periodo)):
            CardComparativo(self._area_comparativo, item).grid(row=0, column=coluna, sticky="nsew", padx=5)
        self._legenda_comparativo.configure(
            text=f"{periodo.descricao()}  ×  {periodo.anterior().descricao()} (período anterior)")

        # 2 e 3) Gráficos de barras.
        nome = NOMES_AGRUPAMENTO[agrupamento]
        self._graf_pedidos.definir(
            rel.serie_vendas(periodo, agrupamento), titulo=f"Vendas ({nome})",
            subtitulo=f"{periodo.descricao()} · pedidos pagos (cancelados e não pagos não entram)")
        self._graf_faturamento.definir(
            rel.serie_faturamento(periodo, agrupamento), titulo=f"Faturamento ({nome})",
            subtitulo=f"{periodo.descricao()} · soma das vendas pagas, pela data do pagamento")

        # 4) Formas de pagamento.
        self._graf_formas.definir(
            rel.formas_pagamento(periodo), formatar_reais,
            {"cartao": "Vendas de antes da separação entre débito e crédito"})
