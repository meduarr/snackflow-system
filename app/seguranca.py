"""
seguranca.py — Senha do administrador (acesso ao Painel Administrativo).

A senha NUNCA é guardada como texto. Guardamos um "hash": o resultado de uma
conta matemática de mão única. É fácil calcular o hash a partir da senha, mas
praticamente impossível fazer o caminho inverso. Para conferir uma senha,
calculamos o hash do que foi digitado e comparamos com o hash guardado.

Detalhes usados aqui (padrão recomendado para senhas):
    • PBKDF2-SHA256 (já vem no Python, módulo `hashlib`): repete a conta
      centenas de milhares de vezes, tornando tentativas em massa lentas.
    • "Sal" (salt): 16 bytes aleatórios misturados à senha. Duas pessoas com
      a mesma senha ficam com hashes diferentes.
    • `hmac.compare_digest`: compara em tempo constante, sem "vazar" pela
      demora quantos caracteres batem.

Formato gravado em configuracoes.valor:
    pbkdf2_sha256$<iterações>$<sal em hexadecimal>$<hash em hexadecimal>

Esqueceu a senha? Apague a linha 'senha_admin' da tabela `configuracoes`
(ex.: com o programa "DB Browser for SQLite"); no próximo acesso o sistema
pedirá para criar uma nova.
"""

from __future__ import annotations

import hashlib
import hmac
import os

from app.banco import BancoDados
from app.erros import SenhaInvalidaError

ITERACOES = 200_000
TAMANHO_MIN_SENHA = 4
CHAVE_CONFIG = "senha_admin"


def gerar_hash(senha: str) -> str:
    sal = os.urandom(16)   # 16 bytes aleatórios e imprevisíveis
    resumo = hashlib.pbkdf2_hmac("sha256", senha.encode("utf-8"), sal, ITERACOES)
    return f"pbkdf2_sha256${ITERACOES}${sal.hex()}${resumo.hex()}"


def conferir_hash(senha: str, armazenado: str) -> bool:
    try:
        _algoritmo, iteracoes, sal_hex, resumo_hex = armazenado.split("$")
        resumo = hashlib.pbkdf2_hmac("sha256", senha.encode("utf-8"),
                                     bytes.fromhex(sal_hex), int(iteracoes))
    except (ValueError, TypeError):
        return False   # Valor gravado corrompido: nega o acesso
    return hmac.compare_digest(resumo.hex(), resumo_hex)


class AcessoAdmin:
    """Cria e confere a senha do administrador."""

    def __init__(self, banco: BancoDados):
        self._banco = banco

    def senha_definida(self) -> bool:
        return self._banco.valor("SELECT valor FROM configuracoes WHERE chave = ?",
                                 (CHAVE_CONFIG,), padrao=None) is not None

    def definir_senha(self, senha: str, confirmacao: str) -> None:
        """Cria (ou troca) a senha, conferindo as regras mínimas."""
        if len(senha) < TAMANHO_MIN_SENHA:
            raise SenhaInvalidaError(f"A senha deve ter pelo menos {TAMANHO_MIN_SENHA} caracteres.")
        if senha != confirmacao:
            raise SenhaInvalidaError("A confirmação não confere com a senha digitada.")
        with self._banco.transacao() as con:
            # "INSERT ... ON CONFLICT DO UPDATE" = insere, ou atualiza se já existir.
            con.execute(
                """INSERT INTO configuracoes (chave, valor) VALUES (?, ?)
                   ON CONFLICT (chave) DO UPDATE SET valor = excluded.valor""",
                (CHAVE_CONFIG, gerar_hash(senha)))

    def verificar(self, senha: str) -> None:
        """Não devolve nada se a senha estiver certa; lança erro se estiver errada."""
        armazenado = self._banco.valor("SELECT valor FROM configuracoes WHERE chave = ?",
                                       (CHAVE_CONFIG,), padrao=None)
        if armazenado is None or not conferir_hash(senha, armazenado):
            raise SenhaInvalidaError("Senha incorreta.")
