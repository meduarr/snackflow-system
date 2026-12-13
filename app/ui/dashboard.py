"""
dashboard.py — Janela principal de visualização (o painel que fica à mostra).

Equivale à antiga função `janela_visualizacao()`. Ela é a janela RAIZ do
programa (`ctk.CTk`): se for fechada, o sistema inteiro é encerrado.

Estrutura visual (de cima para baixo):

    ┌─────────────────────────────────────────────────────────────────┐
    │ ✦ Sistema da Lanchonete                    [14:32:05]  [✎ Edição]│  ← cabeçalho
    │   ● Ao vivo · Gerenciamento de pedidos...                        │
    ├────────────────┬────────────────┬────────────────┬───────────────┤
    │ ☰ Total        │ ◔ A pagar      │ ♨ Em preparação│ ✔ Prontos     │  ← indicadores
    ├────────────────┴────────────────┴┬───────────────┴───────────────┤
    │ ♨ Pedidos em preparação (azul)│ ✔ Pedidos prontos (verde)       │  ← colunas
    │  [card] [card]                │  [card]                         │
    └───────────────────────────────┴─────────────────────────────────┘

Abaixo do título, uma linha mostra quando o caixa está aberto (até 01:30).
É também o dashboard que, a cada 30 segundos, pede ao caixa para
conferir se o expediente terminou: às 01:30 o caixa é fechado
AUTOMATICAMENTE e um aviso lista os pedidos que ficaram pendentes (nenhum
pedido é apagado).

Os cards em preparação mostram os PRODUTOS de cada pedido (sem preços: este
painel costuma ficar à vista dos clientes), para a cozinha saber o que preparar.
Pedidos aguardando pagamento ainda não foram para a cozinha: aparecem só no
indicador laranja e na janela de edição.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Optional

import customtkinter as ctk

from app.caixa import ResumoCaixa
from app.config import (CORES, ESPACO, FONTES, ICONES, INTERVALO_EXPEDIENTE_MS, INTERVALO_RELOGIO_MS,
                        INTERVALO_TEMPO_PEDIDOS_MS, JANELA_DASHBOARD, NOME_SISTEMA,
                        RAIO_BORDA, SUBTITULO_SISTEMA)
from app.servicos import Servicos
from app.ui.admin.janela import JanelaAdmin
from app.ui.componentes import (BotaoModerno, CardIndicador, ColunaPedidos,
                                posicionar_janela)
from app.ui.dialogos import DialogoAviso, DialogoSenha
from app.ui.editor import JanelaEdicao
from app.utilidades import data_por_extenso, formatar_data_hora, formatar_reais

log = logging.getLogger(__name__)


class JanelaDashboard(ctk.CTk):
    """Janela raiz: mostra indicadores e os pedidos, atualizando-se sozinha."""

    def __init__(self, servicos: Servicos):
        super().__init__(fg_color=CORES["fundo"])

        # Serviços compartilhados com as outras janelas (pedidos, caixa...).
        self._servicos = servicos
        # Referência ao "cérebro" dos pedidos, compartilhado com a edição.
        self._gerenciador = servicos.pedidos
        # Referências às janelas secundárias (None enquanto não estiverem abertas).
        self._editor: Optional[JanelaEdicao] = None
        self._admin: Optional[JanelaAdmin] = None
        # Ids dos agendamentos `after`, para cancelá-los ao fechar.
        self._id_relogio: Optional[str] = None
        self._id_tempos: Optional[str] = None
        self._id_expediente: Optional[str] = None
        # Controla a "piscada" do indicador ● Ao vivo.
        self._pulso_ligado = True

        self.title(f"{NOME_SISTEMA} — Dashboard")
        posicionar_janela(self, JANELA_DASHBOARD["largura"], JANELA_DASHBOARD["altura"],
                          posicao_x=0.15)
        self.minsize(JANELA_DASHBOARD["min_largura"], JANELA_DASHBOARD["min_altura"])

        # Grade principal: 1 coluna que estica; a linha 2 (pedidos) estica
        # na vertical, enquanto cabeçalho e indicadores mantêm a altura.
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        self._montar_cabecalho()
        self._montar_indicadores()
        self._montar_colunas()

        # COMUNICAÇÃO ENTRE JANELAS: a partir daqui, toda vez que a janela de
        # edição alterar um pedido, o gerenciador chamará `self.atualizar`.
        self._gerenciador.inscrever(self.atualizar)
        self.atualizar()
        # Também ouvimos o caixa, para a linha "Caixa aberto/fechado" mudar na hora.
        self._servicos.caixa.inscrever(self._atualizar_status_caixa)
        self._atualizar_status_caixa()

        # Inicia os "relógios" internos (funções que se reagendam sozinhas).
        self._tick_relogio()
        self._id_tempos = self.after(INTERVALO_TEMPO_PEDIDOS_MS, self._tick_tempos)
        self._id_expediente = self.after(INTERVALO_EXPEDIENTE_MS, self._tick_expediente)

        # Se o caixa foi fechado automaticamente AO INICIAR o programa (ex.: o
        # computador ficou desligado às 01:30), avisa assim que a tela aparecer.
        if self._servicos.caixa.ultimo_fechamento_automatico is not None:
            self.after(900, lambda: self._avisar_fechamento_automatico(
                self._servicos.caixa.ultimo_fechamento_automatico))

        # WM_DELETE_WINDOW = clique no "X" da janela. Trocamos o comportamento
        # padrão pela nossa função, que faz uma limpeza antes de fechar.
        self.protocol("WM_DELETE_WINDOW", self.fechar)

    # ======================================================================
    # Montagem da interface (executada uma única vez)
    # ======================================================================
    def _montar_cabecalho(self) -> None:
        cabecalho = ctk.CTkFrame(self, fg_color="transparent")
        cabecalho.grid(row=0, column=0, sticky="ew", padx=ESPACO + 8, pady=(ESPACO + 4, ESPACO))
        cabecalho.grid_columnconfigure(1, weight=1)

        # Logotipo: símbolo dentro de um quadrado azul arredondado.
        ctk.CTkLabel(cabecalho, text=ICONES["logo"], width=56, height=56, corner_radius=16,
                     fg_color=CORES["azul"], text_color=CORES["texto"],
                     font=FONTES["icone_grande"]).grid(row=0, column=0, rowspan=2, padx=(0, 16))

        ctk.CTkLabel(cabecalho, text=NOME_SISTEMA, font=FONTES["titulo"],
                     text_color=CORES["texto"], anchor="w").grid(row=0, column=1, sticky="sw")

        # Linha do subtítulo: bolinha "ao vivo" + texto.
        linha_sub = ctk.CTkFrame(cabecalho, fg_color="transparent")
        linha_sub.grid(row=1, column=1, sticky="nw")
        self._ponto_ao_vivo = ctk.CTkLabel(linha_sub, text=ICONES["ao_vivo"],
                                           text_color=CORES["verde"], font=FONTES["pequeno"])
        self._ponto_ao_vivo.pack(side="left")
        ctk.CTkLabel(linha_sub, text=" Ao vivo  ·  ", text_color=CORES["verde"],
                     font=FONTES["pequeno"]).pack(side="left")
        ctk.CTkLabel(linha_sub, text=SUBTITULO_SISTEMA, text_color=CORES["texto_secundario"],
                     font=FONTES["subtitulo"]).pack(side="left")
        # Situação do caixa (ex.: "● Caixa aberto — fecha às 01:30"), numa
        # linha própria para não disputar espaço com o relógio.
        self._status_caixa = ctk.CTkLabel(cabecalho, text="", font=FONTES["pequeno"], anchor="w")
        self._status_caixa.grid(row=2, column=1, sticky="w", pady=(2, 0))

        # Relógio: um card pequeno com hora e data, atualizado a cada segundo.
        relogio = ctk.CTkFrame(cabecalho, fg_color=CORES["card"], corner_radius=RAIO_BORDA,
                               border_width=1, border_color=CORES["borda"])
        relogio.grid(row=0, column=2, rowspan=2, padx=(16, 12))
        self._hora = ctk.CTkLabel(relogio, text="--:--:--", font=FONTES["relogio"],
                                  text_color=CORES["texto"])
        self._hora.pack(padx=20, pady=(8, 0))
        self._data = ctk.CTkLabel(relogio, text="", font=FONTES["pequeno"],
                                  text_color=CORES["texto_secundario"])
        self._data.pack(padx=20, pady=(0, 8))

        # Navegação: as DUAS áreas do sistema, cada uma com a sua cor:
        #   • Pedidos (verde): novos pedidos e pedidos em andamento;
        #   • Administração (azul): gestão interna (pede a senha do proprietário).
        BotaoModerno(cabecalho, "Pedidos", ICONES["editar"], self.abrir_editor,
                     cor=CORES["verde"], variante="contorno", height=52
                     ).grid(row=0, column=3, rowspan=2)
        BotaoModerno(cabecalho, "Administração", ICONES["admin"], self.abrir_admin,
                     cor=CORES["azul"], variante="contorno", height=52
                     ).grid(row=0, column=4, rowspan=2, padx=(10, 0))

    def _montar_indicadores(self) -> None:
        area = ctk.CTkFrame(self, fg_color="transparent")
        area.grid(row=1, column=0, sticky="ew", padx=ESPACO, pady=(0, ESPACO))
        # uniform="ind" faz as 4 colunas terem SEMPRE a mesma largura.
        for i in range(4):
            area.grid_columnconfigure(i, weight=1, uniform="ind")

        self._ind_total = CardIndicador(area, "Pedidos em andamento", ICONES["total"],
                                        CORES["texto"], CORES["borda"])
        self._ind_aguardando = CardIndicador(area, "Aguardando pagamento", ICONES["aguardando"],
                                             CORES["laranja"], CORES["laranja_suave"])
        self._ind_preparando = CardIndicador(area, "Em preparação", ICONES["preparando"],
                                             CORES["azul"], CORES["azul_suave"])
        self._ind_prontos = CardIndicador(area, "Prontos para retirada", ICONES["pronto"],
                                          CORES["verde"], CORES["verde_suave"])

        for i, card in enumerate((self._ind_total, self._ind_aguardando, self._ind_preparando,
                                  self._ind_prontos)):
            card.grid(row=0, column=i, sticky="nsew", padx=8)

    def _montar_colunas(self) -> None:
        area = ctk.CTkFrame(self, fg_color="transparent")
        area.grid(row=2, column=0, sticky="nsew", padx=ESPACO, pady=(0, ESPACO))
        area.grid_rowconfigure(0, weight=1)
        area.grid_columnconfigure((0, 1), weight=1, uniform="colunas")

        # As duas áreas usam o MESMO componente, mudando só os parâmetros.
        self._col_preparando = ColunaPedidos(
            area, "Pedidos em preparação", "Pagos · sendo preparados pela cozinha",
            ICONES["preparando"], CORES["azul"], CORES["azul_suave"],
            texto_vazio="Nenhum pedido em preparação no momento.", max_colunas=3)
        self._col_preparando.grid(row=0, column=0, sticky="nsew", padx=8)

        self._col_prontos = ColunaPedidos(
            area, "Pedidos prontos", "Aguardando retirada no balcão",
            ICONES["pronto"], CORES["verde"], CORES["verde_suave"],
            texto_vazio="Nenhum pedido pronto para retirada.", max_colunas=3)
        self._col_prontos.grid(row=0, column=1, sticky="nsew", padx=8)

    # ======================================================================
    # Atualização dos dados (chamada pelo gerenciador a cada mudança)
    # ======================================================================
    def atualizar(self) -> None:
        """Redesenha indicadores e colunas com os dados atuais.

        Este método é o "ouvinte" inscrito no gerenciador. Substitui a antiga
        `atualizar_periodico()`, que rodava a cada 500 ms mesmo sem mudanças:
        agora a tela só trabalha quando algo realmente acontece."""
        g = self._gerenciador
        total = g.total
        self._ind_total.definir_valor(total, total)
        self._ind_aguardando.definir_valor(len(g.aguardando), total)
        self._ind_preparando.definir_valor(len(g.preparando), total)
        self._ind_prontos.definir_valor(len(g.prontos), total)

        self._col_preparando.sincronizar(g.preparando)
        self._col_prontos.sincronizar(g.prontos)

    # ======================================================================
    # Tarefas periódicas (relógio e "há X min")
    # ======================================================================
    # O Tkinter tem um "laço de eventos" (mainloop) que não pode ser travado
    # com `time.sleep`, senão a janela congela. A forma correta de repetir
    # algo é a função se reagendar com `after`, como abaixo.
    def _tick_relogio(self) -> None:
        agora = datetime.now()
        self._hora.configure(text=agora.strftime("%H:%M:%S"))
        self._data.configure(text=data_por_extenso(agora))

        # Faz a bolinha "● Ao vivo" piscar, indicando que o painel está ativo.
        self._pulso_ligado = not self._pulso_ligado
        self._ponto_ao_vivo.configure(
            text_color=CORES["verde"] if self._pulso_ligado else CORES["verde_suave"])

        self._id_relogio = self.after(INTERVALO_RELOGIO_MS, self._tick_relogio)

    def _tick_tempos(self) -> None:
        # Os dados não mudaram, mas o tempo passou: atualiza só os textos.
        self._col_preparando.atualizar_tempos()
        self._col_prontos.atualizar_tempos()
        self._id_tempos = self.after(INTERVALO_TEMPO_PEDIDOS_MS, self._tick_tempos)

    def _atualizar_status_caixa(self) -> None:
        # Só mostra a linha com o caixa ABERTO ("Caixa aberto — fecha às 01:30").
        # Com o caixa fechado ela fica vazia: não há aviso de "fechado".
        situacao = self._servicos.caixa.situacao()
        texto = f"{ICONES['ao_vivo']}  {situacao.motivo}" if situacao.pode_vender else ""
        self._status_caixa.configure(text=texto, text_color=CORES["verde"])

    def _tick_expediente(self) -> None:
        """A cada 30 s: chegou o horário de encerramento (01:30)?
        Se sim, o caixa é fechado automaticamente e o responsável é avisado."""
        try:
            fechado = self._servicos.caixa.verificar_encerramento()
        except Exception:
            # Um erro aqui (ex.: banco ocupado) não pode parar o relógio:
            # registramos e tentamos de novo no próximo tique.
            fechado = None
            log.exception("Erro ao verificar o fim do expediente.")
        self._atualizar_status_caixa()
        self._id_expediente = self.after(INTERVALO_EXPEDIENTE_MS, self._tick_expediente)
        if fechado is not None:
            self._avisar_fechamento_automatico(fechado)

    def _avisar_fechamento_automatico(self, resumo: ResumoCaixa) -> None:
        """Aviso do fechamento automático, com as PENDÊNCIAS (pedidos pagos
        ainda em preparação ou aguardando entrega). Nada foi apagado."""
        if not self.winfo_exists():
            return
        self._servicos.caixa.ultimo_fechamento_automatico = None     # Avisa uma vez só
        pendencias = self._servicos.caixa.pendencias()
        texto_pendencias = (
            f"Pedidos que continuam em andamento: {pendencias.descricao()}.\n"
            "Eles NÃO foram apagados: os pagos podem ser preparados e entregues normalmente."
            if pendencias.total else "Não havia pedidos pendentes.")
        DialogoAviso(
            self, "Caixa fechado automaticamente",
            f"O expediente terminou às {resumo.fechado_em:%H:%M} e o caixa foi fechado pelo "
            f"sistema.\n\n{texto_pendencias}\n\n"
            "Conte o dinheiro da gaveta e registre o valor em Área Administrativa › Caixa › "
            "Histórico de fechamentos.",
            icone=ICONES["relogio"], cor=CORES["laranja"], cor_suave=CORES["laranja_suave"],
            destaques=[("Fechado em", formatar_data_hora(resumo.fechado_em)),
                       ("Total de vendas", f"{formatar_reais(resumo.total_vendas)} "
                                           f"({resumo.quantidade_vendas} pago(s))"),
                       ("Esperado na gaveta", formatar_reais(resumo.valor_esperado)),
                       ("Pedidos pendentes", str(pendencias.total))]).exibir()

    # ======================================================================
    # Janela de edição
    # ======================================================================
    def abrir_editor(self) -> None:
        """Abre a janela de edição — ou, se já estiver aberta, apenas a traz
        para a frente (evita abrir duas janelas de edição ao mesmo tempo)."""
        if self._editor is not None and self._editor.winfo_exists():
            self._editor.trazer_para_frente()
            return
        # O dashboard é o "master" (pai) da janela de edição: assim, fechar o
        # dashboard fecha a edição junto. Os dois recebem o MESMO gerenciador.
        self._editor = JanelaEdicao(self, self._servicos)

    def abrir_admin(self) -> None:
        """Abre o Painel Administrativo depois de conferir a senha.
        Na primeira vez, o diálogo pede para CRIAR a senha."""
        if self._admin is not None and self._admin.winfo_exists():
            self._admin.trazer_para_frente()
            return
        # `exibir()` pausa aqui até o diálogo fechar; devolve True se liberou.
        if DialogoSenha(self, self._servicos.acesso).exibir():
            self._admin = JanelaAdmin(self, self._servicos)

    # ======================================================================
    # Encerramento
    # ======================================================================
    def fechar(self) -> None:
        """Encerra o sistema de forma limpa."""
        for id_agendamento in (self._id_relogio, self._id_tempos, self._id_expediente):
            if id_agendamento:
                self.after_cancel(id_agendamento)
        self._gerenciador.cancelar_inscricao(self.atualizar)
        self._servicos.caixa.cancelar_inscricao(self._atualizar_status_caixa)
        if self._editor is not None and self._editor.winfo_exists():
            self._editor.fechar()
        if self._admin is not None and self._admin.winfo_exists():
            self._admin.fechar()
        self.destroy()   # Destrói a janela raiz → o mainloop termina
