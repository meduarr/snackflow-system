"""
tabela.py — Tabela escura reutilizável (Histórico, fechamentos, dados dos gráficos).

Por que usar ttk.Treeview em vez de cards?
    O histórico pode ter centenas ou milhares de linhas. Criar um card (vários
    widgets) por linha deixaria a tela lenta. O `ttk.Treeview` é um componente
    nativo do Tkinter feito para tabelas grandes: desenha milhares de linhas
    sem esforço. O CustomTkinter não tem tabela própria, então estilizamos o
    Treeview com as cores do sistema usando `ttk.Style`.

Como funciona o ttk.Style?
    Os widgets "ttk" não aceitam bg/fg diretamente; eles usam ESTILOS nomeados.
    Criamos o estilo "Escura.Treeview" (corpo) e "Escura.Treeview.Heading"
    (cabeçalho) e dizemos ao Treeview para usá-los.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk
from typing import Callable, Optional, Sequence

import customtkinter as ctk

from app.config import CORES, FONTE, RAIO_BORDA

# Cada coluna: (identificador, título, largura mínima, alinhamento "w"/"center"/"e")
Coluna = tuple[str, str, int, str]

_estilo_criado = False   # O estilo só precisa ser configurado uma vez por programa


def _configurar_estilo(widget: tk.Misc) -> int:
    """Configura o estilo escuro (uma vez) e devolve a altura de linha em pixels."""
    global _estilo_criado
    fonte_linha = (FONTE, 11)
    # A altura da linha é calculada a partir da fonte real, para não cortar
    # o texto em telas com zoom (125%, 150%...).
    altura = tkfont.Font(widget, font=fonte_linha).metrics("linespace") + 16
    if _estilo_criado:
        return altura

    estilo = ttk.Style(widget)
    # O tema "clam" é o único dos temas nativos que respeita todas as cores
    # personalizadas no Windows (o tema padrão "vista" ignora várias delas).
    estilo.theme_use("clam")
    estilo.configure("Escura.Treeview", background=CORES["card"], fieldbackground=CORES["card"],
                     foreground=CORES["texto"], rowheight=altura, borderwidth=0,
                     font=fonte_linha)
    estilo.configure("Escura.Treeview.Heading", background=CORES["fundo_painel"],
                     foreground=CORES["texto_secundario"], relief="flat", borderwidth=0,
                     font=(FONTE, 10, "bold"), padding=(10, 9))
    # `map` define cores por ESTADO: linha selecionada, cabeçalho com o mouse em cima...
    estilo.map("Escura.Treeview",
               background=[("selected", CORES["card_selecionado"])],
               foreground=[("selected", CORES["texto"])])
    estilo.map("Escura.Treeview.Heading", background=[("active", CORES["card_hover"])])
    # Remove a borda 3D padrão, deixando só a área das linhas.
    estilo.layout("Escura.Treeview", [("Escura.Treeview.treearea", {"sticky": "nswe"})])
    _estilo_criado = True
    return altura


class TabelaEscura(ctk.CTkFrame):
    """Treeview estilizado + barra de rolagem do CustomTkinter, dentro de um
    card arredondado."""

    def __init__(self, master, colunas: Sequence[Coluna], altura_linhas: int = 10,
                 ao_selecionar: Optional[Callable[[Optional[str]], None]] = None):
        super().__init__(master, fg_color=CORES["card"], corner_radius=RAIO_BORDA,
                         border_width=1, border_color=CORES["borda"])
        _configurar_estilo(self)
        self._ao_selecionar = ao_selecionar

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)

        ids = [c[0] for c in colunas]
        # show="headings" esconde a primeira coluna "árvore" (não usamos hierarquia).
        self.arvore = ttk.Treeview(self, columns=ids, show="headings", style="Escura.Treeview",
                                   height=altura_linhas, selectmode="browse")
        for ident, titulo, largura, alinhamento in colunas:
            self.arvore.heading(ident, text=titulo, anchor=alinhamento)
            self.arvore.column(ident, width=largura, minwidth=largura, anchor=alinhamento, stretch=True)
        self.arvore.grid(row=0, column=0, sticky="nsew", padx=(8, 0), pady=8)

        barra = ctk.CTkScrollbar(self, command=self.arvore.yview,
                                 button_color=CORES["borda"], button_hover_color=CORES["azul"])
        barra.grid(row=0, column=1, sticky="ns", padx=(2, 6), pady=8)
        self.arvore.configure(yscrollcommand=barra.set)

        # "Tags" permitem colorir linhas específicas (ex.: cancelados em vermelho).
        self.arvore.tag_configure("par", background="#1D2638")      # Linhas alternadas ("zebra")
        self.arvore.tag_configure("cancelado", foreground=CORES["perigo"])
        self.arvore.tag_configure("pronto", foreground=CORES["verde"])
        self.arvore.tag_configure("preparando", foreground="#7FB0FF")
        self.arvore.tag_configure("positivo", foreground=CORES["verde"])
        self.arvore.tag_configure("negativo", foreground=CORES["perigo"])
        self.arvore.tag_configure("sobra", foreground=CORES["aviso"])
        self.arvore.tag_configure("apagado", foreground=CORES["texto_secundario"])
        self.arvore.tag_configure("aguardando_pagamento", foreground=CORES["laranja"])
        # Linha-título de um grupo (ex.: a categoria no cardápio): fundo de
        # painel e texto em negrito, para separar visualmente os grupos.
        self.arvore.tag_configure("grupo", background=CORES["fundo_painel"], foreground=CORES["azul"],
                                  font=(FONTE, 10, "bold"))

        # <<TreeviewSelect>> é um "evento virtual" disparado quando a seleção muda.
        self.arvore.bind("<<TreeviewSelect>>", self._selecao_mudou)

    def definir_linhas(self, linhas: Sequence[tuple[str, Sequence[str], Sequence[str]]]) -> None:
        """Substitui o conteúdo. Cada linha: (id_da_linha, valores, tags).
        O id é usado para saber QUAL registro foi selecionado (ex.: id do pedido)."""
        selecionado = self.selecionado()
        self.arvore.delete(*self.arvore.get_children())
        for posicao, (iid, valores, tags) in enumerate(linhas):
            # Linhas-título não entram na "zebra" (a cor delas é a do grupo).
            todas_tags = tuple(tags) + (("par",) if posicao % 2 and "grupo" not in tags else ())
            self.arvore.insert("", "end", iid=iid, values=tuple(valores), tags=todas_tags)
        # Mantém a seleção se o registro continua na tabela após atualizar.
        if selecionado and self.arvore.exists(selecionado):
            self.arvore.selection_set(selecionado)
        elif selecionado and self._ao_selecionar:
            self._ao_selecionar(None)

    def selecionado(self) -> Optional[str]:
        selecao = self.arvore.selection()
        return selecao[0] if selecao else None

    def _selecao_mudou(self, _evento=None) -> None:
        if self._ao_selecionar:
            self._ao_selecionar(self.selecionado())
