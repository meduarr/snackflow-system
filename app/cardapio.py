"""
cardapio.py — Cadastro de produtos e categorias da lanchonete.

O cardápio é a "tabela de preços" do sistema. O vendedor escolhe os produtos
daqui ao montar um pedido, e o preço cobrado é sempre o preço ATUAL do
produto naquele momento.

O que acontece com o histórico se um preço mudar?
    Nada! Cada item vendido guarda uma CÓPIA do nome e do preço praticado
    (tabela pedido_itens). Mudar o preço do X-Burger hoje não altera o valor
    das vendas de ontem.

Histórico de preços:
    Além disso, toda mudança de preço do cardápio é anotada na tabela
    produto_precos (preço anterior, preço novo e quando mudou).

Produtos GRATUITOS (molhos clássicos):
    Ketchup, maionese tradicional e mostarda são oferecidos de graça. Eles
    ficam marcados com `gratuito = True` e têm preço FIXO de R$ 0,00:
    • o vendedor pode adicioná-los ao pedido (com quantidade), e eles
      aparecem no resumo e no histórico, sem aumentar o total;
    • o administrador NÃO consegue dar preço a eles nem excluí-los (pode
      apenas desativar, se o molho acabar). O banco também garante isso.
    Os demais molhos são produtos comuns: o administrador define o preço.

Excluir × desativar:
    • Desativar → o produto some da tela de vendas, mas continua no banco
                  (e nos relatórios). Pode ser reativado a qualquer momento.
    • Excluir   → apaga de vez. Só é permitido para produtos que NUNCA foram
                  vendidos; os que já foram precisam ser desativados, para
                  não "furar" o histórico de vendas.
"""

from __future__ import annotations

import logging
import sqlite3
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from typing import Optional

from app.banco import BancoDados
from app.config import VALOR_MAXIMO_CENTAVOS
from app.erros import ErroCardapio
from app.observavel import Observavel
from app.utilidades import agora_banco, do_banco, formatar_reais

log = logging.getLogger(__name__)

TAMANHO_MAX_NOME = 60            # Nome do produto (cabe nos cards e relatórios)
TAMANHO_MAX_CATEGORIA = 30


def normalizar(texto: str) -> str:
    """Prepara um texto para BUSCA: minúsculas e sem acentos.

    Assim, digitar "hamburguer" encontra "Hambúrguer Artesanal".
    `unicodedata.normalize("NFD")` separa cada letra do seu acento
    ("ú" vira "u" + "´"); depois descartamos os acentos (categoria "Mn").
    """
    decomposto = unicodedata.normalize("NFD", texto.casefold())
    return "".join(c for c in decomposto if unicodedata.category(c) != "Mn")


def limpar_nome(texto: str) -> str:
    """Remove espaços nas pontas e espaços repetidos no meio."""
    return " ".join((texto or "").split())


# ============================================================================
# Modelos de dados
# ============================================================================
@dataclass
class Categoria:
    id: int
    nome: str
    ordem: int


@dataclass
class Produto:
    id: int
    nome: str
    categoria_id: int
    categoria: str            # Nome da categoria (para exibir)
    preco_centavos: int       # Preço ATUAL de venda (0 nos produtos gratuitos)
    ativo: bool               # False = desativado (não aparece para venda)
    gratuito: bool = False    # True = molho clássico oferecido de graça


@dataclass
class AlteracaoPreco:
    """Uma mudança de preço registrada no histórico do produto."""
    preco_anterior: Optional[int]   # None = preço do cadastro (não havia anterior)
    preco_novo: int
    momento: datetime


# ============================================================================
# Gerenciador do cardápio
# ============================================================================
class GerenciadorCardapio(Observavel):
    """Consulta e altera produtos e categorias. Avisa os ouvintes (a tela de
    vendas e a página do cardápio) a cada mudança, para que todas as janelas
    mostrem sempre os mesmos preços."""

    def __init__(self, banco: BancoDados):
        super().__init__()
        self._banco = banco

    # ------------------------------------------------------------------
    # Consultas
    # ------------------------------------------------------------------
    def categorias(self) -> list[Categoria]:
        linhas = self._banco.consultar("SELECT * FROM categorias ORDER BY ordem, nome")
        return [Categoria(l["id"], l["nome"], l["ordem"]) for l in linhas]

    def produtos(self, busca: str = "", categoria_id: Optional[int] = None,
                 incluir_inativos: bool = False) -> list[Produto]:
        """Produtos ordenados por categoria (na ordem do cardápio) e por nome.

        A busca pelo nome é feita aqui no Python (e não com LIKE no SQL)
        porque assim ela ignora acentos: o LIKE do SQLite só ignora
        maiúsculas/minúsculas das letras sem acento."""
        sql = """SELECT p.*, c.nome AS categoria FROM produtos p
                 JOIN categorias c ON c.id = p.categoria_id"""
        condicoes, parametros = [], []
        if categoria_id is not None:
            condicoes.append("p.categoria_id = ?")
            parametros.append(categoria_id)
        if not incluir_inativos:
            condicoes.append("p.ativo = 1")
        if condicoes:
            sql += " WHERE " + " AND ".join(condicoes)
        sql += " ORDER BY c.ordem, c.nome, p.nome COLLATE NOCASE"
        produtos = [self._produto_da_linha(l) for l in self._banco.consultar(sql, parametros)]
        termo = normalizar(busca.strip())
        if termo:
            produtos = [p for p in produtos if termo in normalizar(p.nome)]
        return produtos

    def produto(self, produto_id: int) -> Optional[Produto]:
        linha = self._banco.consultar_um(
            """SELECT p.*, c.nome AS categoria FROM produtos p
               JOIN categorias c ON c.id = p.categoria_id WHERE p.id = ?""", (produto_id,))
        return self._produto_da_linha(linha) if linha else None

    def vezes_vendido(self, produto_id: int) -> int:
        """Em quantos pedidos (de qualquer status) o produto já apareceu."""
        return self._banco.valor("SELECT COUNT(*) FROM pedido_itens WHERE produto_id = ?",
                                 (produto_id,))

    def historico_precos(self, produto_id: int) -> list[AlteracaoPreco]:
        """Mudanças de preço do produto, da mais recente para a mais antiga."""
        linhas = self._banco.consultar(
            """SELECT * FROM produto_precos WHERE produto_id = ?
               ORDER BY alterado_em DESC, id DESC""", (produto_id,))
        return [AlteracaoPreco(l["preco_anterior_centavos"], l["preco_novo_centavos"],
                               do_banco(l["alterado_em"])) for l in linhas]

    def quantidades_vendidas(self) -> dict[int, int]:
        """{id do produto: unidades vendidas desde sempre}, contando só pedidos
        PAGOS (vendas não estornadas). Exibido na lista do cardápio."""
        linhas = self._banco.consultar(
            """SELECT i.produto_id, SUM(i.quantidade) AS qtd FROM pedido_itens i
               JOIN vendas v ON v.pedido_id = i.pedido_id AND v.estornada = 0
               GROUP BY i.produto_id""")
        return {l["produto_id"]: l["qtd"] for l in linhas}

    @staticmethod
    def _produto_da_linha(l: sqlite3.Row) -> Produto:
        return Produto(id=l["id"], nome=l["nome"], categoria_id=l["categoria_id"],
                       categoria=l["categoria"], preco_centavos=l["preco_centavos"],
                       ativo=bool(l["ativo"]), gratuito=bool(l["gratuito"]))

    # ------------------------------------------------------------------
    # Produtos
    # ------------------------------------------------------------------
    def salvar_produto(self, nome: str, categoria_id: Optional[int], preco_centavos: Optional[int],
                       produto_id: Optional[int] = None) -> Produto:
        """Cadastra um produto novo (produto_id=None) ou edita um existente.
        Lança ErroCardapio com uma mensagem clara se algo estiver errado.

        Produtos gratuitos: o nome e a categoria podem ser editados, mas o
        preço continua R$ 0,00 (`preco_centavos` deve ser vazio ou zero)."""
        nome = limpar_nome(nome)
        if not nome:
            raise ErroCardapio("Informe o nome do produto.")
        if len(nome) > TAMANHO_MAX_NOME:
            raise ErroCardapio(f"O nome pode ter no máximo {TAMANHO_MAX_NOME} caracteres.")
        if categoria_id is None or not self._banco.valor(
                "SELECT COUNT(*) FROM categorias WHERE id = ?", (categoria_id,)):
            raise ErroCardapio("Escolha a categoria do produto.")
        existente = self.produto(produto_id) if produto_id is not None else None
        if produto_id is not None and existente is None:
            raise ErroCardapio("Produto não encontrado.")
        if existente is not None and existente.gratuito:
            # Regra da lanchonete: os molhos clássicos NUNCA são cobrados.
            if preco_centavos:
                raise ErroCardapio(f"\"{existente.nome}\" é um molho GRATUITO: o preço é fixo em "
                                   "R$ 0,00 e não pode ser alterado.")
            preco_centavos = 0
        elif preco_centavos is None or preco_centavos <= 0:
            raise ErroCardapio("Informe um preço de venda maior que zero.")
        if preco_centavos > VALOR_MAXIMO_CENTAVOS:
            raise ErroCardapio(f"O preço máximo é {formatar_reais(VALOR_MAXIMO_CENTAVOS)}.")

        agora = agora_banco()
        try:
            with self._banco.transacao() as con:
                if produto_id is None:
                    cursor = con.execute(
                        """INSERT INTO produtos (nome, categoria_id, preco_centavos, criado_em, atualizado_em)
                           VALUES (?, ?, ?, ?, ?)""", (nome, categoria_id, preco_centavos, agora, agora))
                    produto_id = cursor.lastrowid
                    # 1º registro do histórico de preços (sem preço anterior).
                    self._registrar_preco(con, produto_id, None, preco_centavos, agora)
                else:
                    anterior = con.execute("SELECT preco_centavos FROM produtos WHERE id = ?",
                                           (produto_id,)).fetchone()
                    if anterior is None:
                        raise ErroCardapio("Produto não encontrado.")
                    con.execute(
                        """UPDATE produtos SET nome = ?, categoria_id = ?, preco_centavos = ?,
                                  atualizado_em = ? WHERE id = ?""",
                        (nome, categoria_id, preco_centavos, agora, produto_id))
                    # Só registra no histórico se o preço realmente mudou.
                    # As vendas já feitas NÃO mudam: elas guardam o preço da época.
                    if anterior["preco_centavos"] != preco_centavos:
                        self._registrar_preco(con, produto_id, anterior["preco_centavos"],
                                              preco_centavos, agora)
        except sqlite3.IntegrityError:
            # A coluna `nome` é UNIQUE (sem diferenciar maiúsculas): o banco
            # recusou porque já existe um produto com esse nome.
            raise ErroCardapio(f"Já existe um produto chamado \"{nome}\".") from None
        log.info("Produto salvo: %s (%s centavos)", nome, preco_centavos)
        self._notificar()
        return self.produto(produto_id)

    @staticmethod
    def _registrar_preco(con: sqlite3.Connection, produto_id: int, anterior: Optional[int],
                         novo: int, momento: str) -> None:
        """Grava uma linha no histórico de preços (tabela produto_precos)."""
        con.execute("""INSERT INTO produto_precos (produto_id, preco_anterior_centavos,
                                                   preco_novo_centavos, alterado_em)
                       VALUES (?, ?, ?, ?)""", (produto_id, anterior, novo, momento))

    def definir_ativo(self, produto_id: int, ativo: bool) -> None:
        """Desativa (some da tela de vendas) ou reativa um produto."""
        with self._banco.transacao() as con:
            cursor = con.execute("UPDATE produtos SET ativo = ?, atualizado_em = ? WHERE id = ?",
                                 (1 if ativo else 0, agora_banco(), produto_id))
        if cursor.rowcount == 0:
            raise ErroCardapio("Produto não encontrado.")
        self._notificar()

    def excluir_produto(self, produto_id: int) -> None:
        """Apaga um produto que nunca foi vendido (ver explicação no topo)."""
        produto = self.produto(produto_id)
        if produto is not None and produto.gratuito:
            raise ErroCardapio("Os molhos gratuitos não podem ser excluídos. Se o molho acabou, "
                               "use \"Desativar\".")
        if self.vezes_vendido(produto_id):
            raise ErroCardapio("Este produto já aparece em pedidos e não pode ser excluído "
                               "(o histórico de vendas seria perdido). Use \"Desativar\".")
        try:
            with self._banco.transacao() as con:
                cursor = con.execute("DELETE FROM produtos WHERE id = ?", (produto_id,))
        except sqlite3.IntegrityError:
            # Rede de segurança: a chave estrangeira de pedido_itens impede.
            raise ErroCardapio("Este produto já foi vendido; use \"Desativar\".") from None
        if cursor.rowcount == 0:
            raise ErroCardapio("Produto não encontrado.")
        self._notificar()

    # ------------------------------------------------------------------
    # Categorias
    # ------------------------------------------------------------------
    def criar_categoria(self, nome: str) -> Categoria:
        """Cria uma categoria nova, que vai para o fim da lista."""
        nome = limpar_nome(nome)
        if not nome:
            raise ErroCardapio("Informe o nome da categoria.")
        if len(nome) > TAMANHO_MAX_CATEGORIA:
            raise ErroCardapio(f"O nome da categoria pode ter no máximo {TAMANHO_MAX_CATEGORIA} caracteres.")
        ordem = self._banco.valor("SELECT COALESCE(MAX(ordem), 0) + 1 FROM categorias")
        try:
            with self._banco.transacao() as con:
                cursor = con.execute("INSERT INTO categorias (nome, ordem) VALUES (?, ?)", (nome, ordem))
        except sqlite3.IntegrityError:
            raise ErroCardapio(f"A categoria \"{nome}\" já existe.") from None
        self._notificar()
        return Categoria(cursor.lastrowid, nome, ordem)
