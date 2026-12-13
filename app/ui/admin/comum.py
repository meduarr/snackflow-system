"""
comum.py — Peças compartilhadas pelas páginas do Painel Administrativo.

    PaginaAdmin     → classe base de cada página (cabeçalho + método atualizar)
    CardKPI         → card de indicador com ícone, valor e legenda
    CampoData       → campo que só aceita datas no formato DD/MM/AAAA
    SeletorPeriodo  → atalhos de período (Hoje, 7 dias...) + período personalizado
"""

from __future__ import annotations

from datetime import date
from typing import Callable, Optional

import customtkinter as ctk

from app.config import CORES, FONTES, ICONES, RAIO_BORDA, RAIO_BOTAO
from app.servicos import Servicos
from app.ui.componentes import BotaoModerno, ponteiro_esta_dentro, vincular_em_todos
from app.ui.dialogos import criar_seletor
from app.utilidades import PERIODOS_RAPIDOS, Periodo, converter_data, periodo_rapido


# ============================================================================
# Página base
# ============================================================================
class PaginaAdmin(ctk.CTkFrame):
    """Toda página do admin herda desta classe. A janela chama `atualizar()`
    quando a página é exibida e sempre que os dados mudam."""

    def __init__(self, master, servicos: Servicos):
        super().__init__(master, fg_color="transparent")
        self.servicos = servicos
        self.grid_columnconfigure(0, weight=1)

    def montar_cabecalho(self, titulo: str, subtitulo: str, icone: str) -> ctk.CTkFrame:
        """Cria o cabeçalho da página e devolve a área da DIREITA, onde cada
        página pode colocar seus filtros."""
        cabecalho = ctk.CTkFrame(self, fg_color="transparent")
        cabecalho.grid(row=0, column=0, sticky="ew", pady=(0, 16))
        cabecalho.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(cabecalho, text=icone, width=46, height=46, corner_radius=14,
                     fg_color=CORES["azul_suave"], text_color=CORES["azul"],
                     font=FONTES["icone_grande"]).grid(row=0, column=0, rowspan=2, padx=(0, 14))
        ctk.CTkLabel(cabecalho, text=titulo, font=FONTES["titulo"], text_color=CORES["texto"],
                     anchor="w").grid(row=0, column=1, sticky="sw")
        ctk.CTkLabel(cabecalho, text=subtitulo, font=FONTES["subtitulo"],
                     text_color=CORES["texto_secundario"], anchor="w").grid(row=1, column=1, sticky="nw")
        direita = ctk.CTkFrame(cabecalho, fg_color="transparent")
        direita.grid(row=0, column=2, rowspan=2, sticky="e")
        return direita

    def atualizar(self) -> None:
        """Recarrega os dados da página. Cada página implementa o seu."""

    def desligar(self) -> None:
        """Chamado quando a janela do admin fecha. Páginas que se inscrevem em
        algum gerenciador cancelam a inscrição aqui."""


# ============================================================================
# Card de indicador (KPI)
# ============================================================================
class CardKPI(ctk.CTkFrame):
    """Indicador com ícone colorido, título, valor grande e legenda explicativa."""

    def __init__(self, master, titulo: str, icone: str, cor: str, cor_suave: str):
        super().__init__(master, fg_color=CORES["card"], corner_radius=RAIO_BORDA,
                         border_width=1, border_color=CORES["borda"])
        self._cor = cor
        self.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(self, text=icone, width=40, height=40, corner_radius=12, fg_color=cor_suave,
                     text_color=cor, font=FONTES["icone"]
                     ).grid(row=0, column=0, rowspan=2, padx=(16, 12), pady=(16, 0), sticky="n")
        ctk.CTkLabel(self, text=titulo, font=FONTES["indicador_rotulo"],
                     text_color=CORES["texto_secundario"], anchor="w"
                     ).grid(row=0, column=1, sticky="sw", pady=(14, 0), padx=(0, 14))
        self._valor = ctk.CTkLabel(self, text="—", font=(FONTES["indicador_valor"][0], 24, "bold"),
                                   text_color=CORES["texto"], anchor="w")
        self._valor.grid(row=1, column=1, sticky="nw", padx=(0, 14))
        self._legenda = ctk.CTkLabel(self, text="", font=FONTES["pequeno"], anchor="w",
                                     text_color=CORES["texto_apagado"], justify="left")
        self._legenda.grid(row=2, column=0, columnspan=2, sticky="ew", padx=16, pady=(2, 14))

        # Hover: borda acende na cor do indicador (mesma técnica dos outros cards).
        vincular_em_todos(self, "<Enter>", lambda _e: self.configure(border_color=self._cor))
        vincular_em_todos(self, "<Leave>", lambda _e: None if ponteiro_esta_dentro(self)
                          else self.configure(border_color=CORES["borda"]))

    def definir(self, valor: str, legenda: str = "", cor_valor: Optional[str] = None) -> None:
        self._valor.configure(text=valor, text_color=cor_valor or CORES["texto"])
        self._legenda.configure(text=legenda)


# ============================================================================
# Campo de data
# ============================================================================
class CampoData(ctk.CTkEntry):
    """Aceita só dígitos e "/" (máx. 10 caracteres: DD/MM/AAAA)."""

    PLACEHOLDER = "DD/MM/AAAA"

    def __init__(self, master, largura: int = 130):
        comando = (master.register(self._validar_digitacao), "%P")
        super().__init__(master, width=largura, height=38, corner_radius=RAIO_BOTAO,
                         placeholder_text=self.PLACEHOLDER, validate="key", validatecommand=comando,
                         font=FONTES["texto"], fg_color=CORES["campo"], border_color=CORES["borda"],
                         border_width=1, text_color=CORES["texto"],
                         placeholder_text_color=CORES["texto_apagado"])

    def _validar_digitacao(self, proposto: str) -> bool:
        if proposto == self.PLACEHOLDER:     # O texto de exemplo precisa ser aceito
            return True
        return len(proposto) <= 10 and all(c in "0123456789/" for c in proposto)

    def data(self) -> Optional[date]:
        """date digitada; None se vazio; ValueError se inválida."""
        texto = self.get().strip()
        return converter_data(texto) if texto else None

    def definir(self, dia: Optional[date]) -> None:
        self.delete(0, "end")
        if dia:
            self.insert(0, dia.strftime("%d/%m/%Y"))


# ============================================================================
# Seletor de período
# ============================================================================
class SeletorPeriodo(ctk.CTkFrame):
    """Barra de atalhos de período. Com `personalizado=True`, ganha a opção
    "Personalizado", que mostra campos De/Até e o botão Aplicar.

    Sempre que o período muda, chama `ao_mudar(periodo)`. Erros de digitação
    nas datas são enviados para `ao_erro(mensagem)`."""

    def __init__(self, master, ao_mudar: Callable[[Periodo], None],
                 ao_erro: Callable[[str], None] = lambda _m: None,
                 personalizado: bool = False, inicial: str = "Esta semana"):
        super().__init__(master, fg_color="transparent")
        self._ao_mudar, self._ao_erro = ao_mudar, ao_erro
        self.periodo: Periodo = periodo_rapido(inicial)

        opcoes = PERIODOS_RAPIDOS + (["Personalizado"] if personalizado else [])
        self._atalhos = criar_seletor(self, opcoes, comando=self._atalho_escolhido, inicial=inicial)
        self._atalhos.grid(row=0, column=0, sticky="e")

        # Campos do período personalizado (só aparecem quando escolhido).
        self._area_personalizada = ctk.CTkFrame(self, fg_color="transparent")
        self._de, self._ate = CampoData(self._area_personalizada), CampoData(self._area_personalizada)
        ctk.CTkLabel(self._area_personalizada, text="De", font=FONTES["pequeno"],
                     text_color=CORES["texto_secundario"]).pack(side="left", padx=(0, 6))
        self._de.pack(side="left")
        ctk.CTkLabel(self._area_personalizada, text="até", font=FONTES["pequeno"],
                     text_color=CORES["texto_secundario"]).pack(side="left", padx=6)
        self._ate.pack(side="left")
        BotaoModerno(self._area_personalizada, "Aplicar", ICONES["pronto"], self._aplicar_personalizado,
                     height=38, width=110).pack(side="left", padx=(8, 0))
        for campo in (self._de, self._ate):
            campo.bind("<Return>", lambda _e: self._aplicar_personalizado())

    def _atalho_escolhido(self, nome: str) -> None:
        if nome == "Personalizado":
            # Preenche com o período atual, para o usuário só ajustar.
            self._de.definir(self.periodo.inicio)
            self._ate.definir(self.periodo.fim)
            self._area_personalizada.grid(row=1, column=0, sticky="e", pady=(8, 0))
            return
        self._area_personalizada.grid_remove()
        self.periodo = periodo_rapido(nome)
        self._ao_mudar(self.periodo)

    def _aplicar_personalizado(self) -> None:
        try:
            inicio, fim = self._de.data(), self._ate.data()
            if inicio is None or fim is None:
                raise ValueError("Preencha as duas datas do período.")
            if inicio > fim:
                raise ValueError("A data inicial não pode ser depois da data final.")
            if (fim - inicio).days > 3660:
                raise ValueError("Escolha um período de no máximo 10 anos.")
        except ValueError as erro:
            self._ao_erro(str(erro))
            return
        self.periodo = Periodo(inicio, fim)
        self._ao_mudar(self.periodo)
