"""
relatorios.py — Consultas de leitura para o Painel Administrativo.

Este módulo NUNCA altera dados: ele só lê o banco e calcula números para os
indicadores, o histórico e os gráficos. Separar "quem lê" de "quem grava"
deixa cada arquivo mais simples e evita alterações acidentais.

Definições usadas em todos os relatórios (importante para entender os números):

    • Pedidos realizados → todos os pedidos CRIADOS no período (inclusive os
                           cancelados e os que aguardam pagamento).
    • Venda              → o PAGAMENTO confirmado de um pedido. Só pedidos
                           pagos viram venda; pedidos aguardando pagamento e
                           vendas estornadas (pedidos cancelados depois de
                           pagos) NUNCA contam. Cada pedido tem no máximo uma
                           venda, então nada é contado duas vezes.
    • Faturamento        → soma das vendas registradas no período.
    • Ticket médio       → faturamento ÷ quantidade de vendas.
    • Itens vendidos     → produtos dos pedidos PAGOS no período.
    • Pendente           → valor dos pedidos do período ainda não pagos
                           (aguardando pagamento ou antigos sem pagamento).

A data que conta para vendas, faturamento e produtos é a do PAGAMENTO
(vendas.registrado_em): é assim que o dinheiro entra no caixa.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Optional

from app.banco import BancoDados
from app.caixa import VendaCategoria
from app.pedidos import (STATUS_AGUARDANDO, STATUS_CANCELADO, STATUS_PREPARANDO, STATUS_PRONTO,
                         ItemPedido, carregar_itens, modalidade_do_banco)
from app.utilidades import (DIAS_SEMANA, MESES, MESES_CURTOS, Periodo, do_banco,
                            formatar_data)

# Trecho de SQL reutilizado: "vendas válidas do período" (não estornadas).
_VENDAS_DO_PERIODO = "v.estornada = 0 AND v.registrado_em BETWEEN ? AND ?"


# ============================================================================
# Modelos de dados devolvidos pelas consultas
# ============================================================================
@dataclass
class Indicadores:
    total_pedidos: int          # Criados no período (inclui cancelados)
    finalizados: int            # Entregues ao cliente
    cancelados: int
    aguardando_agora: int       # Situação ATUAL (não depende do período)
    em_preparacao: int          # Situação ATUAL
    prontos_agora: int          # Situação ATUAL
    faturamento: int            # centavos — só vendas pagas
    quantidade_vendas: int      # Pedidos pagos no período
    itens_vendidos: int         # Produtos dos pedidos pagos
    pendente: int               # centavos ainda não pagos
    pedidos_sem_valor: int      # Pedidos antigos (não cancelados) sem valor informado

    @property
    def ticket_medio(self) -> Optional[int]:
        """Faturamento ÷ nº de vendas (None se não houve venda).
        A divisão inteira `//` mantém o resultado em centavos inteiros."""
        if self.quantidade_vendas == 0:
            return None
        return self.faturamento // self.quantidade_vendas


@dataclass
class RegistroHistorico:
    """Uma linha da tabela do Histórico de Pedidos."""
    id: int
    numero: str
    criado_em: datetime
    status: str
    valor: Optional[int]            # centavos (None se não informado)
    forma_pagamento: Optional[str]  # None se não pago
    tipo_cartao: Optional[str]      # "debito"/"credito" quando a forma é cartão
    estornada: bool                 # True se a venda foi estornada (cancelado após pagar)
    quantidade_itens: int           # Total de produtos (0 nos pedidos antigos)
    resumo_itens: str               # Ex.: "2× X-Burger, 1× Coca-Cola lata 350 ml"


@dataclass
class EventoPedido:
    status_anterior: Optional[str]
    status_novo: str
    momento: datetime
    observacao: Optional[str]


@dataclass
class DetalheVenda:
    """O pagamento de um pedido, para o painel de detalhes do histórico."""
    valor: int
    forma: str
    tipo_cartao: Optional[str]
    registrado_em: datetime
    valor_recebido: Optional[int]   # Só no dinheiro
    troco: Optional[int]            # Só no dinheiro
    estornada: bool
    estornada_em: Optional[datetime]


@dataclass
class VendaProduto:
    """Desempenho de um produto em um período."""
    produto_id: int
    nome: str
    categoria: str
    ativo: bool
    quantidade: int
    faturamento: int          # centavos (soma dos subtotais, com o preço de cada venda)


@dataclass
class PontoSerie:
    """Um ponto (uma barra) de um gráfico."""
    rotulo: str          # Texto curto do eixo (ex.: "09/12")
    rotulo_longo: str    # Texto da dica ao passar o mouse (ex.: "quarta-feira, 09/12/2026")
    valor: int


@dataclass
class ItemComparativo:
    nome: str
    atual: Optional[int]
    anterior: Optional[int]
    em_reais: bool          # Para formatar como dinheiro ou como quantidade
    maior_e_melhor: bool    # Ex.: mais cancelamentos é PIOR (False)

    @property
    def variacao(self) -> Optional[float]:
        """Variação percentual (ex.: 0.25 = +25%). None se não dá para calcular
        (sem valor anterior ou anterior igual a zero)."""
        if self.atual is None or not self.anterior:
            return None
        return (self.atual - self.anterior) / self.anterior


# ============================================================================
# Serviço de relatórios
# ============================================================================
class ServicoRelatorios:
    def __init__(self, banco: BancoDados):
        self._banco = banco

    # ------------------------------------------------------------------
    # Indicadores do Painel Administrativo
    # ------------------------------------------------------------------
    def indicadores(self, periodo: Periodo) -> Indicadores:
        ini, fim = periodo.inicio_banco(), periodo.fim_banco()

        # Uma consulta conta os pedidos de cada situação no período.
        # BETWEEN ? AND ? funciona porque as datas estão em texto ordenável.
        p = self._banco.consultar_um(
            """SELECT
                   COUNT(*) AS total,
                   SUM(status = 'finalizado') AS finalizados,
                   SUM(status = 'cancelado')  AS cancelados,
                   SUM(status != 'cancelado' AND valor_centavos IS NULL) AS sem_valor
               FROM pedidos WHERE criado_em BETWEEN ? AND ?""", (ini, fim))
        # Observação: no SQLite, uma comparação como (status = 'finalizado')
        # vale 1 (verdadeiro) ou 0 (falso). Somá-las CONTA as linhas verdadeiras.

        # Vendas = pagamentos confirmados e não estornados.
        v = self._banco.consultar_um(
            f"""SELECT COALESCE(SUM(v.valor_centavos), 0) AS faturamento, COUNT(*) AS quantidade
                FROM vendas v WHERE {_VENDAS_DO_PERIODO}""", (ini, fim))
        itens = self._banco.valor(
            f"""SELECT COALESCE(SUM(i.quantidade), 0) FROM vendas v
                JOIN pedido_itens i ON i.pedido_id = v.pedido_id
                WHERE {_VENDAS_DO_PERIODO}""", (ini, fim))

        # Pendente: pedidos do período com valor, não cancelados e SEM venda ativa.
        pendente = self._banco.valor(
            """SELECT COALESCE(SUM(p.valor_centavos), 0) FROM pedidos p
               WHERE p.criado_em BETWEEN ? AND ? AND p.status != 'cancelado'
                 AND p.valor_centavos IS NOT NULL
                 AND NOT EXISTS (SELECT 1 FROM vendas v WHERE v.pedido_id = p.id AND v.estornada = 0)""",
            (ini, fim))

        # Situação atual (independe do período escolhido).
        agora = self._banco.consultar_um(
            "SELECT SUM(status = ?) AS aguardando, SUM(status = ?) AS preparando, "
            "SUM(status = ?) AS prontos FROM pedidos",
            (STATUS_AGUARDANDO, STATUS_PREPARANDO, STATUS_PRONTO))

        return Indicadores(
            total_pedidos=p["total"], finalizados=p["finalizados"] or 0,
            cancelados=p["cancelados"] or 0, aguardando_agora=agora["aguardando"] or 0,
            em_preparacao=agora["preparando"] or 0, prontos_agora=agora["prontos"] or 0,
            faturamento=v["faturamento"], quantidade_vendas=v["quantidade"],
            itens_vendidos=itens, pendente=pendente, pedidos_sem_valor=p["sem_valor"] or 0)

    # ------------------------------------------------------------------
    # Histórico de pedidos
    # ------------------------------------------------------------------
    def historico(self, numero: Optional[str] = None, dia: Optional[date] = None,
                  status: Optional[str] = None, limite: int = 1000) -> list[RegistroHistorico]:
        """Pedidos do mais recente para o mais antigo, com filtros opcionais.

        Os filtros são montados aos poucos: cada filtro informado acrescenta
        uma condição ao WHERE e um valor à lista de parâmetros. Os valores
        SEMPRE vão como parâmetros "?" (nunca colados no texto do SQL)."""
        condicoes, parametros = [], []
        if numero:
            # LIKE com "%" permite busca parcial: "25" encontra "0025" e "2501".
            condicoes.append("p.numero LIKE ?")
            parametros.append(f"%{numero}%")
        if dia:
            condicoes.append("p.criado_em BETWEEN ? AND ?")
            parametros += [f"{dia.isoformat()} 00:00:00", f"{dia.isoformat()} 23:59:59"]
        if status:
            condicoes.append("p.status = ?")
            parametros.append(status)
        where = ("WHERE " + " AND ".join(condicoes)) if condicoes else ""

        # As duas subconsultas "(SELECT ... WHERE i.pedido_id = p.id)" são
        # calculadas para cada pedido: a quantidade de itens e um resumo em
        # texto (GROUP_CONCAT junta várias linhas em um único texto).
        linhas = self._banco.consultar(
            f"""SELECT p.id, p.numero, p.criado_em, p.status, p.valor_centavos,
                       v.forma_pagamento, v.tipo_cartao, v.estornada,
                       (SELECT COALESCE(SUM(i.quantidade), 0) FROM pedido_itens i
                         WHERE i.pedido_id = p.id) AS qtd_itens,
                       (SELECT GROUP_CONCAT(i.quantidade || '× ' || i.nome_produto, ', ')
                          FROM pedido_itens i WHERE i.pedido_id = p.id) AS resumo
                FROM pedidos p
                LEFT JOIN vendas v ON v.pedido_id = p.id
                {where}
                ORDER BY p.criado_em DESC, p.id DESC
                LIMIT ?""", (*parametros, limite))
        return [RegistroHistorico(
                    id=l["id"], numero=l["numero"], criado_em=do_banco(l["criado_em"]),
                    status=l["status"], valor=l["valor_centavos"],
                    forma_pagamento=l["forma_pagamento"], tipo_cartao=l["tipo_cartao"],
                    estornada=bool(l["estornada"]), quantidade_itens=l["qtd_itens"],
                    resumo_itens=l["resumo"] or "")
                for l in linhas]

    def contar_pedidos_no_dia(self, dia: date) -> int:
        return self._banco.valor(
            "SELECT COUNT(*) FROM pedidos WHERE criado_em BETWEEN ? AND ?",
            (f"{dia.isoformat()} 00:00:00", f"{dia.isoformat()} 23:59:59"))

    def itens_do_pedido(self, pedido_id: int) -> list[ItemPedido]:
        """Produtos de um pedido, com o preço praticado na venda."""
        return carregar_itens(self._banco, [pedido_id]).get(pedido_id, [])

    def eventos(self, pedido_id: int) -> list[EventoPedido]:
        """Linha do tempo de status de um pedido, do primeiro ao último."""
        linhas = self._banco.consultar(
            "SELECT * FROM pedido_eventos WHERE pedido_id = ? ORDER BY momento, id", (pedido_id,))
        return [EventoPedido(l["status_anterior"], l["status_novo"], do_banco(l["momento"]),
                             l["observacao"]) for l in linhas]

    def venda_do_pedido(self, pedido_id: int) -> Optional[DetalheVenda]:
        linha = self._banco.consultar_um("SELECT * FROM vendas WHERE pedido_id = ?", (pedido_id,))
        if linha is None:
            return None
        return DetalheVenda(
            valor=linha["valor_centavos"], forma=linha["forma_pagamento"],
            tipo_cartao=linha["tipo_cartao"], registrado_em=do_banco(linha["registrado_em"]),
            valor_recebido=linha["valor_recebido_centavos"], troco=linha["troco_centavos"],
            estornada=bool(linha["estornada"]), estornada_em=do_banco(linha["estornada_em"]))

    # ------------------------------------------------------------------
    # Séries para gráficos
    # ------------------------------------------------------------------
    def serie_pedidos(self, periodo: Periodo, agrupamento: str) -> list[PontoSerie]:
        """Quantidade de pedidos criados (não cancelados) por dia, semana ou mês."""
        linhas = self._banco.consultar(
            """SELECT date(criado_em) AS dia, COUNT(*) AS valor FROM pedidos
               WHERE criado_em BETWEEN ? AND ? AND status != ?
               GROUP BY dia""", (periodo.inicio_banco(), periodo.fim_banco(), STATUS_CANCELADO))
        return self._agrupar(linhas, periodo, agrupamento)

    def serie_vendas(self, periodo: Periodo, agrupamento: str) -> list[PontoSerie]:
        """Quantidade de vendas (pedidos pagos) por dia, semana ou mês."""
        linhas = self._banco.consultar(
            f"""SELECT date(v.registrado_em) AS dia, COUNT(*) AS valor FROM vendas v
                WHERE {_VENDAS_DO_PERIODO} GROUP BY dia""",
            (periodo.inicio_banco(), periodo.fim_banco()))
        return self._agrupar(linhas, periodo, agrupamento)

    def serie_faturamento(self, periodo: Periodo, agrupamento: str) -> list[PontoSerie]:
        """Faturamento (centavos de vendas pagas) por dia, semana ou mês."""
        linhas = self._banco.consultar(
            f"""SELECT date(v.registrado_em) AS dia, SUM(v.valor_centavos) AS valor FROM vendas v
                WHERE {_VENDAS_DO_PERIODO} GROUP BY dia""",
            (periodo.inicio_banco(), periodo.fim_banco()))
        return self._agrupar(linhas, periodo, agrupamento)

    def serie_itens(self, periodo: Periodo, agrupamento: str,
                    categoria_id: Optional[int] = None) -> list[PontoSerie]:
        """Quantidade de produtos vendidos por dia/semana/mês (opcionalmente
        de uma só categoria — ex.: quantos hambúrgueres por dia)."""
        filtro, parametros = "", [periodo.inicio_banco(), periodo.fim_banco()]
        if categoria_id is not None:
            filtro = "AND i.categoria_id = ?"
            parametros.append(categoria_id)
        linhas = self._banco.consultar(
            f"""SELECT date(v.registrado_em) AS dia, SUM(i.quantidade) AS valor FROM vendas v
                JOIN pedido_itens i ON i.pedido_id = v.pedido_id
                WHERE {_VENDAS_DO_PERIODO} {filtro} GROUP BY dia""", parametros)
        return self._agrupar(linhas, periodo, agrupamento)

    @staticmethod
    def _agrupar(linhas, periodo: Periodo, agrupamento: str) -> list[PontoSerie]:
        """Transforma totais POR DIA em totais por dia/semana/mês.

        Dias sem nenhum pedido não aparecem no resultado do banco; aqui eles
        são preenchidos com ZERO. Sem isso, o gráfico "pularia" dias e daria
        a impressão errada de movimento contínuo."""
        por_dia = {date.fromisoformat(l["dia"]): l["valor"] for l in linhas}
        pontos: list[PontoSerie] = []

        if agrupamento == "dia":
            atual = periodo.inicio
            while atual <= periodo.fim:
                pontos.append(PontoSerie(
                    atual.strftime("%d/%m"),
                    f"{DIAS_SEMANA[atual.weekday()]}, {formatar_data(atual)}",
                    por_dia.get(atual, 0)))
                atual += timedelta(days=1)

        elif agrupamento == "semana":
            # Semanas de segunda a domingo. `weekday()` = 0 na segunda-feira.
            inicio_semana = periodo.inicio - timedelta(days=periodo.inicio.weekday())
            while inicio_semana <= periodo.fim:
                a = max(inicio_semana, periodo.inicio)                     # Não sai do período
                b = min(inicio_semana + timedelta(days=6), periodo.fim)
                total = sum(v for d, v in por_dia.items() if a <= d <= b)
                pontos.append(PontoSerie(
                    a.strftime("%d/%m"),
                    f"Semana de {a.strftime('%d/%m')} a {b.strftime('%d/%m/%Y')}", total))
                inicio_semana += timedelta(days=7)

        elif agrupamento == "mes":
            ano, mes = periodo.inicio.year, periodo.inicio.month
            while (ano, mes) <= (periodo.fim.year, periodo.fim.month):
                total = sum(v for d, v in por_dia.items() if (d.year, d.month) == (ano, mes))
                pontos.append(PontoSerie(f"{MESES_CURTOS[mes - 1]}/{ano % 100:02d}",
                                         f"{MESES[mes - 1]} de {ano}", total))
                mes += 1
                if mes > 12:
                    ano, mes = ano + 1, 1
        else:
            raise ValueError(f"Agrupamento desconhecido: {agrupamento}")
        return pontos

    def formas_pagamento(self, periodo: Periodo) -> dict[str, tuple[int, int]]:
        """{modalidade: (quantidade, total em centavos)} das vendas do período.

        Modalidades: "dinheiro", "pix", "debito", "credito" — e "cartao" para
        vendas antigas no cartão, registradas sem o detalhe débito/crédito."""
        linhas = self._banco.consultar(
            f"""SELECT v.forma_pagamento, v.tipo_cartao, COUNT(*) AS qtd, SUM(v.valor_centavos) AS total
                FROM vendas v WHERE {_VENDAS_DO_PERIODO}
                GROUP BY v.forma_pagamento, v.tipo_cartao""",
            (periodo.inicio_banco(), periodo.fim_banco()))
        resultado: dict[str, tuple[int, int]] = {}
        for l in linhas:
            chave = modalidade_do_banco(l["forma_pagamento"], l["tipo_cartao"])
            qtd, total = resultado.get(chave, (0, 0))
            resultado[chave] = (qtd + l["qtd"], total + l["total"])
        return resultado

    # ------------------------------------------------------------------
    # Produtos vendidos
    # ------------------------------------------------------------------
    def produtos_vendidos(self, periodo: Periodo) -> list[VendaProduto]:
        """Quantidade e faturamento de cada produto no período, do mais vendido
        para o menos vendido.

        Inclui os produtos ATIVOS que não venderam nada (quantidade 0): eles
        são justamente os "menos vendidos". Produtos desativados só aparecem
        se tiveram vendas no período.

        `WITH vendidos AS (...)` cria uma "tabela temporária" com os totais por
        produto; depois ela é ligada ao cadastro com LEFT JOIN (que mantém os
        produtos sem venda, com quantidade NULL → 0)."""
        linhas = self._banco.consultar(
            f"""WITH vendidos AS (
                    SELECT i.produto_id, SUM(i.quantidade) AS qtd, SUM(i.subtotal_centavos) AS total
                    FROM vendas v JOIN pedido_itens i ON i.pedido_id = v.pedido_id
                    WHERE {_VENDAS_DO_PERIODO}
                    GROUP BY i.produto_id)
                SELECT p.id, p.nome, c.nome AS categoria, p.ativo,
                       COALESCE(vd.qtd, 0) AS qtd, COALESCE(vd.total, 0) AS total
                FROM produtos p
                JOIN categorias c ON c.id = p.categoria_id
                LEFT JOIN vendidos vd ON vd.produto_id = p.id
                WHERE p.ativo = 1 OR vd.qtd IS NOT NULL
                ORDER BY qtd DESC, total DESC, p.nome COLLATE NOCASE""",
            (periodo.inicio_banco(), periodo.fim_banco()))
        return [VendaProduto(l["id"], l["nome"], l["categoria"], bool(l["ativo"]),
                             l["qtd"], l["total"]) for l in linhas]

    def categorias_vendidas(self, periodo: Periodo) -> list[VendaCategoria]:
        """Quantidade de produtos e faturamento por categoria, na ordem do
        cardápio. Usa a categoria GRAVADA NO ITEM (a da época da venda)."""
        linhas = self._banco.consultar(
            f"""WITH vendidos AS (
                    SELECT i.categoria_id, SUM(i.quantidade) AS qtd, SUM(i.subtotal_centavos) AS total
                    FROM vendas v JOIN pedido_itens i ON i.pedido_id = v.pedido_id
                    WHERE {_VENDAS_DO_PERIODO}
                    GROUP BY i.categoria_id)
                SELECT c.nome, COALESCE(vd.qtd, 0) AS qtd, COALESCE(vd.total, 0) AS total
                FROM categorias c LEFT JOIN vendidos vd ON vd.categoria_id = c.id
                ORDER BY c.ordem, c.nome""",
            (periodo.inicio_banco(), periodo.fim_banco()))
        return [VendaCategoria(l["nome"], l["qtd"], l["total"]) for l in linhas]

    def comparativo(self, periodo: Periodo) -> list[ItemComparativo]:
        """Compara o período escolhido com o período anterior de mesmo tamanho."""
        atual, anterior = self.indicadores(periodo), self.indicadores(periodo.anterior())
        return [
            ItemComparativo("Vendas (pedidos pagos)", atual.quantidade_vendas,
                            anterior.quantidade_vendas, False, True),
            ItemComparativo("Faturamento", atual.faturamento, anterior.faturamento, True, True),
            ItemComparativo("Itens vendidos", atual.itens_vendidos, anterior.itens_vendidos, False, True),
            ItemComparativo("Ticket médio", atual.ticket_medio, anterior.ticket_medio, True, True),
            ItemComparativo("Cancelamentos", atual.cancelados, anterior.cancelados, False, False),
        ]

