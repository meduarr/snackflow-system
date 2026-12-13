"""
erros.py — Todas as exceções (erros) de regra de negócio do sistema.

Por que um arquivo só para erros?
    Pedidos, caixa e acesso administrativo têm erros próprios, mas as janelas
    precisam tratá-los de forma parecida (mostrar a mensagem ao usuário).
    Como todos herdam de `ErroNegocio`, uma janela pode escrever simplesmente:

        try:
            ...
        except ErroNegocio as erro:
            mostrar(str(erro))

    e capturar QUALQUER erro de regra, sem precisar listar um por um.

Erros de regra (ex.: "pedido duplicado") são esperados e têm mensagem
amigável. Erros inesperados (bugs) continuam sendo `Exception` comuns e são
registrados no terminal com detalhes.
"""


class ErroNegocio(Exception):
    """Base de todos os erros de regra de negócio. A mensagem (str(erro)) é
    sempre escrita para ser mostrada diretamente ao usuário."""


# --- Pedidos -----------------------------------------------------------------
class ErroPedido(ErroNegocio):
    """Base dos erros relacionados a pedidos."""


class PedidoInvalidoError(ErroPedido):
    """O pedido não pode ser registrado: sem produtos, total inválido,
    produto desativado, quantidade fora do limite..."""


class PedidoDuplicadoError(ErroPedido):
    """O banco recusou o número gerado para o pedido (rede de segurança:
    não deveria acontecer, pois a numeração é automática e sequencial)."""


class PedidoNaoEncontradoError(ErroPedido):
    """Tentou-se mover/remover/cancelar um pedido que não existe."""


class PagamentoInvalidoError(ErroPedido):
    """Valor ou forma de pagamento inválidos, pedido já pago, cancelado etc."""


class NumeracaoEsgotadaError(ErroPedido):
    """A sequência de numeração chegou a 9999: não há mais números de
    4 dígitos disponíveis até o administrador iniciar uma nova sequência."""


# --- Caixa -------------------------------------------------------------------
class ErroCaixa(ErroNegocio):
    """Base dos erros relacionados ao caixa."""


class CaixaFechadoError(ErroCaixa):
    """A operação exige um caixa aberto (ex.: registrar um pedido ou um
    pagamento), ou está fora do horário de funcionamento."""


class RelogioAlteradoError(CaixaFechadoError):
    """O relógio do computador está ANTES do último registro gravado no banco
    (alguém atrasou a hora do Windows). Pedidos, pagamentos e aberturas ficam
    bloqueados até o horário ser corrigido."""


class CaixaJaAbertoError(ErroCaixa):
    """Tentou-se abrir um caixa enquanto outro ainda está aberto."""


class ValorInvalidoError(ErroCaixa):
    """Valor em dinheiro inválido (negativo, zero quando não pode, etc.)."""


# --- Cardápio ----------------------------------------------------------------
class ErroCardapio(ErroNegocio):
    """Produto ou categoria inválidos (nome vazio, preço zerado, nome repetido,
    tentativa de excluir produto que já foi vendido...)."""


# --- Acesso administrativo ----------------------------------------------------
class SenhaInvalidaError(ErroNegocio):
    """Senha incorreta ou fora das regras (muito curta, confirmação diferente)."""
