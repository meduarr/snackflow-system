"""
pagina_caixa.py — Fechamento de Caixa e controle do expediente.

Duas abas (CTkTabview):

    • Caixa atual
        - Caixa FECHADO → formulário de abertura: valor inicial, responsável
          (opcional) e a data/hora da abertura, registradas AUTOMATICAMENTE
          pelo relógio do computador. Fora do horário de funcionamento
          (18:00 às 01:30) o botão de abertura fica bloqueado.
        - Caixa ABERTO  → totais por forma de pagamento, produtos vendidos por
          categoria, despesas/retiradas, valor esperado na gaveta e o
          fechamento MANUAL (que pode ser feito antes das 01:30). Às 01:30 o
          caixa fecha sozinho (ver caixa.py, verificar_encerramento).
        - Numeração dos pedidos → situação da sequência automática
          (0001 a 9999) e o botão para iniciar uma nova quando ela acabar.

    • Histórico de fechamentos → tabela com todos os caixas já fechados e,
      ao selecionar um, o resumo completo. Caixas fechados AUTOMATICAMENTE
      ficam "aguardando conferência" até alguém contar a gaveta e informar o
      valor aqui.

Só pedidos PAGOS entram no caixa: os que aguardam pagamento ainda não são
vendas, e os cancelados têm a venda estornada.

Os cálculos ficam em caixa.py (ResumoCaixa); esta tela só exibe e coleta dados.
"""

from __future__ import annotations

import logging
from typing import Optional

import customtkinter as ctk

from app.caixa import TAMANHO_MAX_RESPONSAVEL, TIPOS_FECHAMENTO, TIPOS_MOVIMENTACAO, ResumoCaixa
from app.config import (COR_GRAFICO_PRODUTOS, CORES, CORES_PAGAMENTO, FONTES, ICONES,
                        INTERVALO_EXPEDIENTE_MS, NUMERO_MAXIMO_PEDIDO, RAIO_BORDA, RAIO_BOTAO)
from app.erros import ErroNegocio
from app.expediente import HORARIO
from app.pedidos import formatar_numero
from app.ui.admin.comum import CardKPI, PaginaAdmin
from app.ui.componentes import BotaoModerno, CampoDinheiro, MensagemFeedback
from app.ui.dialogos import DialogoConfirmacao, criar_seletor
from app.ui.graficos import GraficoRanking, LinhaRanking
from app.ui.tabela import TabelaEscura
from app.utilidades import agora, formatar_data, formatar_data_hora, formatar_reais

log = logging.getLogger(__name__)


def descrever_diferenca(diferenca: Optional[int]) -> tuple[str, str]:
    """Texto e cor para a diferença contado − esperado."""
    if diferenca is None:
        return "Aguardando conferência (gaveta não contada)", CORES["laranja"]
    if diferenca == 0:
        return "Caixa conferido: sem diferença", CORES["verde"]
    if diferenca > 0:
        return f"Sobra de {formatar_reais(diferenca)}", CORES["aviso"]
    return f"Falta de {formatar_reais(-diferenca)}", CORES["perigo"]


def novo_card(master) -> ctk.CTkFrame:
    """Card padrão (fundo cinza-escuro, borda discreta, cantos arredondados)."""
    return ctk.CTkFrame(master, fg_color=CORES["card"], corner_radius=RAIO_BORDA,
                        border_width=1, border_color=CORES["borda"])


def titulo_card(master, texto: str, linha: int = 0) -> None:
    ctk.CTkLabel(master, text=texto, font=FONTES["secao"], text_color=CORES["texto"], anchor="w"
                 ).grid(row=linha, column=0, columnspan=2, sticky="ew", padx=18, pady=(14, 8))


def campo_texto(master, placeholder: str) -> ctk.CTkEntry:
    """Campo de texto no padrão escuro do sistema."""
    return ctk.CTkEntry(master, height=42, corner_radius=RAIO_BOTAO, font=FONTES["texto"],
                        placeholder_text=placeholder, fg_color=CORES["campo"],
                        border_color=CORES["borda"], border_width=1, text_color=CORES["texto"],
                        placeholder_text_color=CORES["texto_apagado"])


def rotulo_campo(master, texto: str, linha: int, coluna: int = 0) -> None:
    ctk.CTkLabel(master, text=texto, font=FONTES["pequeno"], text_color=CORES["texto_secundario"],
                 anchor="w").grid(row=linha, column=coluna, sticky="w", padx=18, pady=(10, 2))


def descrever_responsaveis(r: ResumoCaixa) -> str:
    """Ex.: "Ana / João" (abertura / fechamento); "—" quando não informado."""
    if not r.aberto_por and not r.fechado_por:
        return "Não informado"
    return f"{r.aberto_por or '—'} / {r.fechado_por or '—'}"


class CardResumoFechamento(ctk.CTkFrame):
    """Resumo completo de um fechamento: horários, responsáveis, totais,
    valor esperado, contado, diferença e pedidos pendentes."""

    # Rótulos curtos: o card também aparece numa coluna estreita (histórico).
    ITENS = ["Expediente", "Abertura", "Fechamento", "Tipo de fechamento", "Responsáveis",
             "Valor inicial", "Vendas em dinheiro", "Vendas por PIX", "Vendas no débito",
             "Vendas no crédito", "Total de vendas", "Pedidos (pagos / total)",
             "Despesas e retiradas", "Esperado na gaveta", "Valor contado", "Diferença",
             "Pendentes no fechamento"]

    def __init__(self, master, titulo: str):
        super().__init__(master, fg_color=CORES["card"], corner_radius=RAIO_BORDA,
                         border_width=1, border_color=CORES["borda"])
        self.grid_columnconfigure(1, weight=1)
        titulo_card(self, titulo)
        self._valores: dict[str, ctk.CTkLabel] = {}
        for linha, nome in enumerate(self.ITENS, start=1):
            ctk.CTkLabel(self, text=nome, font=FONTES["pequeno"], text_color=CORES["texto_secundario"],
                         anchor="w").grid(row=linha, column=0, sticky="w", padx=(18, 8), pady=2)
            valor = ctk.CTkLabel(self, text="—", font=FONTES["botao"], text_color=CORES["texto"],
                                 anchor="e", justify="right")
            valor.grid(row=linha, column=1, sticky="e", padx=18, pady=2)
            self._valores[nome] = valor
        self._situacao = ctk.CTkLabel(self, text="", font=FONTES["pequeno"], anchor="e",
                                      justify="right", wraplength=260)
        self._situacao.grid(row=len(self.ITENS) + 1, column=0, columnspan=2, sticky="e",
                            padx=18, pady=(4, 14))

    def definir(self, r: Optional[ResumoCaixa]) -> None:
        if r is None or r.aberto:
            for valor in self._valores.values():
                valor.configure(text="—", text_color=CORES["texto"])
            self._situacao.configure(text="Nenhum caixa fechado ainda.", text_color=CORES["texto_apagado"])
            return
        v = self._valores
        v["Expediente"].configure(text=formatar_data(r.expediente))
        v["Abertura"].configure(text=f"{r.aberto_em:%d/%m %H:%M}")
        v["Fechamento"].configure(text=f"{r.fechado_em:%d/%m %H:%M}")
        tipo = TIPOS_FECHAMENTO.get(r.tipo_fechamento, "Manual")
        v["Tipo de fechamento"].configure(
            text=tipo, text_color=CORES["laranja"] if r.tipo_fechamento == "automatico" else CORES["texto"])
        v["Responsáveis"].configure(text=descrever_responsaveis(r))
        v["Valor inicial"].configure(text=formatar_reais(r.valor_inicial))
        v["Vendas em dinheiro"].configure(text=formatar_reais(r.total_dinheiro))
        v["Vendas por PIX"].configure(text=formatar_reais(r.total_pix))
        v["Vendas no débito"].configure(text=formatar_reais(r.cartao_debito))
        # Vendas antigas no cartão (sem débito/crédito) somam-se ao crédito com aviso.
        credito = formatar_reais(r.cartao_credito)
        if r.cartao_sem_detalhe:
            credito += f"\n(+ {formatar_reais(r.cartao_sem_detalhe)} cartão antigo)"
        v["Vendas no crédito"].configure(text=credito)
        v["Total de vendas"].configure(text=formatar_reais(r.total_vendas))
        v["Pedidos (pagos / total)"].configure(text=f"{r.quantidade_vendas} / {r.quantidade_pedidos}")
        v["Despesas e retiradas"].configure(text=formatar_reais(r.total_saidas))
        v["Esperado na gaveta"].configure(text=formatar_reais(r.valor_esperado))
        v["Valor contado"].configure(text=formatar_reais(r.valor_contado, vazio="Não contado"),
                                     text_color=CORES["laranja"] if r.valor_contado is None
                                     else CORES["texto"])
        texto, cor = descrever_diferenca(r.diferenca)
        v["Diferença"].configure(text=formatar_reais(r.diferenca, vazio="—"), text_color=cor)
        pendentes = r.pedidos_pendentes
        v["Pendentes no fechamento"].configure(
            text="—" if pendentes is None else str(pendentes),
            text_color=CORES["laranja"] if pendentes else CORES["texto"])
        if r.conferido_em:
            texto += f"\nContagem registrada em {formatar_data_hora(r.conferido_em)}"
        self._situacao.configure(text=texto, text_color=cor)


class PaginaCaixa(PaginaAdmin):
    def __init__(self, master, servicos):
        super().__init__(master, servicos)
        self.grid_rowconfigure(1, weight=1)
        self._status = self.montar_cabecalho("Fechamento de Caixa",
                                             f"Expediente {HORARIO.descricao()} · abertura, "
                                             "movimentações e conferência",
                                             ICONES["caixa"])
        self._pilula = ctk.CTkLabel(self._status, text="", font=FONTES["botao"], height=34,
                                    corner_radius=17)
        self._pilula.pack()
        self._resumo: Optional[ResumoCaixa] = None
        self._id_relogio: Optional[str] = None

        # CTkTabview: componente de abas. `add` cria uma aba e devolve o frame dela.
        abas = ctk.CTkTabview(self, fg_color=CORES["fundo"], corner_radius=RAIO_BORDA,
                              segmented_button_fg_color=CORES["campo"],
                              segmented_button_selected_color=CORES["azul"],
                              segmented_button_selected_hover_color=CORES["azul_hover"],
                              segmented_button_unselected_color=CORES["campo"],
                              segmented_button_unselected_hover_color=CORES["card_hover"],
                              text_color=CORES["texto"], anchor="w")
        abas.grid(row=1, column=0, sticky="nsew")
        aba_atual = abas.add("Caixa atual")
        aba_historico = abas.add("Histórico de fechamentos")
        self._abas = abas

        # A aba "Caixa atual" rola (cabe em telas pequenas).
        aba_atual.grid_columnconfigure(0, weight=1)
        aba_atual.grid_rowconfigure(0, weight=1)
        rolagem = ctk.CTkScrollableFrame(aba_atual, fg_color="transparent",
                                         scrollbar_button_color=CORES["borda"])
        rolagem.grid(row=0, column=0, sticky="nsew")
        rolagem.grid_columnconfigure(0, weight=1)

        # Os dois "estados" da aba ficam prontos; mostramos um OU outro.
        self._area_fechado = self._montar_area_fechado(rolagem)
        self._area_aberto = self._montar_area_aberto(rolagem)
        self._montar_numeracao(rolagem)
        self._montar_historico(aba_historico)

        # A pílula e o formulário de abertura dependem do HORÁRIO, que muda
        # sozinho: um "tique" a cada 30 s os mantém em dia.
        self._id_relogio = self.after(INTERVALO_EXPEDIENTE_MS, self._tick_horario)
        # Quando a numeração muda (novo pedido), o card de numeração atualiza.
        servicos.pedidos.inscrever(self._atualizar_numeracao)

    # ======================================================================
    # Montagem: caixa FECHADO (abertura)
    # ======================================================================
    def _montar_area_fechado(self, master) -> ctk.CTkFrame:
        area = ctk.CTkFrame(master, fg_color="transparent")
        area.grid_columnconfigure((0, 1), weight=1, uniform="f")

        card = novo_card(area)
        card.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        card.grid_columnconfigure(0, weight=1)
        titulo_card(card, f"{ICONES['caixa']}  Abrir o caixa")
        ctk.CTkLabel(card, text="Informe quanto dinheiro há na gaveta agora (o troco inicial).\n"
                                "As vendas feitas com o caixa aberto entram no fechamento dele.",
                     font=FONTES["pequeno"], text_color=CORES["texto_secundario"], justify="left",
                     anchor="w").grid(row=1, column=0, sticky="ew", padx=18)

        # Quadro com o horário: a data e a hora da abertura NÃO são digitadas;
        # o sistema usa o relógio do computador no momento do clique.
        quadro = ctk.CTkFrame(card, fg_color=CORES["fundo_painel"], corner_radius=RAIO_BOTAO)
        quadro.grid(row=2, column=0, sticky="ew", padx=18, pady=(12, 0))
        quadro.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(quadro, text="Horário de funcionamento", font=FONTES["pequeno"],
                     text_color=CORES["texto_secundario"]).grid(row=0, column=0, sticky="w", padx=14, pady=(10, 2))
        ctk.CTkLabel(quadro, text=f"{HORARIO.abertura:%H:%M} às {HORARIO.encerramento:%H:%M}",
                     font=FONTES["botao"], text_color=CORES["texto"]
                     ).grid(row=0, column=1, sticky="e", padx=14, pady=(10, 2))
        ctk.CTkLabel(quadro, text="Data e horário da abertura", font=FONTES["pequeno"],
                     text_color=CORES["texto_secundario"]).grid(row=1, column=0, sticky="w", padx=14, pady=2)
        self._hora_abertura = ctk.CTkLabel(quadro, text="", font=FONTES["botao"], text_color=CORES["texto"])
        self._hora_abertura.grid(row=1, column=1, sticky="e", padx=14, pady=2)
        self._situacao_horario = ctk.CTkLabel(quadro, text="", font=FONTES["pequeno"], anchor="w",
                                              justify="left")
        self._situacao_horario.grid(row=2, column=0, columnspan=2, sticky="w", padx=14, pady=(2, 10))

        rotulo_campo(card, "Valor inicial (R$)", 3)
        self._valor_inicial = CampoDinheiro(card)
        self._valor_inicial.grid(row=4, column=0, sticky="ew", padx=18)
        self._valor_inicial.bind("<Return>", lambda _e: self._abrir_caixa())
        rotulo_campo(card, "Responsável pela abertura (opcional)", 5)
        self._resp_abertura = campo_texto(card, "Nome de quem está abrindo o caixa")
        self._resp_abertura.grid(row=6, column=0, sticky="ew", padx=18)
        self._msg_abrir = MensagemFeedback(card)
        self._msg_abrir.grid(row=7, column=0, sticky="ew", padx=18, pady=(8, 0))
        self._btn_abrir = BotaoModerno(card, "Abrir caixa", ICONES["caixa"], self._abrir_caixa,
                                       cor=CORES["verde"], cor_hover=CORES["verde_hover"])
        self._btn_abrir.grid(row=8, column=0, sticky="ew", padx=18, pady=(8, 18))

        self._ultimo_fechamento = CardResumoFechamento(area, "Último fechamento")
        self._ultimo_fechamento.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        return area

    # ======================================================================
    # Montagem: caixa ABERTO
    # ======================================================================
    def _montar_area_aberto(self, master) -> ctk.CTkFrame:
        area = ctk.CTkFrame(master, fg_color="transparent")
        for c in range(4):
            area.grid_columnconfigure(c, weight=1, uniform="k")

        # Indicadores do caixa (2 linhas × 4).
        defs = [
            # As quatro formas de pagamento usam as MESMAS cores dos gráficos.
            ("dinheiro", "Vendido em dinheiro", ICONES["caixa"], CORES_PAGAMENTO["dinheiro"], CORES["verde_suave"]),
            ("pix", "Vendido por PIX", ICONES["pagamento"], CORES_PAGAMENTO["pix"], "#3A2216"),
            ("debito", "Vendido no débito", ICONES["pagamento"], CORES_PAGAMENTO["debito"], CORES["azul_suave"]),
            ("credito", "Vendido no crédito", ICONES["pagamento"], CORES_PAGAMENTO["credito"], "#2E2445"),
            ("vendas", "Total das vendas", ICONES["relatorios"], CORES["verde"], CORES["verde_suave"]),
            ("inicial", "Valor inicial", ICONES["caixa"], CORES["texto"], CORES["borda"]),
            ("saidas", "Despesas e retiradas", ICONES["remover"], CORES["perigo"], CORES["perigo_suave"]),
            ("esperado", "Esperado na gaveta", ICONES["pronto"], CORES["azul"], CORES["azul_suave"]),
        ]
        self._kpis: dict[str, CardKPI] = {}
        for posicao, (chave, titulo, icone, cor, suave) in enumerate(defs):
            card = CardKPI(area, titulo, icone, cor, suave)
            card.grid(row=posicao // 4, column=posicao % 4, sticky="nsew", padx=5, pady=5)
            self._kpis[chave] = card

        # --- Card: despesas e retiradas --------------------------------------
        mov = novo_card(area)
        mov.grid(row=2, column=0, columnspan=2, sticky="nsew", padx=5, pady=(10, 5))
        mov.grid_columnconfigure(0, weight=1)
        titulo_card(mov, f"{ICONES['remover']}  Despesas e retiradas")
        self._tipo_mov = criar_seletor(mov, list(TIPOS_MOVIMENTACAO.values()), CORES["perigo"],
                                       inicial="Despesa")
        self._tipo_mov.grid(row=1, column=0, columnspan=2, sticky="ew", padx=18)
        self._descricao = campo_texto(mov, "Descrição (ex.: compra de gelo, sangria para o cofre)")
        self._descricao.grid(row=2, column=0, sticky="ew", padx=(18, 8), pady=10)
        self._valor_mov = CampoDinheiro(mov, width=120)
        self._valor_mov.grid(row=2, column=1, sticky="e", padx=(0, 18), pady=10)
        self._msg_mov = MensagemFeedback(mov)
        self._msg_mov.grid(row=3, column=0, columnspan=2, sticky="ew", padx=18)
        BotaoModerno(mov, "Registrar movimentação", ICONES["adicionar"], self._registrar_movimentacao,
                     cor=CORES["perigo"], cor_hover=CORES["perigo_hover"]
                     ).grid(row=4, column=0, columnspan=2, sticky="ew", padx=18, pady=(6, 10))
        self._lista_mov = ctk.CTkLabel(mov, text="", font=FONTES["pequeno"], justify="left",
                                       anchor="w", text_color=CORES["texto_secundario"])
        self._lista_mov.grid(row=5, column=0, columnspan=2, sticky="ew", padx=18, pady=(0, 16))

        # --- Card: encerramento ------------------------------------------------
        enc = novo_card(area)
        enc.grid(row=2, column=2, columnspan=2, sticky="nsew", padx=5, pady=(10, 5))
        enc.grid_columnconfigure(0, weight=1)
        titulo_card(enc, f"{ICONES['pronto']}  Encerramento do caixa")
        # Prazo do fechamento automático (ex.: "Fecha sozinho às 01:30 de 13/12").
        self._prazo = ctk.CTkLabel(enc, text="", font=FONTES["pequeno"], anchor="w", justify="left",
                                   text_color=CORES["texto_secundario"], wraplength=420)
        self._prazo.grid(row=1, column=0, sticky="ew", padx=18, pady=(0, 8))
        # A conta do valor esperado, passo a passo, em uma grade alinhada.
        conta = ctk.CTkFrame(enc, fg_color=CORES["fundo_painel"], corner_radius=RAIO_BOTAO)
        conta.grid(row=2, column=0, sticky="ew", padx=18)
        conta.grid_columnconfigure(1, weight=1)
        self._conta: dict[str, ctk.CTkLabel] = {}
        passos = [("", "Valor inicial"), ("+", "Vendas em dinheiro"), ("−", "Despesas"),
                  ("−", "Retiradas"), ("=", "Esperado na gaveta")]
        for linha, (sinal, nome) in enumerate(passos):
            negrito = sinal == "="
            fonte = FONTES["botao"] if negrito else FONTES["texto"]
            cor = CORES["texto"] if negrito else CORES["texto_secundario"]
            ctk.CTkLabel(conta, text=sinal, width=18, font=fonte, text_color=cor
                         ).grid(row=linha, column=0, padx=(12, 4), pady=(8 if linha == 0 else 1, 8 if negrito else 1))
            ctk.CTkLabel(conta, text=nome, font=fonte, text_color=cor, anchor="w"
                         ).grid(row=linha, column=1, sticky="w")
            valor = ctk.CTkLabel(conta, text="", font=fonte, text_color=cor, anchor="e")
            valor.grid(row=linha, column=2, sticky="e", padx=(8, 14))
            self._conta[nome] = valor
        rotulo_campo(enc, "Valor contado fisicamente na gaveta (R$)", 3)
        self._contado = CampoDinheiro(enc)
        self._contado.grid(row=4, column=0, sticky="ew", padx=18)
        # A diferença é recalculada a cada tecla (prévia antes de fechar).
        self._contado.bind("<KeyRelease>", lambda _e: self._atualizar_previa())
        self._previa = ctk.CTkLabel(enc, text="", font=FONTES["botao"], anchor="w")
        self._previa.grid(row=5, column=0, sticky="ew", padx=18, pady=(8, 0))
        rotulo_campo(enc, "Responsável pelo fechamento (opcional)", 6)
        self._resp_fechamento = campo_texto(enc, "Nome de quem está fechando o caixa")
        self._resp_fechamento.grid(row=7, column=0, sticky="ew", padx=18)
        # Pedidos ainda em andamento: não são apagados, mas o responsável é avisado.
        self._pendencias = ctk.CTkLabel(enc, text="", font=FONTES["pequeno"], anchor="w",
                                        justify="left", wraplength=420)
        self._pendencias.grid(row=8, column=0, sticky="ew", padx=18, pady=(8, 0))
        self._msg_fechar = MensagemFeedback(enc)
        self._msg_fechar.grid(row=9, column=0, sticky="ew", padx=18, pady=(4, 0))
        BotaoModerno(enc, "Fechar caixa agora", ICONES["pronto"], self._fechar_caixa
                     ).grid(row=10, column=0, sticky="ew", padx=18, pady=(6, 18))
        # --- Card: produtos vendidos por categoria -----------------------------
        self._categorias = GraficoRanking(area, f"{ICONES['produtos']}  Produtos vendidos por categoria",
                                          "Itens dos pedidos pagos neste caixa",
                                          texto_vazio="Nenhum produto vendido neste caixa ainda.")
        self._categorias.grid(row=3, column=0, columnspan=4, sticky="nsew", padx=5, pady=(5, 5))
        return area

    # ======================================================================
    # Montagem: numeração automática dos pedidos
    # ======================================================================
    def _montar_numeracao(self, master) -> None:
        card = novo_card(master)
        card.grid(row=1, column=0, sticky="ew", padx=5, pady=(14, 5))
        card.grid_columnconfigure(0, weight=1)
        titulo_card(card, "#  Numeração dos pedidos")
        self._numeracao_texto = ctk.CTkLabel(card, text="", font=FONTES["texto"], anchor="w",
                                             justify="left", text_color=CORES["texto_secundario"])
        self._numeracao_texto.grid(row=1, column=0, sticky="ew", padx=18)
        # Barra: quanto da sequência 0001–9999 já foi usado.
        self._numeracao_barra = ctk.CTkProgressBar(card, height=10, corner_radius=5,
                                                   fg_color=CORES["fundo_painel"],
                                                   progress_color=CORES["azul"])
        self._numeracao_barra.grid(row=2, column=0, sticky="ew", padx=18, pady=(10, 4))
        self._numeracao_legenda = ctk.CTkLabel(card, text="", font=FONTES["pequeno"], anchor="w",
                                               text_color=CORES["texto_apagado"])
        self._numeracao_legenda.grid(row=3, column=0, sticky="ew", padx=18)
        self._msg_numeracao = MensagemFeedback(card)
        self._msg_numeracao.grid(row=4, column=0, sticky="ew", padx=18, pady=(6, 0))
        self._btn_sequencia = BotaoModerno(card, "Iniciar nova sequência (0001)", "#",
                                           self._iniciar_sequencia, cor=CORES["laranja"],
                                           cor_hover=CORES["laranja_hover"], variante="contorno")
        self._btn_sequencia.grid(row=5, column=0, sticky="w", padx=18, pady=(6, 16))

    # ======================================================================
    # Montagem: histórico de fechamentos (tabela + detalhe)
    # ======================================================================
    def _montar_historico(self, aba) -> None:
        aba.grid_columnconfigure(0, weight=1)
        aba.grid_rowconfigure(0, weight=1)
        self._tabela = TabelaEscura(aba, [
            ("expediente", "Expediente", 88, "center"), ("fechamento", "Fechamento", 96, "center"),
            ("tipo", "Tipo", 86, "center"), ("pedidos", "Pedidos", 64, "center"),
            ("vendas", "Vendas", 92, "e"), ("diferenca", "Diferença", 140, "e")],
            ao_selecionar=self._fechamento_selecionado)
        self._tabela.grid(row=0, column=0, sticky="nsew")

        detalhe = ctk.CTkScrollableFrame(aba, width=300, fg_color="transparent",
                                         scrollbar_button_color=CORES["borda"])
        detalhe.grid(row=0, column=1, sticky="nsew", padx=(10, 0))
        detalhe.grid_columnconfigure(0, weight=1)
        self._detalhe = CardResumoFechamento(detalhe, "Detalhes do fechamento")
        self._detalhe.grid(row=0, column=0, sticky="ew")
        ctk.CTkLabel(detalhe, text="Selecione um fechamento na tabela.", font=FONTES["pequeno"],
                     text_color=CORES["texto_apagado"]).grid(row=1, column=0, pady=6)

        # Conferência: só aparece para caixas fechados AUTOMATICAMENTE que
        # ainda não tiveram a gaveta contada.
        self._conferencia = novo_card(detalhe)
        self._conferencia.grid_columnconfigure(0, weight=1)
        titulo_card(self._conferencia, f"{ICONES['caixa']}  Registrar contagem da gaveta")
        ctk.CTkLabel(self._conferencia, text="Este caixa foi fechado automaticamente no fim do\n"
                                             "expediente. Conte o dinheiro e informe o valor.",
                     font=FONTES["pequeno"], text_color=CORES["texto_secundario"], justify="left",
                     anchor="w").grid(row=1, column=0, sticky="ew", padx=18)
        rotulo_campo(self._conferencia, "Valor contado (R$)", 2)
        self._contado_conferencia = CampoDinheiro(self._conferencia)
        self._contado_conferencia.grid(row=3, column=0, sticky="ew", padx=18)
        rotulo_campo(self._conferencia, "Responsável pela contagem (opcional)", 4)
        self._resp_conferencia = campo_texto(self._conferencia, "Nome")
        self._resp_conferencia.grid(row=5, column=0, sticky="ew", padx=18)
        self._msg_conferencia = MensagemFeedback(self._conferencia)
        self._msg_conferencia.grid(row=6, column=0, sticky="ew", padx=18, pady=(6, 0))
        BotaoModerno(self._conferencia, "Registrar contagem", ICONES["pronto"], self._conferir,
                     cor=CORES["laranja"], cor_hover=CORES["laranja_hover"]
                     ).grid(row=7, column=0, sticky="ew", padx=18, pady=(6, 18))

    # ======================================================================
    # Atualização
    # ======================================================================
    def atualizar(self) -> None:
        caixa = self.servicos.caixa
        self._resumo = resumo = caixa.resumo()   # None se o caixa estiver fechado

        if resumo is None:
            self._area_aberto.grid_remove()
            self._area_fechado.grid(row=0, column=0, sticky="nsew")
            historico = caixa.historico_fechamentos(limite=1)
            self._ultimo_fechamento.definir(historico[0] if historico else None)
        else:
            self._area_fechado.grid_remove()
            self._area_aberto.grid(row=0, column=0, sticky="nsew")
            self._preencher_aberto(resumo)

        self._atualizar_horario()
        self._atualizar_numeracao()
        self._preencher_historico()

    def _atualizar_horario(self) -> None:
        """Pílula do cabeçalho e quadro de abertura (dependem do relógio)."""
        situacao = self.servicos.caixa.situacao()
        if self._resumo is None or not situacao.pode_vender:
            # Caixa fechado (ou expediente encerrado): nenhuma mensagem é exibida.
            self._pilula.configure(text="", fg_color="transparent")
        else:
            self._pilula.configure(text=f"  {ICONES['ao_vivo']}  Caixa aberto desde "
                                        f"{formatar_data_hora(self._resumo.aberto_em)}  ·  "
                                        f"fecha às {self._resumo.prazo:%H:%M}  ",
                                   text_color=CORES["verde"], fg_color=CORES["verde_suave"])

        self._hora_abertura.configure(text=f"{formatar_data_hora(situacao.momento)} (automático)")
        if situacao.no_horario:
            self._situacao_horario.configure(
                text=f"{ICONES['pronto']}  Dentro do horário de funcionamento: abertura liberada.",
                text_color=CORES["verde"])
            self._btn_abrir.definir_ativo(True)
        else:
            # Fora do horário: nenhuma mensagem é exibida.
            self._situacao_horario.configure(text="")
            self._btn_abrir.definir_ativo(False)

    def _tick_horario(self) -> None:
        if self.winfo_exists():
            self._atualizar_horario()
            self._id_relogio = self.after(INTERVALO_EXPEDIENTE_MS, self._tick_horario)

    def _preencher_aberto(self, r: ResumoCaixa) -> None:
        k = self._kpis
        k["dinheiro"].definir(formatar_reais(r.total_dinheiro), "Entra na gaveta")
        k["pix"].definir(formatar_reais(r.total_pix), "Não entra na gaveta")
        k["debito"].definir(formatar_reais(r.cartao_debito), "Não entra na gaveta")
        legenda_credito = "Não entra na gaveta"
        if r.cartao_sem_detalhe:
            # Vendas antigas no cartão, registradas antes de existir débito/crédito.
            legenda_credito = f"+ {formatar_reais(r.cartao_sem_detalhe)} em cartão (vendas antigas)"
        k["credito"].definir(formatar_reais(r.cartao_credito), legenda_credito)
        k["vendas"].definir(formatar_reais(r.total_vendas),
                            f"{r.quantidade_vendas} pago(s) · {r.quantidade_pedidos} pedido(s)")
        k["inicial"].definir(formatar_reais(r.valor_inicial),
                             f"Aberto por {r.aberto_por}" if r.aberto_por else "Troco na abertura")
        k["saidas"].definir(formatar_reais(r.total_saidas),
                            f"Despesas {formatar_reais(r.total_despesas)} · "
                            f"Retiradas {formatar_reais(r.total_retiradas)}")
        k["esperado"].definir(formatar_reais(r.valor_esperado), "Inicial + dinheiro − saídas")

        self._prazo.configure(
            text=f"{ICONES['relogio']}  Fechamento automático às {r.prazo:%H:%M} de "
                 f"{r.prazo:%d/%m} (fim do expediente). Você pode fechar antes, se precisar.")

        # Produtos por categoria (só pedidos pagos neste caixa).
        self._categorias.definir([
            LinhaRanking(c.categoria, c.quantidade,
                         f"{c.quantidade} un. · {formatar_reais(c.total)}", COR_GRAFICO_PRODUTOS)
            for c in self.servicos.caixa.produtos_por_categoria(r.id)])

        # Conta explicada passo a passo (didático e útil na conferência).
        for nome, valor in [("Valor inicial", r.valor_inicial), ("Vendas em dinheiro", r.total_dinheiro),
                            ("Despesas", r.total_despesas), ("Retiradas", r.total_retiradas),
                            ("Esperado na gaveta", r.valor_esperado)]:
            self._conta[nome].configure(text=formatar_reais(valor))

        pendencias = self.servicos.caixa.pendencias()
        if pendencias.total:
            self._pendencias.configure(
                text=f"! Pedidos em andamento: {pendencias.descricao()}. Eles NÃO serão apagados "
                     "no fechamento: continuam nas telas para serem preparados e entregues.",
                text_color=CORES["laranja"])
        else:
            self._pendencias.configure(text="Nenhum pedido em andamento.",
                                       text_color=CORES["texto_apagado"])

        movimentacoes = self.servicos.caixa.movimentacoes()
        if movimentacoes:
            linhas = [f"{m.registrado_em:%H:%M}  ·  {TIPOS_MOVIMENTACAO[m.tipo]}  ·  "
                      f"{m.descricao}  ·  {formatar_reais(m.valor)}" for m in movimentacoes[:8]]
            if len(movimentacoes) > 8:
                linhas.append(f"… e mais {len(movimentacoes) - 8} anterior(es)")
            self._lista_mov.configure(text="Últimas movimentações:\n" + "\n".join(linhas))
        else:
            self._lista_mov.configure(text="Nenhuma despesa ou retirada registrada neste caixa.")
        self._atualizar_previa()

    def _atualizar_previa(self) -> None:
        """Mostra a diferença enquanto o valor contado é digitado."""
        if self._resumo is None:
            return
        try:
            contado = self._contado.centavos(obrigatorio=False)
        except ValueError:
            contado = None
        if contado is None:
            self._previa.configure(text="Digite o valor contado para ver a diferença.",
                                   text_color=CORES["texto_apagado"])
            return
        texto, cor = descrever_diferenca(contado - self._resumo.valor_esperado)
        self._previa.configure(text=texto, text_color=cor)

    def _atualizar_numeracao(self) -> None:
        """Card "Numeração dos pedidos": sequência atual e quanto já foi usado."""
        n = self.servicos.pedidos.numeracao()
        ultimo = n.ultimo_codigo or "nenhum ainda"
        proximo = self.servicos.pedidos.previsao_proximo_numero()
        self._numeracao_texto.configure(
            text=f"Sequência nº {n.ordem}, iniciada em {formatar_data_hora(n.iniciada_em)}.\n"
                 f"Último número usado: {ultimo}   ·   Próximo pedido: {proximo or '—'}")
        self._numeracao_barra.set(n.ultimo_numero / NUMERO_MAXIMO_PEDIDO)
        maximo = formatar_numero(NUMERO_MAXIMO_PEDIDO)
        if n.esgotada:
            cor, legenda = CORES["perigo"], (f"Sequência ESGOTADA ({maximo}): novos pedidos estão "
                                             "bloqueados até iniciar uma nova sequência.")
        elif n.perto_do_fim:
            cor, legenda = CORES["laranja"], f"Atenção: restam só {n.restantes} números (até {maximo})."
        else:
            cor, legenda = CORES["azul"], (f"Restam {n.restantes} números (até {maximo}). Os números "
                                           "nunca se repetem, nem os de pedidos cancelados.")
        self._numeracao_barra.configure(progress_color=cor)
        self._numeracao_legenda.configure(text=legenda, text_color=cor if cor != CORES["azul"]
                                          else CORES["texto_apagado"])
        self._btn_sequencia.definir_ativo(n.esgotada)

    def _preencher_historico(self) -> None:
        linhas = []
        for r in self.servicos.caixa.historico_fechamentos():
            # Só os caixas COM diferença ganham cor (falta = vermelho, sobra =
            # amarelo); os aguardando conferência ficam laranja.
            # A palavra "falta"/"sobra" acompanha a cor (a informação não
            # depende só da cor).
            if r.diferenca is None:
                tag, texto_dif = "aguardando_pagamento", "A conferir"
            elif r.diferenca < 0:
                tag, texto_dif = "negativo", f"{formatar_reais(r.diferenca)} (falta)"
            elif r.diferenca > 0:
                tag, texto_dif = "sobra", f"{formatar_reais(r.diferenca)} (sobra)"
            else:
                tag, texto_dif = "", formatar_reais(0)
            linhas.append((str(r.id), (
                formatar_data(r.expediente), r.fechado_em.strftime("%d/%m %H:%M"),
                TIPOS_FECHAMENTO.get(r.tipo_fechamento, "Manual"), str(r.quantidade_pedidos),
                formatar_reais(r.total_vendas), texto_dif), (tag,) if tag else ()))
        self._tabela.definir_linhas(linhas)
        self._fechamento_selecionado(self._tabela.selecionado())

    def _fechamento_selecionado(self, caixa_id: Optional[str]) -> None:
        resumo = self.servicos.caixa.resumo(int(caixa_id)) if caixa_id else None
        self._detalhe.definir(resumo)
        if resumo is not None and resumo.aguardando_conferencia:
            self._conferencia.grid(row=2, column=0, sticky="ew", pady=(10, 0))
        else:
            self._conferencia.grid_remove()

    # ======================================================================
    # Ações
    # ======================================================================
    def _abrir_caixa(self) -> None:
        try:
            # Valor inicial pode ser zero (caixa sem troco): campo vazio = R$ 0,00.
            valor = self._valor_inicial.centavos(obrigatorio=False) or 0
            self.servicos.caixa.abrir(valor, self._resp_abertura.get())
        except (ValueError, ErroNegocio) as erro:
            self._msg_abrir.mostrar(str(erro), "erro")
        except Exception:
            log.exception("Erro inesperado ao abrir o caixa.")
            self._msg_abrir.mostrar("Erro inesperado ao abrir o caixa.", "erro")
        else:
            self._valor_inicial.limpar()
            self._resp_abertura.delete(0, "end")

    def _registrar_movimentacao(self) -> None:
        tipo = next(k for k, v in TIPOS_MOVIMENTACAO.items() if v == self._tipo_mov.get())
        try:
            valor = self._valor_mov.centavos()
            self.servicos.caixa.registrar_movimentacao(tipo, self._descricao.get(), valor)
        except (ValueError, ErroNegocio) as erro:
            self._msg_mov.mostrar(str(erro), "erro")
        except Exception:
            log.exception("Erro inesperado ao registrar movimentação.")
            self._msg_mov.mostrar("Erro inesperado ao registrar a movimentação.", "erro")
        else:
            self._descricao.delete(0, "end")
            self._valor_mov.limpar()
            self._msg_mov.mostrar(f"{TIPOS_MOVIMENTACAO[tipo]} registrada.", "sucesso")

    def _fechar_caixa(self) -> None:
        """Fechamento MANUAL (antes ou depois de 01:30, a critério do responsável)."""
        if self._resumo is None:
            return
        try:
            contado = self._contado.centavos()
        except ValueError as erro:
            self._msg_fechar.mostrar(f"Valor contado: {erro}", "erro")
            return
        responsavel = self._resp_fechamento.get().strip()
        if len(responsavel) > TAMANHO_MAX_RESPONSAVEL:
            self._msg_fechar.mostrar(f"Responsável: no máximo {TAMANHO_MAX_RESPONSAVEL} caracteres.", "erro")
            return
        texto, _cor = descrever_diferenca(contado - self._resumo.valor_esperado)
        pendencias = self.servicos.caixa.pendencias()
        aviso_pendencias = ""
        if pendencias.total:
            aviso_pendencias = (f"\n\nATENÇÃO: há pedidos em andamento ({pendencias.descricao()}). "
                                "Eles NÃO serão apagados e continuam nas telas.")
        antecipado = ""
        if agora() < self._resumo.prazo:
            antecipado = f"\nO expediente iria até as {self._resumo.prazo:%H:%M}."
        confirmado = DialogoConfirmacao(
            self, "Fechar o caixa",
            f"Esperado na gaveta: {formatar_reais(self._resumo.valor_esperado)}\n"
            f"Valor contado: {formatar_reais(contado)}\n{texto}.{antecipado}{aviso_pendencias}\n\n"
            "Depois de fechado, o caixa não pode ser reaberto e os totais ficam registrados "
            "no histórico. Deseja continuar?",
            texto_confirmar="Fechar caixa", perigo=bool(pendencias.total)).exibir()
        if not confirmado:
            return
        try:
            self.servicos.caixa.fechar(contado, responsavel)
        except ErroNegocio as erro:
            self._msg_fechar.mostrar(str(erro), "erro")
        except Exception:
            log.exception("Erro inesperado ao fechar o caixa.")
            self._msg_fechar.mostrar("Erro inesperado ao fechar o caixa.", "erro")
        else:
            self._contado.limpar()
            self._resp_fechamento.delete(0, "end")
            # Após fechar, a tela mostra o formulário de abertura e o resumo
            # do fechamento recém-feito (via atualização automática).
            self._msg_abrir.mostrar("Caixa fechado com sucesso. Confira o resumo ao lado.", "sucesso")

    def _conferir(self) -> None:
        """Registra o valor contado de um caixa fechado automaticamente."""
        caixa_id = self._tabela.selecionado()
        if not caixa_id:
            return
        try:
            contado = self._contado_conferencia.centavos()
            resumo = self.servicos.caixa.conferir(int(caixa_id), contado, self._resp_conferencia.get())
        except (ValueError, ErroNegocio) as erro:
            self._msg_conferencia.mostrar(str(erro), "erro")
        except Exception:
            log.exception("Erro inesperado ao conferir o caixa.")
            self._msg_conferencia.mostrar("Erro inesperado ao registrar a contagem.", "erro")
        else:
            self._contado_conferencia.limpar()
            self._resp_conferencia.delete(0, "end")
            texto, _cor = descrever_diferenca(resumo.diferenca)
            log.info("Contagem registrada para o caixa %s: %s", caixa_id, texto)

    def _iniciar_sequencia(self) -> None:
        confirmado = DialogoConfirmacao(
            self, "Nova sequência de numeração",
            f"A numeração chegou a {formatar_numero(NUMERO_MAXIMO_PEDIDO)}. Iniciar uma nova sequência "
            "faz os próximos pedidos começarem em 0001.\n\nOs pedidos antigos continuam no histórico "
            "com os seus números. Deseja continuar?", texto_confirmar="Iniciar").exibir()
        if not confirmado:
            return
        try:
            self.servicos.pedidos.iniciar_nova_sequencia()
        except ErroNegocio as erro:
            self._msg_numeracao.mostrar(str(erro), "erro")
        else:
            self._msg_numeracao.mostrar("Nova sequência iniciada: o próximo pedido será o 0001.", "sucesso")

    def desligar(self) -> None:
        if self._id_relogio:
            self.after_cancel(self._id_relogio)
            self._id_relogio = None
        self.servicos.pedidos.cancelar_inscricao(self._atualizar_numeracao)
