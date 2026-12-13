"""
main.py — Ponto de entrada do Sistema da Lanchonete.

Execute com:   python main.py

Este arquivo é propositalmente curto: ele só PREPARA e LIGA o sistema.
Toda a lógica fica dentro da pasta `app/`:

    app/config.py          → cores, fontes, ícones, tamanhos e caminho do banco
    app/banco.py           → banco de dados SQLite (tabelas, migrações e transações)
    app/cardapio.py        → produtos, categorias e histórico de preços
    app/carrinho.py        → pedido em montagem (itens, quantidades e total)
    app/pedidos.py         → regras dos pedidos e pagamentos (sem interface)
    app/expediente.py      → horário de funcionamento (18:00 às 01:30)
    app/caixa.py           → abertura, movimentações e fechamento (manual e automático)
    app/relatorios.py      → consultas para indicadores, histórico e gráficos
    app/seguranca.py       → senha do administrador
    app/servicos.py        → cria e reúne todos os serviços acima
    app/ui/...             → janelas e componentes visuais
    app/ui/admin/...       → Área Administrativa (exclusiva do proprietário)

A versão original do projeto está guardada em `legado/main_original.py`.
"""

import logging
import sys


def configurar_log() -> None:
    """Configura as mensagens técnicas exibidas no terminal.
    Formato: horário, gravidade (INFO/ERROR) e mensagem."""
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s [%(levelname)s] %(message)s",
                        datefmt="%H:%M:%S")


def main() -> None:
    configurar_log()

    # Verifica a dependência ANTES de importar o resto do sistema. Se o
    # CustomTkinter não estiver instalado, mostramos como resolver em vez de
    # um erro técnico difícil de entender.
    try:
        import customtkinter as ctk
    except ImportError:
        print("\n[ERRO] A biblioteca CustomTkinter não está instalada.\n"
              "Instale com:   python -m pip install -r requirements.txt\n")
        sys.exit(1)

    # Estas importações ficam aqui dentro (e não no topo do arquivo) porque
    # dependem do CustomTkinter, verificado logo acima.
    import sqlite3

    from app.config import ARQUIVO_BANCO
    from app.servicos import criar_servicos
    from app.ui.dashboard import JanelaDashboard

    # Modo escuro FIXO: o sistema não oferece modo claro, e "dark" ignora o
    # tema configurado no Windows. O tema "blue" define cores-padrão dos
    # widgets que nós não personalizamos explicitamente.
    ctk.set_appearance_mode("dark")
    ctk.set_default_color_theme("blue")

    # Abre o banco de dados e cria os serviços UMA única vez. O mesmo objeto
    # é entregue a todas as janelas: é isso que permite que elas compartilhem
    # os mesmos pedidos, o mesmo caixa e os mesmos avisos de mudança.
    try:
        servicos = criar_servicos(ARQUIVO_BANCO)
    except sqlite3.Error as erro:
        print(f"\n[ERRO] Não foi possível abrir o banco de dados ({ARQUIVO_BANCO}):\n  {erro}\n"
              "Verifique se a pasta não está protegida contra gravação e tente de novo.\n")
        sys.exit(1)

    dashboard = JanelaDashboard(servicos)      # Janela principal
    dashboard.abrir_editor()                   # Abre a janela de edição junto

    # Erros dentro de cliques/eventos normalmente só aparecem no terminal de
    # forma bagunçada. Aqui direcionamos esses erros para o `logging`.
    def registrar_erro(tipo, valor, rastreio):
        logging.getLogger("tkinter").error("Erro em um evento da interface.",
                                           exc_info=(tipo, valor, rastreio))
    dashboard.report_callback_exception = registrar_erro

    # mainloop(): mantém o programa aberto, "escutando" cliques, teclas e
    # agendamentos, até a janela principal ser fechada.
    try:
        dashboard.mainloop()
    finally:
        # `finally` garante que o banco seja fechado corretamente, mesmo que
        # o programa termine por causa de um erro.
        servicos.fechar()


# Este `if` garante que `main()` só rode quando o arquivo é executado
# diretamente (python main.py), e não quando é importado por outro arquivo.
if __name__ == "__main__":
    main()
