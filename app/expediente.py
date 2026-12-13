"""
expediente.py — Horário de funcionamento da lanchonete.

A lanchonete abre às 18:00 e encerra às 01:30 da madrugada do dia SEGUINTE.
Ou seja, o expediente "atravessa a meia-noite":

    dia 12  18:00 ─────────── 23:59 │ 00:00 ──── 01:29 │ 01:30   dia 13
            ▲ abre                  meia-noite          ▲ fecha
            └──────────── expediente "do dia 12" ───────┘

Por que isso exige cuidado?
    Uma conta ingênua como `18:00 <= hora < 01:30` NUNCA é verdadeira
    (nenhum número é ao mesmo tempo maior que 18 e menor que 1,5). Quando o
    encerramento é "menor" que a abertura, a regra certa é:

        aberto  ⇔  hora >= 18:00  OU  hora < 01:30

    Exemplos: 17:59 fechado · 18:00 aberto · 23:59 aberto · 00:30 aberto ·
              01:29 aberto · 01:30 fechado.

Este arquivo só faz CONTAS COM HORÁRIOS (não grava nada no banco). Por isso
todas as funções recebem o horário como parâmetro: fica fácil testar qualquer
situação, e o horário de verdade vem de `utilidades.agora()` (relógio local do
Windows, com o fuso horário configurado no computador).

Os horários ficam em config.py (HORARIO_ABERTURA e HORARIO_ENCERRAMENTO).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Optional

from app.config import HORARIO_ABERTURA, HORARIO_ENCERRAMENTO


def _converter_horario(texto: str) -> time:
    """"18:00" → time(18, 0). Erro claro se o config.py tiver um valor inválido."""
    try:
        return datetime.strptime(texto.strip(), "%H:%M").time()
    except ValueError:
        raise ValueError(f'Horário inválido em config.py: "{texto}". Use o formato HH:MM.') from None


@dataclass(frozen=True)
class HorarioFuncionamento:
    """Regras de um horário de funcionamento (abertura e encerramento)."""
    abertura: time
    encerramento: time

    # ------------------------------------------------------------------
    # Informações gerais
    # ------------------------------------------------------------------
    @property
    def atravessa_meia_noite(self) -> bool:
        """True quando o encerramento é no dia seguinte (ex.: 18:00 → 01:30)."""
        return self.encerramento <= self.abertura

    @property
    def duracao(self) -> timedelta:
        """Duração do expediente (18:00 → 01:30 = 7 h 30 min)."""
        hoje = date(2000, 1, 1)               # Qualquer data serve para a conta
        inicio = datetime.combine(hoje, self.abertura)
        fim = datetime.combine(hoje, self.encerramento)
        if self.atravessa_meia_noite:
            fim += timedelta(days=1)
        return fim - inicio

    def descricao(self) -> str:
        """Ex.: "das 18:00 às 01:30"."""
        return f"das {self.abertura:%H:%M} às {self.encerramento:%H:%M}"

    # ------------------------------------------------------------------
    # Perguntas sobre um momento
    # ------------------------------------------------------------------
    def esta_aberto(self, momento: datetime) -> bool:
        """O estabelecimento funciona neste momento?

        A abertura é INCLUÍDA (18:00 em ponto já está aberto) e o
        encerramento é EXCLUÍDO (01:30 em ponto já está fechado)."""
        hora = momento.time()
        if self.atravessa_meia_noite:
            return hora >= self.abertura or hora < self.encerramento
        return self.abertura <= hora < self.encerramento

    def inicio_do_expediente(self, momento: datetime) -> Optional[datetime]:
        """Data e hora em que começou o expediente que está acontecendo neste
        momento, ou None se o estabelecimento estiver fechado.

        Ex.: às 00:30 do dia 13 → 18:00 do dia 12 (o expediente começou ONTEM)."""
        if not self.esta_aberto(momento):
            return None
        dia = momento.date()
        if self.atravessa_meia_noite and momento.time() < self.encerramento:
            dia -= timedelta(days=1)          # Madrugada: o expediente é do dia anterior
        return datetime.combine(dia, self.abertura)

    def proximo_encerramento(self, depois_de: datetime) -> datetime:
        """Primeiro horário de encerramento ESTRITAMENTE depois de `depois_de`.

        É o "prazo" de um caixa: um caixa aberto às 18:05 do dia 12 deve ser
        fechado até 01:30 do dia 13. Também funciona para caixas antigos,
        abertos fora do horário (ex.: às 16:44 → fecha às 01:30 seguinte)."""
        candidato = datetime.combine(depois_de.date(), self.encerramento)
        if candidato <= depois_de:
            candidato += timedelta(days=1)
        return candidato

    def proxima_abertura(self, depois_de: datetime) -> datetime:
        """Próximo horário de abertura a partir de `depois_de` (inclusive)."""
        candidato = datetime.combine(depois_de.date(), self.abertura)
        if candidato < depois_de:
            candidato += timedelta(days=1)
        return candidato

    def dia_do_expediente(self, encerramento: datetime) -> date:
        """Data "de referência" do expediente que termina em `encerramento`.
        Ex.: expediente de 18:00 do dia 12 até 01:30 do dia 13 → dia 12.
        Assim, os fechamentos aparecem no histórico com o dia em que a
        lanchonete ABRIU, mesmo que fechem depois da meia-noite."""
        return (encerramento - self.duracao).date()


# O horário oficial da lanchonete, montado a partir do config.py.
HORARIO = HorarioFuncionamento(_converter_horario(HORARIO_ABERTURA),
                               _converter_horario(HORARIO_ENCERRAMENTO))
