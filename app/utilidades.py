"""
utilidades.py — Funções pequenas de formatação e conversão, usadas por várias telas.

Ficam separadas porque não pertencem a nenhuma janela específica e são
fáceis de testar isoladamente. Estão agrupadas em três assuntos:

    • Tempo:    "há 5 min", data por extenso, conversão de/para texto do banco
    • Dinheiro: "45,90" → 4590 centavos → "R$ 45,90"
    • Períodos: "últimos 7 dias", "este mês"... usados nos filtros do admin
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Optional

from app.config import VALOR_MAXIMO_CENTAVOS

# Nomes em português: o Python usa o idioma do sistema operacional para
# `strftime("%A")`, o que poderia mostrar "Wednesday" em um Windows em inglês.
# Montando o texto nós mesmos, o resultado é sempre em português.
DIAS_SEMANA = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira",
               "sexta-feira", "sábado", "domingo"]
MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho",
         "agosto", "setembro", "outubro", "novembro", "dezembro"]
MESES_CURTOS = ["jan", "fev", "mar", "abr", "mai", "jun",
                "jul", "ago", "set", "out", "nov", "dez"]

# Formato usado para gravar datas/horas no banco (ver banco.py).
FORMATO_BANCO = "%Y-%m-%d %H:%M:%S"


# ============================================================================
# Tempo
# ============================================================================
def tempo_decorrido(inicio: datetime, agora: Optional[datetime] = None) -> str:
    """Transforma um horário em um texto amigável, como "há 5 min".

    Ex.: um pedido criado às 14:00, visto às 15:12 → "há 1 h 12 min".
    """
    agora = agora or datetime.now()
    # `total_seconds()` dá a diferença em segundos; `// 60` converte para
    # minutos inteiros (divisão inteira, descartando a parte decimal).
    minutos = max(0, int((agora - inicio).total_seconds()) // 60)

    if minutos < 1:
        return "agora mesmo"
    if minutos < 60:
        return f"há {minutos} min"
    # `divmod` devolve o quociente e o resto da divisão de uma só vez.
    horas, resto = divmod(minutos, 60)
    return f"há {horas} h {resto:02d} min"  # :02d → sempre 2 dígitos (05, 12...)


def data_por_extenso(momento: datetime | date) -> str:
    """Ex.: "quarta-feira, 9 de dezembro"."""
    return f"{DIAS_SEMANA[momento.weekday()]}, {momento.day} de {MESES[momento.month - 1]}"


# ----------------------------------------------------------------------------
# Relógio do sistema
# ----------------------------------------------------------------------------
# TODAS as regras que dependem do horário (gravar datas, horário de
# funcionamento, fechamento automático do caixa) perguntam a hora a `agora()`,
# e não direto a `datetime.now()`. Vantagens:
#   • `datetime.now()` devolve o horário LOCAL do computador, já com o fuso
#     horário configurado no Windows (ex.: horário de Brasília);
#   • nos testes, dá para "fingir" qualquer horário (ex.: 01:29 e 01:30) com
#     `definir_relogio`, sem precisar esperar a madrugada chegar.
_relogio = datetime.now


def definir_relogio(funcao=None) -> None:
    """Troca a fonte do horário (usado SÓ em testes). Sem argumento, volta
    ao relógio real do computador."""
    global _relogio
    _relogio = funcao or datetime.now


def agora() -> datetime:
    """Horário local atual, sem microssegundos."""
    return _relogio().replace(microsecond=0)


def agora_banco() -> str:
    """Horário atual no formato do banco. Cortamos os microssegundos para o
    texto ficar limpo ("2026-12-09 18:45:02")."""
    return agora().strftime(FORMATO_BANCO)


def para_banco(momento: datetime) -> str:
    """datetime → texto no formato do banco."""
    return momento.replace(microsecond=0).strftime(FORMATO_BANCO)


def do_banco(texto: Optional[str]) -> Optional[datetime]:
    """Converte o texto gravado no banco de volta para datetime."""
    return datetime.strptime(texto, FORMATO_BANCO) if texto else None


def formatar_data(momento: Optional[datetime | date]) -> str:
    """Ex.: 09/12/2026. Devolve "—" quando não há data."""
    return momento.strftime("%d/%m/%Y") if momento else "—"


def formatar_data_hora(momento: Optional[datetime]) -> str:
    """Ex.: 09/12/2026 às 18:45."""
    return momento.strftime("%d/%m/%Y às %H:%M") if momento else "—"


def converter_data(texto: str) -> date:
    """Converte "09/12/2026" em date. Lança ValueError com mensagem amigável
    se o texto não for uma data válida (ex.: 31/02/2026)."""
    try:
        return datetime.strptime(texto.strip(), "%d/%m/%Y").date()
    except ValueError:
        raise ValueError(f'Data inválida: "{texto}". Use o formato DD/MM/AAAA.') from None


# ============================================================================
# Dinheiro
# ============================================================================
# Regex usada tanto para validar a digitação quanto o texto final:
#   \d{0,5}        → até 5 dígitos de reais (máx. 99.999)
#   ([.,]\d{0,2})? → opcionalmente, vírgula OU ponto seguidos de até 2 centavos
PADRAO_DINHEIRO = re.compile(r"\d{0,5}([.,]\d{0,2})?")


def converter_para_centavos(texto: str) -> int:
    """Converte o que o usuário digitou ("45,9", "45,90", "45.90", "45") em
    centavos (4590). Lança ValueError com mensagem amigável se for inválido.

    Usamos `Decimal` (e não float) porque ele representa valores decimais
    EXATAMENTE: Decimal("45.90") * 100 é exatamente 4590.
    """
    texto = texto.strip()
    if not texto:
        raise ValueError("Informe um valor.")
    if not PADRAO_DINHEIRO.fullmatch(texto) or texto in {",", "."}:
        raise ValueError("Valor inválido. Use apenas números, com vírgula para os centavos (ex.: 45,90).")
    try:
        centavos = int(Decimal(texto.replace(",", ".")) * 100)
    except InvalidOperation:
        raise ValueError("Valor inválido.") from None
    if centavos <= 0:
        raise ValueError("O valor deve ser maior que zero.")
    if centavos > VALOR_MAXIMO_CENTAVOS:
        raise ValueError(f"O valor máximo permitido é {formatar_reais(VALOR_MAXIMO_CENTAVOS)}.")
    return centavos


def formatar_reais(centavos: Optional[int], vazio: str = "—") -> str:
    """4590 → "R$ 45,90"; 123456 → "R$ 1.234,56"; -500 → "-R$ 5,00".

    O Python formata números no padrão americano (1,234.56). O truque abaixo
    troca os separadores: vírgula vira "X" (temporário), ponto vira vírgula
    e "X" vira ponto.
    """
    if centavos is None:
        return vazio
    sinal = "-" if centavos < 0 else ""
    reais = abs(centavos) / 100       # Só para EXIBIR; as contas usam centavos
    texto = f"{reais:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{sinal}R$ {texto}"


def formatar_preco(centavos: Optional[int], gratis: str = "Grátis") -> str:
    """Como formatar_reais, mas R$ 0,00 aparece como "Grátis".
    Usado nos itens de pedido: um molho gratuito mostra "Grátis" em vez de
    "R$ 0,00", deixando claro que não foi cobrado (e não que faltou o preço)."""
    return gratis if centavos == 0 else formatar_reais(centavos)


def centavos_para_campo(centavos: Optional[int]) -> str:
    """4590 → "45,90" (para preencher um campo de texto)."""
    if centavos is None:
        return ""
    return f"{centavos // 100},{centavos % 100:02d}"


# ============================================================================
# Períodos (filtros do Painel Administrativo)
# ============================================================================
@dataclass(frozen=True)
class Periodo:
    """Intervalo de datas, INCLUINDO o primeiro e o último dia.
    `frozen=True` torna o objeto imutável (não pode ser alterado depois)."""
    inicio: date
    fim: date

    @property
    def dias(self) -> int:
        return (self.fim - self.inicio).days + 1

    def inicio_banco(self) -> str:
        """Início do primeiro dia, no formato do banco (para o WHERE)."""
        return f"{self.inicio.isoformat()} 00:00:00"

    def fim_banco(self) -> str:
        """Último instante do último dia, no formato do banco."""
        return f"{self.fim.isoformat()} 23:59:59"

    def anterior(self) -> "Periodo":
        """Período IMEDIATAMENTE anterior, com a mesma quantidade de dias.
        Ex.: 08/12–14/12 → 01/12–07/12. Usado no comparativo."""
        fim = self.inicio - timedelta(days=1)
        return Periodo(fim - timedelta(days=self.dias - 1), fim)

    def descricao(self) -> str:
        if self.inicio == self.fim:
            return formatar_data(self.inicio)
        return f"{formatar_data(self.inicio)} a {formatar_data(self.fim)}"


# Nomes dos atalhos de período exibidos nos filtros (na ordem dos botões):
# filtros por dia, semana e mês, além dos últimos 30 dias e do ano.
PERIODOS_RAPIDOS = ["Hoje", "Esta semana", "Este mês", "30 dias", "Este ano"]


def periodo_rapido(nome: str, hoje: Optional[date] = None) -> Periodo:
    """Converte o nome de um atalho ("7 dias", "Este mês"...) em um Periodo."""
    hoje = hoje or date.today()
    if nome == "Hoje":
        return Periodo(hoje, hoje)
    if nome == "Esta semana":
        # De segunda-feira até hoje. `weekday()` = 0 na segunda-feira.
        return Periodo(hoje - timedelta(days=hoje.weekday()), hoje)
    if nome == "7 dias":
        return Periodo(hoje - timedelta(days=6), hoje)    # hoje + 6 dias anteriores
    if nome == "30 dias":
        return Periodo(hoje - timedelta(days=29), hoje)
    if nome == "Este mês":
        return Periodo(hoje.replace(day=1), hoje)
    if nome == "Este ano":
        return Periodo(hoje.replace(month=1, day=1), hoje)
    raise ValueError(f"Período desconhecido: {nome}")
