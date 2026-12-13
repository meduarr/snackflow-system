"""
caixa.py — Controle financeiro diário: abertura, movimentações e fechamento,
respeitando o HORÁRIO DE FUNCIONAMENTO da lanchonete (18:00 às 01:30).

O caixa tem dois estados:

    ┌──────────────┐   abrir (só das 18:00 às 01:30)    ┌──────────────┐
    │ CAIXA FECHADO│ ─────────────────────────────────▶ │ CAIXA ABERTO │
    │ vendas SEM   │ ◀───────────────────────────────── │ vendas entram│
    │ caixa        │   fechar: manual (a qualquer hora) │ neste caixa  │
    └──────────────┘   ou AUTOMÁTICO às 01:30           └──────────────┘

Pedidos e pagamentos NUNCA são bloqueados pelo caixa (versão 7 do banco).
Com o caixa fechado, a venda é gravada sem caixa: aparece no histórico e
nos relatórios por data, mas não no fechamento de nenhum caixa.

Ciclo de vida de um caixa:

    1. ABRIR      → o responsável informa quanto dinheiro há na gaveta (troco).
                    A data e o horário da abertura são gravados pelo sistema
                    (não são digitados, para não poderem ser "inventados").
    2. OPERAR     → pedidos e vendas são registrados (ver pedidos.py);
                    despesas e retiradas são lançadas aqui.
    3. FECHAR     → • MANUAL: o responsável conta a gaveta e informa o valor;
                      o sistema compara com o valor ESPERADO.
                    • AUTOMÁTICO: às 01:30 o sistema fecha sozinho. Como
                      ninguém contou a gaveta, o caixa fica "aguardando
                      conferência" até o proprietário informar o valor contado.

Em TODOS os fechamentos, os pedidos que ainda estiverem em andamento
(em preparação, prontos ou aguardando pagamento) NÃO são apagados nem
alterados: continuam nas telas para serem entregues, e a quantidade fica
registrada no fechamento como "pendências".

Como o valor esperado é calculado?

    esperado = valor inicial + vendas em DINHEIRO − despesas − retiradas

    (O troco dado ao cliente não entra na conta: a venda em dinheiro é
    registrada pelo valor do pedido, e não pelo valor entregue.)
    Cartão e PIX não entram: esse dinheiro vai para o banco, não para a gaveta.

    diferença = valor contado − valor esperado
        • 0        → caixa correto
        • positiva → sobrou dinheiro
        • negativa → faltou dinheiro

Proteções contra mudança no relógio do computador:
    • a abertura só acontece dentro do horário de funcionamento;
    • se o relógio estiver ANTES do último registro gravado no banco (ou seja,
      alguém atrasou a hora do Windows), a abertura (e, com um caixa aberto,
      pedidos e vendas) é recusada até a hora ser corrigida;
    • cada caixa tem um "prazo" (o encerramento seguinte à sua abertura): se o
      relógio for adiantado além dele, o caixa é fechado, e não reaproveitado.
"""

from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Optional

from app.banco import BancoDados
from app.config import TOLERANCIA_RELOGIO_MIN
from app.erros import (CaixaFechadoError, CaixaJaAbertoError, RelogioAlteradoError,
                       ValorInvalidoError)
from app.expediente import HORARIO
from app.observavel import Observavel
from app.utilidades import agora, do_banco, formatar_data_hora, para_banco

log = logging.getLogger(__name__)

# Tipos de movimentação aceitos (chave gravada no banco → nome exibido).
TIPOS_MOVIMENTACAO = {"despesa": "Despesa", "retirada": "Retirada"}
TAMANHO_MAX_DESCRICAO = 80
TAMANHO_MAX_RESPONSAVEL = 40
TIPOS_FECHAMENTO = {"manual": "Manual", "automatico": "Automático"}

# Status de pedido ainda "em andamento" (os mesmos de pedidos.STATUS_ATIVOS;
# repetidos aqui porque pedidos.py importa este arquivo, e não o contrário).
_STATUS_ATIVOS = ("aguardando_pagamento", "preparando", "pronto")


# ============================================================================
# Modelos de dados
# ============================================================================
@dataclass
class ResumoCaixa:
    """Todos os números de um caixa (aberto ou já fechado), em centavos."""
    id: int
    aberto_em: datetime
    fechado_em: Optional[datetime]
    valor_inicial: int
    total_dinheiro: int
    total_cartao: int
    total_pix: int
    quantidade_vendas: int
    total_despesas: int
    total_retiradas: int
    valor_contado: Optional[int] = None     # Só existe depois da contagem da gaveta
    # Detalhe do total do cartão (crédito + débito + vendas antigas sem o
    # detalhe = total_cartao). Não muda o valor esperado: cartão não vai para a gaveta.
    cartao_credito: int = 0
    cartao_debito: int = 0
    # Dados do expediente (versão 5 do banco):
    expediente: Optional[date] = None        # Dia em que o expediente começou
    prazo: Optional[datetime] = None         # Encerramento previsto (01:30)
    aberto_por: Optional[str] = None
    fechado_por: Optional[str] = None
    tipo_fechamento: Optional[str] = None    # "manual" ou "automatico"
    quantidade_pedidos: int = 0              # Pedidos registrados neste caixa
    pedidos_pendentes: Optional[int] = None  # Em andamento no momento do fechamento
    conferido_em: Optional[datetime] = None  # Contagem feita depois do fechamento automático

    # `@property` = valor calculado a partir dos outros (não é guardado).
    @property
    def aberto(self) -> bool:
        return self.fechado_em is None

    @property
    def aguardando_conferencia(self) -> bool:
        """Fechado (ex.: automaticamente às 01:30), mas a gaveta ainda não foi contada."""
        return not self.aberto and self.valor_contado is None

    @property
    def total_vendas(self) -> int:
        return self.total_dinheiro + self.total_cartao + self.total_pix

    @property
    def cartao_sem_detalhe(self) -> int:
        """Vendas antigas no cartão, gravadas antes de existir débito/crédito."""
        return self.total_cartao - self.cartao_credito - self.cartao_debito

    @property
    def total_saidas(self) -> int:
        return self.total_despesas + self.total_retiradas

    @property
    def valor_esperado(self) -> int:
        """Dinheiro que DEVERIA estar na gaveta (ver explicação no topo)."""
        return self.valor_inicial + self.total_dinheiro - self.total_saidas

    @property
    def diferenca(self) -> Optional[int]:
        """Contado − esperado. None enquanto a gaveta não for contada."""
        if self.valor_contado is None:
            return None
        return self.valor_contado - self.valor_esperado


@dataclass
class Pendencias:
    """Pedidos ainda em andamento (nada disso é apagado no fechamento)."""
    aguardando_pagamento: int = 0
    em_preparacao: int = 0
    prontos: int = 0

    @property
    def total(self) -> int:
        return self.aguardando_pagamento + self.em_preparacao + self.prontos

    def descricao(self) -> str:
        """Ex.: "2 em preparação, 1 pronto para entrega"."""
        partes = []
        if self.em_preparacao:
            partes.append(f"{self.em_preparacao} em preparação")
        if self.prontos:
            partes.append(f"{self.prontos} {'pronto' if self.prontos == 1 else 'prontos'} para entrega")
        if self.aguardando_pagamento:
            partes.append(f"{self.aguardando_pagamento} aguardando pagamento")
        return ", ".join(partes) if partes else "nenhum pedido pendente"


@dataclass
class SituacaoCaixa:
    """Fotografia do momento: o caixa está aberto? É possível vender agora?
    Usada pelas telas para mostrar avisos e liberar/bloquear botões."""
    momento: datetime
    no_horario: bool                     # Dentro do horário de funcionamento?
    caixa_aberto: bool
    pode_vender: bool                    # Caixa aberto E dentro do expediente
    motivo: str                          # Explicação curta (para a barra de status)
    prazo: Optional[datetime] = None     # Fechamento automático previsto
    proxima_abertura: Optional[datetime] = None


@dataclass
class VendaCategoria:
    """Quantidade de produtos vendidos de uma categoria (em um caixa)."""
    categoria: str
    quantidade: int
    total: int                # centavos


@dataclass
class Movimentacao:
    id: int
    tipo: str                 # "despesa" ou "retirada"
    descricao: str
    valor: int                # centavos
    registrado_em: datetime


def _limpar_responsavel(nome: Optional[str]) -> Optional[str]:
    """Remove espaços extras do nome do responsável (que é opcional)."""
    nome = " ".join((nome or "").split())
    if len(nome) > TAMANHO_MAX_RESPONSAVEL:
        raise ValorInvalidoError(
            f"O nome do responsável pode ter no máximo {TAMANHO_MAX_RESPONSAVEL} caracteres.")
    return nome or None


# ============================================================================
# Gerenciador
# ============================================================================
class GerenciadorCaixa(Observavel):
    """Regras do caixa. Avisa os ouvintes (janelas) a cada mudança."""

    def __init__(self, banco: BancoDados):
        super().__init__()   # Inicializa a lista de ouvintes (classe Observavel)
        self._banco = banco
        # Último fechamento AUTOMÁTICO feito nesta sessão (as telas o usam
        # para avisar o responsável sobre as pendências). None = nenhum.
        self.ultimo_fechamento_automatico: Optional[ResumoCaixa] = None

    # ------------------------------------------------------------------
    # Consultas
    # ------------------------------------------------------------------
    def id_caixa_aberto(self) -> Optional[int]:
        """Id do caixa aberto, ou None se o caixa estiver fechado."""
        return self._banco.valor("SELECT id FROM caixas WHERE fechado_em IS NULL", padrao=None)

    @property
    def esta_aberto(self) -> bool:
        return self.id_caixa_aberto() is not None

    def situacao(self) -> SituacaoCaixa:
        """Diz, AGORA, se dá para registrar pedidos e por quê (para as telas)."""
        momento = agora()
        no_horario = HORARIO.esta_aberto(momento)
        proxima = None if no_horario else HORARIO.proxima_abertura(momento)
        linha = self._banco.consultar_um("SELECT aberto_em FROM caixas WHERE fechado_em IS NULL")
        if linha is None:
            motivo = ("Caixa fechado — aguardando a abertura" if no_horario
                      else f"Caixa fechado — abre às {HORARIO.abertura:%H:%M}")
            return SituacaoCaixa(momento, no_horario, False, False, motivo, proxima_abertura=proxima)
        aberto_em = do_banco(linha["aberto_em"])
        prazo = HORARIO.proximo_encerramento(aberto_em)
        try:
            self._conferir_horario_de_venda(momento, aberto_em, prazo)
        except CaixaFechadoError as erro:
            # Primeira linha da mensagem = motivo curto para a barra de status.
            return SituacaoCaixa(momento, no_horario, True, False, str(erro).split("\n")[0],
                                 prazo, proxima)
        return SituacaoCaixa(momento, no_horario, True, True,
                             f"Caixa aberto — fecha às {prazo:%H:%M}", prazo, proxima)

    def resumo(self, caixa_id: Optional[int] = None) -> Optional[ResumoCaixa]:
        """Resumo de um caixa. Sem `caixa_id`, usa o caixa aberto.

        Para um caixa FECHADO, usa a fotografia gravada no fechamento.
        Para o caixa ABERTO, calcula os totais agora, a partir das vendas e
        movimentações registradas (por isso o resumo está sempre atualizado).
        """
        caixa_id = caixa_id or self.id_caixa_aberto()
        if caixa_id is None:
            return None
        c = self._banco.consultar_um("SELECT * FROM caixas WHERE id = ?", (caixa_id,))
        if c is None:
            return None

        if c["fechado_em"] is not None:
            # Caixa fechado: os totais já foram gravados no fechamento.
            qtd = self._banco.valor(
                "SELECT COUNT(*) FROM vendas WHERE caixa_id = ? AND estornada = 0", (caixa_id,))
            resumo = ResumoCaixa(
                id=c["id"], aberto_em=do_banco(c["aberto_em"]), fechado_em=do_banco(c["fechado_em"]),
                valor_inicial=c["valor_inicial_centavos"],
                total_dinheiro=c["total_dinheiro_centavos"], total_cartao=c["total_cartao_centavos"],
                total_pix=c["total_pix_centavos"], quantidade_vendas=qtd,
                total_despesas=c["total_despesas_centavos"],
                total_retiradas=c["total_retiradas_centavos"],
                valor_contado=c["valor_contado_centavos"],
                pedidos_pendentes=c["pedidos_pendentes"], fechado_por=c["fechado_por"],
                tipo_fechamento=c["tipo_fechamento"], conferido_em=do_banco(c["conferido_em"]))
        else:
            resumo = self._calcular_resumo_aberto(c)
        resumo.cartao_credito, resumo.cartao_debito = self._detalhar_cartao(caixa_id)
        resumo.aberto_por = c["aberto_por"]
        resumo.prazo = HORARIO.proximo_encerramento(resumo.aberto_em)
        # Caixas antigos (antes da versão 5) não têm o dia do expediente gravado:
        # ele é deduzido do prazo de encerramento.
        resumo.expediente = (date.fromisoformat(c["expediente"]) if c["expediente"]
                             else HORARIO.dia_do_expediente(resumo.prazo))
        resumo.quantidade_pedidos = (c["quantidade_pedidos"] if c["quantidade_pedidos"] is not None
                                     else self._contar_pedidos(caixa_id))
        return resumo

    def _contar_pedidos(self, caixa_id: int) -> int:
        """Pedidos registrados durante o caixa (inclusive os cancelados)."""
        return self._banco.valor("SELECT COUNT(*) FROM pedidos WHERE caixa_id = ?", (caixa_id,))

    def _detalhar_cartao(self, caixa_id: int) -> tuple[int, int]:
        """(total no crédito, total no débito) das vendas não estornadas do caixa."""
        linha = self._banco.consultar_um(
            """SELECT
                   COALESCE(SUM(CASE WHEN tipo_cartao = 'credito' THEN valor_centavos END), 0) AS credito,
                   COALESCE(SUM(CASE WHEN tipo_cartao = 'debito'  THEN valor_centavos END), 0) AS debito
               FROM vendas WHERE caixa_id = ? AND estornada = 0 AND forma_pagamento = 'cartao'""",
            (caixa_id,))
        return linha["credito"], linha["debito"]

    def _calcular_resumo_aberto(self, c: sqlite3.Row) -> ResumoCaixa:
        """Soma as vendas (não estornadas) por forma de pagamento e as saídas."""
        # SUM(CASE WHEN ...) soma só as linhas que atendem a condição — assim
        # uma ÚNICA consulta calcula os três totais de uma vez.
        vendas = self._banco.consultar_um(
            """SELECT
                   COALESCE(SUM(CASE WHEN forma_pagamento = 'dinheiro' THEN valor_centavos END), 0) AS dinheiro,
                   COALESCE(SUM(CASE WHEN forma_pagamento = 'cartao'   THEN valor_centavos END), 0) AS cartao,
                   COALESCE(SUM(CASE WHEN forma_pagamento = 'pix'      THEN valor_centavos END), 0) AS pix,
                   COUNT(*) AS quantidade
               FROM vendas
               WHERE caixa_id = ? AND estornada = 0""", (c["id"],))
        saidas = self._banco.consultar_um(
            """SELECT
                   COALESCE(SUM(CASE WHEN tipo = 'despesa'  THEN valor_centavos END), 0) AS despesas,
                   COALESCE(SUM(CASE WHEN tipo = 'retirada' THEN valor_centavos END), 0) AS retiradas
               FROM movimentacoes_caixa WHERE caixa_id = ?""", (c["id"],))
        # COALESCE(x, 0) troca NULL por 0 (SUM de nenhuma linha dá NULL).
        return ResumoCaixa(
            id=c["id"], aberto_em=do_banco(c["aberto_em"]), fechado_em=None,
            valor_inicial=c["valor_inicial_centavos"],
            total_dinheiro=vendas["dinheiro"], total_cartao=vendas["cartao"],
            total_pix=vendas["pix"], quantidade_vendas=vendas["quantidade"],
            total_despesas=saidas["despesas"], total_retiradas=saidas["retiradas"])

    def pendencias(self) -> Pendencias:
        """Quantos pedidos ainda estão em andamento, por etapa."""
        marcadores = ", ".join("?" * len(_STATUS_ATIVOS))
        contagem = {l["status"]: l["qtd"] for l in self._banco.consultar(
            f"SELECT status, COUNT(*) AS qtd FROM pedidos WHERE status IN ({marcadores}) "
            "GROUP BY status", _STATUS_ATIVOS)}
        return Pendencias(contagem.get("aguardando_pagamento", 0), contagem.get("preparando", 0),
                          contagem.get("pronto", 0))

    def produtos_por_categoria(self, caixa_id: Optional[int] = None) -> list[VendaCategoria]:
        """Quantos produtos de cada categoria foram vendidos no caixa.

        Só entram pedidos efetivamente PAGOS neste caixa (com venda não
        estornada): pedidos aguardando pagamento ou cancelados ficam de fora.
        Como cada pedido tem no máximo UMA venda, nenhum item conta duas vezes."""
        caixa_id = caixa_id or self.id_caixa_aberto()
        if caixa_id is None:
            return []
        linhas = self._banco.consultar(
            """SELECT c.nome AS categoria, SUM(i.quantidade) AS quantidade,
                      SUM(i.subtotal_centavos) AS total
               FROM vendas v
               JOIN pedido_itens i ON i.pedido_id = v.pedido_id
               JOIN categorias c   ON c.id = i.categoria_id
               WHERE v.caixa_id = ? AND v.estornada = 0
               GROUP BY c.id ORDER BY quantidade DESC, c.ordem""", (caixa_id,))
        return [VendaCategoria(l["categoria"], l["quantidade"], l["total"]) for l in linhas]

    def movimentacoes(self, caixa_id: Optional[int] = None) -> list[Movimentacao]:
        """Despesas e retiradas de um caixa, da mais recente para a mais antiga."""
        caixa_id = caixa_id or self.id_caixa_aberto()
        if caixa_id is None:
            return []
        linhas = self._banco.consultar(
            """SELECT * FROM movimentacoes_caixa WHERE caixa_id = ?
               ORDER BY registrado_em DESC, id DESC""", (caixa_id,))
        return [Movimentacao(l["id"], l["tipo"], l["descricao"], l["valor_centavos"],
                             do_banco(l["registrado_em"])) for l in linhas]

    def historico_fechamentos(self, limite: int = 200) -> list[ResumoCaixa]:
        """Caixas já fechados, do mais recente para o mais antigo."""
        ids = self._banco.consultar(
            "SELECT id FROM caixas WHERE fechado_em IS NOT NULL ORDER BY fechado_em DESC, id DESC LIMIT ?",
            (limite,))
        return [self.resumo(linha["id"]) for linha in ids]

    # ------------------------------------------------------------------
    # Regras de horário (usadas também pelo GerenciadorPedidos)
    # ------------------------------------------------------------------
    def _ultimo_registro(self) -> Optional[datetime]:
        """O horário MAIS RECENTE já gravado no banco (eventos de pedidos,
        vendas, movimentações, aberturas e fechamentos de caixa).
        Serve para descobrir se o relógio do computador foi atrasado."""
        texto = self._banco.valor(
            """SELECT MAX(m) FROM (
                   SELECT MAX(momento) AS m FROM pedido_eventos
                   UNION ALL SELECT MAX(registrado_em) FROM vendas
                   UNION ALL SELECT MAX(registrado_em) FROM movimentacoes_caixa
                   UNION ALL SELECT MAX(aberto_em)     FROM caixas
                   UNION ALL SELECT MAX(fechado_em)    FROM caixas)""", padrao=None)
        return do_banco(texto)

    def _conferir_relogio(self, momento: datetime) -> None:
        """Bloqueia a operação se o relógio estiver "voltando no tempo".

        Se o último registro é das 23:10 e o computador diz que agora são
        19:00 do mesmo dia, alguém atrasou o relógio — talvez para abrir o
        caixa de novo ou registrar pedidos com data falsa. Pequenas correções
        automáticas do Windows (até TOLERANCIA_RELOGIO_MIN minutos) são aceitas."""
        ultimo = self._ultimo_registro()
        if ultimo and momento < ultimo - timedelta(minutes=TOLERANCIA_RELOGIO_MIN):
            raise RelogioAlteradoError(
                "O relógio do computador está atrasado em relação aos registros do sistema "
                f"(último registro: {formatar_data_hora(ultimo)}; relógio agora: "
                f"{formatar_data_hora(momento)}).\nCorrija a data e a hora do Windows para continuar.")

    def _conferir_horario_de_venda(self, momento: datetime, aberto_em: datetime,
                                   prazo: datetime) -> None:
        """Lança CaixaFechadoError se o caixa aberto já passou do expediente."""
        if momento < aberto_em - timedelta(minutes=TOLERANCIA_RELOGIO_MIN):
            raise RelogioAlteradoError(
                "O relógio do computador está antes do horário de abertura do caixa.\n"
                "Corrija a data e a hora do Windows para continuar.")
        if momento >= prazo:
            raise CaixaFechadoError(f"O expediente terminou às {prazo:%H:%M}: o caixa será fechado.")
        if not HORARIO.esta_aberto(momento):
            raise CaixaFechadoError("Fora do horário de funcionamento.")

    def caixa_para_vendas(self) -> Optional[int]:
        """Diz em qual caixa um pedido ou venda feito AGORA deve entrar.

        Pedidos e pagamentos NÃO dependem de um caixa aberto: o sistema
        funciona normalmente com o caixa fechado. Esta função só decide a
        ligação com o caixa:
            • caixa aberto e dentro do expediente → devolve o id dele;
            • sem caixa aberto (ou expediente já encerrado) → devolve None, e a
              venda é gravada SEM caixa (aparece no histórico e nos relatórios
              por data, mas não no fechamento de nenhum caixa).

        A única recusa que continua é a do RELÓGIO atrasado com um caixa
        aberto (RelogioAlteradoError), que protege a numeração e as datas.
        É chamada pelo GerenciadorPedidos DENTRO da transação que grava."""
        momento = agora()
        linha = self._banco.consultar_um("SELECT id, aberto_em FROM caixas WHERE fechado_em IS NULL")
        if linha is None:
            return None
        aberto_em = do_banco(linha["aberto_em"])
        self._conferir_relogio(momento)
        try:
            self._conferir_horario_de_venda(momento, aberto_em, HORARIO.proximo_encerramento(aberto_em))
        except RelogioAlteradoError:
            raise
        except CaixaFechadoError:
            return None             # Expediente do caixa encerrado: venda sem caixa
        return linha["id"]

    # ------------------------------------------------------------------
    # Ações
    # ------------------------------------------------------------------
    def vendas_alteradas(self) -> None:
        """Chamado pelo GerenciadorPedidos quando uma venda é registrada ou
        estornada: os totais do caixa mudaram, então as telas do caixa
        precisam ser avisadas."""
        self._notificar()

    def abrir(self, valor_inicial_centavos: int, responsavel: Optional[str] = None) -> ResumoCaixa:
        """Registra a abertura do caixa com o valor inicial (troco) da gaveta.

        A data e o horário da abertura vêm do relógio do computador. Só é
        permitido abrir dentro do horário de funcionamento."""
        self.verificar_encerramento()       # Fecha antes um caixa de expediente vencido
        if self.esta_aberto:
            raise CaixaJaAbertoError("Já existe um caixa aberto. Feche-o antes de abrir outro.")
        if valor_inicial_centavos < 0:
            raise ValorInvalidoError("O valor inicial não pode ser negativo.")
        responsavel = _limpar_responsavel(responsavel)

        momento = agora()
        if not HORARIO.esta_aberto(momento):
            raise CaixaFechadoError(
                f"Fora do horário de funcionamento ({HORARIO.descricao()}).\n"
                f"O caixa só pode ser aberto a partir das {HORARIO.abertura:%H:%M} "
                f"(próxima abertura: {formatar_data_hora(HORARIO.proxima_abertura(momento))}).")
        self._conferir_relogio(momento)

        expediente = HORARIO.inicio_do_expediente(momento).date()
        try:
            with self._banco.transacao(imediata=True) as con:
                con.execute(
                    """INSERT INTO caixas (aberto_em, valor_inicial_centavos, expediente, aberto_por)
                       VALUES (?, ?, ?, ?)""",
                    (para_banco(momento), valor_inicial_centavos, expediente.isoformat(), responsavel))
        except sqlite3.IntegrityError:
            # Rede de segurança: o índice único do banco também impede 2 caixas abertos.
            raise CaixaJaAbertoError("Já existe um caixa aberto.") from None
        log.info("Caixa aberto com %s centavos (expediente de %s).", valor_inicial_centavos, expediente)
        self._notificar()
        return self.resumo()

    def registrar_movimentacao(self, tipo: str, descricao: str, valor_centavos: int) -> None:
        """Lança uma despesa (ex.: compra de gelo) ou retirada (ex.: sangria
        para o cofre). As duas reduzem o dinheiro esperado na gaveta."""
        caixa_id = self.id_caixa_aberto()
        if caixa_id is None:
            raise CaixaFechadoError("Abra o caixa antes de registrar despesas ou retiradas.")
        if tipo not in TIPOS_MOVIMENTACAO:
            raise ValorInvalidoError("Tipo de movimentação inválido.")
        descricao = " ".join(descricao.split())   # Remove espaços extras
        if not descricao:
            raise ValorInvalidoError("Descreva a movimentação (ex.: compra de gelo).")
        if len(descricao) > TAMANHO_MAX_DESCRICAO:
            raise ValorInvalidoError(f"A descrição pode ter no máximo {TAMANHO_MAX_DESCRICAO} caracteres.")
        if valor_centavos <= 0:
            raise ValorInvalidoError("O valor deve ser maior que zero.")
        momento = agora()
        self._conferir_relogio(momento)

        with self._banco.transacao() as con:
            con.execute(
                """INSERT INTO movimentacoes_caixa (caixa_id, tipo, descricao, valor_centavos, registrado_em)
                   VALUES (?, ?, ?, ?, ?)""",
                (caixa_id, tipo, descricao, valor_centavos, para_banco(momento)))
        log.info("Movimentação registrada: %s de %s centavos.", tipo, valor_centavos)
        self._notificar()

    def fechar(self, valor_contado_centavos: int, responsavel: Optional[str] = None) -> ResumoCaixa:
        """Fechamento MANUAL: pode ser feito a qualquer momento (inclusive antes
        das 01:30). Grava o valor contado e a fotografia de todos os totais."""
        resumo = self.resumo()
        if resumo is None:
            raise CaixaFechadoError("Não há caixa aberto para fechar.")
        if valor_contado_centavos < 0:
            raise ValorInvalidoError("O valor contado não pode ser negativo.")
        responsavel = _limpar_responsavel(responsavel)
        # O fechamento nunca fica com horário ANTERIOR à abertura (relógio atrasado)
        # nem POSTERIOR ao prazo (se o programa ficou aberto depois das 01:30
        # sem fechar sozinho, vale o horário oficial do encerramento).
        momento = min(max(agora(), resumo.aberto_em), resumo.prazo)
        self._gravar_fechamento(resumo, momento, "manual", valor_contado_centavos, responsavel)
        log.info("Caixa %s fechado manualmente. Diferença: %s centavos.", resumo.id, resumo.diferenca)
        self._notificar()
        return resumo

    def verificar_encerramento(self) -> Optional[ResumoCaixa]:
        """Fechamento AUTOMÁTICO: se o caixa aberto passou do prazo (01:30),
        ele é fechado agora, com o horário oficial do encerramento.

        Chamado ao iniciar o programa e a cada 30 segundos pelo dashboard.
        Também cobre o caso de o programa ter ficado DESLIGADO às 01:30: na
        próxima vez que for aberto, o caixa esquecido é fechado com a data e
        o horário em que o expediente terminou.

        • Nenhum pedido é apagado ou alterado: os pendentes continuam nas
          telas, e a quantidade fica registrada no fechamento.
        • Como ninguém contou a gaveta, o caixa fica "aguardando conferência".
        Devolve o resumo do caixa fechado, ou None se nada foi feito."""
        resumo = self.resumo()
        if resumo is None or agora() < resumo.prazo:
            return None
        try:
            self._gravar_fechamento(resumo, resumo.prazo, "automatico", None, None)
        except CaixaFechadoError:
            return None          # Outro programa fechou este caixa primeiro
        log.warning("Caixa %s fechado AUTOMATICAMENTE às %s (fim do expediente). "
                    "Pedidos pendentes: %s.", resumo.id, resumo.fechado_em, resumo.pedidos_pendentes)
        self.ultimo_fechamento_automatico = resumo
        self._notificar()
        return resumo

    def _gravar_fechamento(self, resumo: ResumoCaixa, momento: datetime, tipo: str,
                           contado: Optional[int], responsavel: Optional[str]) -> None:
        """Grava a "fotografia" do caixa no fechamento (manual ou automático)."""
        pendencias = self.pendencias()
        resumo.fechado_em = momento.replace(microsecond=0)
        resumo.valor_contado = contado
        resumo.tipo_fechamento = tipo
        resumo.fechado_por = responsavel
        resumo.pedidos_pendentes = pendencias.total
        resumo.quantidade_pedidos = self._contar_pedidos(resumo.id)
        with self._banco.transacao(imediata=True) as con:
            cursor = con.execute(
                """UPDATE caixas SET
                       fechado_em = ?, total_dinheiro_centavos = ?, total_cartao_centavos = ?,
                       total_pix_centavos = ?, total_despesas_centavos = ?,
                       total_retiradas_centavos = ?, valor_esperado_centavos = ?,
                       valor_contado_centavos = ?, diferenca_centavos = ?,
                       tipo_fechamento = ?, fechado_por = ?, total_vendas_centavos = ?,
                       quantidade_vendas = ?, quantidade_pedidos = ?, pedidos_pendentes = ?,
                       expediente = COALESCE(expediente, ?)
                   WHERE id = ? AND fechado_em IS NULL""",
                (para_banco(resumo.fechado_em), resumo.total_dinheiro, resumo.total_cartao,
                 resumo.total_pix, resumo.total_despesas, resumo.total_retiradas,
                 resumo.valor_esperado, contado, resumo.diferenca, tipo, responsavel,
                 resumo.total_vendas, resumo.quantidade_vendas, resumo.quantidade_pedidos,
                 pendencias.total, resumo.expediente.isoformat(), resumo.id))
            if cursor.rowcount == 0:
                # Outro programa (ou o fechamento automático) fechou antes.
                raise CaixaFechadoError("Este caixa já foi fechado.")

    def conferir(self, caixa_id: int, valor_contado_centavos: int,
                 responsavel: Optional[str] = None) -> ResumoCaixa:
        """Registra a contagem da gaveta de um caixa fechado AUTOMATICAMENTE
        (que ficou "aguardando conferência"). Calcula e grava a diferença."""
        resumo = self.resumo(caixa_id)
        if resumo is None:
            raise CaixaFechadoError("Caixa não encontrado.")
        if resumo.aberto:
            raise CaixaJaAbertoError("Este caixa ainda está aberto: use \"Fechar caixa\".")
        if not resumo.aguardando_conferencia:
            raise ValorInvalidoError("Este caixa já foi conferido.")
        if valor_contado_centavos < 0:
            raise ValorInvalidoError("O valor contado não pode ser negativo.")
        responsavel = _limpar_responsavel(responsavel)
        resumo.valor_contado = valor_contado_centavos
        with self._banco.transacao() as con:
            con.execute(
                """UPDATE caixas SET valor_contado_centavos = ?, diferenca_centavos = ?,
                       conferido_em = ?, fechado_por = COALESCE(?, fechado_por)
                   WHERE id = ? AND valor_contado_centavos IS NULL""",
                (valor_contado_centavos, resumo.diferenca, para_banco(agora()), responsavel, caixa_id))
        log.info("Caixa %s conferido. Diferença: %s centavos.", caixa_id, resumo.diferenca)
        self._notificar()
        return self.resumo(caixa_id)
