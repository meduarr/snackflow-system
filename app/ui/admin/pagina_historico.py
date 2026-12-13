"""
pagina_historico.py — 10.2 Histórico de Pedidos.

Lista TODOS os pedidos já feitos (inclusive finalizados e cancelados), do
mais recente para o mais antigo, com:
    • busca pelo número (parcial: "25" encontra 0025 e 2501);
    • filtro por data (e a contagem de pedidos daquele dia);
    • filtro por status;
    • painel de detalhes com os PRODUTOS vendidos (quantidade, preço
      unitário praticado na venda e subtotal), o pagamento (com valor
      recebido e troco, no dinheiro) e a linha do tempo de status;
    • botão "Registrar pagamento" para pedidos que ainda não foram pagos.

Pedidos antigos, registrados antes do cardápio, não têm produtos: para eles
o painel mostra só o valor.

Lembrete: remover um pedido da tela principal só muda o status para
"finalizado" — ele nunca é apagado do banco, por isso continua aqui.
"""

from __future__ import annotations

import logging
from datetime import date
from typing import Optional

import customtkinter as ctk

from app.config import CORES, DIGITOS_PEDIDO, FONTES, ICONES, RAIO_BORDA, RAIO_BOTAO
from app.erros import ErroNegocio
from app.pedidos import (NOMES_STATUS, STATUS_AGUARDANDO, STATUS_CANCELADO, STATUS_FINALIZADO,
                         STATUS_PREPARANDO, STATUS_PRONTO, MODALIDADES, descrever_forma)
from app.relatorios import RegistroHistorico
from app.ui.admin.comum import CampoData, PaginaAdmin
from app.ui.componentes import BotaoModerno, MensagemFeedback
from app.ui.dialogos import DialogoPagamento, criar_menu_opcoes
from app.ui.tabela import TabelaEscura
from app.utilidades import formatar_data, formatar_preco, formatar_reais

log = logging.getLogger(__name__)

LIMITE_REGISTROS = 1000   # Máximo de linhas exibidas de uma vez (mantém a tela rápida)

# Opção do filtro → status gravado no banco (None = todos).
FILTRO_STATUS = {
    "Todos os status": None,
    "Aguardando pagamento": STATUS_AGUARDANDO,
    "Em preparação": STATUS_PREPARANDO,
    "Pronto": STATUS_PRONTO,
    "Finalizado": STATUS_FINALIZADO,
    "Cancelado": STATUS_CANCELADO,
}
# Na tabela, o status "aguardando pagamento" aparece abreviado (coluna estreita).
NOMES_CURTOS_STATUS = {STATUS_AGUARDANDO: "A pagar"}
# Cor de cada status no painel de detalhes: (texto, fundo)
CORES_STATUS = {
    STATUS_AGUARDANDO: (CORES["laranja"], CORES["laranja_suave"]),
    STATUS_PREPARANDO: (CORES["azul"], CORES["azul_suave"]),
    STATUS_PRONTO: (CORES["verde"], CORES["verde_suave"]),
    STATUS_FINALIZADO: (CORES["texto_secundario"], CORES["borda"]),
    STATUS_CANCELADO: (CORES["perigo"], CORES["perigo_suave"]),
}


def descrever_pagamento(r: RegistroHistorico) -> str:
    """Texto da coluna Pagamento: "PIX", "Cartão de débito", "Estornado (PIX)" ou "—"."""
    if r.forma_pagamento is None:
        return "—" if r.status == STATUS_CANCELADO or r.valor is None else "Não pago"
    nome = descrever_forma(r.forma_pagamento, r.tipo_cartao)
    return f"Estornado ({nome})" if r.estornada else nome


class PaginaHistorico(PaginaAdmin):
    def __init__(self, master, servicos):
        super().__init__(master, servicos)
        self.grid_rowconfigure(3, weight=1)
        self._registros: dict[str, RegistroHistorico] = {}   # id (texto) → registro
        self._id_busca: Optional[str] = None                  # Agendamento da busca "ao digitar"
        self._dia: Optional[date] = None                      # Filtro de data aplicado

        direita = self.montar_cabecalho("Histórico de Pedidos",
                                        "Consulte todos os pedidos já realizados",
                                        ICONES["historico"])
        BotaoModerno(direita, "Limpar filtros", ICONES["fechar"], self._limpar_filtros,
                     cor=CORES["texto_secundario"], variante="contorno", height=38).pack()

        self._montar_filtros()

        # Linha de informações (quantidade de registros e de pedidos no dia).
        self._info = ctk.CTkLabel(self, text="", font=FONTES["pequeno"],
                                  text_color=CORES["texto_secundario"], anchor="w")
        self._info.grid(row=2, column=0, sticky="ew", padx=4, pady=(8, 6))

        corpo = ctk.CTkFrame(self, fg_color="transparent")
        corpo.grid(row=3, column=0, sticky="nsew")
        corpo.grid_columnconfigure(0, weight=1)
        corpo.grid_rowconfigure(0, weight=1)

        self._tabela = TabelaEscura(
            corpo,
            [("numero", "Pedido", 58, "center"), ("data", "Data", 86, "center"),
             ("hora", "Hora", 52, "center"), ("status", "Status", 100, "w"),
             ("itens", "Produtos", 150, "w"), ("valor", "Valor", 82, "e"),
             ("pagamento", "Pagamento", 110, "w")],
            ao_selecionar=self._mostrar_detalhes)
        self._tabela.grid(row=0, column=0, sticky="nsew", padx=(0, 12))

        self._montar_detalhes(corpo)

    # ======================================================================
    # Montagem
    # ======================================================================
    def _montar_filtros(self) -> None:
        card = ctk.CTkFrame(self, fg_color=CORES["card"], corner_radius=RAIO_BORDA,
                            border_width=1, border_color=CORES["borda"])
        card.grid(row=1, column=0, sticky="ew")

        # Busca pelo número: aceita só dígitos (até 4), como no cadastro.
        validar = (self.register(self._validar_busca), "%P")
        self._busca = ctk.CTkEntry(card, width=120, height=38, corner_radius=RAIO_BOTAO,
                                   placeholder_text="Nº do pedido", validate="key",
                                   validatecommand=validar, font=FONTES["texto"],
                                   fg_color=CORES["campo"], border_color=CORES["borda"],
                                   border_width=1, text_color=CORES["texto"],
                                   placeholder_text_color=CORES["texto_apagado"])
        ctk.CTkLabel(card, text=ICONES["buscar"], font=FONTES["icone"],
                     text_color=CORES["texto_secundario"]).pack(side="left", padx=(16, 6), pady=12)
        self._busca.pack(side="left", pady=12)
        # <KeyRelease>: a busca acontece enquanto se digita (com um pequeno
        # atraso, para não consultar o banco a cada tecla).
        self._busca.bind("<KeyRelease>", self._agendar_busca)

        ctk.CTkLabel(card, text="Data", font=FONTES["pequeno"],
                     text_color=CORES["texto_secundario"]).pack(side="left", padx=(18, 6))
        self._campo_data = CampoData(card)
        self._campo_data.pack(side="left")
        self._campo_data.bind("<Return>", lambda _e: self._aplicar_data())
        BotaoModerno(card, "Filtrar", ICONES["buscar"], self._aplicar_data, height=38, width=96
                     ).pack(side="left", padx=(6, 0))
        BotaoModerno(card, "Hoje", ICONES["relogio"], self._filtrar_hoje, height=38, width=86,
                     variante="contorno").pack(side="left", padx=(6, 0))

        # Menu suspenso: são 6 opções, que não caberiam lado a lado.
        self._status = criar_menu_opcoes(card, list(FILTRO_STATUS), comando=lambda _v: self.atualizar(),
                                         largura=170, inicial="Todos os status")
        self._status.pack(side="right", padx=16)

    def _montar_detalhes(self, master) -> None:
        """Painel lateral com os dados do pedido selecionado."""
        painel = ctk.CTkFrame(master, width=310, fg_color=CORES["card"], corner_radius=RAIO_BORDA,
                              border_width=1, border_color=CORES["borda"])
        painel.grid(row=0, column=1, sticky="ns")
        painel.grid_propagate(False)        # Mantém a largura fixa de 310 px
        painel.grid_columnconfigure(0, weight=1)
        painel.grid_rowconfigure(2, weight=1)
        # O conteúdo do painel rola: um pedido pode ter muitos produtos.
        topo = painel
        painel = ctk.CTkScrollableFrame(topo, fg_color="transparent",
                                        scrollbar_button_color=CORES["borda"])
        painel.grid(row=0, column=0, rowspan=3, sticky="nsew", padx=2, pady=(4, 0))
        painel.grid_columnconfigure(0, weight=1)

        self._det_titulo = ctk.CTkLabel(painel, text="Selecione um pedido", font=FONTES["secao"],
                                        text_color=CORES["texto"], anchor="w")
        self._det_titulo.grid(row=0, column=0, sticky="ew", padx=18, pady=(16, 4))
        self._det_status = ctk.CTkLabel(painel, text="", font=FONTES["pilula"], height=24,
                                        corner_radius=8, fg_color="transparent")
        self._det_status.grid(row=1, column=0, sticky="w", padx=18)
        # Dados em uma pequena grade: rótulo à esquerda, valor à direita.
        # (Alinhar com espaços não funciona: nas fontes proporcionais cada
        # letra tem uma largura diferente.)
        grade = ctk.CTkFrame(painel, fg_color="transparent")
        grade.grid(row=2, column=0, sticky="ew", padx=18, pady=(10, 6))
        grade.grid_columnconfigure(1, weight=1)
        self._det_campos: dict[str, ctk.CTkLabel] = {}
        for linha, nome in enumerate(["Data", "Horário", "Total", "Pagamento"]):
            ctk.CTkLabel(grade, text=nome, font=FONTES["pequeno"], text_color=CORES["texto_apagado"],
                         anchor="nw").grid(row=linha, column=0, sticky="nw", pady=2, padx=(0, 12))
            valor = ctk.CTkLabel(grade, text="—", font=FONTES["texto"], text_color=CORES["texto"],
                                 anchor="w", justify="left", wraplength=165)
            valor.grid(row=linha, column=1, sticky="w", pady=2)
            self._det_campos[nome] = valor
        # Produtos comprados: uma grade "quantidade × nome ... subtotal".
        ctk.CTkLabel(painel, text="Produtos", font=FONTES["botao"], text_color=CORES["texto"],
                     anchor="w").grid(row=3, column=0, sticky="ew", padx=18, pady=(8, 2))
        self._det_itens = ctk.CTkFrame(painel, fg_color=CORES["fundo_painel"], corner_radius=RAIO_BOTAO)
        self._det_itens.grid(row=4, column=0, sticky="ew", padx=14)
        self._det_itens.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(painel, text="Linha do tempo", font=FONTES["botao"], text_color=CORES["texto"],
                     anchor="w").grid(row=5, column=0, sticky="ew", padx=18, pady=(10, 2))
        self._det_eventos = ctk.CTkLabel(painel, text="—", font=FONTES["pequeno"], justify="left",
                                         anchor="nw", text_color=CORES["texto_secundario"],
                                         wraplength=260)
        self._det_eventos.grid(row=6, column=0, sticky="new", padx=18, pady=(0, 8))

        # Mensagem e botão ficam FORA da rolagem, sempre visíveis no rodapé.
        self._mensagem = MensagemFeedback(topo)
        self._mensagem.configure(wraplength=260)
        self._mensagem.grid(row=3, column=0, sticky="ew", padx=12, pady=(6, 4))
        self._btn_pagamento = BotaoModerno(topo, "Registrar pagamento", ICONES["pagamento"],
                                           self._registrar_pagamento, cor=CORES["verde"],
                                           cor_hover=CORES["verde_hover"])
        self._btn_pagamento.grid(row=4, column=0, sticky="ew", padx=16, pady=(4, 16))
        self._btn_pagamento.definir_ativo(False)

    # ======================================================================
    # Filtros
    # ======================================================================
    @staticmethod
    def _validar_busca(proposto: str) -> bool:
        """Mesma regra do cadastro: só algarismos de 0 a 9, no máximo 4.
        O placeholder (texto cinza de exemplo) também precisa ser aceito."""
        if proposto == "Nº do pedido":
            return True
        return len(proposto) <= DIGITOS_PEDIDO and all(c in "0123456789" for c in proposto)

    def _agendar_busca(self, _evento=None) -> None:
        # "Debounce": cada tecla cancela a busca anterior e agenda uma nova
        # para daqui a 250 ms. A consulta só roda quando a pessoa para de digitar.
        if self._id_busca:
            self.after_cancel(self._id_busca)
        self._id_busca = self.after(250, self.atualizar)

    def _aplicar_data(self) -> None:
        try:
            self._dia = self._campo_data.data()     # None se o campo estiver vazio
        except ValueError as erro:
            self._mensagem.mostrar(str(erro), "erro")
            return
        self.atualizar()

    def _filtrar_hoje(self) -> None:
        self._campo_data.definir(date.today())
        self._aplicar_data()

    def _limpar_filtros(self) -> None:
        self._busca.delete(0, "end")
        self._campo_data.definir(None)
        self._dia = None
        self._status.set("Todos os status")
        self.atualizar()

    # ======================================================================
    # Atualização
    # ======================================================================
    def atualizar(self) -> None:
        self._id_busca = None
        numero = self._busca.get().strip() or None
        status = FILTRO_STATUS[self._status.get()]
        registros = self.servicos.relatorios.historico(numero=numero, dia=self._dia,
                                                       status=status, limite=LIMITE_REGISTROS)
        self._registros = {str(r.id): r for r in registros}

        linhas = []
        for r in registros:
            # A tag colore a linha conforme o status (cores definidas em tabela.py).
            tags = (r.status,) if r.status != STATUS_FINALIZADO else ()
            produtos = r.resumo_itens or "— (pedido antigo, sem produtos)"
            linhas.append((str(r.id), (
                r.numero, formatar_data(r.criado_em), r.criado_em.strftime("%H:%M"),
                NOMES_CURTOS_STATUS.get(r.status, NOMES_STATUS[r.status]), produtos,
                formatar_reais(r.valor), descrever_pagamento(r)), tags))
        self._tabela.definir_linhas(linhas)

        # Texto de informações: total encontrado + quantidade de pedidos no dia.
        dia = self._dia or date.today()
        no_dia = self.servicos.relatorios.contar_pedidos_no_dia(dia)
        rotulo_dia = formatar_data(dia) if self._dia else f"hoje ({formatar_data(dia)})"
        texto = (f"{len(registros)} registro(s) encontrado(s)  ·  "
                 f"{no_dia} pedido(s) realizado(s) em {rotulo_dia}")
        if len(registros) == LIMITE_REGISTROS:
            texto += f"  ·  exibindo os {LIMITE_REGISTROS} mais recentes — use os filtros para refinar"
        self._info.configure(text=texto)
        self._mostrar_detalhes(self._tabela.selecionado())

    def _mostrar_detalhes(self, iid: Optional[str]) -> None:
        r = self._registros.get(iid) if iid else None
        if r is None:
            self._det_titulo.configure(text="Selecione um pedido")
            self._det_status.configure(text="", fg_color="transparent")
            for campo in self._det_campos.values():
                campo.configure(text="—")
            self._det_eventos.configure(text="Clique em uma linha da tabela.")
            self._mostrar_itens([])
            self._btn_pagamento.definir_ativo(False)
            return

        cor, fundo = CORES_STATUS[r.status]
        self._det_titulo.configure(text=f"Pedido {r.numero}")
        self._det_status.configure(text=f"  {NOMES_STATUS[r.status].upper()}  ", text_color=cor,
                                   fg_color=fundo)

        venda = self.servicos.relatorios.venda_do_pedido(r.id)
        if venda is None:
            pagamento = "não pago" if r.status != STATUS_CANCELADO else "—"
        else:
            pagamento = f"{descrever_forma(venda.forma, venda.tipo_cartao)} em {venda.registrado_em:%d/%m %H:%M}"
            if venda.troco is not None:
                pagamento += (f"\nrecebido {formatar_reais(venda.valor_recebido)} · "
                              f"troco {formatar_reais(venda.troco)}")
            if venda.estornada:
                pagamento += f"\nestornado em {venda.estornada_em:%d/%m %H:%M}"
        c = self._det_campos
        c["Data"].configure(text=formatar_data(r.criado_em))
        c["Horário"].configure(text=f"{r.criado_em:%H:%M:%S}")
        c["Total"].configure(text=formatar_reais(r.valor, vazio="não informado"))
        c["Pagamento"].configure(text=pagamento)
        self._mostrar_itens(self.servicos.relatorios.itens_do_pedido(r.id))

        # Linha do tempo: um evento por linha, com horário e observação.
        linhas = []
        for e in self.servicos.relatorios.eventos(r.id):
            texto = f"{e.momento:%d/%m %H:%M}  ·  {NOMES_STATUS[e.status_novo]}"
            if e.observacao:
                # Cancelamento: o motivo; pagamento/registro: o detalhe gravado.
                rotulo = "motivo" if e.status_novo == STATUS_CANCELADO else "detalhe"
                texto += f"\n        {rotulo}: {e.observacao}"
            linhas.append(texto)
        self._det_eventos.configure(text="\n".join(linhas) or "—")

        # Pagamento só para pedidos não cancelados e ainda sem venda.
        self._btn_pagamento.definir_ativo(r.status != STATUS_CANCELADO and venda is None)

    def _mostrar_itens(self, itens) -> None:
        """Preenche a grade de produtos do painel de detalhes."""
        for widget in self._det_itens.winfo_children():
            widget.destroy()
        if not itens:
            ctk.CTkLabel(self._det_itens, text="Sem produtos registrados.", font=FONTES["pequeno"],
                         text_color=CORES["texto_apagado"], anchor="w"
                         ).grid(row=0, column=0, sticky="w", padx=12, pady=8)
            return
        for linha, item in enumerate(itens):
            primeira = 8 if linha == 0 else 2
            ultima = 8 if linha == len(itens) - 1 else 2
            ctk.CTkLabel(self._det_itens, text=f"{item.quantidade}× {item.nome}", font=FONTES["pequeno"],
                         text_color=CORES["texto"], anchor="w", justify="left", wraplength=180
                         ).grid(row=linha * 2, column=0, sticky="w", padx=(12, 6), pady=(primeira, 0))
            # Preço unitário PRATICADO NA VENDA (não o preço atual do cardápio).
            # Preço 0 = molho gratuito: aparece como "Grátis" (não foi cobrado).
            gratis = item.preco_unitario == 0
            ctk.CTkLabel(self._det_itens, text="Gratuito" if gratis else f"{formatar_reais(item.preco_unitario)} cada",
                         font=FONTES["pequeno"], anchor="w",
                         text_color=CORES["verde"] if gratis else CORES["texto_apagado"]
                         ).grid(row=linha * 2 + 1, column=0, sticky="w", padx=(12, 6), pady=(0, ultima))
            ctk.CTkLabel(self._det_itens, text=formatar_preco(item.subtotal), font=FONTES["pequeno"],
                         text_color=CORES["verde"] if gratis else CORES["texto"], anchor="e"
                         ).grid(row=linha * 2, column=1, rowspan=2, sticky="e", padx=(6, 12))

    # ======================================================================
    # Ações
    # ======================================================================
    def _registrar_pagamento(self) -> None:
        iid = self._tabela.selecionado()
        r = self._registros.get(iid) if iid else None
        if r is None:
            return
        itens = self.servicos.relatorios.itens_do_pedido(r.id)
        # Pedidos com produtos têm o total calculado; os antigos, sem produtos,
        # permitem digitar o valor.
        resposta = DialogoPagamento(self, r.numero, r.valor, itens, valor_editavel=not itens).exibir()
        if resposta is None:          # Clicou em "Voltar"
            return
        modalidade, recebido, valor = resposta
        try:
            resultado = self.servicos.pedidos.registrar_pagamento(r.id, modalidade, recebido, valor)
        except ErroNegocio as erro:
            self._mensagem.mostrar(str(erro), "erro")
        except Exception:
            log.exception("Erro inesperado ao registrar pagamento pelo histórico.")
            self._mensagem.mostrar("Erro inesperado ao registrar o pagamento.", "erro")
        else:
            # Os avisos do gerenciador já fazem a tabela se atualizar sozinha.
            texto = f"Pagamento do pedido {r.numero} registrado ({MODALIDADES[modalidade]})."
            if resultado.troco:
                texto += f" Troco: {formatar_reais(resultado.troco)}."
            self._mensagem.mostrar(texto, "sucesso")
