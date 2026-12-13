"""
dialogos.py — Janelas pequenas que fazem UMA pergunta e devolvem a resposta.

Por que não usar `tkinter.messagebox`?
    As caixas de mensagem padrão do Windows são claras (brancas) e quebrariam
    a identidade visual escura. Aqui criamos as nossas, com o mesmo estilo.

O que é um diálogo "modal"?
    Enquanto ele está aberto, as outras janelas do programa ficam bloqueadas
    (o funcionário precisa responder antes de continuar). Isso é feito com:
        • transient(master) → o diálogo fica sempre por cima da janela-mãe;
        • grab_set()        → captura todos os cliques e teclas do programa;
        • wait_window()     → o código que abriu o diálogo PAUSA até ele fechar.

Como usar (exemplo):
    dialogo = DialogoConfirmacao(janela, "Cancelar pedido", "Tem certeza?")
    if dialogo.resultado:        # True se confirmou, None/False se desistiu
        ...
"""

from __future__ import annotations

from typing import Any, Optional, Sequence

import customtkinter as ctk

from app.config import CORES, FONTES, ICONES, RAIO_BOTAO
from app.erros import ErroNegocio
from app.pedidos import ItemPedido
from app.seguranca import AcessoAdmin
from app.ui.componentes import BotaoModerno, CampoDinheiro, MensagemFeedback
from app.utilidades import centavos_para_campo, formatar_preco, formatar_reais

# Nomes curtos das 4 formas de pagamento, para caberem lado a lado nos botões.
# As chaves são as mesmas de MODALIDADES (pedidos.py).
NOMES_CURTOS_MODALIDADE = {"dinheiro": "Dinheiro", "pix": "PIX", "debito": "Débito", "credito": "Crédito"}


class DialogoBase(ctk.CTkToplevel):
    """Base de todos os diálogos: cabeçalho com ícone, área de conteúdo
    (preenchida pelas classes filhas) e botões Cancelar/Confirmar."""

    def __init__(self, master, titulo: str, icone: str, cor: str, cor_suave: str,
                 texto_confirmar: str = "Confirmar", largura: int = 440,
                 texto_voltar: Optional[str] = "Voltar", fonte_titulo=None):
        super().__init__(master, fg_color=CORES["fundo"])
        self.resultado: Any = None      # O que o diálogo devolve a quem o abriu
        self._largura = largura

        self.title(titulo)
        self.resizable(False, False)
        self.transient(master.winfo_toplevel())   # Fica por cima da janela-mãe

        self.grid_columnconfigure(0, weight=1)

        # Cabeçalho: ícone + título
        topo = ctk.CTkFrame(self, fg_color="transparent")
        topo.grid(row=0, column=0, sticky="ew", padx=24, pady=(22, 10))
        ctk.CTkLabel(topo, text=icone, width=42, height=42, corner_radius=12,
                     fg_color=cor_suave, text_color=cor, font=FONTES["icone"]
                     ).pack(side="left", padx=(0, 12))
        ctk.CTkLabel(topo, text=titulo, font=fonte_titulo or FONTES["secao"],
                     text_color=cor if fonte_titulo else CORES["texto"]).pack(side="left")

        # Área onde cada diálogo coloca seus campos.
        self.conteudo = ctk.CTkFrame(self, fg_color="transparent")
        self.conteudo.grid(row=1, column=0, sticky="nsew", padx=24)
        self.conteudo.grid_columnconfigure(0, weight=1)

        # Mensagem de erro de validação (ex.: "valor inválido").
        self.mensagem = MensagemFeedback(self)
        self.mensagem.grid(row=2, column=0, sticky="ew", padx=24, pady=(8, 0))

        # Botões: Voltar (contorno) e Confirmar (sólido, cor do diálogo).
        # Sem `texto_voltar`, fica só o botão principal (avisos do tipo "Entendi").
        botoes = ctk.CTkFrame(self, fg_color="transparent")
        botoes.grid(row=3, column=0, sticky="ew", padx=24, pady=(12, 22))
        botoes.grid_columnconfigure((0, 1), weight=1, uniform="b")
        if texto_voltar:
            BotaoModerno(botoes, texto_voltar, ICONES["fechar"], self.cancelar,
                         cor=CORES["texto_secundario"], variante="contorno"
                         ).grid(row=0, column=0, sticky="ew", padx=(0, 6))
        hover = {CORES["perigo"]: CORES["perigo_hover"], CORES["verde"]: CORES["verde_hover"],
                 CORES["laranja"]: CORES["laranja_hover"]}
        BotaoModerno(botoes, texto_confirmar, ICONES["pronto"], self.confirmar,
                     cor=cor, cor_hover=hover.get(cor, CORES["azul_hover"])
                     ).grid(row=0, column=1 if texto_voltar else 0,
                            columnspan=1 if texto_voltar else 2, sticky="ew",
                            padx=(6, 0) if texto_voltar else 0)

        # Teclado: Enter confirma, Esc cancela. "X" da janela = cancelar.
        self.bind("<Return>", lambda _e: self.confirmar())
        self.bind("<KP_Enter>", lambda _e: self.confirmar())
        self.bind("<Escape>", lambda _e: self.cancelar())
        self.protocol("WM_DELETE_WINDOW", self.cancelar)

    def exibir(self) -> Any:
        """Centraliza sobre a janela-mãe, torna modal e ESPERA a resposta."""
        self.update_idletasks()
        mae = self.master.winfo_toplevel()
        escala = ctk.ScalingTracker.get_window_scaling(self)
        largura_px = int(self._largura * escala)
        altura_px = self.winfo_reqheight()
        x = mae.winfo_rootx() + (mae.winfo_width() - largura_px) // 2
        y = mae.winfo_rooty() + max(0, (mae.winfo_height() - altura_px) // 3)
        # Largura/altura em unidades "lógicas" (o CTk aplica a escala); x/y em pixels reais.
        self.geometry(f"{self._largura}x{int(altura_px / escala)}+{max(0, x)}+{max(0, y)}")

        # No Windows, o grab só funciona depois que a janela está visível;
        # por isso esperamos ela aparecer antes de "capturar" o foco.
        self.after(120, self._ativar)
        self.wait_window()          # Pausa aqui até o diálogo ser destruído
        return self.resultado

    def _ativar(self) -> None:
        if not self.winfo_exists():
            return
        self.lift()
        self.focus_force()
        try:
            self.grab_set()
        except Exception:
            pass   # Se o grab falhar, o diálogo continua funcionando (só não fica modal)
        self.focar_primeiro_campo()

    # Métodos que as classes filhas podem sobrescrever:
    def focar_primeiro_campo(self) -> None:
        pass

    def coletar(self) -> Any:
        """Lê e valida os campos. Deve devolver o resultado ou lançar
        ValueError/ErroNegocio com a mensagem a mostrar."""
        return True

    def confirmar(self) -> None:
        try:
            self.resultado = self.coletar()
        except (ValueError, ErroNegocio) as erro:
            self.mensagem.mostrar(str(erro), "erro")
            return                  # Mantém o diálogo aberto para corrigir
        self.destroy()

    def cancelar(self) -> None:
        self.resultado = None
        self.destroy()


# ============================================================================
# Confirmação simples (Sim / Não)
# ============================================================================
class DialogoConfirmacao(DialogoBase):
    def __init__(self, master, titulo: str, mensagem: str, texto_confirmar: str = "Confirmar",
                 perigo: bool = False):
        cor, suave = ((CORES["perigo"], CORES["perigo_suave"]) if perigo
                      else (CORES["azul"], CORES["azul_suave"]))
        super().__init__(master, titulo, "!" if perigo else ICONES["info"], cor, suave,
                         texto_confirmar=texto_confirmar)
        ctk.CTkLabel(self.conteudo, text=mensagem, font=FONTES["texto"], justify="left",
                     text_color=CORES["texto_secundario"], wraplength=380, anchor="w"
                     ).grid(row=0, column=0, sticky="ew", pady=(4, 0))


# ============================================================================
# Avisos (um botão só) — ex.: "Caixa fechado automaticamente"
# ============================================================================
class DialogoAviso(DialogoBase):
    """Aviso que BLOQUEIA a operação: o funcionário só pode fechá-lo.

    • `mensagem`: texto principal (aceita quebras de linha);
    • `destaques`: pares (rótulo, valor) mostrados num quadro, como
      ("Horário de funcionamento", "18:00 às 01:30")."""

    def __init__(self, master, titulo: str, mensagem: str, icone: str = "!",
                 cor: str = CORES["perigo"], cor_suave: str = CORES["perigo_suave"],
                 destaques: Sequence[tuple[str, str]] = (), texto_botao: str = "Entendi"):
        super().__init__(master, titulo, icone, cor, cor_suave, texto_confirmar=texto_botao,
                         largura=470, texto_voltar=None,
                         fonte_titulo=(FONTES["titulo"][0], 22, "bold"))
        ctk.CTkLabel(self.conteudo, text=mensagem, font=FONTES["texto"], justify="left",
                     text_color=CORES["texto_secundario"], wraplength=410, anchor="w"
                     ).grid(row=0, column=0, sticky="ew", pady=(4, 0))
        if destaques:
            quadro = ctk.CTkFrame(self.conteudo, fg_color=CORES["card"], corner_radius=RAIO_BOTAO,
                                  border_width=1, border_color=cor)
            quadro.grid(row=1, column=0, sticky="ew", pady=(14, 0))
            quadro.grid_columnconfigure(1, weight=1)
            for linha, (rotulo, valor) in enumerate(destaques):
                margem = (12 if linha == 0 else 2, 12 if linha == len(destaques) - 1 else 2)
                ctk.CTkLabel(quadro, text=rotulo, font=FONTES["pequeno"],
                             text_color=CORES["texto_secundario"], anchor="w"
                             ).grid(row=linha, column=0, sticky="w", padx=(14, 8), pady=margem)
                ctk.CTkLabel(quadro, text=valor, font=FONTES["botao"], text_color=CORES["texto"],
                             anchor="e").grid(row=linha, column=1, sticky="e", padx=(8, 14), pady=margem)


# ============================================================================
# Registro de pagamento (forma obrigatória + troco no dinheiro)
# ============================================================================
class DialogoPagamento(DialogoBase):
    """Confirma o pagamento de um pedido.

    Mostra os produtos e o TOTAL (calculado pelos itens, não pode ser
    alterado), pede a forma de pagamento — obrigatória — e, no dinheiro, o
    valor entregue pelo cliente, calculando o troco enquanto se digita.

    Pedidos antigos (cadastrados antes do cardápio, sem itens) não têm um
    total calculado; para eles, `valor_editavel=True` mostra um campo de valor.

    Resultado: (modalidade, valor_recebido, valor) ou None se cancelado.
        • modalidade: "dinheiro", "pix", "debito" ou "credito";
        • valor_recebido: centavos entregues (só dinheiro; None = valor exato);
        • valor: total cobrado, em centavos.
    """

    def __init__(self, master, numero_pedido: str, total: Optional[int],
                 itens: Sequence[ItemPedido] = (), valor_editavel: bool = False):
        super().__init__(master, f"Pagamento do pedido {numero_pedido}", ICONES["pagamento"],
                         CORES["verde"], CORES["verde_suave"], texto_confirmar="Confirmar pagamento",
                         largura=470)
        self._total = total
        self._valor_editavel = valor_editavel
        linha = 0

        # --- Resumo dos produtos ------------------------------------------------
        # TODOS os itens aparecem (inclusive os molhos gratuitos). Com muitos
        # itens, a lista ganha barra de rolagem para o diálogo não crescer demais.
        if itens:
            if len(itens) > 6:
                resumo = ctk.CTkScrollableFrame(self.conteudo, height=170, fg_color=CORES["card"],
                                                corner_radius=RAIO_BOTAO,
                                                scrollbar_button_color=CORES["borda"])
            else:
                resumo = ctk.CTkFrame(self.conteudo, fg_color=CORES["card"], corner_radius=RAIO_BOTAO)
            resumo.grid(row=linha, column=0, sticky="ew", pady=(0, 12))
            resumo.grid_columnconfigure(0, weight=1)
            for posicao, item in enumerate(itens):
                gratis = item.subtotal == 0          # Molho gratuito: não soma no total
                ctk.CTkLabel(resumo, text=f"{item.quantidade}× {item.nome}", font=FONTES["texto"],
                             text_color=CORES["texto"], anchor="w"
                             ).grid(row=posicao, column=0, sticky="w", padx=(14, 8),
                                    pady=(10 if posicao == 0 else 0, 0))
                ctk.CTkLabel(resumo, text=formatar_preco(item.subtotal), font=FONTES["texto"],
                             text_color=CORES["verde"] if gratis else CORES["texto_secundario"],
                             anchor="e").grid(row=posicao, column=1, sticky="e", padx=(8, 14),
                                              pady=(10 if posicao == 0 else 0, 0))
            ctk.CTkFrame(resumo, height=6, fg_color="transparent").grid(row=len(itens), column=0)
            linha += 1

        # --- Total ----------------------------------------------------------------
        caixa_total = ctk.CTkFrame(self.conteudo, fg_color="transparent")
        caixa_total.grid(row=linha, column=0, sticky="ew", pady=(0, 12))
        caixa_total.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(caixa_total, text="Total a pagar", font=FONTES["texto"],
                     text_color=CORES["texto_secundario"], anchor="w").grid(row=0, column=0, sticky="w")
        self._valor = CampoDinheiro(caixa_total, width=160)
        if valor_editavel:
            # Pedido antigo: o valor é digitado (vem preenchido, se já havia um).
            if total is not None:
                self._valor.insert(0, centavos_para_campo(total))
            self._valor.grid(row=0, column=1, sticky="e")
            self._valor.bind("<KeyRelease>", lambda _e: self._atualizar_troco())
        else:
            ctk.CTkLabel(caixa_total, text=formatar_reais(total), font=(FONTES["titulo"][0], 24, "bold"),
                         text_color=CORES["texto"], anchor="e").grid(row=0, column=1, sticky="e")
        linha += 1

        # --- Forma de pagamento (obrigatória) -------------------------------------
        ctk.CTkLabel(self.conteudo, text="Forma de pagamento (obrigatória)", font=FONTES["pequeno"],
                     text_color=CORES["texto_secundario"], anchor="w").grid(row=linha, column=0, sticky="w")
        # Começa SEM nada marcado: o operador precisa escolher conscientemente.
        self._forma = criar_seletor(self.conteudo, list(NOMES_CURTOS_MODALIDADE.values()),
                                    CORES["verde"], comando=self._forma_mudou)
        self._forma.grid(row=linha + 1, column=0, sticky="ew", pady=(4, 0))
        linha += 2

        # --- Dinheiro: valor recebido e troco (só aparece no dinheiro) ------------
        self._area_dinheiro = ctk.CTkFrame(self.conteudo, fg_color=CORES["card"], corner_radius=RAIO_BOTAO)
        self._area_dinheiro.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(self._area_dinheiro, text="Valor recebido do cliente (R$)", font=FONTES["pequeno"],
                     text_color=CORES["texto_secundario"], anchor="w"
                     ).grid(row=0, column=0, sticky="w", padx=14, pady=(10, 2))
        self._recebido = CampoDinheiro(self._area_dinheiro, placeholder="vazio = valor exato")
        self._recebido.grid(row=1, column=0, sticky="ew", padx=(14, 8), pady=(0, 12))
        # A cada tecla, o troco é recalculado (sem precisar clicar em nada).
        self._recebido.bind("<KeyRelease>", lambda _e: self._atualizar_troco())
        self._troco = ctk.CTkLabel(self._area_dinheiro, text="", font=FONTES["botao"], anchor="e",
                                   width=170)
        self._troco.grid(row=1, column=1, sticky="e", padx=(0, 14), pady=(0, 12))
        self._linha_dinheiro = linha

    # ------------------------------------------------------------------
    def _modalidade(self) -> Optional[str]:
        """Chave da modalidade marcada ("dinheiro", "pix"...) ou None."""
        nome = self._forma.get()
        return next((k for k, v in NOMES_CURTOS_MODALIDADE.items() if v == nome), None)

    def _forma_mudou(self, _nome: str) -> None:
        """Mostra o campo "valor recebido" só quando a forma é dinheiro."""
        if self._modalidade() == "dinheiro":
            self._area_dinheiro.grid(row=self._linha_dinheiro, column=0, sticky="ew", pady=(12, 0))
            self._atualizar_troco()
            self.after(50, self._recebido.focus_set)
        else:
            self._area_dinheiro.grid_remove()
            self._recebido.limpar()
        self._ajustar_altura()

    def _ajustar_altura(self) -> None:
        """A janela foi aberta com altura fixa; ao mostrar/esconder a área do
        dinheiro, recalculamos a altura para nada ficar cortado."""
        self.update_idletasks()
        escala = ctk.ScalingTracker.get_window_scaling(self)
        self.geometry(f"{self._largura}x{int(self.winfo_reqheight() / escala)}")

    def _valor_total(self, validar: bool = False) -> Optional[int]:
        if not self._valor_editavel:
            return self._total
        try:
            return self._valor.centavos()
        except ValueError:
            if validar:
                raise
            return None

    def _atualizar_troco(self) -> None:
        """Calcula o troco ao vivo: recebido − total."""
        total = self._valor_total()
        try:
            recebido = self._recebido.centavos(obrigatorio=False)
        except ValueError:
            recebido = None
        if recebido is None or total is None:
            self._troco.configure(text="Troco: R$ 0,00", text_color=CORES["texto_secundario"])
        elif recebido < total:
            self._troco.configure(text=f"Faltam {formatar_reais(total - recebido)}",
                                  text_color=CORES["perigo"])
        else:
            self._troco.configure(text=f"Troco: {formatar_reais(recebido - total)}",
                                  text_color=CORES["verde"])

    def focar_primeiro_campo(self) -> None:
        if self._valor_editavel:
            self._valor.focus_set()

    def coletar(self):
        valor = self._valor_total(validar=True)
        if not valor or valor <= 0:
            raise ValueError("O pedido não tem um valor total válido.")
        modalidade = self._modalidade()
        if modalidade is None:
            raise ValueError("Selecione a forma de pagamento.")
        recebido = None
        if modalidade == "dinheiro":
            recebido = self._recebido.centavos(obrigatorio=False)   # None = valor exato
            if recebido is not None and recebido < valor:
                raise ValueError(f"O valor recebido é menor que o total. "
                                 f"Faltam {formatar_reais(valor - recebido)}.")
        return modalidade, recebido, valor


# ============================================================================
# Senha do administrador
# ============================================================================
class DialogoSenha(DialogoBase):
    """Modo "criar" (primeiro acesso: senha + confirmação) ou "entrar".
    O próprio diálogo confere a senha: se estiver errada, mostra o erro e
    continua aberto para nova tentativa. Resultado: True se liberou o acesso."""

    def __init__(self, master, acesso: AcessoAdmin):
        self._acesso = acesso
        self._criar = criar = not acesso.senha_definida()
        titulo = "Criar senha do administrador" if criar else "Acesso administrativo"
        super().__init__(master, titulo, ICONES["senha"], CORES["azul"], CORES["azul_suave"],
                         texto_confirmar="Salvar senha" if criar else "Entrar")

        texto = ("Primeiro acesso: crie a senha que protegerá o Painel Administrativo "
                 "(mínimo de 4 caracteres)." if criar
                 else "Digite a senha do administrador para continuar.")
        ctk.CTkLabel(self.conteudo, text=texto, font=FONTES["texto"], wraplength=380,
                     justify="left", text_color=CORES["texto_secundario"], anchor="w"
                     ).grid(row=0, column=0, sticky="ew", pady=(0, 10))

        # show="•" esconde os caracteres digitados.
        estilo = dict(height=42, corner_radius=RAIO_BOTAO, font=FONTES["campo"], show="•",
                      fg_color=CORES["campo"], border_color=CORES["borda"], border_width=1,
                      text_color=CORES["texto"])
        self._senha = ctk.CTkEntry(self.conteudo, **estilo)
        self._senha.grid(row=1, column=0, sticky="ew")
        self._confirmacao = ctk.CTkEntry(self.conteudo, **estilo)
        if criar:
            ctk.CTkLabel(self.conteudo, text="Confirme a senha", font=FONTES["pequeno"],
                         text_color=CORES["texto_secundario"], anchor="w"
                         ).grid(row=2, column=0, sticky="w", pady=(10, 0))
            self._confirmacao.grid(row=3, column=0, sticky="ew", pady=(4, 0))

    def focar_primeiro_campo(self) -> None:
        self._senha.focus_set()

    def coletar(self) -> bool:
        if not self._senha.get():
            raise ValueError("Digite a senha.")
        # Erros de senha (SenhaInvalidaError) são capturados em `confirmar`,
        # que mostra a mensagem e mantém o diálogo aberto.
        if self._criar:
            self._acesso.definir_senha(self._senha.get(), self._confirmacao.get())
        else:
            self._acesso.verificar(self._senha.get())
        return True


# ============================================================================
# Auxiliar: seletor de opções com o visual do sistema
# ============================================================================
def criar_seletor(master, opcoes: list[str], cor: str = CORES["azul"],
                  comando=None, inicial: Optional[str] = None) -> ctk.CTkSegmentedButton:
    """Cria um CTkSegmentedButton: uma barra de botões em que só um fica
    selecionado por vez (como um "rádio" moderno)."""
    seletor = ctk.CTkSegmentedButton(
        master, values=opcoes, command=comando, height=38, corner_radius=RAIO_BOTAO,
        font=FONTES["texto"], fg_color=CORES["campo"],
        selected_color=cor, selected_hover_color=cor,
        unselected_color=CORES["campo"], unselected_hover_color=CORES["card_hover"],
        text_color=CORES["texto"], text_color_disabled=CORES["texto_desativado"])
    if inicial is not None:
        seletor.set(inicial)
    return seletor


def criar_menu_opcoes(master, opcoes: list[str], comando=None, largura: int = 180,
                      inicial: Optional[str] = None) -> ctk.CTkOptionMenu:
    """Cria um menu suspenso (lista que abre ao clicar) com o visual escuro.
    Usado quando há opções demais para um seletor lado a lado (ex.: categorias)."""
    menu = ctk.CTkOptionMenu(
        master, values=opcoes, command=comando, width=largura, height=38,
        corner_radius=RAIO_BOTAO, font=FONTES["texto"], dropdown_font=FONTES["texto"],
        fg_color=CORES["campo"], button_color=CORES["borda"], button_hover_color=CORES["card_hover"],
        text_color=CORES["texto"], dropdown_fg_color=CORES["card"],
        dropdown_hover_color=CORES["card_hover"], dropdown_text_color=CORES["texto"])
    if inicial is not None:
        menu.set(inicial)
    return menu
