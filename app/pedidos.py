"""
pedidos.py — Regras de negócio dos pedidos (o "cérebro" do sistema).

Este arquivo NÃO sabe que existe uma interface gráfica. Ele só cuida de:
    • registrar QUAIS produtos cada cliente comprou (com o preço da época);
    • guardar os pedidos ativos (aguardando pagamento, em preparação e prontos);
    • GRAVAR tudo no banco de dados, para nada se perder ao fechar o programa;
    • validar número do pedido, itens, valor e forma de pagamento;
    • impedir pedidos duplicados e pagamentos em dobro;
    • avisar quem estiver "ouvindo" sempre que algo mudar.

Separar a lógica da interface é uma boa prática muito usada no mercado:
você poderia trocar o Tkinter por um site, por exemplo, e este arquivo
continuaria funcionando sem nenhuma alteração.

---------------------------------------------------------------------------
Ciclo de vida de um pedido (status)
---------------------------------------------------------------------------

    aguardando pagamento ──(pagou)──▶ em preparação ──▶ pronto ──▶ finalizado
             │                              │              │
             └──────────────────────────────┴──────────────┴──▶ cancelado

    0. O caixa precisa estar ABERTO (e dentro do horário de funcionamento).
    1. O vendedor escolhe os produtos e confirma → "aguardando pagamento".
       O NÚMERO do pedido é gerado automaticamente nesse momento.
    2. O cliente paga (forma obrigatória)        → "em preparação" (vai à cozinha).
    3. A cozinha termina                         → "pronto".
    4. O cliente retira                          → "finalizado" (sai da tela,
                                                   mas CONTINUA no banco).
    • Cada mudança gera uma linha em `pedido_eventos` (com horário): é o
      histórico de alterações do pedido.

---------------------------------------------------------------------------
Como as janelas se comunicam? (Padrão Observador / "Observer")
---------------------------------------------------------------------------
Existe UM objeto `GerenciadorPedidos`, compartilhado por todas as janelas:

    ┌──────────────────┐  criar / pagar / mover / cancelar ┌───────────────────┐
    │ Janela de Edição │ ────────────────────────────────▶ │ GerenciadorPedidos│──▶ banco
    └──────────────────┘                                   └─────────┬─────────┘
             ▲                                                       │ notifica
             │            "os pedidos mudaram!"                      │ todos os
             └──────────────┬─────────────────────┬──────────────────┘ ouvintes
                            ▼                     ▼
                  ┌──────────────────┐  ┌──────────────────────┐
                  │    Dashboard     │  │ Painel Administrativo│
                  └──────────────────┘  └──────────────────────┘

Cada janela se "inscreve" no gerenciador entregando uma função (callback).
Quando um pedido muda, o gerenciador chama todas essas funções e as janelas
se redesenham NA HORA. (O código de inscrição fica em observavel.py.)
"""

from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime
from typing import Iterable, Optional, Sequence

from app.banco import BancoDados
from app.caixa import GerenciadorCaixa
from app.config import (AVISO_FIM_NUMERACAO, DIGITOS_PEDIDO, NUMERO_MAXIMO_PEDIDO,
                        QUANTIDADE_MAXIMA_ITEM, VALOR_MAXIMO_CENTAVOS)
# Os erros ficam em erros.py; importá-los aqui permite que outros arquivos
# continuem escrevendo `from app.pedidos import PedidoDuplicadoError`.
from app.erros import (CaixaFechadoError, ErroPedido, NumeracaoEsgotadaError,  # noqa: F401
                       PagamentoInvalidoError, PedidoDuplicadoError, PedidoInvalidoError,
                       PedidoNaoEncontradoError)
from app.observavel import Observavel
from app.utilidades import agora_banco, do_banco, formatar_reais

# O módulo `logging` registra mensagens técnicas no terminal. É melhor do que
# `print` porque indica a gravidade (INFO, ERRO...) e o arquivo de origem.
log = logging.getLogger(__name__)


# ============================================================================
# Status
# ============================================================================
# Usar constantes evita erros de digitação: se você escrever STATUS_PRONT,
# o Python acusa o erro; se escrever "pront" entre aspas, ninguém percebe.
STATUS_AGUARDANDO = "aguardando_pagamento"
STATUS_PREPARANDO = "preparando"
STATUS_PRONTO = "pronto"
STATUS_FINALIZADO = "finalizado"
STATUS_CANCELADO = "cancelado"
# Os que aparecem nas telas de operação (os demais ficam só no histórico).
STATUS_ATIVOS = (STATUS_AGUARDANDO, STATUS_PREPARANDO, STATUS_PRONTO)

# Nome de cada status para exibição (na ordem do fluxo).
NOMES_STATUS = {
    STATUS_AGUARDANDO: "Aguardando pagamento",
    STATUS_PREPARANDO: "Em preparação",
    STATUS_PRONTO: "Pronto",
    STATUS_FINALIZADO: "Finalizado",
    STATUS_CANCELADO: "Cancelado",
}


# ============================================================================
# Formas de pagamento
# ============================================================================
# No BANCO, o pagamento é gravado em duas colunas: `forma_pagamento`
# ("dinheiro", "cartao" ou "pix") e, só no cartão, `tipo_cartao` ("debito" ou
# "credito"). Assim os bancos de versões anteriores continuam válidos.
FORMAS_PAGAMENTO = {"dinheiro": "Dinheiro", "cartao": "Cartão", "pix": "PIX"}
TIPOS_CARTAO = {"debito": "Débito", "credito": "Crédito"}

# Para o USUÁRIO, são 4 opções ("modalidades"). Cada uma corresponde a um
# par (forma, tipo_cartao) do banco. A ordem aqui é a ordem dos botões.
MODALIDADES = {
    "dinheiro": "Dinheiro",
    "pix": "PIX",
    "debito": "Cartão de débito",
    "credito": "Cartão de crédito",
}
_MODALIDADE_NO_BANCO = {
    "dinheiro": ("dinheiro", None),
    "pix": ("pix", None),
    "debito": ("cartao", "debito"),
    "credito": ("cartao", "credito"),
}


def modalidade_para_banco(modalidade: str) -> tuple[str, Optional[str]]:
    """"debito" → ("cartao", "debito"). Lança erro se a modalidade for inválida."""
    if modalidade not in _MODALIDADE_NO_BANCO:
        raise PagamentoInvalidoError("Selecione a forma de pagamento.")
    return _MODALIDADE_NO_BANCO[modalidade]


def modalidade_do_banco(forma: Optional[str], tipo_cartao: Optional[str]) -> Optional[str]:
    """Caminho inverso: ("cartao", "credito") → "credito".
    Vendas antigas no cartão, sem débito/crédito, devolvem "cartao"."""
    if forma == "cartao":
        return tipo_cartao if tipo_cartao in TIPOS_CARTAO else "cartao"
    return forma


def descrever_forma(forma: Optional[str], tipo_cartao: Optional[str] = None,
                    curto: bool = False) -> str:
    """Nome amigável do pagamento.

        descrever_forma("pix")                     → "PIX"
        descrever_forma("cartao", "credito")       → "Cartão de crédito"
        descrever_forma("cartao", "credito", True) → "Crédito"   (para espaços pequenos)
        descrever_forma("cartao", None)            → "Cartão"    (vendas antigas, sem o detalhe)
    """
    if forma is None:
        return "—"
    if forma == "cartao" and tipo_cartao in TIPOS_CARTAO:
        nome = TIPOS_CARTAO[tipo_cartao]
        return nome if curto else f"Cartão de {nome.lower()}"
    return FORMAS_PAGAMENTO.get(forma, forma)


# ============================================================================
# Modelos de dados
# ============================================================================
# `@dataclass` cria automaticamente o __init__ e outros métodos a partir dos
# atributos declarados.
@dataclass
class ItemPedido:
    """Um produto vendido em um pedido, com os dados CONGELADOS da venda:
    se o preço do cardápio mudar amanhã, este item continua com o preço de hoje."""
    produto_id: int
    nome: str
    categoria_id: int
    preco_unitario: int       # centavos, no momento da venda
    quantidade: int

    @property
    def subtotal(self) -> int:
        return self.preco_unitario * self.quantidade


@dataclass
class Pedido:
    id: int                                   # Identificador interno (chave do banco)
    codigo: str                               # Número do pedido, sempre 4 dígitos (ex.: "0025")
    status: str                               # Um dos STATUS_... acima
    criado_em: datetime                       # Momento do cadastro
    pronto_em: Optional[datetime] = None      # Preenchido quando ficar pronto
    valor_centavos: Optional[int] = None      # Total do pedido (soma dos itens)
    forma_pagamento: Optional[str] = None     # Preenchido quando o pedido for PAGO
    tipo_cartao: Optional[str] = None         # "debito"/"credito" (só se forma = cartão)
    itens: list[ItemPedido] = field(default_factory=list)   # O que o cliente comprou

    # Por que `id` E `codigo`? Com o histórico permanente, o número "0025" pode
    # aparecer em dias diferentes (a regra de duplicados vale só para pedidos
    # ATIVOS). O `id` diferencia cada pedido para sempre; o `codigo` é o que o
    # cliente vê.

    @property
    def pago(self) -> bool:
        return self.forma_pagamento is not None

    @property
    def quantidade_itens(self) -> int:
        return sum(item.quantidade for item in self.itens)


@dataclass
class ResultadoPagamento:
    """O que o sistema devolve ao confirmar um pagamento (para mostrar na tela)."""
    numero: str
    valor: int                    # Total cobrado (centavos)
    modalidade: str               # "dinheiro", "pix", "debito" ou "credito"
    valor_recebido: Optional[int] = None   # Só no dinheiro
    troco: Optional[int] = None            # Só no dinheiro


@dataclass
class NumeracaoPedidos:
    """Situação da sequência de numeração automática (para as telas)."""
    sequencia_id: int
    ordem: int                    # 1ª, 2ª... sequência (quantas já existiram)
    ultimo_numero: int            # Último número entregue (0 = nenhum ainda)
    iniciada_em: datetime

    @property
    def restantes(self) -> int:
        """Quantos números ainda podem ser usados nesta sequência."""
        return NUMERO_MAXIMO_PEDIDO - self.ultimo_numero

    @property
    def esgotada(self) -> bool:
        return self.restantes <= 0

    @property
    def perto_do_fim(self) -> bool:
        return 0 < self.restantes <= AVISO_FIM_NUMERACAO

    @property
    def ultimo_codigo(self) -> Optional[str]:
        return formatar_numero(self.ultimo_numero) if self.ultimo_numero else None


def formatar_numero(numero: int) -> str:
    """42 → "0042". O número é guardado como TEXTO com zeros à esquerda:
    se fosse um int, "0042" viraria 42 e os zeros se perderiam."""
    return f"{numero:0{DIGITOS_PEDIDO}d}"


def mensagem_numeracao_esgotada() -> str:
    return (f"A numeração dos pedidos chegou a {formatar_numero(NUMERO_MAXIMO_PEDIDO)}, o último "
            f"número com {DIGITOS_PEDIDO} dígitos.\n\nNão é possível registrar novos pedidos nesta "
            "sequência. Peça ao administrador para iniciar uma nova sequência em "
            "Área Administrativa › Caixa › Numeração dos pedidos.")


def resumir_itens(itens: Sequence[ItemPedido], limite: int = 3, separador: str = " · ") -> str:
    """Texto curto com os itens: "2× X-Burger · 1× Coca-Cola · +2 itens".
    Usado nos cards de pedido, onde não cabe a lista inteira."""
    partes = [f"{item.quantidade}× {item.nome}" for item in itens[:limite]]
    if len(itens) > limite:
        resto = len(itens) - limite
        partes.append(f"+{resto} {'item' if resto == 1 else 'itens'}")
    return separador.join(partes)


def carregar_itens(banco: BancoDados, pedido_ids: Iterable[int]) -> dict[int, list[ItemPedido]]:
    """Busca os itens de VÁRIOS pedidos com uma única consulta.
    Devolve {id do pedido: [itens]} (pedidos sem itens não aparecem)."""
    ids = list(pedido_ids)
    resultado: dict[int, list[ItemPedido]] = {}
    if not ids:
        return resultado
    # Um "?" para cada id: "IN (?, ?, ?)". Os valores continuam indo como
    # parâmetros (nunca colados no SQL).
    marcadores = ", ".join("?" * len(ids))
    linhas = banco.consultar(
        f"""SELECT * FROM pedido_itens WHERE pedido_id IN ({marcadores})
            ORDER BY pedido_id, id""", ids)
    for l in linhas:
        resultado.setdefault(l["pedido_id"], []).append(ItemPedido(
            produto_id=l["produto_id"], nome=l["nome_produto"], categoria_id=l["categoria_id"],
            preco_unitario=l["preco_unitario_centavos"], quantidade=l["quantidade"]))
    return resultado


# ============================================================================
# Gerenciador de pedidos
# ============================================================================
class GerenciadorPedidos(Observavel):
    """Guarda os pedidos ativos, aplica todas as regras e grava no banco."""

    def __init__(self, banco: BancoDados, caixa: GerenciadorCaixa) -> None:
        super().__init__()   # Inicializa a lista de ouvintes (classe Observavel)
        self._banco = banco
        # O caixa é consultado antes de registrar pagamentos (precisa estar aberto).
        self._caixa = caixa

        # Listas em memória com os pedidos ATIVOS, para as telas lerem rápido
        # (o "_" no início indica que são de uso interno: as janelas não devem
        # alterá-las diretamente, e sim pelos métodos).
        self._aguardando: list[Pedido] = []
        self._preparando: list[Pedido] = []
        self._prontos: list[Pedido] = []
        self._carregar_ativos()

    def _lista_do_status(self, status: str) -> list[Pedido]:
        """Lista em memória correspondente a um status ativo."""
        return {STATUS_AGUARDANDO: self._aguardando, STATUS_PREPARANDO: self._preparando,
                STATUS_PRONTO: self._prontos}[status]

    def _carregar_ativos(self) -> None:
        """Ao abrir o programa, recarrega do banco os pedidos que ainda estavam
        ativos. Assim, fechar o programa sem querer não faz a cozinha perder
        os pedidos em andamento."""
        # LEFT JOIN traz o pedido mesmo que ele não tenha venda (não pago);
        # nesse caso, forma_pagamento vem como NULL (None no Python).
        linhas = self._banco.consultar(
            f"""SELECT p.*, v.forma_pagamento, v.tipo_cartao
                FROM pedidos p
                LEFT JOIN vendas v ON v.pedido_id = p.id AND v.estornada = 0
                WHERE p.status IN ({", ".join("?" * len(STATUS_ATIVOS))})
                ORDER BY COALESCE(p.pronto_em, p.criado_em), p.id""", STATUS_ATIVOS)
        itens = carregar_itens(self._banco, (l["id"] for l in linhas))
        for linha in linhas:
            pedido = self._pedido_da_linha(linha)
            pedido.itens = itens.get(pedido.id, [])
            self._lista_do_status(pedido.status).append(pedido)
        if linhas:
            log.info("%d pedido(s) ativo(s) recuperado(s) do banco.", len(linhas))

    @staticmethod
    def _pedido_da_linha(linha: sqlite3.Row) -> Pedido:
        """Converte uma linha do banco em um objeto Pedido."""
        return Pedido(
            id=linha["id"], codigo=linha["numero"], status=linha["status"],
            criado_em=do_banco(linha["criado_em"]), pronto_em=do_banco(linha["pronto_em"]),
            valor_centavos=linha["valor_centavos"], forma_pagamento=linha["forma_pagamento"],
            tipo_cartao=linha["tipo_cartao"])

    # ------------------------------------------------------------------
    # Consultas (somente leitura)
    # ------------------------------------------------------------------
    # `@property` permite acessar um método como se fosse um atributo:
    # `gerenciador.preparando` em vez de `gerenciador.preparando()`.
    # Devolvemos uma TUPLA (imutável), e não a lista original, para que
    # nenhuma janela consiga modificar os dados "por fora" das regras.
    @property
    def aguardando(self) -> tuple[Pedido, ...]:
        return tuple(self._aguardando)

    @property
    def preparando(self) -> tuple[Pedido, ...]:
        return tuple(self._preparando)

    @property
    def prontos(self) -> tuple[Pedido, ...]:
        return tuple(self._prontos)

    @property
    def total(self) -> int:
        """Total de pedidos ATIVOS (aguardando, em preparação e prontos)."""
        return len(self._aguardando) + len(self._preparando) + len(self._prontos)

    def _ativos(self) -> list[Pedido]:
        return self._aguardando + self._preparando + self._prontos

    def buscar_ativo(self, codigo: str) -> Optional[Pedido]:
        """Pedido ativo com esse número (ou None)."""
        for pedido in self._ativos():
            if pedido.codigo == codigo:
                return pedido
        return None

    # ------------------------------------------------------------------
    # Numeração automática
    # ------------------------------------------------------------------
    # Como funciona:
    #   • A tabela `sequencias_pedidos` guarda o ÚLTIMO número entregue.
    #   • Ao confirmar um pedido, DENTRO da mesma transação que o grava, o
    #     sistema soma 1 a esse número e o usa no pedido novo.
    #   • A transação é "imediata" (BEGIN IMMEDIATE): o banco fica reservado
    #     do momento da leitura até o COMMIT, então dois pedidos nunca leem
    #     o mesmo "último número" (o segundo espera o primeiro terminar).
    #   • Se algo falhar, o ROLLBACK desfaz também o contador: nenhum número
    #     é "pulado" por erro. Pedidos cancelados mantêm o seu número.
    #   • A data/hora do computador não participa da conta: mudar o relógio
    #     não gera números repetidos.
    def numeracao(self) -> NumeracaoPedidos:
        """Situação da sequência de numeração em uso."""
        linha = self._banco.consultar_um(
            """SELECT s.*, (SELECT COUNT(*) FROM sequencias_pedidos t WHERE t.id <= s.id) AS ordem
               FROM sequencias_pedidos s WHERE s.encerrada_em IS NULL""")
        return NumeracaoPedidos(linha["id"], linha["ordem"], linha["ultimo_numero"],
                                do_banco(linha["iniciada_em"]))

    def previsao_proximo_numero(self) -> Optional[str]:
        """Número que o PRÓXIMO pedido deve receber (só para exibir na tela).
        O número definitivo é gerado na gravação, de forma segura. None se a
        sequência chegou ao fim."""
        numero = self.numeracao().ultimo_numero + 1
        # Pula números ocupados por pedidos ATIVOS antigos (do tempo em que o
        # número era digitado), exatamente como a gravação faz.
        while numero <= NUMERO_MAXIMO_PEDIDO and self.existe(formatar_numero(numero)):
            numero += 1
        return formatar_numero(numero) if numero <= NUMERO_MAXIMO_PEDIDO else None

    @staticmethod
    def _gerar_numero(con: sqlite3.Connection) -> tuple[int, str]:
        """Reserva o próximo número da sequência. Deve ser chamada DENTRO da
        transação que grava o pedido. Devolve (id da sequência, "0042")."""
        sequencia = con.execute(
            "SELECT id, ultimo_numero FROM sequencias_pedidos WHERE encerrada_em IS NULL").fetchone()
        numero = sequencia["ultimo_numero"]
        while True:
            numero += 1
            if numero > NUMERO_MAXIMO_PEDIDO:
                raise NumeracaoEsgotadaError(mensagem_numeracao_esgotada())
            codigo = formatar_numero(numero)
            # Um pedido ATIVO antigo (digitado à mão) pode estar usando este
            # número: ele é pulado, para não haver dois pedidos iguais na tela.
            ocupado = con.execute(
                f"SELECT 1 FROM pedidos WHERE numero = ? AND status IN "
                f"({', '.join('?' * len(STATUS_ATIVOS))})", (codigo, *STATUS_ATIVOS)).fetchone()
            if not ocupado:
                break
        con.execute("UPDATE sequencias_pedidos SET ultimo_numero = ? WHERE id = ?",
                    (numero, sequencia["id"]))
        return sequencia["id"], codigo

    def iniciar_nova_sequencia(self) -> NumeracaoPedidos:
        """Encerra a sequência atual e começa outra a partir de 0001.

        Só é permitido quando a sequência atual chegou a 9999. Os pedidos
        antigos continuam no histórico com os seus números (e a sequência a
        que pertencem), então nada se mistura nem se perde."""
        atual = self.numeracao()
        if not atual.esgotada:
            raise PedidoInvalidoError(
                f"A sequência atual ainda tem {atual.restantes} números disponíveis. "
                "Uma nova sequência só pode ser iniciada quando a atual chegar a "
                f"{formatar_numero(NUMERO_MAXIMO_PEDIDO)}.")
        agora = agora_banco()
        with self._banco.transacao(imediata=True) as con:
            con.execute("UPDATE sequencias_pedidos SET encerrada_em = ? WHERE id = ?",
                        (agora, atual.sequencia_id))
            con.execute("INSERT INTO sequencias_pedidos (iniciada_em, ultimo_numero) VALUES (?, 0)",
                        (agora,))
        log.info("Nova sequência de numeração iniciada (a anterior chegou a %s).",
                 formatar_numero(NUMERO_MAXIMO_PEDIDO))
        self._notificar()
        return self.numeracao()

    # ------------------------------------------------------------------
    # Validação
    # ------------------------------------------------------------------
    def existe(self, codigo: str) -> bool:
        """Diz se o número está em uso por um pedido ATIVO (aguardando
        pagamento, em preparação ou pronto)."""
        return self.buscar_ativo(codigo) is not None

    def _conferir_itens(self, itens: Sequence[tuple[int, int]]) -> list[ItemPedido]:
        """Valida os itens escolhidos e devolve-os com nome e preço ATUAIS do
        cardápio (lidos do banco, que é a fonte oficial dos preços)."""
        # Regra 1: pedido sem produtos não pode ser confirmado.
        if not itens:
            raise PedidoInvalidoError("Adicione pelo menos um produto ao pedido.")

        # Junta repetições: [(7, 1), (7, 2)] vira {7: 3}.
        quantidades: dict[int, int] = {}
        for produto_id, quantidade in itens:
            quantidades[produto_id] = quantidades.get(produto_id, 0) + quantidade

        marcadores = ", ".join("?" * len(quantidades))
        produtos = {l["id"]: l for l in self._banco.consultar(
            f"SELECT id, nome, categoria_id, preco_centavos, ativo FROM produtos "
            f"WHERE id IN ({marcadores})", list(quantidades))}

        conferidos = []
        for produto_id, quantidade in quantidades.items():
            p = produtos.get(produto_id)
            if p is None:
                raise PedidoInvalidoError("Um dos produtos escolhidos não existe mais no cardápio.")
            if not p["ativo"]:
                raise PedidoInvalidoError(f"\"{p['nome']}\" foi desativado no cardápio. Remova-o do pedido.")
            if not 1 <= quantidade <= QUANTIDADE_MAXIMA_ITEM:
                raise PedidoInvalidoError(
                    f"Quantidade inválida para \"{p['nome']}\" (de 1 a {QUANTIDADE_MAXIMA_ITEM}).")
            conferidos.append(ItemPedido(produto_id, p["nome"], p["categoria_id"],
                                         p["preco_centavos"], quantidade))
        return conferidos

    # ------------------------------------------------------------------
    # Ações (cada uma corresponde a um botão da janela de edição)
    # ------------------------------------------------------------------
    def criar_pedido(self, itens: Sequence[tuple[int, int]]) -> Pedido:
        """Registra um pedido novo com os produtos escolhidos.

        `itens` é uma lista de pares (id do produto, quantidade), como a
        devolvida por Carrinho.para_pedido(). O NÚMERO do pedido não é
        informado: ele é gerado automaticamente (0001, 0002, ...).

        Ordem das conferências:
            1. produtos válidos e total maior que zero;
            2. já dentro da transação: em qual caixa o pedido entra (o caixa
               aberto, ou nenhum — o caixa fechado NÃO bloqueia o pedido);
            3. geração do número e gravação do pedido, dos itens e do evento.
        O pedido nasce AGUARDANDO PAGAMENTO: ele só vai para a cozinha depois
        que o pagamento for confirmado (ver registrar_pagamento)."""
        conferidos = self._conferir_itens(itens)
        # Itens GRATUITOS (molhos clássicos) têm preço 0: entram no pedido e
        # no histórico, mas não mudam o total.
        total = sum(item.subtotal for item in conferidos)
        # Regra 2: o total precisa ser válido (maior que zero e dentro do limite).
        if total <= 0:
            raise PedidoInvalidoError(
                "O valor total do pedido precisa ser maior que zero. Os molhos gratuitos "
                "acompanham outros produtos e não formam um pedido sozinhos.")
        if total > VALOR_MAXIMO_CENTAVOS:
            raise PedidoInvalidoError(
                f"O total passou do limite de {formatar_reais(VALOR_MAXIMO_CENTAVOS)}.")

        agora = agora_banco()
        try:
            # Tudo dentro de UMA transação imediata: caixa, número, pedido,
            # itens e evento. Se qualquer passo falhar, nada fica gravado pela
            # metade e o número NÃO é consumido.
            with self._banco.transacao(imediata=True) as con:
                # O pedido NÃO depende de caixa aberto: caixa_id fica vazio
                # (None) quando não há caixa aberto no momento.
                caixa_id = self._caixa.caixa_para_vendas()
                sequencia_id, codigo = self._gerar_numero(con)
                cursor = con.execute(
                    """INSERT INTO pedidos (numero, status, valor_centavos, criado_em,
                                            sequencia_id, caixa_id)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (codigo, STATUS_AGUARDANDO, total, agora, sequencia_id, caixa_id))
                pedido_id = cursor.lastrowid        # id gerado pelo AUTOINCREMENT
                for item in conferidos:
                    # Nome, categoria e preço são COPIADOS para o item: é isso
                    # que preserva o histórico se o cardápio mudar depois.
                    con.execute(
                        """INSERT INTO pedido_itens (pedido_id, produto_id, nome_produto, categoria_id,
                                                     preco_unitario_centavos, quantidade, subtotal_centavos)
                           VALUES (?, ?, ?, ?, ?, ?, ?)""",
                        (pedido_id, item.produto_id, item.nome, item.categoria_id,
                         item.preco_unitario, item.quantidade, item.subtotal))
                self._registrar_evento(con, pedido_id, None, STATUS_AGUARDANDO, agora,
                                       f"{sum(i.quantidade for i in conferidos)} item(ns) · "
                                       f"{formatar_reais(total)}")
        except sqlite3.IntegrityError:
            # Rede de segurança: os índices únicos do banco recusaram o número.
            # (Não deveria acontecer: o número vem da sequência.)
            log.exception("O banco recusou o número gerado para o pedido.")
            raise PedidoDuplicadoError("Não foi possível gerar um número único para o pedido. "
                                       "Tente novamente.") from None

        pedido = Pedido(id=pedido_id, codigo=codigo, status=STATUS_AGUARDANDO,
                        criado_em=do_banco(agora), valor_centavos=total, itens=conferidos)
        self._aguardando.append(pedido)
        log.info("Pedido %s registrado (aguardando pagamento): %s centavos.", codigo, total)
        self._notificar()
        return pedido

    def registrar_pagamento(self, pedido_id: int, modalidade: str,
                            valor_recebido: Optional[int] = None,
                            valor_centavos: Optional[int] = None) -> ResultadoPagamento:
        """Confirma o pagamento de um pedido e, se ele estava aguardando
        pagamento, envia-o para a preparação. Tudo em UMA transação.

        • `modalidade`: "dinheiro", "pix", "debito" ou "credito" (obrigatória).
        • `valor_recebido`: só no dinheiro — quanto o cliente entregou. Se
          ficar vazio, considera-se que pagou o valor exato (troco zero).
        • `valor_centavos`: só para pedidos ANTIGOS, cadastrados antes do
          cardápio (sem itens) e sem valor. Nos pedidos com itens, o valor é
          SEMPRE o total dos itens — não pode ser digitado.
        """
        forma, tipo_cartao = modalidade_para_banco(modalidade)   # Regra 3: forma obrigatória
        linha = self._banco.consultar_um("SELECT * FROM pedidos WHERE id = ?", (pedido_id,))
        if linha is None:
            raise PedidoNaoEncontradoError("Pedido não encontrado.")
        numero = linha["numero"]
        if linha["status"] == STATUS_CANCELADO:
            # Regra: pedido cancelado NUNCA é contabilizado como venda.
            raise PagamentoInvalidoError("Pedidos cancelados não podem receber pagamento.")
        # Conferimos "já pago" ANTES do caixa, para a mensagem apontar o
        # problema real. (O UNIQUE do banco continua como rede de segurança.)
        if self._banco.valor("SELECT COUNT(*) FROM vendas WHERE pedido_id = ?", (pedido_id,)):
            raise PagamentoInvalidoError(f"O pedido {numero} já está pago.")

        tem_itens = bool(self._banco.valor(
            "SELECT COUNT(*) FROM pedido_itens WHERE pedido_id = ?", (pedido_id,)))
        if linha["status"] == STATUS_AGUARDANDO and not tem_itens:
            raise PagamentoInvalidoError(f"O pedido {numero} não tem produtos e não pode ser pago.")
        valor = linha["valor_centavos"] if tem_itens else (valor_centavos or linha["valor_centavos"])
        # Regra 2: sem valor válido, não há pagamento.
        if valor is None or not 0 < valor <= VALOR_MAXIMO_CENTAVOS:
            raise PagamentoInvalidoError(f"Informe o valor do pedido {numero} para registrar o pagamento.")

        # Dinheiro: confere o valor entregue e calcula o troco.
        troco = None
        if forma == "dinheiro":
            recebido = valor if valor_recebido is None else valor_recebido
            if recebido < valor:
                raise PagamentoInvalidoError(
                    f"O valor recebido ({formatar_reais(recebido)}) é menor que o total "
                    f"({formatar_reais(valor)}). Faltam {formatar_reais(valor - recebido)}.")
            if recebido > VALOR_MAXIMO_CENTAVOS:
                raise PagamentoInvalidoError("Valor recebido muito alto. Confira a digitação.")
            troco = recebido - valor
        else:
            recebido = None          # PIX e cartão: o valor é exato, não há troco

        status_antes = linha["status"]
        status_depois = STATUS_PREPARANDO if status_antes == STATUS_AGUARDANDO else status_antes
        descricao = f"Pago com {MODALIDADES[modalidade]} · {formatar_reais(valor)}"
        if troco:
            descricao += f" (recebido {formatar_reais(recebido)}, troco {formatar_reais(troco)})"
        agora = agora_banco()
        try:
            with self._banco.transacao(imediata=True) as con:
                caixa_id = self._caixa.caixa_para_vendas()
                if not tem_itens:
                    con.execute("UPDATE pedidos SET valor_centavos = ? WHERE id = ?", (valor, pedido_id))
                con.execute(
                    """INSERT INTO vendas (pedido_id, caixa_id, valor_centavos, forma_pagamento,
                                           tipo_cartao, registrado_em, valor_recebido_centavos,
                                           troco_centavos)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (pedido_id, caixa_id, valor, forma, tipo_cartao, agora, recebido, troco))
                if status_depois != status_antes:
                    con.execute("UPDATE pedidos SET status = ? WHERE id = ?", (status_depois, pedido_id))
                # O pagamento também entra na linha do tempo do pedido.
                self._registrar_evento(con, pedido_id, status_antes, status_depois, agora, descricao)
        except sqlite3.IntegrityError:
            # A coluna vendas.pedido_id é UNIQUE: um pedido só pode ter UMA
            # venda. É isso que impede contar a mesma venda duas vezes.
            raise PagamentoInvalidoError(f"O pedido {numero} já está pago.") from None

        # Atualiza o pedido em memória (se ele estiver em alguma tela).
        for pedido in self._ativos():
            if pedido.id == pedido_id:
                pedido.valor_centavos = valor
                pedido.forma_pagamento, pedido.tipo_cartao = forma, tipo_cartao
                if status_depois != pedido.status:
                    self._lista_do_status(pedido.status).remove(pedido)
                    pedido.status = status_depois
                    self._lista_do_status(status_depois).append(pedido)
        log.info("Pagamento do pedido %s: %s", numero, descricao)
        self._notificar()
        self._caixa.vendas_alteradas()   # Os totais do caixa mudaram
        return ResultadoPagamento(numero, valor, modalidade, recebido, troco)

    def marcar_como_pronto(self, codigo: str) -> Pedido:
        """Move um pedido de "em preparação" para "pronto"."""
        pedido = self._buscar(self._preparando, codigo)
        agora = agora_banco()
        with self._banco.transacao() as con:
            con.execute("UPDATE pedidos SET status = ?, pronto_em = ? WHERE id = ?",
                        (STATUS_PRONTO, agora, pedido.id))
            self._registrar_evento(con, pedido.id, STATUS_PREPARANDO, STATUS_PRONTO, agora)

        # Só mexemos na memória DEPOIS que o banco confirmou a gravação.
        self._preparando.remove(pedido)
        pedido.status = STATUS_PRONTO
        pedido.pronto_em = do_banco(agora)
        self._prontos.append(pedido)
        log.info("Pedido pronto: %s", codigo)
        self._notificar()
        return pedido

    def finalizar(self, codigo: str) -> Pedido:
        """Finaliza um pedido entregue ao cliente: ele sai da tela, mas fica no
        histórico com status "finalizado".

        Regra 3: nenhum pedido é finalizado sem pagamento registrado. (Pelo
        fluxo novo isso já é garantido; a conferência protege pedidos antigos.)"""
        pedido = self._buscar(self._prontos, codigo)
        if not pedido.pago:
            raise PagamentoInvalidoError(
                f"O pedido {codigo} ainda não foi pago. Registre o pagamento antes de finalizar.")
        agora = agora_banco()
        with self._banco.transacao() as con:
            con.execute("UPDATE pedidos SET status = ?, finalizado_em = ? WHERE id = ?",
                        (STATUS_FINALIZADO, agora, pedido.id))
            self._registrar_evento(con, pedido.id, STATUS_PRONTO, STATUS_FINALIZADO, agora)

        self._prontos.remove(pedido)
        pedido.status = STATUS_FINALIZADO
        log.info("Pedido finalizado: %s", codigo)
        self._notificar()
        return pedido

    def cancelar(self, codigo: str, motivo: Optional[str] = None) -> Pedido:
        """Cancela um pedido ativo. Se ele já estava pago, a venda é ESTORNADA
        (deixa de contar no caixa e no faturamento), mas fica registrada."""
        pedido = self.buscar_ativo(codigo)
        if pedido is None:
            raise PedidoNaoEncontradoError(f"Pedido {codigo} não encontrado entre os pedidos ativos.")

        # Se a venda pertence a um caixa JÁ FECHADO, cancelar alteraria um
        # fechamento já conferido. Por segurança, isso é bloqueado.
        venda = self._banco.consultar_um(
            # LEFT JOIN: vendas feitas SEM caixa aberto (caixa_id vazio) também
            # são encontradas (e podem ser canceladas/estornadas).
            """SELECT v.id, c.fechado_em FROM vendas v LEFT JOIN caixas c ON c.id = v.caixa_id
               WHERE v.pedido_id = ? AND v.estornada = 0""", (pedido.id,))
        if venda is not None and venda["fechado_em"] is not None:
            raise PagamentoInvalidoError(
                f"O pedido {codigo} foi pago em um caixa que já foi fechado, por isso não "
                "pode ser cancelado aqui.")

        agora = agora_banco()
        with self._banco.transacao() as con:
            con.execute("UPDATE pedidos SET status = ?, cancelado_em = ? WHERE id = ?",
                        (STATUS_CANCELADO, agora, pedido.id))
            self._registrar_evento(con, pedido.id, pedido.status, STATUS_CANCELADO, agora, motivo)
            if venda is not None:
                con.execute("UPDATE vendas SET estornada = 1, estornada_em = ? WHERE id = ?",
                            (agora, venda["id"]))

        self._lista_do_status(pedido.status).remove(pedido)
        pedido.status = STATUS_CANCELADO
        log.info("Pedido cancelado: %s", codigo)
        self._notificar()
        # O caixa também precisa ser avisado: se havia venda, os totais mudaram.
        if venda is not None:
            self._caixa.vendas_alteradas()
        return pedido

    # ------------------------------------------------------------------
    # Auxiliares internos
    # ------------------------------------------------------------------
    @staticmethod
    def _registrar_evento(con: sqlite3.Connection, pedido_id: int, anterior: Optional[str],
                          novo: str, momento: str, observacao: Optional[str] = None) -> None:
        """Grava uma linha na "linha do tempo" do pedido (pedido_eventos)."""
        con.execute(
            """INSERT INTO pedido_eventos (pedido_id, status_anterior, status_novo, momento, observacao)
               VALUES (?, ?, ?, ?, ?)""", (pedido_id, anterior, novo, momento, observacao))

    @staticmethod
    def _buscar(lista: list[Pedido], codigo: str) -> Pedido:
        """Procura um pedido pelo número exato dentro de uma lista.

        A versão original usava a POSIÇÃO do item (índice) na Listbox. Buscar
        pelo número é mais seguro: a posição pode mudar entre o clique e a
        ação, mas o número do pedido não muda."""
        for pedido in lista:
            if pedido.codigo == codigo:
                return pedido
        raise PedidoNaoEncontradoError(f"Pedido {codigo} não encontrado.")
