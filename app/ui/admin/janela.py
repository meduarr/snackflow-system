"""
janela.py — ÁREA ADMINISTRATIVA (exclusiva do proprietário, protegida por senha).

Administração e caixa:
    Tudo funciona a qualquer hora, com o caixa aberto ou fechado. Alterar o
    cardápio ou os preços nunca cria vendas (vendas antigas guardam o preço
    da época). Só as despesas/retiradas precisam de um caixa aberto, porque
    pertencem à gaveta daquele caixa.

Estrutura:

    ┌──────────────┬──────────────────────────────────────────────┐
    │ ✦ Admin      │                                              │
    │              │                                              │
    │ ⌂ Painel     │          página selecionada                  │
    │ ▦ Cardápio   │   (Painel / Cardápio / Histórico / Caixa /   │
    │ ☷ Histórico  │    Relatórios / Produtos vendidos)           │
    │ $ Caixa      │                                              │
    │ ◕ Relatórios │                                              │
    │ ▤ Produtos   │                                              │
    │              │                                              │
    │ ● Caixa ...  │                                              │
    │ ✕ Sair       │                                              │
    └──────────────┴──────────────────────────────────────────────┘

Como as páginas trocam?
    Todas as páginas ocupam a MESMA célula da grade. Mostrar uma página é
    chamar `.grid()` nela e `.grid_remove()` nas outras (grid_remove esconde
    sem destruir, guardando o que já foi digitado).

Como a janela fica atualizada em tempo real?
    Ela se inscreve nos gerenciadores de pedidos E de caixa. Quando algo muda
    (ex.: o funcionário cadastra um pedido no editor), a página visível é
    recarregada. As outras páginas são marcadas como "desatualizadas" e
    recarregam quando forem abertas — assim não gastamos tempo atualizando
    telas que ninguém está vendo.
"""

from __future__ import annotations

from typing import Optional

import customtkinter as ctk

from app.config import CORES, FONTES, ICONES, JANELA_ADMIN, NOME_SISTEMA, RAIO_BOTAO
from app.servicos import Servicos
from app.ui.admin.comum import PaginaAdmin
from app.ui.admin.pagina_caixa import PaginaCaixa
from app.ui.admin.pagina_cardapio import PaginaCardapio
from app.ui.admin.pagina_historico import PaginaHistorico
from app.ui.admin.pagina_painel import PaginaPainel
from app.ui.admin.pagina_produtos import PaginaProdutos
from app.ui.admin.pagina_relatorios import PaginaRelatorios
from app.ui.componentes import posicionar_janela
from app.utilidades import formatar_data_hora

# Itens do menu: (nome, ícone, classe da página). A ordem aqui é a do menu.
MENU = [
    ("Painel", ICONES["painel"], PaginaPainel),
    ("Cardápio", ICONES["cardapio"], PaginaCardapio),
    ("Histórico", ICONES["historico"], PaginaHistorico),
    ("Caixa", ICONES["caixa"], PaginaCaixa),
    ("Relatórios", ICONES["relatorios"], PaginaRelatorios),
    ("Produtos vendidos", ICONES["produtos"], PaginaProdutos),
]


class JanelaAdmin(ctk.CTkToplevel):
    def __init__(self, master, servicos: Servicos):
        super().__init__(master, fg_color=CORES["fundo"])
        self.servicos = servicos
        self._paginas: dict[str, PaginaAdmin] = {}     # Criadas só quando abertas
        self._botoes: dict[str, ctk.CTkButton] = {}
        self._atual: Optional[str] = None
        self._desatualizadas: set[str] = set()
        self._id_atualizacao: Optional[str] = None

        self.title(f"{NOME_SISTEMA} — Área Administrativa")
        posicionar_janela(self, JANELA_ADMIN["largura"], JANELA_ADMIN["altura"], posicao_x=0.5)
        self.minsize(JANELA_ADMIN["min_largura"], JANELA_ADMIN["min_altura"])

        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self._montar_menu()

        self._area = ctk.CTkFrame(self, fg_color="transparent")
        self._area.grid(row=0, column=1, sticky="nsew", padx=24, pady=20)
        self._area.grid_columnconfigure(0, weight=1)
        self._area.grid_rowconfigure(0, weight=1)

        # COMUNICAÇÃO: ouvir pedidos e caixa (as mudanças podem vir do editor).
        servicos.pedidos.inscrever(self._dados_mudaram)
        servicos.caixa.inscrever(self._dados_mudaram)
        self.protocol("WM_DELETE_WINDOW", self.fechar)

        self.mostrar("Painel")
        self._atualizar_status_caixa()
        self.after(250, self.trazer_para_frente)

    # ======================================================================
    # Menu lateral
    # ======================================================================
    def _montar_menu(self) -> None:
        menu = ctk.CTkFrame(self, width=220, fg_color=CORES["fundo_painel"], corner_radius=0)
        menu.grid(row=0, column=0, sticky="ns")
        menu.grid_propagate(False)            # Largura fixa
        menu.grid_columnconfigure(0, weight=1)
        menu.grid_rowconfigure(len(MENU) + 2, weight=1)   # Empurra o rodapé para baixo

        topo = ctk.CTkFrame(menu, fg_color="transparent")
        topo.grid(row=0, column=0, sticky="ew", padx=18, pady=(22, 26))
        ctk.CTkLabel(topo, text=ICONES["admin"], width=40, height=40, corner_radius=12,
                     fg_color=CORES["azul"], text_color=CORES["texto"], font=FONTES["icone"]
                     ).pack(side="left", padx=(0, 10))
        textos = ctk.CTkFrame(topo, fg_color="transparent")
        textos.pack(side="left")
        ctk.CTkLabel(textos, text="Área Administrativa", font=FONTES["botao"], text_color=CORES["texto"],
                     anchor="w").pack(anchor="w")
        ctk.CTkLabel(textos, text="Gestão interna da loja", font=FONTES["pequeno"],
                     text_color=CORES["texto_secundario"], anchor="w").pack(anchor="w")

        for linha, (nome, icone, _classe) in enumerate(MENU, start=1):
            # O `lambda n=nome:` "congela" o nome atual do laço. Sem o `n=nome`,
            # todos os botões usariam o ÚLTIMO nome do laço (armadilha clássica).
            botao = ctk.CTkButton(menu, text=f"  {icone}    {nome}", anchor="w", height=44,
                                  corner_radius=RAIO_BOTAO, font=FONTES["botao"],
                                  fg_color="transparent", hover_color=CORES["card_hover"],
                                  text_color=CORES["texto_secundario"],
                                  command=lambda n=nome: self.mostrar(n))
            botao.grid(row=linha, column=0, sticky="ew", padx=12, pady=3)
            self._botoes[nome] = botao

        self._status_caixa = ctk.CTkLabel(menu, text="", font=FONTES["pequeno"], justify="left",
                                          anchor="w", wraplength=180)
        self._status_caixa.grid(row=len(MENU) + 3, column=0, sticky="ew", padx=20, pady=(0, 10))
        ctk.CTkButton(menu, text=f"  {ICONES['fechar']}    Sair do painel", anchor="w", height=40,
                      corner_radius=RAIO_BOTAO, font=FONTES["texto"], fg_color="transparent",
                      hover_color=CORES["perigo_suave"], text_color=CORES["texto_secundario"],
                      command=self.fechar).grid(row=len(MENU) + 4, column=0, sticky="ew", padx=12, pady=(0, 18))

    # ======================================================================
    # Navegação
    # ======================================================================
    def mostrar(self, nome: str) -> None:
        """Exibe a página `nome`, criando-a na primeira vez."""
        if nome not in self._paginas:
            classe = next(c for n, _i, c in MENU if n == nome)
            self._paginas[nome] = classe(self._area, self.servicos)
        for outro, pagina in self._paginas.items():
            if outro != nome:
                pagina.grid_remove()
        self._paginas[nome].grid(row=0, column=0, sticky="nsew")

        # Destaque do item ativo no menu (fundo azul suave e texto azul).
        for outro, botao in self._botoes.items():
            ativo = outro == nome
            botao.configure(fg_color=CORES["azul_suave"] if ativo else "transparent",
                            text_color=CORES["azul"] if ativo else CORES["texto_secundario"])
        self._atual = nome
        self._desatualizadas.discard(nome)
        self._paginas[nome].atualizar()

    # ======================================================================
    # Atualização automática
    # ======================================================================
    def _dados_mudaram(self) -> None:
        """Chamado pelos gerenciadores. Várias mudanças seguidas (ex.: cancelar
        um pedido pago avisa pedidos E caixa) são agrupadas em UMA atualização,
        agendada para "assim que o programa estiver livre" (after_idle)."""
        self._desatualizadas.update(self._paginas)
        if self._id_atualizacao is None:
            self._id_atualizacao = self.after_idle(self._atualizar_pagina_atual)

    def _atualizar_pagina_atual(self) -> None:
        self._id_atualizacao = None
        if not self.winfo_exists():
            return
        self._atualizar_status_caixa()
        if self._atual in self._desatualizadas:
            self._desatualizadas.discard(self._atual)
            self._paginas[self._atual].atualizar()

    def _atualizar_status_caixa(self) -> None:
        resumo = self.servicos.caixa.resumo()
        if resumo is None:
            # Caixa fechado: nenhuma mensagem é exibida.
            self._status_caixa.configure(text="")
        else:
            self._status_caixa.configure(
                text=f"{ICONES['ao_vivo']}  Caixa aberto\n     desde {formatar_data_hora(resumo.aberto_em)}"
                     f"\n     fecha às {resumo.prazo:%H:%M}",
                text_color=CORES["verde"])

    # ======================================================================
    # Controle da janela
    # ======================================================================
    def trazer_para_frente(self) -> None:
        if self.winfo_exists():
            self.deiconify()
            self.lift()
            self.focus_force()

    def fechar(self) -> None:
        # Deixa de ouvir os gerenciadores antes de destruir a janela.
        for pagina in self._paginas.values():
            pagina.desligar()
        self.servicos.pedidos.cancelar_inscricao(self._dados_mudaram)
        self.servicos.caixa.cancelar_inscricao(self._dados_mudaram)
        if self._id_atualizacao:
            self.after_cancel(self._id_atualizacao)
        self.destroy()
