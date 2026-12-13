"""
observavel.py — Mecanismo de "avisar quem estiver ouvindo" (padrão Observador).

Antes, esse código ficava dentro do GerenciadorPedidos. Agora o gerenciador
do CAIXA também precisa avisar as janelas (ex.: o editor mostra "Caixa
aberto"/"Caixa fechado"). Para não copiar o mesmo código duas vezes, ele foi
movido para esta classe, e os dois gerenciadores a HERDAM:

    class GerenciadorPedidos(Observavel): ...
    class GerenciadorCaixa(Observavel): ...

Herdar significa: "GerenciadorPedidos É um Observavel e ganha os métodos
inscrever / cancelar_inscricao / _notificar sem precisar reescrevê-los".
"""

from __future__ import annotations

import logging
from typing import Callable

log = logging.getLogger(__name__)


class Observavel:
    """Mantém uma lista de funções (ouvintes) e as chama a cada mudança."""

    def __init__(self) -> None:
        self._ouvintes: list[Callable[[], None]] = []

    def inscrever(self, callback: Callable[[], None]) -> None:
        """Registra uma função que será chamada a cada mudança."""
        if callback not in self._ouvintes:
            self._ouvintes.append(callback)

    def cancelar_inscricao(self, callback: Callable[[], None]) -> None:
        """Remove o ouvinte. Usado quando uma janela é fechada, para que ninguém
        tente atualizar uma janela que não existe mais."""
        if callback in self._ouvintes:
            self._ouvintes.remove(callback)

    def _notificar(self) -> None:
        """Avisa todos os ouvintes que algo mudou."""
        # Percorremos uma CÓPIA da lista (`list(...)`) porque um ouvinte
        # pode cancelar a própria inscrição durante a notificação.
        for callback in list(self._ouvintes):
            try:
                callback()
            except Exception:
                # Se uma janela falhar ao se atualizar, registramos o erro e
                # seguimos avisando as demais — um problema não derruba tudo.
                log.exception("Falha ao atualizar um ouvinte.")
