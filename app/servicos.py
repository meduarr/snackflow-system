"""
servicos.py — Cria e reúne todos os "serviços" do sistema em um só objeto.

As janelas precisam de várias peças: o banco, o cardápio, os pedidos, o
caixa, os relatórios e o controle de acesso. Em vez de passar 6 parâmetros para cada
janela, agrupamos tudo em um `Servicos` e passamos só ele:

    servicos = criar_servicos()
    JanelaDashboard(servicos)

Todas as janelas recebem o MESMO objeto — é assim que elas compartilham
os mesmos dados e os mesmos avisos de mudança.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from app.banco import BancoDados
from app.caixa import GerenciadorCaixa
from app.cardapio import GerenciadorCardapio
from app.config import ARQUIVO_BANCO
from app.pedidos import GerenciadorPedidos
from app.relatorios import ServicoRelatorios
from app.seguranca import AcessoAdmin


@dataclass
class Servicos:
    banco: BancoDados
    cardapio: GerenciadorCardapio
    caixa: GerenciadorCaixa
    pedidos: GerenciadorPedidos
    relatorios: ServicoRelatorios
    acesso: AcessoAdmin

    def fechar(self) -> None:
        """Fecha a conexão com o banco ao encerrar o programa."""
        self.banco.fechar()


def criar_servicos(caminho_banco: Path | str = ARQUIVO_BANCO) -> Servicos:
    """Monta os serviços na ordem certa: o caixa vem antes dos pedidos porque
    os pedidos consultam o caixa ao registrar pagamentos."""
    banco = BancoDados(caminho_banco)
    caixa = GerenciadorCaixa(banco)
    # Se o programa ficou fechado durante o horário de encerramento (01:30),
    # o caixa que ficou aberto é fechado agora, com o horário oficial.
    caixa.verificar_encerramento()
    return Servicos(
        banco=banco,
        cardapio=GerenciadorCardapio(banco),
        caixa=caixa,
        pedidos=GerenciadorPedidos(banco, caixa),
        relatorios=ServicoRelatorios(banco),
        acesso=AcessoAdmin(banco),
    )
