"""
carrinho.py — O pedido "em montagem", antes de ser confirmado.

Enquanto o vendedor escolhe os produtos, nada é gravado no banco: os itens
ficam neste Carrinho, na memória. Só quando ele clica em "Confirmar itens" o
pedido é criado de verdade (ver GerenciadorPedidos.criar_pedido).

Por que separar o carrinho da tela?
    As contas (subtotal de cada item e total do pedido) são REGRAS, não
    aparência. Deixando-as aqui, elas podem ser testadas sem abrir janelas,
    e a tela só precisa mostrar os números que o carrinho calcula.

Exemplo:
    carrinho = Carrinho()
    carrinho.adicionar(x_burger)            # 1× X-Burger      R$ 22,90
    carrinho.adicionar(coca, 2)             # 2× Coca-Cola     R$ 13,80
    carrinho.total                          # 3670 centavos  → R$ 36,70
"""

from __future__ import annotations

from dataclasses import dataclass

from app.cardapio import Produto
from app.config import QUANTIDADE_MAXIMA_ITEM
from app.erros import PedidoInvalidoError


@dataclass
class ItemCarrinho:
    """Um produto escolhido e sua quantidade."""
    produto_id: int
    nome: str
    categoria: str
    preco_centavos: int     # Preço unitário ATUAL do cardápio
    quantidade: int

    @property
    def subtotal(self) -> int:
        """Quantidade × preço unitário (em centavos, conta sempre exata)."""
        return self.quantidade * self.preco_centavos


class Carrinho:
    """Lista de itens do pedido em montagem. Cada produto aparece UMA vez;
    escolher o mesmo produto de novo aumenta a quantidade."""

    def __init__(self) -> None:
        # Dicionário produto_id → item. Em Python 3.7+ o dicionário mantém a
        # ordem de inserção, então os itens aparecem na ordem em que foram escolhidos.
        self._itens: dict[int, ItemCarrinho] = {}

    # ------------------------------------------------------------------
    # Consultas
    # ------------------------------------------------------------------
    @property
    def itens(self) -> list[ItemCarrinho]:
        return list(self._itens.values())

    @property
    def vazio(self) -> bool:
        return not self._itens

    @property
    def total(self) -> int:
        """Soma dos subtotais (centavos)."""
        return sum(item.subtotal for item in self._itens.values())

    @property
    def quantidade_total(self) -> int:
        """Quantos produtos no total (ex.: 2 Cocas + 1 X-Burger = 3)."""
        return sum(item.quantidade for item in self._itens.values())

    def quantidade_de(self, produto_id: int) -> int:
        item = self._itens.get(produto_id)
        return item.quantidade if item else 0

    def para_pedido(self) -> list[tuple[int, int]]:
        """Formato aceito por GerenciadorPedidos.criar_pedido: [(produto_id, quantidade), ...]."""
        return [(item.produto_id, item.quantidade) for item in self._itens.values()]

    # ------------------------------------------------------------------
    # Alterações
    # ------------------------------------------------------------------
    def adicionar(self, produto: Produto, quantidade: int = 1) -> ItemCarrinho:
        """Acrescenta o produto (ou soma à quantidade, se ele já estiver no carrinho)."""
        if not produto.ativo:
            raise PedidoInvalidoError(f"\"{produto.nome}\" está desativado no cardápio.")
        item = self._itens.get(produto.id)
        nova = (item.quantidade if item else 0) + quantidade
        self._conferir_quantidade(nova, produto.nome)
        if item is None:
            item = ItemCarrinho(produto.id, produto.nome, produto.categoria,
                                produto.preco_centavos, nova)
            self._itens[produto.id] = item
        else:
            item.quantidade = nova
        return item

    def alterar_quantidade(self, produto_id: int, quantidade: int) -> None:
        """Define a quantidade de um item. Quantidade 0 remove o item."""
        item = self._itens.get(produto_id)
        if item is None:
            return
        if quantidade <= 0:
            self.remover(produto_id)
            return
        self._conferir_quantidade(quantidade, item.nome)
        item.quantidade = quantidade

    def remover(self, produto_id: int) -> None:
        self._itens.pop(produto_id, None)

    def limpar(self) -> None:
        self._itens.clear()

    def sincronizar_com_cardapio(self, produtos_ativos: dict[int, Produto]) -> list[str]:
        """Atualiza nomes e preços pelo cardápio atual e retira os produtos que
        foram desativados ou excluídos enquanto o pedido era montado.
        Devolve os nomes dos itens retirados (para avisar o vendedor)."""
        retirados = []
        for produto_id, item in list(self._itens.items()):
            produto = produtos_ativos.get(produto_id)
            if produto is None:
                retirados.append(item.nome)
                del self._itens[produto_id]
            else:
                item.nome, item.categoria = produto.nome, produto.categoria
                item.preco_centavos = produto.preco_centavos
        return retirados

    @staticmethod
    def _conferir_quantidade(quantidade: int, nome: str) -> None:
        if quantidade > QUANTIDADE_MAXIMA_ITEM:
            raise PedidoInvalidoError(
                f"Quantidade máxima por produto: {QUANTIDADE_MAXIMA_ITEM} ({nome}).")
