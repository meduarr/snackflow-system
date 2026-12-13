"""
graficos.py — Gráficos desenhados com o Canvas do Tkinter (sem bibliotecas extras).

Por que desenhar "na mão" em vez de usar o matplotlib?
    • Não exige instalar nada além do CustomTkinter.
    • Controle total do visual escuro (cores, fontes, cantos arredondados).
    • É ótimo para aprender: um gráfico de barras é só uma sequência de
      retângulos posicionados com um pouco de matemática.

O Canvas é uma "tela de desenho": usamos create_line (linhas), create_rectangle
(retângulos), create_arc (cantos arredondados) e create_text (textos). Cada
desenho recebe coordenadas (x, y) em pixels, com (0, 0) no canto SUPERIOR
esquerdo — ou seja, o y CRESCE PARA BAIXO.

Regras de boa visualização aplicadas:
    • Barras finas (no máximo 24 px), com topo arredondado (4 px) e base reta,
      sempre partindo de uma linha de base comum (o zero).
    • Linhas de grade discretas (1 px, cor próxima do fundo).
    • Só o MAIOR valor vem escrito sobre a barra; os demais aparecem na dica
      ao passar o mouse (números em todas as barras poluiriam o gráfico).
    • Textos sempre em branco/cinza — a cor da barra só identifica a série.
    • A área sensível ao mouse é a COLUNA inteira, maior que a barra, para
      facilitar a mira.
    • Toda informação também pode ser vista como TABELA (botão "Tabela").
"""

from __future__ import annotations

import math
import tkinter as tk
from dataclasses import dataclass
from typing import Callable, Optional, Sequence

import customtkinter as ctk

from app.config import COR_GRADE, CORES, FONTE, FONTES, RAIO_BORDA
from app.relatorios import PontoSerie
from app.ui.tabela import TabelaEscura


def clarear(cor: str, fator: float = 0.25) -> str:
    """Mistura a cor com branco (fator 0.25 = 25% mais clara). Usado no hover.
    "#RRGGBB" → separa os três canais, aproxima cada um de 255 e remonta."""
    r, g, b = (int(cor[i:i + 2], 16) for i in (1, 3, 5))
    r, g, b = (round(c + (255 - c) * fator) for c in (r, g, b))
    return f"#{r:02x}{g:02x}{b:02x}"


def escala_bonita(maximo: float, divisoes: int = 4) -> tuple[float, float]:
    """Escolhe um topo de eixo e um passo "redondos" para a grade.

    Ex.: máximo 37 → passo 10, topo 40 (em vez de passo 9,25 e topo 37).
    O passo é sempre 1, 2, 2,5 ou 5 vezes uma potência de 10."""
    if maximo <= 0:
        return float(divisoes), 1.0
    bruto = maximo / divisoes
    potencia = 10 ** math.floor(math.log10(bruto))
    for multiplo in (1, 2, 2.5, 5, 10):
        passo = multiplo * potencia
        if passo * divisoes >= maximo:
            return passo * divisoes, passo
    return 10 * potencia * divisoes, 10 * potencia


class GraficoBarras(ctk.CTkFrame):
    """Gráfico de colunas (barras verticais) de UMA série, com dica no hover
    e alternância Gráfico/Tabela."""

    def __init__(self, master, titulo: str, subtitulo: str, cor: str,
                 formatar_valor: Callable[[int], str], formatar_eixo: Callable[[float], str],
                 altura: int = 250, nome_valor: str = "Valor", passo_minimo: float = 1):
        super().__init__(master, fg_color=CORES["card"], corner_radius=RAIO_BORDA,
                         border_width=1, border_color=CORES["borda"])
        self._cor = cor
        self._cor_hover = clarear(cor)
        self._formatar_valor = formatar_valor    # Ex.: 4590 → "R$ 45,90" (dica)
        self._formatar_eixo = formatar_eixo      # Ex.: 40 → "40" (eixo Y)
        self._nome_valor = nome_valor
        # Menor passo da grade: 1 para quantidades (não existe "0,25 pedido"),
        # 100 centavos (R$ 1) para dinheiro.
        self._passo_minimo = passo_minimo
        self._pontos: list[PontoSerie] = []
        self._barras: list[int] = []              # ids dos desenhos de cada barra
        self._indice_hover: Optional[int] = None
        self._geometria: Optional[tuple[float, float, float, float, float]] = None

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        # Cabeçalho: título (nomeia a série — dispensa legenda) + alternador.
        topo = ctk.CTkFrame(self, fg_color="transparent")
        topo.grid(row=0, column=0, sticky="ew", padx=18, pady=(14, 4))
        topo.grid_columnconfigure(0, weight=1)
        self._titulo = ctk.CTkLabel(topo, text=titulo, font=FONTES["secao"],
                                    text_color=CORES["texto"], anchor="w")
        self._titulo.grid(row=0, column=0, sticky="w")
        self._subtitulo = ctk.CTkLabel(topo, text=subtitulo, font=FONTES["pequeno"],
                                       text_color=CORES["texto_secundario"], anchor="w")
        self._subtitulo.grid(row=1, column=0, sticky="w")
        self._modo = ctk.CTkSegmentedButton(
            topo, values=["Gráfico", "Tabela"], command=self._trocar_modo, height=28,
            font=FONTES["pequeno"], fg_color=CORES["campo"], selected_color=CORES["borda"],
            selected_hover_color=CORES["borda"], unselected_color=CORES["campo"],
            unselected_hover_color=CORES["card_hover"], text_color=CORES["texto"])
        self._modo.set("Gráfico")
        self._modo.grid(row=0, column=1, rowspan=2, sticky="e")

        # Área de desenho. highlightthickness=0 remove a borda de foco padrão.
        self._canvas = tk.Canvas(self, height=altura, bg=CORES["card"], highlightthickness=0)
        self._canvas.grid(row=1, column=0, sticky="nsew", padx=12, pady=(4, 12))

        # Visão em tabela (criada agora, exibida só quando escolhida).
        self._tabela = TabelaEscura(self, [("periodo", "Período", 220, "w"),
                                           ("valor", nome_valor, 120, "e")], altura_linhas=7)

        # Eventos: redesenhar ao mudar de tamanho; dica ao mover o mouse.
        self._canvas.bind("<Configure>", lambda _e: self._desenhar())
        self._canvas.bind("<Motion>", self._ao_mover)
        self._canvas.bind("<Leave>", lambda _e: self._limpar_hover())

    # ------------------------------------------------------------------
    # API pública
    # ------------------------------------------------------------------
    def definir(self, pontos: Sequence[PontoSerie], titulo: Optional[str] = None,
                subtitulo: Optional[str] = None) -> None:
        self._pontos = list(pontos)
        if titulo:
            self._titulo.configure(text=titulo)
        if subtitulo is not None:
            self._subtitulo.configure(text=subtitulo)
        self._tabela.definir_linhas(
            [(str(i), (p.rotulo_longo, self._formatar_valor(p.valor)), ()) for i, p in enumerate(self._pontos)])
        self._desenhar()

    def _trocar_modo(self, modo: str) -> None:
        if modo == "Tabela":
            self._canvas.grid_remove()
            self._tabela.grid(row=1, column=0, sticky="nsew", padx=12, pady=(4, 12))
        else:
            self._tabela.grid_remove()
            self._canvas.grid()

    # ------------------------------------------------------------------
    # Desenho
    # ------------------------------------------------------------------
    def _desenhar(self) -> None:
        c = self._canvas
        c.delete("all")                    # Apaga o desenho anterior
        self._barras, self._indice_hover = [], None
        largura, altura = c.winfo_width(), c.winfo_height()
        if largura < 50 or altura < 50:    # Ainda não foi exibido na tela
            return

        escala = ctk.ScalingTracker.get_widget_scaling(self)
        fonte_eixo = (FONTE, 9)
        maximo = max((p.valor for p in self._pontos), default=0)

        if not self._pontos or maximo == 0:
            c.create_text(largura / 2, altura / 2, text="Sem dados no período selecionado",
                          fill=CORES["texto_apagado"], font=(FONTE, 11))
            return

        topo_eixo, passo = escala_bonita(maximo)
        if passo < self._passo_minimo:
            passo = self._passo_minimo
            topo_eixo = passo * max(1, math.ceil(maximo / passo))

        # Margens: à esquerda cabe o maior rótulo do eixo Y; embaixo, as datas.
        rotulo_maior = self._formatar_eixo(topo_eixo)
        margem_esq = 14 * escala + len(rotulo_maior) * 7 * escala
        margem_dir, margem_sup, margem_inf = 10 * escala, 22 * escala, 26 * escala
        x0, x1 = margem_esq, largura - margem_dir      # Limites horizontais do gráfico
        y0, y1 = margem_sup, altura - margem_inf       # y1 = linha de base (zero)

        def y_de(valor: float) -> float:
            """Converte um valor em coordenada y (regra de três)."""
            return y1 - (valor / topo_eixo) * (y1 - y0)

        # 1) Grade horizontal e rótulos do eixo Y.
        n_linhas = round(topo_eixo / passo)
        for i in range(n_linhas + 1):
            valor = i * passo
            y = y_de(valor)
            c.create_line(x0, y, x1, y, fill=COR_GRADE, width=1)
            c.create_text(x0 - 8 * escala, y, text=self._formatar_eixo(valor), anchor="e",
                          fill=CORES["texto_secundario"], font=fonte_eixo)

        # 2) Barras. Cada ponto ocupa uma "fatia" (slot) de largura igual.
        n = len(self._pontos)
        fatia = (x1 - x0) / n
        largura_barra = max(1.0, min(24 * escala, fatia * 0.62))
        if fatia - largura_barra < 2:                 # Garante 2 px de espaço entre barras
            largura_barra = max(1.0, fatia - 2)
        raio = 4 * escala
        indice_max = max(range(n), key=lambda i: self._pontos[i].valor)

        for i, ponto in enumerate(self._pontos):
            centro = x0 + fatia * (i + 0.5)
            esquerda, direita = centro - largura_barra / 2, centro + largura_barra / 2
            topo = y_de(ponto.valor)
            tag = f"barra{i}"
            if ponto.valor > 0:
                self._barra_arredondada(esquerda, topo, direita, y1, raio, tag)
            self._barras.append(i)

        # 3) Rótulos do eixo X: só alguns, se não couberem todos (evita sobreposição).
        largura_rotulo = 46 * escala
        intervalo = max(1, math.ceil(n / max(1, (x1 - x0) / largura_rotulo)))
        for i in range(0, n, intervalo):
            c.create_text(x0 + fatia * (i + 0.5), y1 + 14 * escala, text=self._pontos[i].rotulo,
                          fill=CORES["texto_secundario"], font=fonte_eixo)

        # 4) Rótulo direto: só o MAIOR valor, acima da sua barra.
        c.create_text(x0 + fatia * (indice_max + 0.5), y_de(self._pontos[indice_max].valor) - 9 * escala,
                      text=self._formatar_valor(self._pontos[indice_max].valor),
                      fill=CORES["texto"], font=(FONTE, 9, "bold"))

        self._geometria = (x0, x1, y0, y1, fatia)

    def _barra_arredondada(self, x0: float, y0: float, x1: float, y1: float, raio: float, tag: str) -> None:
        """Desenha uma barra com os DOIS cantos de cima arredondados e a base reta.
        É composta por: um retângulo (corpo), um retângulo estreito (faixa do
        topo, entre os cantos) e dois quartos de círculo (os cantos)."""
        c = self._canvas
        raio = min(raio, (x1 - x0) / 2, (y1 - y0))    # O raio não pode passar da barra
        opcoes = dict(fill=self._cor, outline="", tags=(tag, "barra"))
        if raio < 1:
            c.create_rectangle(x0, y0, x1, y1, **opcoes)
            return
        c.create_rectangle(x0, y0 + raio, x1, y1, **opcoes)                 # Corpo
        c.create_rectangle(x0 + raio, y0, x1 - raio, y0 + raio + 1, **opcoes)  # Faixa do topo
        # create_arc com style "pieslice" desenha uma "fatia de pizza"; start=90
        # e extent=90 é o quarto superior esquerdo; start=0 é o superior direito.
        c.create_arc(x0, y0, x0 + 2 * raio, y0 + 2 * raio, start=90, extent=90, style="pieslice", **opcoes)
        c.create_arc(x1 - 2 * raio, y0, x1, y0 + 2 * raio, start=0, extent=90, style="pieslice", **opcoes)

    # ------------------------------------------------------------------
    # Interação (dica ao passar o mouse)
    # ------------------------------------------------------------------
    def _ao_mover(self, evento) -> None:
        if not self._geometria or not self._pontos:
            return
        x0, x1, _y0, y1, fatia = self._geometria
        if not (x0 <= evento.x <= x1) or evento.y > y1 + 20:
            self._limpar_hover()
            return
        # Em qual "fatia" (coluna) o mouse está? Divisão inteira da posição.
        indice = min(len(self._pontos) - 1, int((evento.x - x0) // fatia))
        if indice != self._indice_hover:
            self._limpar_hover()
            self._indice_hover = indice
            self._canvas.itemconfigure(f"barra{indice}", fill=self._cor_hover)
            self._desenhar_dica(indice, evento.x, evento.y)

    def _desenhar_dica(self, indice: int, x: float, y: float) -> None:
        c = self._canvas
        ponto = self._pontos[indice]
        texto = f"{ponto.rotulo_longo}\n{self._nome_valor}: {self._formatar_valor(ponto.valor)}"
        # Escreve o texto, mede o tamanho (bbox) e só então desenha o fundo.
        id_texto = c.create_text(0, 0, text=texto, anchor="nw", fill=CORES["texto"],
                                 font=(FONTE, 10), tags="dica")
        esq, cima, dir_, baixo = c.bbox(id_texto)
        larg, alt = dir_ - esq + 20, baixo - cima + 14
        # Posiciona ao lado do cursor, sem sair da área do gráfico.
        px = x + 14 if x + 14 + larg < c.winfo_width() else x - 14 - larg
        py = max(4, min(y - alt / 2, c.winfo_height() - alt - 4))
        c.coords(id_texto, px + 10, py + 7)
        fundo = c.create_rectangle(px, py, px + larg, py + alt, fill=CORES["card_hover"],
                                   outline=CORES["borda"], tags="dica")
        c.tag_raise(id_texto, fundo)      # Texto por cima do fundo

    def _limpar_hover(self) -> None:
        if self._indice_hover is not None:
            self._canvas.itemconfigure(f"barra{self._indice_hover}", fill=self._cor)
        self._indice_hover = None
        self._canvas.delete("dica")


class GraficoFormasPagamento(ctk.CTkFrame):
    """Barras horizontais: uma por forma de pagamento, ordenadas da mais usada
    para a menos usada. Cada linha mostra o nome, a barra e os números ao lado
    (quantidade, % e valor) — por isso dispensa legenda e dica."""

    def __init__(self, master, nomes: dict[str, str], cores: dict[str, str],
                 opcionais: Sequence[str] = ()):
        super().__init__(master, fg_color=CORES["card"], corner_radius=RAIO_BORDA,
                         border_width=1, border_color=CORES["borda"])
        self._nomes, self._cores = nomes, cores
        self._opcionais = set(opcionais)   # Só aparecem se tiverem pagamentos
        self.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(self, text="Formas de pagamento mais utilizadas", font=FONTES["secao"],
                     text_color=CORES["texto"], anchor="w"
                     ).grid(row=0, column=0, columnspan=3, sticky="w", padx=18, pady=(14, 0))
        ctk.CTkLabel(self, text="Quantidade de pagamentos no período (vendas estornadas não contam)",
                     font=FONTES["pequeno"], text_color=CORES["texto_secundario"], anchor="w"
                     ).grid(row=1, column=0, columnspan=3, sticky="w", padx=18, pady=(0, 8))
        self._linhas: list[ctk.CTkBaseClass] = []

    def definir(self, dados: dict[str, tuple[int, int]], formatar_reais: Callable[[int], str],
                detalhes: Optional[dict[str, str]] = None) -> None:
        """`dados`: {forma: (quantidade, total em centavos)}.
        `detalhes`: texto opcional exibido numa linha menor logo abaixo da
        forma (ex.: uma observação sobre vendas antigas)."""
        detalhes = detalhes or {}
        # Formas "opcionais" (ex.: cartão antigo sem débito/crédito) só
        # aparecem quando têm pagamentos no período.
        nomes = {f: n for f, n in self._nomes.items()
                 if f not in self._opcionais or dados.get(f, (0, 0))[0]}
        for widget in self._linhas:
            widget.destroy()
        self._linhas = []
        total = sum(qtd for qtd, _ in dados.values())
        if total == 0:
            vazio = ctk.CTkLabel(self, text="Nenhum pagamento registrado no período.",
                                 font=FONTES["texto"], text_color=CORES["texto_apagado"])
            vazio.grid(row=2, column=0, columnspan=3, pady=(10, 22))
            self._linhas.append(vazio)
            return
        maior = max(qtd for qtd, _ in dados.values())
        # Ordena pela quantidade (mais usada primeiro). A COR segue a forma de
        # pagamento, não a posição: PIX é sempre laranja, mesmo se mudar de lugar.
        ordem = sorted(nomes, key=lambda f: dados.get(f, (0, 0))[0], reverse=True)
        linha = 2                      # linhas 0 e 1 são título e subtítulo
        for forma in ordem:
            qtd, valor = dados.get(forma, (0, 0))
            nome = ctk.CTkLabel(self, text=self._nomes[forma], font=FONTES["texto"],
                                text_color=CORES["texto"], anchor="w", width=130)
            nome.grid(row=linha, column=0, sticky="w", padx=(18, 10), pady=6)
            barra = ctk.CTkProgressBar(self, height=14, corner_radius=4,
                                       progress_color=self._cores[forma], fg_color=CORES["fundo_painel"])
            barra.set(qtd / maior if maior else 0)
            barra.grid(row=linha, column=1, sticky="ew", pady=6)
            numeros = ctk.CTkLabel(
                self, text=f"{qtd} pag. · {qtd / total:.0%} · {formatar_reais(valor)}",
                font=FONTES["pequeno"], text_color=CORES["texto_secundario"], anchor="e", width=190)
            numeros.grid(row=linha, column=2, sticky="e", padx=(10, 18), pady=6)
            self._linhas += [nome, barra, numeros]
            linha += 1
            if detalhes.get(forma):
                # Sub-linha recuada, sem barra própria: detalha a de cima.
                sub = ctk.CTkLabel(self, text=detalhes[forma], font=FONTES["pequeno"],
                                   text_color=CORES["texto_secundario"], anchor="w")
                sub.grid(row=linha, column=1, columnspan=2, sticky="w", pady=(0, 6))
                self._linhas.append(sub)
                linha += 1
        # Espaço extra no fim do card. width=1: um CTkFrame nasce com 200 px
        # de largura, o que alargaria a coluna dos nomes.
        espaco = ctk.CTkFrame(self, width=1, height=10, fg_color="transparent")
        espaco.grid(row=linha, column=0)
        self._linhas.append(espaco)


# ============================================================================
# Ranking (barras horizontais genéricas)
# ============================================================================
@dataclass
class LinhaRanking:
    """Uma linha do ranking: nome, valor (define o tamanho da barra), texto
    exibido à direita (já formatado) e a cor da barra."""
    nome: str
    valor: int
    texto: str
    cor: str


class GraficoRanking(ctk.CTkFrame):
    """Lista ordenada com uma barra por item (ex.: produtos mais vendidos).

    Por que barras HORIZONTAIS? Os nomes dos produtos são longos; deitados,
    eles ficam legíveis à esquerda da barra, sem precisar inclinar o texto.
    A barra mais comprida é a do maior valor; as outras são proporcionais."""

    def __init__(self, master, titulo: str, subtitulo: str = "",
                 texto_vazio: str = "Nenhuma venda no período."):
        super().__init__(master, fg_color=CORES["card"], corner_radius=RAIO_BORDA,
                         border_width=1, border_color=CORES["borda"])
        self._texto_vazio = texto_vazio
        self.grid_columnconfigure(1, weight=1)
        self._titulo = ctk.CTkLabel(self, text=titulo, font=FONTES["secao"],
                                    text_color=CORES["texto"], anchor="w")
        self._titulo.grid(row=0, column=0, columnspan=3, sticky="w", padx=18, pady=(14, 0))
        self._subtitulo = ctk.CTkLabel(self, text=subtitulo, font=FONTES["pequeno"],
                                       text_color=CORES["texto_secundario"], anchor="w")
        self._subtitulo.grid(row=1, column=0, columnspan=3, sticky="w", padx=18, pady=(0, 8))
        self._widgets: list[ctk.CTkBaseClass] = []

    def definir(self, linhas: Sequence[LinhaRanking], subtitulo: Optional[str] = None) -> None:
        if subtitulo is not None:
            self._subtitulo.configure(text=subtitulo)
        for widget in self._widgets:
            widget.destroy()
        self._widgets = []
        if not linhas:
            vazio = ctk.CTkLabel(self, text=self._texto_vazio, font=FONTES["texto"],
                                 text_color=CORES["texto_apagado"])
            vazio.grid(row=2, column=0, columnspan=3, pady=(10, 22))
            self._widgets.append(vazio)
            return
        maior = max(linha.valor for linha in linhas)
        for posicao, linha in enumerate(linhas, start=2):
            # wraplength quebra nomes longos em duas linhas em vez de alargar a coluna.
            nome = ctk.CTkLabel(self, text=linha.nome, font=FONTES["pequeno"], text_color=CORES["texto"],
                                anchor="w", justify="left", width=170, wraplength=170)
            nome.grid(row=posicao, column=0, sticky="w", padx=(18, 10), pady=3)
            # Valor zero: a "tinta" da barra recebe a cor do trilho. (Mesmo com 0%,
            # o CTkProgressBar desenha um pontinho, que pareceria um valor pequeno.)
            barra = ctk.CTkProgressBar(self, height=12, corner_radius=4, fg_color=CORES["fundo_painel"],
                                       progress_color=linha.cor if linha.valor else CORES["fundo_painel"])
            # Valor zero: a barra fica vazia (só o trilho), deixando claro que não vendeu.
            barra.set(linha.valor / maior if maior else 0)
            barra.grid(row=posicao, column=1, sticky="ew", pady=3)
            numeros = ctk.CTkLabel(self, text=linha.texto, font=FONTES["pequeno"],
                                   text_color=CORES["texto_secundario"], anchor="e", width=150)
            numeros.grid(row=posicao, column=2, sticky="e", padx=(10, 18), pady=3)
            self._widgets += [nome, barra, numeros]
        espaco = ctk.CTkFrame(self, width=1, height=10, fg_color="transparent")
        espaco.grid(row=len(linhas) + 2, column=0)
        self._widgets.append(espaco)
