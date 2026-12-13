"""
pagina_cardapio.py — 11.1 Cardápio / Produtos (cadastro e gerenciamento).

    ┌──────────────────────────────────────────────┬──────────────────────┐
    │ ⌕ Buscar...   [Categoria ▼]  [ ] desativados │  Editar produto      │
    ├──────────────────────────────────────────────┤  Nome  [...........] │
    │ HAMBÚRGUERES (6)                             │  Categoria [.....▼]  │
    │   X-Burger           R$ 22,90  Ativo    12   │  Preço [.....]       │
    │   X-Salada           R$ 24,90  Ativo     3   │  [Salvar] [Novo]     │
    │ BEBIDAS (4)                                  │  [Desativar][Excluir]│
    │   ...                                        │  Histórico de preços │
    └──────────────────────────────────────────────┴──────────────────────┘

A tabela mostra os produtos AGRUPADOS POR CATEGORIA (uma linha-título para
cada categoria). Clicar em um produto carrega os dados no formulário da
direita, onde ele pode ser editado, desativado/reativado ou excluído.

Todas as regras (nome obrigatório e sem repetição, preço maior que zero,
não excluir produto já vendido...) ficam em cardapio.py; esta tela só
coleta os dados e mostra as mensagens.
"""

from __future__ import annotations

import logging
from typing import Optional

import customtkinter as ctk

from app.cardapio import Produto
from app.config import CORES, FONTES, ICONES, RAIO_BORDA, RAIO_BOTAO
from app.erros import ErroNegocio
from app.ui.admin.comum import PaginaAdmin
from app.ui.componentes import BotaoModerno, CampoDinheiro, MensagemFeedback
from app.ui.dialogos import DialogoConfirmacao, criar_menu_opcoes
from app.ui.tabela import TabelaEscura
from app.utilidades import centavos_para_campo, formatar_reais

log = logging.getLogger(__name__)

TODAS = "Todas as categorias"
PREFIXO_GRUPO = "grupo-"      # id das linhas-título da tabela (não são produtos)


class PaginaCardapio(PaginaAdmin):
    def __init__(self, master, servicos):
        super().__init__(master, servicos)
        self.grid_rowconfigure(2, weight=1)
        self._cardapio = servicos.cardapio
        self._produtos: dict[str, Produto] = {}       # id (texto) → produto da tabela
        self._editando: Optional[Produto] = None      # None = cadastrando um produto novo
        self._id_busca: Optional[str] = None

        direita = self.montar_cabecalho("Cardápio", "Produtos vendidos pela lanchonete",
                                        ICONES["cardapio"])
        self._contagem = ctk.CTkLabel(direita, text="", font=FONTES["pequeno"],
                                      text_color=CORES["texto_secundario"])
        self._contagem.pack()

        self._montar_filtros()
        corpo = ctk.CTkFrame(self, fg_color="transparent")
        corpo.grid(row=2, column=0, sticky="nsew", pady=(10, 0))
        corpo.grid_columnconfigure(0, weight=1)
        corpo.grid_rowconfigure(0, weight=1)
        self._tabela = TabelaEscura(
            corpo, [("produto", "Produto", 200, "w"), ("categoria", "Categoria", 105, "w"),
                    ("preco", "Preço", 78, "e"), ("situacao", "Situação", 82, "center"),
                    ("vendidos", "Vendidos", 66, "e")],
            ao_selecionar=self._selecionar)
        self._tabela.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        self._montar_formulario(corpo)

        # Esta página também ouve o CARDÁPIO (as outras páginas do admin só
        # ouvem pedidos e caixa). A inscrição é cancelada em `desligar`.
        self._cardapio.inscrever(self.atualizar)

    # ======================================================================
    # Montagem
    # ======================================================================
    def _montar_filtros(self) -> None:
        card = ctk.CTkFrame(self, fg_color=CORES["card"], corner_radius=RAIO_BORDA,
                            border_width=1, border_color=CORES["borda"])
        card.grid(row=1, column=0, sticky="ew")
        ctk.CTkLabel(card, text=ICONES["buscar"], font=FONTES["icone"],
                     text_color=CORES["texto_secundario"]).pack(side="left", padx=(16, 6), pady=12)
        self._busca = ctk.CTkEntry(card, width=200, height=38, corner_radius=RAIO_BOTAO,
                                   placeholder_text="Pesquisar pelo nome", font=FONTES["texto"],
                                   fg_color=CORES["campo"], border_color=CORES["borda"], border_width=1,
                                   text_color=CORES["texto"], placeholder_text_color=CORES["texto_apagado"])
        self._busca.pack(side="left", pady=12)
        self._busca.bind("<KeyRelease>", self._agendar_busca)
        self._filtro = criar_menu_opcoes(card, [TODAS], comando=lambda _v: self.atualizar(),
                                         largura=180, inicial=TODAS)
        self._filtro.pack(side="left", padx=(12, 0))
        # CTkSwitch: um "interruptor" liga/desliga.
        self._ver_inativos = ctk.CTkSwitch(card, text="Mostrar desativados", font=FONTES["pequeno"],
                                           text_color=CORES["texto_secundario"],
                                           progress_color=CORES["azul"], command=self.atualizar)
        self._ver_inativos.pack(side="right", padx=16)

        # Nova categoria (as sugeridas já vêm cadastradas; aqui se criam outras).
        BotaoModerno(card, "Criar", ICONES["adicionar"], self._criar_categoria, variante="contorno",
                     height=38, width=84).pack(side="right")
        self._nova_categoria = ctk.CTkEntry(card, width=150, height=38, corner_radius=RAIO_BOTAO,
                                            font=FONTES["texto"], placeholder_text="Nova categoria",
                                            fg_color=CORES["campo"], border_color=CORES["borda"],
                                            border_width=1, text_color=CORES["texto"],
                                            placeholder_text_color=CORES["texto_apagado"])
        self._nova_categoria.pack(side="right", padx=(0, 6))
        self._nova_categoria.bind("<Return>", lambda _e: self._criar_categoria())

    def _montar_formulario(self, master) -> None:
        externo = ctk.CTkFrame(master, width=320, fg_color=CORES["card"], corner_radius=RAIO_BORDA,
                               border_width=1, border_color=CORES["borda"])
        externo.grid(row=0, column=1, sticky="ns")
        externo.grid_propagate(False)          # Mantém a largura fixa
        externo.grid_columnconfigure(0, weight=1)
        externo.grid_rowconfigure(0, weight=1)
        # O formulário rola: em telas baixas, o histórico de preços continua acessível.
        painel = ctk.CTkScrollableFrame(externo, fg_color="transparent",
                                        scrollbar_button_color=CORES["borda"])
        painel.grid(row=0, column=0, sticky="nsew", padx=2, pady=4)
        painel.grid_columnconfigure(0, weight=1)

        self._titulo_form = ctk.CTkLabel(painel, text="", font=FONTES["secao"],
                                         text_color=CORES["texto"], anchor="w")
        self._titulo_form.grid(row=0, column=0, sticky="ew", padx=18, pady=(16, 8))

        def rotulo(texto: str, linha: int) -> None:
            ctk.CTkLabel(painel, text=texto, font=FONTES["pequeno"], text_color=CORES["texto_secundario"],
                         anchor="w").grid(row=linha, column=0, sticky="w", padx=18, pady=(6, 2))

        rotulo("Nome do produto", 1)
        self._nome = ctk.CTkEntry(painel, height=40, corner_radius=RAIO_BOTAO, font=FONTES["texto"],
                                  placeholder_text="Ex.: X-Burger", fg_color=CORES["campo"],
                                  border_color=CORES["borda"], border_width=1, text_color=CORES["texto"],
                                  placeholder_text_color=CORES["texto_apagado"])
        self._nome.grid(row=2, column=0, sticky="ew", padx=18)
        self._nome.bind("<Return>", lambda _e: self._salvar())

        rotulo("Categoria", 3)
        self._categoria = criar_menu_opcoes(painel, [""], largura=260)
        self._categoria.grid(row=4, column=0, sticky="ew", padx=18)

        rotulo("Preço de venda (R$)", 5)
        self._preco = CampoDinheiro(painel, height=40)
        self._preco.grid(row=6, column=0, sticky="ew", padx=18)
        self._preco.bind("<Return>", lambda _e: self._salvar())

        self._mensagem = MensagemFeedback(painel)
        self._mensagem.configure(wraplength=250)
        self._mensagem.grid(row=7, column=0, sticky="ew", padx=12, pady=(10, 4))

        linha1 = ctk.CTkFrame(painel, fg_color="transparent")
        linha1.grid(row=8, column=0, sticky="ew", padx=18, pady=(2, 6))
        linha1.grid_columnconfigure(0, weight=1)
        BotaoModerno(linha1, "Salvar", ICONES["pronto"], self._salvar, cor=CORES["verde"],
                     cor_hover=CORES["verde_hover"]).grid(row=0, column=0, sticky="ew")
        BotaoModerno(linha1, "Novo", ICONES["adicionar"], self._novo, variante="contorno",
                     width=100).grid(row=0, column=1, padx=(8, 0))

        linha2 = ctk.CTkFrame(painel, fg_color="transparent")
        linha2.grid(row=9, column=0, sticky="ew", padx=18)
        linha2.grid_columnconfigure((0, 1), weight=1, uniform="b")
        self._btn_ativo = BotaoModerno(linha2, "Desativar", ICONES["cancelar"], self._alternar_ativo,
                                       cor=CORES["aviso"], variante="contorno")
        self._btn_ativo.grid(row=0, column=0, sticky="ew", padx=(0, 4))
        self._btn_excluir = BotaoModerno(linha2, "Excluir", ICONES["remover"], self._excluir,
                                         cor=CORES["perigo"], variante="contorno")
        self._btn_excluir.grid(row=0, column=1, sticky="ew", padx=(4, 0))

        # Informações do produto selecionado + histórico de preços.
        ctk.CTkFrame(painel, height=1, fg_color=CORES["borda"]).grid(row=10, column=0, sticky="ew",
                                                                     padx=18, pady=(14, 4))
        self._info = ctk.CTkLabel(painel, text="", font=FONTES["pequeno"], justify="left", anchor="nw",
                                  text_color=CORES["texto_secundario"], wraplength=260)
        self._info.grid(row=11, column=0, sticky="new", padx=18, pady=(6, 16))
        self._novo()

    # ======================================================================
    # Atualização
    # ======================================================================
    def _agendar_busca(self, _evento=None) -> None:
        # Pesquisa "ao digitar", com 250 ms de atraso (ver pagina_historico.py).
        if self._id_busca:
            self.after_cancel(self._id_busca)
        self._id_busca = self.after(250, self.atualizar)

    def atualizar(self) -> None:
        self._id_busca = None
        categorias = self._cardapio.categorias()
        self._ids_categoria = {c.nome: c.id for c in categorias}
        nomes = list(self._ids_categoria)
        # Atualiza as listas de categorias (podem ter surgido categorias novas).
        self._filtro.configure(values=[TODAS] + nomes)
        if self._filtro.get() not in nomes:
            self._filtro.set(TODAS)
        self._categoria.configure(values=nomes)
        if self._categoria.get() not in nomes and nomes:
            self._categoria.set(nomes[0])

        incluir_inativos = bool(self._ver_inativos.get())
        produtos = self._cardapio.produtos(busca=self._busca.get().strip(),
                                           categoria_id=self._ids_categoria.get(self._filtro.get()),
                                           incluir_inativos=incluir_inativos)
        vendidos = self._cardapio.quantidades_vendidas()
        self._produtos = {str(p.id): p for p in produtos}

        # Monta as linhas: um título por categoria, seguido dos seus produtos.
        linhas, grupo_atual = [], None
        for p in produtos:
            if p.categoria != grupo_atual:
                grupo_atual = p.categoria
                quantidade = sum(1 for x in produtos if x.categoria == grupo_atual)
                linhas.append((f"{PREFIXO_GRUPO}{p.categoria_id}",
                               (f"{grupo_atual.upper()}  ({quantidade})", "", "", "", ""), ("grupo",)))
            linhas.append((str(p.id), (
                f"   {p.nome}", p.categoria, "Gratuito" if p.gratuito else formatar_reais(p.preco_centavos),
                "Ativo" if p.ativo else "Desativado", str(vendidos.get(p.id, 0))),
                () if p.ativo else ("apagado",)))
        self._tabela.definir_linhas(linhas)

        total_ativos = len(self._cardapio.produtos())
        self._contagem.configure(text=f"{total_ativos} produto(s) ativo(s) em {len(categorias)} categorias")

        # Se o produto em edição mudou (ou foi excluído), recarrega o formulário.
        if self._editando is not None:
            atual = self._cardapio.produto(self._editando.id)
            if atual is None:
                self._novo()
            else:
                self._editando = atual
                self._mostrar_info(atual)

    def _selecionar(self, iid: Optional[str]) -> None:
        """Clique em uma linha da tabela: carrega o produto no formulário."""
        if not iid or iid.startswith(PREFIXO_GRUPO):
            return                       # Linha-título de categoria: nada a editar
        produto = self._produtos.get(iid)
        if produto is None:
            return
        self._editando = produto
        self._titulo_form.configure(text=f"{ICONES['editar']}  Editar produto")
        self._nome.delete(0, "end")
        self._nome.insert(0, produto.nome)
        self._categoria.set(produto.categoria)
        self._liberar_preco(True)
        self._preco.delete(0, "end")
        if produto.gratuito:
            # Molho GRATUITO: o preço é fixo (R$ 0,00). O campo fica travado, e
            # o gerenciador do cardápio recusaria qualquer outro valor.
            self._preco.insert(0, "0,00")
            self._liberar_preco(False)
        else:
            self._preco.insert(0, centavos_para_campo(produto.preco_centavos))
        self._mostrar_info(produto)

    def _liberar_preco(self, liberado: bool) -> None:
        """Ativa ou trava o campo de preço (travado para os molhos gratuitos)."""
        self._preco.configure(state="normal" if liberado else "disabled",
                              text_color=CORES["texto"] if liberado else CORES["verde"])

    def _mostrar_info(self, produto: Produto) -> None:
        self._btn_ativo.configure(text=f"{ICONES['cancelar']}   Desativar" if produto.ativo
                                  else f"{ICONES['pronto']}   Reativar")
        self._btn_ativo.definir_ativo(True)
        # Excluir só é possível para produtos que nunca apareceram em pedidos.
        vezes = self._cardapio.vezes_vendido(produto.id)
        self._btn_excluir.definir_ativo(vezes == 0 and not produto.gratuito)
        linhas = [f"Situação: {'ativo (aparece para venda)' if produto.ativo else 'desativado'}",
                  f"Aparece em {vezes} pedido(s)." + ("" if vezes == 0 else
                                                     " Por isso não pode ser excluído, só desativado.")]
        if produto.gratuito:
            linhas.append("\nMOLHO GRATUITO: o preço é fixo em R$ 0,00 e não pode ser alterado. "
                          "Ele entra no pedido sem aumentar o total. Não pode ser excluído, "
                          "apenas desativado (ex.: se acabar).")
        historico = self._cardapio.historico_precos(produto.id)
        if historico:
            linhas.append("\nHistórico de preços:")
            for h in historico[:6]:
                if h.preco_anterior is None:
                    linhas.append(f"{h.momento:%d/%m/%Y %H:%M}  ·  cadastrado a {formatar_reais(h.preco_novo)}")
                else:
                    linhas.append(f"{h.momento:%d/%m/%Y %H:%M}  ·  {formatar_reais(h.preco_anterior)} "
                                  f"{ICONES['mover']} {formatar_reais(h.preco_novo)}")
            linhas.append("As vendas já feitas mantêm o preço da época.")
        self._info.configure(text="\n".join(linhas))

    # ======================================================================
    # Ações
    # ======================================================================
    def _novo(self) -> None:
        """Limpa o formulário para cadastrar um produto novo."""
        self._editando = None
        self._titulo_form.configure(text=f"{ICONES['adicionar']}  Novo produto")
        self._nome.delete(0, "end")
        self._liberar_preco(True)
        self._preco.limpar()
        self._btn_ativo.configure(text=f"{ICONES['cancelar']}   Desativar")
        self._btn_ativo.definir_ativo(False)
        self._btn_excluir.definir_ativo(False)
        self._info.configure(text="Preencha nome, categoria e preço e clique em Salvar.\n"
                                  "Para editar, clique em um produto da lista.")
        if self._tabela.selecionado():
            self._tabela.arvore.selection_remove(self._tabela.selecionado())
        self._nome.focus_set()

    def _salvar(self) -> None:
        try:
            # Molho gratuito: o preço não é lido (fica R$ 0,00 sempre).
            gratuito = self._editando is not None and self._editando.gratuito
            preco = None if gratuito else self._preco.centavos()
            produto = self._cardapio.salvar_produto(
                self._nome.get(), self._ids_categoria.get(self._categoria.get()), preco,
                self._editando.id if self._editando else None)
        except (ValueError, ErroNegocio) as erro:
            # ValueError: preço digitado inválido; ErroNegocio: regra do cardápio.
            self._mensagem.mostrar(str(erro), "erro")
            return
        except Exception:
            log.exception("Erro inesperado ao salvar produto.")
            self._mensagem.mostrar("Erro inesperado ao salvar o produto.", "erro")
            return
        novo = self._editando is None
        self._mensagem.mostrar(f"\"{produto.nome}\" {'cadastrado' if novo else 'atualizado'}.", "sucesso")
        if novo:
            self._novo()          # Pronto para cadastrar o próximo
        # A tabela já se atualizou pelo aviso do cardápio (inscrição).

    def _alternar_ativo(self) -> None:
        if self._editando is None:
            return
        ativar = not self._editando.ativo
        try:
            self._cardapio.definir_ativo(self._editando.id, ativar)
        except ErroNegocio as erro:
            self._mensagem.mostrar(str(erro), "erro")
            return
        self._mensagem.mostrar(
            f"\"{self._editando.nome}\" {'reativado' if ativar else 'desativado (não aparece mais para venda)'}.",
            "sucesso" if ativar else "aviso")
        if not ativar and not self._ver_inativos.get():
            self._novo()          # Sumiu da lista: limpa o formulário

    def _excluir(self) -> None:
        if self._editando is None:
            return
        nome = self._editando.nome
        if not DialogoConfirmacao(self, "Excluir produto",
                                  f"Excluir \"{nome}\" do cardápio? Esta ação não pode ser desfeita.",
                                  texto_confirmar="Excluir", perigo=True).exibir():
            return
        try:
            self._cardapio.excluir_produto(self._editando.id)
        except ErroNegocio as erro:
            self._mensagem.mostrar(str(erro), "erro")
            return
        self._novo()
        self._mensagem.mostrar(f"\"{nome}\" excluído.", "sucesso")

    def _criar_categoria(self) -> None:
        try:
            categoria = self._cardapio.criar_categoria(self._nova_categoria.get())
        except ErroNegocio as erro:
            self._mensagem.mostrar(str(erro), "erro")
            return
        self._nova_categoria.delete(0, "end")
        self._categoria.set(categoria.nome)     # Já fica escolhida no formulário
        self._mensagem.mostrar(f"Categoria \"{categoria.nome}\" criada.", "sucesso")

    def desligar(self) -> None:
        """Chamado pela janela do admin ao fechar: para de ouvir o cardápio."""
        self._cardapio.cancelar_inscricao(self.atualizar)
        if self._id_busca:
            self.after_cancel(self._id_busca)
