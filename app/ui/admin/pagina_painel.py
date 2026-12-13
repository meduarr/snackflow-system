"""
pagina_painel.py — 10.1 Painel Administrativo: indicadores da lanchonete.

Mostra, para o período escolhido (Hoje, Esta semana, Este mês...):

    Operação:   pedidos realizados · finalizados · em andamento · cancelados
    Financeiro: faturamento (só pedidos pagos) · itens vendidos · ticket médio · pendente

As definições exatas de cada número estão em relatorios.py.
"""

from __future__ import annotations

import customtkinter as ctk

from app.config import COR_GRAFICO_PEDIDOS, CORES, FONTES, ICONES
from app.ui.admin.comum import CardKPI, PaginaAdmin, SeletorPeriodo
from app.ui.graficos import GraficoBarras
from app.utilidades import Periodo, formatar_reais


def agrupamento_automatico(periodo: Periodo) -> str:
    """Escolhe dia/semana/mês conforme o tamanho do período, para o gráfico
    nunca ficar com barras demais (ex.: um ano inteiro dia a dia)."""
    if periodo.dias <= 45:
        return "dia"
    if periodo.dias <= 190:
        return "semana"
    return "mes"


class PaginaPainel(PaginaAdmin):
    def __init__(self, master, servicos):
        super().__init__(master, servicos)
        self.grid_rowconfigure(4, weight=1)    # O gráfico ocupa o espaço que sobrar

        filtros = self.montar_cabecalho("Painel Administrativo",
                                        "Visão geral da movimentação da lanchonete",
                                        ICONES["painel"])
        self._seletor = SeletorPeriodo(filtros, ao_mudar=lambda _p: self.atualizar(), inicial="Hoje")
        self._seletor.pack()

        # --- Cards de indicadores: 2 linhas × 4 colunas ----------------------
        grade = ctk.CTkFrame(self, fg_color="transparent")
        grade.grid(row=1, column=0, sticky="ew")
        for coluna in range(4):
            grade.grid_columnconfigure(coluna, weight=1, uniform="kpi")

        # (atributo, título, ícone, cor, cor suave, linha, coluna)
        definicoes = [
            ("total", "Pedidos realizados", ICONES["total"], CORES["texto"], CORES["borda"], 0, 0),
            ("finalizados", "Pedidos finalizados", ICONES["pronto"], CORES["verde"], CORES["verde_suave"], 0, 1),
            ("andamento", "Em andamento agora", ICONES["preparando"], CORES["azul"], CORES["azul_suave"], 0, 2),
            ("cancelados", "Pedidos cancelados", ICONES["cancelar"], CORES["perigo"], CORES["perigo_suave"], 0, 3),
            ("faturamento", "Faturamento (vendas pagas)", ICONES["relatorios"], CORES["verde"], CORES["verde_suave"], 1, 0),
            ("itens", "Itens vendidos", ICONES["produtos"], CORES["verde"], CORES["verde_suave"], 1, 1),
            ("ticket", "Ticket médio", ICONES["pagamento"], CORES["azul"], CORES["azul_suave"], 1, 2),
            ("pendente", "Pendente de pagamento", ICONES["aguardando"], CORES["laranja"], CORES["laranja_suave"], 1, 3),
        ]
        # Guardamos os cards em um dicionário para atualizá-los pelo nome.
        self._cards: dict[str, CardKPI] = {}
        for chave, titulo, icone, cor, suave, linha, coluna in definicoes:
            card = CardKPI(grade, titulo, icone, cor, suave)
            card.grid(row=linha, column=coluna, sticky="nsew", padx=6, pady=6)
            self._cards[chave] = card

        # Aviso exibido quando há pedidos sem valor (que não entram no faturamento).
        self._aviso = ctk.CTkLabel(self, text="", font=FONTES["pequeno"],
                                   text_color=CORES["texto_secundario"], anchor="w")
        self._aviso.grid(row=2, column=0, sticky="ew", padx=8, pady=(4, 8))

        self._grafico = GraficoBarras(
            self, "Pedidos realizados", "", COR_GRAFICO_PEDIDOS,
            formatar_valor=lambda v: f"{v} pedido{'s' if v != 1 else ''}",
            formatar_eixo=lambda v: f"{v:.0f}", altura=200, nome_valor="Pedidos")
        self._grafico.grid(row=4, column=0, sticky="nsew", padx=6, pady=(0, 4))

    def atualizar(self) -> None:
        periodo = self._seletor.periodo
        i = self.servicos.relatorios.indicadores(periodo)
        c = self._cards

        c["total"].definir(str(i.total_pedidos), f"Criados em {periodo.descricao()}")
        c["finalizados"].definir(str(i.finalizados), "Entregues ao cliente")
        c["andamento"].definir(str(i.aguardando_agora + i.em_preparacao + i.prontos_agora),
                               f"{i.aguardando_agora} a pagar · {i.em_preparacao} em preparo · "
                               f"{i.prontos_agora} pronto(s)")
        c["cancelados"].definir(str(i.cancelados), "Não contam como venda",
                                cor_valor=CORES["perigo"] if i.cancelados else None)
        c["faturamento"].definir(formatar_reais(i.faturamento),
                                 f"{i.quantidade_vendas} pedido(s) pago(s)")
        c["itens"].definir(str(i.itens_vendidos), "Produtos dos pedidos pagos")
        c["ticket"].definir(formatar_reais(i.ticket_medio, vazio="—"), "Faturamento ÷ pedidos pagos")
        c["pendente"].definir(formatar_reais(i.pendente), "Pedidos registrados ainda não pagos",
                              cor_valor=CORES["laranja"] if i.pendente else None)

        if i.pedidos_sem_valor:
            self._aviso.configure(
                text=f"{ICONES['info']}  {i.pedidos_sem_valor} pedido(s) antigo(s) do período não têm "
                     "valor informado e por isso não entram nos totais.")
        else:
            self._aviso.configure(text="")

        agrupamento = agrupamento_automatico(periodo)
        nomes = {"dia": "por dia", "semana": "por semana", "mes": "por mês"}
        self._grafico.definir(self.servicos.relatorios.serie_pedidos(periodo, agrupamento),
                              titulo=f"Pedidos realizados {nomes[agrupamento]}",
                              subtitulo=f"{periodo.descricao()} · pedidos cancelados não entram")
