"""
componentes.py — Peças visuais reutilizáveis das duas janelas.

Na versão original, cada janela tinha a própria função `criar_coluna` /
`criar_lista`, com código quase igual. Aqui cada peça vira uma CLASSE que
pode ser usada em qualquer janela, configurada por parâmetros:

    BotaoModerno      → botão com ícone, cor, hover e estado desativado
    CardIndicador     → card de número do topo do dashboard (Total, Prontos...)
    CardPedido        → card de um pedido, com os produtos comprados
    ColunaPedidos     → área com título, contador e grade rolável de cards
    CampoDinheiro     → campo que só aceita valores em reais (ex.: 45,90)
    MensagemFeedback  → aviso colorido que aparece e some sozinho

Sobre o CustomTkinter (ctk):
    É uma biblioteca construída SOBRE o Tkinter. Os widgets dela (CTkFrame,
    CTkLabel, CTkButton...) funcionam como os do Tkinter, mas já desenham
    cantos arredondados, efeitos de hover e respeitam o modo escuro.
    Quando dizemos que um componente "herda" de `ctk.CTkFrame`, significa que
    ele É um frame (pode ser posicionado com .grid/.pack) com comportamentos
    extras que nós adicionamos.
"""

from __future__ import annotations

import tkinter as tk
from typing import Callable, Optional

import customtkinter as ctk

from app.config import (CORES, DURACAO_DESTAQUE_MS, DURACAO_MENSAGEM_MS, ESPACO_PEQUENO,
                        FONTES, ICONES, LARGURA_MIN_CARD, RAIO_BORDA, RAIO_BOTAO)
from app.pedidos import (STATUS_AGUARDANDO, STATUS_PRONTO, Pedido, descrever_forma,
                         resumir_itens)
from app.utilidades import PADRAO_DINHEIRO, converter_para_centavos, formatar_reais, tempo_decorrido


# ============================================================================
# Funções auxiliares para eventos de mouse
# ============================================================================
# Um card é formado por vários widgets empilhados (frame, textos, faixa
# colorida...). Se ligássemos o clique só no frame, clicar EM CIMA do texto
# não funcionaria. Por isso ligamos o evento em todos os "descendentes".

def vincular_em_todos(widget: tk.Misc, sequencia: str, funcao: Callable) -> None:
    """Liga um evento (ex.: "<Button-1>" = clique esquerdo) ao widget e a
    todos os widgets que estão dentro dele, de forma recursiva."""
    # Usamos `tk.Misc.bind` / `tk.Misc.winfo_children` (do Tkinter puro) porque
    # o CustomTkinter "esconde" seus widgets internos (como o canvas que desenha
    # os cantos arredondados) — e é justamente sobre eles que o mouse passa.
    # add="+" ACRESCENTA nossa função sem apagar as que o CTk já usa.
    tk.Misc.bind(widget, sequencia, funcao, add="+")
    for filho in tk.Misc.winfo_children(widget):
        vincular_em_todos(filho, sequencia, funcao)


def ponteiro_esta_dentro(widget: tk.Misc) -> bool:
    """Diz se o cursor do mouse está sobre o widget (ou sobre algo dentro dele)."""
    try:
        x, y = widget.winfo_pointerxy()           # Posição do mouse na tela
        alvo = widget.winfo_containing(x, y)      # Widget que está nessa posição
    except (tk.TclError, KeyError):
        return False
    if alvo is None:
        return False
    # Todo widget Tkinter tem um "caminho" como ".!ctkframe.!ctklabel".
    # Se o caminho do alvo começa com o caminho do card, o alvo está DENTRO dele.
    caminho, base = str(alvo), str(widget)
    return caminho == base or caminho.startswith(base + ".")


def posicionar_janela(janela, largura: int, altura: int, posicao_x: float = 0.5) -> None:
    """Define o tamanho da janela e a posiciona na tela, sem ultrapassar a tela.

    `posicao_x` vai de 0.0 (encostada à esquerda) a 1.0 (encostada à direita);
    0.5 centraliza. Assim as duas janelas abrem lado a lado, sem se cobrir.

    Detalhe do Windows: com zoom de tela (125%, 150%...), o CustomTkinter
    multiplica a largura/altura pela escala, mas NÃO a posição x/y. Por isso
    fazemos as contas de posição em pixels reais da tela.
    """
    escala = ctk.ScalingTracker.get_window_scaling(janela)
    tela_l, tela_a = janela.winfo_screenwidth(), janela.winfo_screenheight()

    # Limita o tamanho ao que cabe na tela (descontando a barra de tarefas).
    largura = int(min(largura, (tela_l - 40) / escala))
    altura = int(min(altura, (tela_a - 90) / escala))

    x = int((tela_l - largura * escala) * posicao_x)
    y = int(max(0, (tela_a - altura * escala) / 2 - 30))
    janela.geometry(f"{largura}x{altura}+{x}+{y}")


# ============================================================================
# Botão moderno
# ============================================================================
class BotaoModerno(ctk.CTkButton):
    """Botão com ícone + texto, cantos arredondados e cor de hover.

    variante="solido"   → fundo colorido (ações principais)
    variante="contorno" → fundo transparente com borda (ações secundárias)
    """

    def __init__(self, master, texto: str, icone: str, comando: Callable,
                 cor: str = CORES["azul"], cor_hover: str = CORES["azul_hover"],
                 variante: str = "solido", **kwargs):
        self._variante = variante
        self._cor = cor

        if variante == "contorno":
            cores = dict(fg_color="transparent", hover_color=CORES["card_hover"],
                         border_width=1, border_color=CORES["borda"], text_color=cor)
        else:
            cores = dict(fg_color=cor, hover_color=cor_hover, text_color=CORES["texto"])

        super().__init__(
            master,
            text=f"{icone}   {texto}",        # O ícone é só um caractere antes do texto
            command=comando,                  # Função chamada no clique
            font=FONTES["botao"],
            corner_radius=RAIO_BOTAO,
            height=kwargs.pop("height", 44),
            text_color_disabled=CORES["texto_desativado"],
            **cores,
            **kwargs,
        )

    def definir_ativo(self, ativo: bool) -> None:
        """Ativa/desativa o botão. Desativado, ele fica cinza e ignora cliques —
        isso mostra ao funcionário que falta algo (ex.: selecionar um pedido)."""
        if self._variante == "contorno":
            self.configure(state="normal" if ativo else "disabled")
        else:
            self.configure(state="normal" if ativo else "disabled",
                           fg_color=self._cor if ativo else CORES["desativado"])


# ============================================================================
# Card de indicador (números do topo do dashboard)
# ============================================================================
class CardIndicador(ctk.CTkFrame):
    """Mostra um número grande (ex.: 12 pedidos), um ícone e uma barra de
    proporção em relação ao total."""

    def __init__(self, master, titulo: str, icone: str, cor: str, cor_suave: str):
        super().__init__(master, fg_color=CORES["card"], corner_radius=RAIO_BORDA,
                         border_width=1, border_color=CORES["borda"])
        self._cor = cor

        # Coluna 1 (textos) estica; coluna 0 (ícone) e 2 (percentual) não.
        self.grid_columnconfigure(1, weight=1)

        # "Bolha" do ícone: um label com fundo colorido suave e cantos redondos.
        ctk.CTkLabel(self, text=icone, width=54, height=54, corner_radius=14,
                     fg_color=cor_suave, text_color=cor, font=FONTES["icone_grande"]
                     ).grid(row=0, column=0, rowspan=2, padx=(18, 14), pady=(18, 6))

        ctk.CTkLabel(self, text=titulo, font=FONTES["indicador_rotulo"],
                     text_color=CORES["texto_secundario"], anchor="w"
                     ).grid(row=0, column=1, columnspan=2, sticky="sw", pady=(16, 0))

        self._valor = ctk.CTkLabel(self, text="0", font=FONTES["indicador_valor"],
                                   text_color=CORES["texto"], anchor="w")
        self._valor.grid(row=1, column=1, sticky="nw")

        self._percentual = ctk.CTkLabel(self, text="", font=FONTES["pequeno"],
                                        text_color=CORES["texto_secundario"])
        self._percentual.grid(row=1, column=2, sticky="e", padx=(0, 18))

        # Barra de progresso usada como "medidor": mostra a fatia que este
        # indicador representa do total de pedidos.
        self._barra = ctk.CTkProgressBar(self, height=6, corner_radius=3,
                                         progress_color=cor, fg_color=CORES["borda"])
        self._barra.grid(row=2, column=0, columnspan=3, sticky="ew", padx=18, pady=(4, 18))
        self._barra.set(0)

        # Efeito de hover: a borda acende na cor do indicador.
        vincular_em_todos(self, "<Enter>", lambda _e: self.configure(border_color=self._cor))
        vincular_em_todos(self, "<Leave>", self._ao_sair)

    def _ao_sair(self, _evento=None) -> None:
        # O evento <Leave> também dispara ao passar de um filho para outro
        # DENTRO do card; só apagamos a borda se o mouse saiu de verdade.
        if not ponteiro_esta_dentro(self):
            self.configure(border_color=CORES["borda"])

    def definir_valor(self, valor: int, total: int) -> None:
        """Atualiza o número e a barra. `total` é usado para a proporção."""
        self._valor.configure(text=str(valor))
        proporcao = valor / total if total else 0.0   # Evita divisão por zero
        self._barra.set(proporcao)
        self._percentual.configure(text=f"{proporcao:.0%} do total" if total else "—")


# ============================================================================
# Card de pedido
# ============================================================================
class CardPedido(ctk.CTkFrame):
    """Representa UM pedido. Substitui a linha de texto da antiga Listbox.

    Estados visuais (combinados no método `_aplicar_visual`):
        normal      → fundo cinza-escuro, borda discreta
        hover       → fundo um pouco mais claro, borda colorida
        selecionado → fundo destacado, borda colorida (só na janela de edição)
        destaque    → borda colorida por alguns segundos (pedido que acabou de chegar)
    """

    def __init__(self, master, pedido: Pedido, cor: str, cor_suave: str,
                 compacto: bool = False,
                 ao_clicar: Optional[Callable[[str], None]] = None,
                 ao_duplo_clique: Optional[Callable[[str], None]] = None):
        super().__init__(master, fg_color=CORES["card"], corner_radius=RAIO_BORDA,
                         border_width=2, border_color=CORES["borda"])

        self.pedido = pedido                  # Dados exibidos pelo card
        self._cor = cor                       # Laranja (a pagar), azul (preparando) ou verde (pronto)
        self._hover = False                   # Mouse está em cima?
        self._selecionado = False             # Foi clicado na janela de edição?
        self._destaque = False                # Acabou de aparecer?
        self._id_destaque: Optional[str] = None  # Agendamento do fim do destaque
        self._compacto = compacto

        self.grid_columnconfigure(1, weight=1)

        # Faixa vertical colorida à esquerda: identifica o status de longe.
        # height=10 é proposital: um CTkFrame nasce com 200 px de altura, o que
        # esticaria o card. Com altura pequena + sticky="ns", a faixa apenas
        # acompanha a altura do conteúdo.
        ctk.CTkFrame(self, width=5, height=10, fg_color=cor, corner_radius=3
                     ).grid(row=0, column=0, rowspan=4, sticky="ns",
                            padx=(12, 12), pady=14)

        ctk.CTkLabel(self, text="PEDIDO", font=FONTES["pilula"],
                     text_color=CORES["texto_secundario"], anchor="w"
                     ).grid(row=0, column=1, sticky="w", pady=(12, 0))

        # "Pílula" de status (ex.: ♨ PREPARANDO) no canto superior direito.
        textos_status = {
            STATUS_AGUARDANDO: f"{ICONES['aguardando']} A PAGAR",
            STATUS_PRONTO: f"{ICONES['pronto']} PRONTO",
        }
        texto_status = textos_status.get(pedido.status, f"{ICONES['preparando']} PREPARANDO")
        ctk.CTkLabel(self, text=texto_status, font=FONTES["pilula"], height=22,
                     corner_radius=8, fg_color=cor_suave, text_color=cor
                     ).grid(row=0, column=2, sticky="e", padx=(6, 14), pady=(12, 0))

        self._codigo = ctk.CTkLabel(self, text=pedido.codigo, anchor="w",
                                    text_color=CORES["texto"], font=self._fonte_codigo())
        self._codigo.grid(row=1, column=1, sticky="w")

        # Valor e situação do pagamento. Só aparece na janela de edição
        # (compacto): o dashboard costuma ficar à vista dos clientes, então
        # não exibe valores.
        self._pagamento = ctk.CTkLabel(self, text="", font=FONTES["pequeno"], anchor="e")
        if compacto:
            self._pagamento.grid(row=1, column=2, sticky="e", padx=(6, 14))

        # O que o cliente comprou. Na janela de edição, uma linha resumida;
        # no dashboard (visto pela cozinha), um produto por linha.
        # wraplength quebra nomes muito longos em vez de alargar o card.
        self._itens = ctk.CTkLabel(self, text="", anchor="w", justify="left",
                                   font=FONTES["pedido_info"], text_color=CORES["texto"],
                                   wraplength=260 if compacto else 190)
        self._itens.grid(row=2, column=1, columnspan=2, sticky="w", padx=(0, 14))

        self._info = ctk.CTkLabel(self, text="", anchor="w", font=FONTES["pedido_info"],
                                  text_color=CORES["texto_secundario"])
        self._info.grid(row=3, column=1, columnspan=2, sticky="w", padx=(0, 14), pady=(2, 12))
        self.atualizar()

        # --- Eventos de mouse ------------------------------------------------
        vincular_em_todos(self, "<Enter>", self._ao_entrar)
        vincular_em_todos(self, "<Leave>", self._ao_sair)
        if ao_clicar:
            # O `lambda` "guarda" o código deste card: quando clicado, a coluna
            # recebe QUAL pedido foi escolhido.
            vincular_em_todos(self, "<Button-1>", lambda _e: ao_clicar(self.pedido.codigo))
            tk.Frame.configure(self, cursor="hand2")  # Mãozinha: indica que é clicável
        if ao_duplo_clique:
            vincular_em_todos(self, "<Double-Button-1>",
                              lambda _e: ao_duplo_clique(self.pedido.codigo))

    def _fonte_codigo(self):
        # Na janela de edição (cards mais estreitos) a fonte é um pouco menor.
        if self._compacto:
            return FONTES["pedido_codigo_compacto"]
        return FONTES["pedido_codigo"]

    # --- Atualização de conteúdo ---------------------------------------------
    def atualizar(self) -> None:
        """Atualiza todos os textos variáveis do card (itens, tempo e pagamento)."""
        self.atualizar_tempo()
        p = self.pedido
        if p.itens:
            if self._compacto:
                self._itens.configure(text=resumir_itens(p.itens, limite=3))
            else:
                self._itens.configure(text=resumir_itens(p.itens, limite=4, separador="\n"))
            self._itens.grid()
        else:
            self._itens.grid_remove()       # Pedidos antigos, sem produtos registrados
        if p.status == STATUS_AGUARDANDO:
            self._pagamento.configure(text=f"{formatar_reais(p.valor_centavos)} · a pagar",
                                      text_color=CORES["laranja"])
        elif p.pago:
            # Pago: valor + forma, em verde (cartão aparece como "Débito"/"Crédito").
            self._pagamento.configure(
                text=f"{formatar_reais(p.valor_centavos)} · {descrever_forma(p.forma_pagamento, p.tipo_cartao, curto=True)} {ICONES['pronto']}",
                text_color=CORES["verde"])
        elif p.valor_centavos is not None:
            # Tem valor, mas ainda não foi pago: destaque em amarelo.
            self._pagamento.configure(text=f"{formatar_reais(p.valor_centavos)} · a pagar",
                                      text_color=CORES["aviso"])
        else:
            self._pagamento.configure(text="sem valor", text_color=CORES["texto_apagado"])

    def atualizar_tempo(self) -> None:
        """Recalcula o texto de horário (ex.: "Entrou às 14:32 · há 5 min").
        É chamado periodicamente pela janela, pois o tempo passa sozinho."""
        p = self.pedido
        if p.status == STATUS_PRONTO and p.pronto_em:
            texto = f"{ICONES['relogio']}  Pronto às {p.pronto_em:%H:%M} · {tempo_decorrido(p.pronto_em)}"
        elif p.status == STATUS_AGUARDANDO:
            texto = f"{ICONES['relogio']}  Registrado às {p.criado_em:%H:%M} · {tempo_decorrido(p.criado_em)}"
        else:
            texto = f"{ICONES['relogio']}  Entrou às {p.criado_em:%H:%M} · {tempo_decorrido(p.criado_em)}"
        self._info.configure(text=texto)

    # --- Estados visuais ------------------------------------------------------
    def definir_selecionado(self, selecionado: bool) -> None:
        if selecionado != self._selecionado:
            self._selecionado = selecionado
            self._aplicar_visual()

    def destacar(self) -> None:
        """Acende a borda por alguns instantes para chamar a atenção ao
        pedido recém-chegado (ex.: quando um pedido fica pronto)."""
        self._destaque = True
        self._aplicar_visual()
        # `after(ms, funcao)` agenda uma função para rodar no futuro SEM
        # travar a janela. Guardamos o id para poder cancelar se o card sumir.
        self._id_destaque = self.after(DURACAO_DESTAQUE_MS, self._fim_destaque)

    def _fim_destaque(self) -> None:
        self._id_destaque = None
        self._destaque = False
        self._aplicar_visual()

    def _ao_entrar(self, _evento=None) -> None:
        if not self._hover:
            self._hover = True
            self._aplicar_visual()

    def _ao_sair(self, _evento=None) -> None:
        if self._hover and not ponteiro_esta_dentro(self):
            self._hover = False
            self._aplicar_visual()

    def _aplicar_visual(self) -> None:
        """Escolhe fundo e borda conforme a combinação de estados atual."""
        if self._selecionado:
            fundo, borda = CORES["card_selecionado"], self._cor
        elif self._hover:
            fundo, borda = CORES["card_hover"], self._cor
        elif self._destaque:
            fundo, borda = CORES["card"], self._cor
        else:
            fundo, borda = CORES["card"], CORES["borda"]
        self.configure(fg_color=fundo, border_color=borda)

    def destroy(self) -> None:
        # Cancela o agendamento pendente; sem isso, o Tkinter tentaria mexer
        # em um card já destruído e mostraria um erro no terminal.
        if self._id_destaque:
            self.after_cancel(self._id_destaque)
        super().destroy()


# ============================================================================
# Coluna de pedidos (área "Em preparação" ou "Prontos")
# ============================================================================
class ColunaPedidos(ctk.CTkFrame):
    """Painel com cabeçalho (ícone, título, contador) e uma grade rolável de
    cards. A grade é RESPONSIVA: quanto mais larga a janela, mais cards por
    linha (até `max_colunas`).

    Na janela de edição, a coluna é "selecionável": clicar em um card o
    seleciona, e a janela é avisada por `ao_mudar_selecao`.
    """

    def __init__(self, master, titulo: str, subtitulo: str, icone: str, cor: str,
                 cor_suave: str, texto_vazio: str, max_colunas: int = 4,
                 compacto: bool = False, selecionavel: bool = False,
                 ao_mudar_selecao: Optional[Callable[[Optional[str]], None]] = None,
                 ao_duplo_clique: Optional[Callable[[str], None]] = None):
        super().__init__(master, fg_color=CORES["fundo_painel"], corner_radius=RAIO_BORDA + 4,
                         border_width=1, border_color=CORES["borda"])

        self._cor, self._cor_suave = cor, cor_suave
        self._max_colunas = max_colunas
        self._compacto = compacto
        self._selecionavel = selecionavel
        self._ao_mudar_selecao = ao_mudar_selecao
        self._ao_duplo_clique = ao_duplo_clique

        self._cards: dict[str, CardPedido] = {}   # código do pedido → card na tela
        self._ordem: list[str] = []               # ordem em que os cards aparecem
        self._selecionado: Optional[str] = None   # código do card selecionado
        self._n_colunas = 1                       # cards por linha no momento
        self._primeira_carga = True               # evita "piscar" tudo ao abrir

        # Linha 1 (a lista) estica para ocupar a altura disponível.
        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)

        # --- Cabeçalho da coluna -------------------------------------------
        cabecalho = ctk.CTkFrame(self, fg_color="transparent")
        cabecalho.grid(row=0, column=0, sticky="ew", padx=18, pady=(16, 8))
        cabecalho.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(cabecalho, text=icone, width=40, height=40, corner_radius=12,
                     fg_color=cor_suave, text_color=cor, font=FONTES["icone"]
                     ).grid(row=0, column=0, rowspan=2, padx=(0, 12))
        ctk.CTkLabel(cabecalho, text=titulo, font=FONTES["secao"], text_color=CORES["texto"],
                     anchor="w").grid(row=0, column=1, sticky="sw")
        ctk.CTkLabel(cabecalho, text=subtitulo, font=FONTES["pequeno"],
                     text_color=CORES["texto_secundario"], anchor="w"
                     ).grid(row=1, column=1, sticky="nw")

        # "Badge" com a quantidade de pedidos desta coluna.
        self._contador = ctk.CTkLabel(cabecalho, text="0", width=40, height=28, corner_radius=14,
                                      fg_color=cor_suave, text_color=cor, font=FONTES["botao"])
        self._contador.grid(row=0, column=2, rowspan=2, sticky="e")

        # Linha fina colorida separando o cabeçalho da lista.
        ctk.CTkFrame(self, height=2, fg_color=cor, corner_radius=1
                     ).grid(row=0, column=0, sticky="sew", padx=18)

        # --- Lista rolável ---------------------------------------------------
        # CTkScrollableFrame: um frame com barra de rolagem embutida. Substitui
        # a dupla Listbox + Scrollbar da versão original.
        self._lista = ctk.CTkScrollableFrame(
            self, fg_color="transparent",
            scrollbar_button_color=CORES["borda"], scrollbar_button_hover_color=cor)
        self._lista.grid(row=1, column=0, sticky="nsew", padx=8, pady=(8, 12))

        # Mensagem exibida quando não há pedidos (o "estado vazio").
        self._vazio = ctk.CTkLabel(self._lista, text=f"{icone}\n\n{texto_vazio}",
                                   font=FONTES["texto"], text_color=CORES["texto_apagado"],
                                   justify="center")

        # <Configure> dispara sempre que o widget muda de tamanho (ex.: o
        # usuário redimensiona a janela). É o que torna a grade responsiva.
        tk.Misc.bind(self, "<Configure>", self._ao_redimensionar, add="+")
        self._reorganizar()

    # --- Propriedades públicas ------------------------------------------------
    @property
    def selecionado(self) -> Optional[str]:
        """Código do pedido selecionado (ou None se nenhum)."""
        return self._selecionado

    # --- Sincronização com os dados ------------------------------------------
    def sincronizar(self, pedidos: tuple[Pedido, ...]) -> None:
        """Faz a tela refletir exatamente a lista de pedidos recebida.

        Em vez de apagar TUDO e redesenhar (como `lista.delete(0, END)` fazia),
        compara o que está na tela com os dados novos:
            • cards de pedidos que saíram → são destruídos;
            • pedidos novos               → ganham um card (com destaque);
            • pedidos que continuam       → são mantidos.
        Isso evita o "pisca-pisca" e preserva o hover e a seleção.
        """
        codigos_novos = [p.codigo for p in pedidos]

        # 1) Remove cards de pedidos que não existem mais nesta coluna.
        for codigo in [c for c in self._cards if c not in codigos_novos]:
            self._cards.pop(codigo).destroy()

        # 2) Cria cards para pedidos novos e atualiza os existentes.
        for pedido in pedidos:
            card = self._cards.get(pedido.codigo)
            if card is None:
                card = CardPedido(
                    self._lista, pedido, self._cor, self._cor_suave, compacto=self._compacto,
                    ao_clicar=self._ao_clicar_card if self._selecionavel else None,
                    ao_duplo_clique=self._ao_duplo_clique)
                self._cards[pedido.codigo] = card
                if not self._primeira_carga:
                    card.destacar()
            else:
                card.pedido = pedido
                card.atualizar()   # O pagamento pode ter mudado

        self._ordem = codigos_novos
        self._primeira_carga = False
        self._contador.configure(text=str(len(codigos_novos)))

        # 3) Se o pedido selecionado saiu da coluna, limpa a seleção.
        if self._selecionado not in self._cards:
            self._definir_selecao(None)

        self._reorganizar()

    def atualizar_tempos(self) -> None:
        """Atualiza o "há X min" de todos os cards da coluna."""
        for card in self._cards.values():
            card.atualizar_tempo()

    # --- Seleção (janela de edição) -------------------------------------------
    def _ao_clicar_card(self, codigo: str) -> None:
        # Clicar de novo no mesmo card desmarca (comportamento de "alternar").
        self._definir_selecao(None if codigo == self._selecionado else codigo)

    def limpar_selecao(self) -> None:
        self._definir_selecao(None)

    def _definir_selecao(self, codigo: Optional[str]) -> None:
        anterior = self._selecionado
        self._selecionado = codigo
        for cod, card in self._cards.items():
            card.definir_selecionado(cod == codigo)
        # Só avisa a janela se a seleção realmente mudou.
        if anterior != codigo and self._ao_mudar_selecao:
            self._ao_mudar_selecao(codigo)

    # --- Layout responsivo ----------------------------------------------------
    def _ao_redimensionar(self, evento) -> None:
        # O tamanho do evento vem em pixels reais; a largura mínima do card é
        # multiplicada pela escala do Windows (100%, 125%, 150%...) para que a
        # conta continue certa em telas com zoom.
        escala = ctk.ScalingTracker.get_widget_scaling(self)
        largura_util = evento.width - 40 * escala
        n = int(largura_util // (LARGURA_MIN_CARD * escala))
        n = max(1, min(self._max_colunas, n))   # Limita entre 1 e max_colunas
        if n != self._n_colunas:                # Só reorganiza se mudou
            self._n_colunas = n
            self._reorganizar()

    def _reorganizar(self) -> None:
        """Posiciona os cards em uma grade de `_n_colunas` colunas."""
        n = self._n_colunas
        for i in range(self._max_colunas):
            # weight=1 → a coluna estica; uniform → todas com a mesma largura.
            ativa = i < n
            self._lista.grid_columnconfigure(i, weight=1 if ativa else 0,
                                             uniform="cards" if ativa else "")

        if not self._ordem:
            self._vazio.grid(row=0, column=0, columnspan=n, sticky="ew", pady=70)
            return
        self._vazio.grid_remove()

        # `divmod(posicao, n)` converte a posição na lista em (linha, coluna).
        # Ex.: com 3 colunas, o 5º card (posição 4) vai para linha 1, coluna 1.
        for posicao, codigo in enumerate(self._ordem):
            linha, coluna = divmod(posicao, n)
            self._cards[codigo].grid(row=linha, column=coluna, sticky="nsew",
                                     padx=ESPACO_PEQUENO // 2, pady=ESPACO_PEQUENO // 2)


# ============================================================================
# Campo de dinheiro
# ============================================================================
class CampoDinheiro(ctk.CTkEntry):
    """Campo de texto que só aceita valores em reais (ex.: 45,90).

    Usa a mesma técnica do campo do número do pedido (validatecommand): cada
    tecla é conferida ANTES de entrar no campo. Aqui a regra é a expressão
    regular PADRAO_DINHEIRO (até 5 dígitos, vírgula ou ponto e até 2 centavos).
    """

    def __init__(self, master, placeholder: str = "0,00", **kwargs):
        self._placeholder = placeholder
        comando = (master.register(self._validar_digitacao), "%P")
        estilo = dict(height=42, corner_radius=RAIO_BOTAO, font=FONTES["campo"],
                      fg_color=CORES["campo"], border_color=CORES["borda"], border_width=1,
                      text_color=CORES["texto"], placeholder_text_color=CORES["texto_apagado"])
        estilo.update(kwargs)   # Permite sobrescrever o estilo (ex.: width)
        super().__init__(master, placeholder_text=placeholder, validate="key",
                         validatecommand=comando, **estilo)
        # Borda azul quando o campo está em foco.
        self.bind("<FocusIn>", lambda _e: self.configure(border_color=CORES["azul"]))
        self.bind("<FocusOut>", lambda _e: self.configure(border_color=CORES["borda"]))

    def _validar_digitacao(self, proposto: str) -> bool:
        # O placeholder é escrito dentro do campo pelo próprio CustomTkinter.
        return proposto == self._placeholder or bool(PADRAO_DINHEIRO.fullmatch(proposto))

    def centavos(self, obrigatorio: bool = True) -> Optional[int]:
        """Valor digitado em centavos. Campo vazio → None (se não for
        obrigatório). Lança ValueError com mensagem amigável se inválido."""
        texto = self.get().strip()
        if not texto and not obrigatorio:
            return None
        return converter_para_centavos(texto)

    def limpar(self) -> None:
        self.delete(0, "end")
        # O CustomTkinter só volta a mostrar o texto de exemplo quando o campo
        # perde o foco. Se ele já está sem foco, reativamos na hora.
        if self.focus_get() is not self._entry:
            self._activate_placeholder()


# ============================================================================
# Mensagem de feedback
# ============================================================================
class MensagemFeedback(ctk.CTkLabel):
    """Faixa de aviso que mostra o resultado de uma ação e some sozinha.
    Substitui janelas pop-up (messagebox), que interrompem o funcionário."""

    # Para cada tipo de mensagem: (ícone, cor do texto, cor de fundo)
    ESTILOS = {
        "sucesso": (ICONES["pronto"], CORES["verde"], CORES["verde_suave"]),
        "erro": (ICONES["remover"], CORES["perigo"], CORES["perigo_suave"]),
        "aviso": ("!", CORES["aviso"], CORES["aviso_suave"]),
        "info": (ICONES["info"], CORES["azul"], CORES["azul_suave"]),
    }

    def __init__(self, master, recolher: bool = False):
        super().__init__(master, text="", height=38, corner_radius=RAIO_BOTAO,
                         fg_color="transparent", font=FONTES["texto"], anchor="w")
        self._id_ocultar: Optional[str] = None
        # recolher=True: sem mensagem, o espaço some (grid_remove) em vez de
        # ficar reservado. Útil onde um vão vazio ficaria estranho.
        self._recolher = recolher

    def mostrar(self, texto: str, tipo: str = "info") -> None:
        icone, cor, fundo = self.ESTILOS.get(tipo, self.ESTILOS["info"])
        self.configure(text=f"   {icone}   {texto}", text_color=cor, fg_color=fundo)
        if self._recolher:
            self.grid()      # Reexibe na mesma posição em que foi colocada antes
        # Se já havia uma mensagem agendada para sumir, cancela e recomeça a
        # contagem — assim a mensagem nova fica o tempo completo na tela.
        if self._id_ocultar:
            self.after_cancel(self._id_ocultar)
        self._id_ocultar = self.after(DURACAO_MENSAGEM_MS, self.ocultar)

    def ocultar(self) -> None:
        self._id_ocultar = None
        # Mantém a altura reservada (evita que o layout "pule") e só apaga.
        self.configure(text="", fg_color="transparent")
        if self._recolher:
            self.grid_remove()

    def destroy(self) -> None:
        if self._id_ocultar:
            self.after_cancel(self._id_ocultar)
        super().destroy()
