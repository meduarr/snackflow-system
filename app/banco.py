"""
banco.py — Conexão com o banco de dados SQLite e criação das tabelas.

O que é o SQLite?
    Um banco de dados completo que fica guardado em UM arquivo
    (dados/restaurante.db). Ele já vem com o Python (módulo `sqlite3`), então
    não precisa instalar nada nem rodar um servidor. É o que garante que os
    pedidos, o caixa e o histórico NÃO se percam ao fechar o programa.

Organização das tabelas e relacionamentos
------------------------------------------

    categorias ──< produtos                 (1 categoria → vários produtos)
                      │
                      └──< pedido_itens >── pedidos
                           (cada linha = 1 produto de 1 pedido, com a
                            quantidade e o PREÇO DO MOMENTO da venda)

    pedidos ─────────┬──< pedido_eventos     (1 pedido → vários eventos)
       │             │
       │             └──── vendas ─────>── caixas
       │                  (1 pedido → no máximo 1 venda; 1 caixa → várias vendas)
       │
    caixas ──────────────< movimentacoes_caixa (1 caixa → várias despesas/retiradas)

    produtos ────────< produto_precos        (1 produto → várias mudanças de preço)

    configuracoes  (pares chave/valor, ex.: a senha do administrador)

    • categorias           → grupos do cardápio (Hambúrgueres, Bebidas...).
    • produtos             → itens vendidos: nome, categoria, preço atual.
    • produto_precos       → histórico de alterações de preço de cada produto.
    • pedido_itens         → o que cada cliente comprou. Guarda uma CÓPIA do
                             nome e do preço do produto: se o preço mudar no
                             cardápio, o histórico continua com o valor cobrado.
    • pedidos              → cada pedido já feito (nunca é apagado).
    • pedido_eventos       → linha do tempo de status: aguardando pagamento,
                             em preparação, pronto, finalizado, cancelado.
    • vendas               → o PAGAMENTO de um pedido (valor + forma; no
                             cartão, débito ou crédito; no dinheiro, o valor
                             recebido e o troco).
    • caixas               → cada abertura de caixa e, depois, o fechamento.
    • movimentacoes_caixa  → despesas e retiradas feitas com dinheiro do caixa.

Regras garantidas PELO PRÓPRIO BANCO (além do código Python):
    • número do pedido com exatamente 4 dígitos (CHECK ... GLOB);
    • subtotal do item = quantidade × preço unitário (CHECK);
    • nomes de produtos e categorias sem repetição (UNIQUE);
    • nenhum número repetido entre pedidos ATIVOS (índice único parcial);
    • uma venda por pedido, no máximo (UNIQUE) → a mesma venda nunca conta 2x;
    • só um caixa aberto por vez (índice único parcial);
    • valores em dinheiro sempre positivos (CHECK) — a única exceção são os
      produtos GRATUITOS (molhos clássicos), que têm preço fixo em R$ 0,00;
    • um produto gratuito nunca passa a ser cobrado nem pode ser excluído (gatilhos).
    Ter as regras também no banco é uma "rede de segurança": mesmo que um bug
    no Python tentasse gravar algo errado, o banco recusaria.

Por que guardar dinheiro em CENTAVOS (números inteiros)?
    Números decimais (float) têm imprecisões: em Python, 0.1 + 0.2 dá
    0.30000000000000004. Em contas de caixa, esses erros se acumulam.
    Guardando R$ 45,90 como 4590 centavos, toda conta é exata.

Datas e horários
    São gravados como texto no formato "AAAA-MM-DD HH:MM:SS"
    (ex.: "2026-12-09 18:45:02"). Nesse formato, a ordem alfabética é a
    mesma ordem cronológica, e o SQLite entende funções como date(...).
"""

from __future__ import annotations

import logging
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Optional, Sequence

log = logging.getLogger(__name__)

# Versão atual da estrutura do banco. Se no futuro for preciso criar uma
# coluna nova, aumentamos este número e escrevemos a "migração" (o passo que
# atualiza bancos antigos), sem perder os dados de quem já usa o sistema.
VERSAO_ESQUEMA = 7

# Comandos SQL que criam as tabelas (versão 1). `IF NOT EXISTS` evita erro
# caso a tabela já exista.
ESQUEMA_V1 = """
CREATE TABLE IF NOT EXISTS pedidos (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,  -- identificador interno único
    numero          TEXT    NOT NULL                     -- número exibido (4 dígitos)
                    CHECK (numero GLOB '[0-9][0-9][0-9][0-9]'),
    status          TEXT    NOT NULL
                    CHECK (status IN ('preparando', 'pronto', 'finalizado', 'cancelado')),
    valor_centavos  INTEGER CHECK (valor_centavos IS NULL OR valor_centavos > 0),
    criado_em       TEXT    NOT NULL,
    pronto_em       TEXT,
    finalizado_em   TEXT,
    cancelado_em    TEXT
);

-- Índice único PARCIAL: o número só precisa ser único entre os pedidos ativos.
-- Depois de entregue/cancelado, o número pode ser reutilizado por outro pedido.
CREATE UNIQUE INDEX IF NOT EXISTS ux_pedidos_numero_ativo
    ON pedidos (numero) WHERE status IN ('preparando', 'pronto');

-- Índices comuns: deixam rápidas as buscas por data e por número.
CREATE INDEX IF NOT EXISTS ix_pedidos_criado_em ON pedidos (criado_em);
CREATE INDEX IF NOT EXISTS ix_pedidos_numero    ON pedidos (numero);

CREATE TABLE IF NOT EXISTS pedido_eventos (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    pedido_id        INTEGER NOT NULL REFERENCES pedidos (id),
    status_anterior  TEXT,                -- NULL no evento de criação
    status_novo      TEXT    NOT NULL,
    momento          TEXT    NOT NULL,
    observacao       TEXT
);
CREATE INDEX IF NOT EXISTS ix_eventos_pedido ON pedido_eventos (pedido_id);

CREATE TABLE IF NOT EXISTS caixas (
    id                        INTEGER PRIMARY KEY AUTOINCREMENT,
    aberto_em                 TEXT    NOT NULL,
    valor_inicial_centavos    INTEGER NOT NULL CHECK (valor_inicial_centavos >= 0),
    -- Preenchidos no FECHAMENTO (uma "fotografia" dos totais daquele momento):
    fechado_em                TEXT,
    total_dinheiro_centavos   INTEGER,
    total_cartao_centavos     INTEGER,
    total_pix_centavos        INTEGER,
    total_despesas_centavos   INTEGER,
    total_retiradas_centavos  INTEGER,
    valor_esperado_centavos   INTEGER,
    valor_contado_centavos    INTEGER CHECK (valor_contado_centavos IS NULL
                                             OR valor_contado_centavos >= 0),
    diferenca_centavos        INTEGER
);
-- Só pode existir UM caixa com fechado_em vazio (ou seja, aberto) por vez.
CREATE UNIQUE INDEX IF NOT EXISTS ux_um_caixa_aberto
    ON caixas ((fechado_em IS NULL)) WHERE fechado_em IS NULL;

CREATE TABLE IF NOT EXISTS vendas (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    pedido_id        INTEGER NOT NULL UNIQUE REFERENCES pedidos (id),  -- 1 venda por pedido
    caixa_id         INTEGER NOT NULL REFERENCES caixas (id),
    valor_centavos   INTEGER NOT NULL CHECK (valor_centavos > 0),
    forma_pagamento  TEXT    NOT NULL CHECK (forma_pagamento IN ('dinheiro', 'cartao', 'pix')),
    registrado_em    TEXT    NOT NULL,
    -- Venda de pedido cancelado é "estornada": continua no histórico,
    -- mas deixa de contar como venda (estornada = 1).
    estornada        INTEGER NOT NULL DEFAULT 0 CHECK (estornada IN (0, 1)),
    estornada_em     TEXT
);
CREATE INDEX IF NOT EXISTS ix_vendas_caixa ON vendas (caixa_id);
CREATE INDEX IF NOT EXISTS ix_vendas_registro ON vendas (registrado_em);

CREATE TABLE IF NOT EXISTS movimentacoes_caixa (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    caixa_id        INTEGER NOT NULL REFERENCES caixas (id),
    tipo            TEXT    NOT NULL CHECK (tipo IN ('despesa', 'retirada')),
    descricao       TEXT    NOT NULL,
    valor_centavos  INTEGER NOT NULL CHECK (valor_centavos > 0),
    registrado_em   TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_movimentacoes_caixa ON movimentacoes_caixa (caixa_id);

CREATE TABLE IF NOT EXISTS configuracoes (
    chave  TEXT PRIMARY KEY,
    valor  TEXT NOT NULL
);
"""

# Versão 2: no pagamento com cartão, registrar se foi DÉBITO ou CRÉDITO.
# Em vez de recriar a tabela, apenas ACRESCENTAMOS uma coluna (ALTER TABLE).
# As vendas já gravadas continuam intactas; as de cartão anteriores a esta
# versão ficam com tipo_cartao vazio (NULL) e aparecem como "Cartão".
MIGRACAO_V2 = """
ALTER TABLE vendas ADD COLUMN tipo_cartao TEXT
    CHECK (tipo_cartao IS NULL OR tipo_cartao IN ('debito', 'credito'));
"""


# Versão 3: cardápio (categorias e produtos), itens de cada pedido, o novo
# status "aguardando_pagamento" e o troco dos pagamentos em dinheiro.
#
# Detalhe técnico: o SQLite não permite alterar a regra CHECK de uma coluna
# já existente. Para aceitar o status novo, a tabela `pedidos` é RECONSTRUÍDA:
# cria-se uma cópia com a regra nova, os dados são copiados (mesmos ids, para
# não quebrar as ligações com eventos e vendas), a antiga é apagada e a cópia
# ganha o nome original. Tudo dentro de UMA transação (BEGIN ... COMMIT): se
# algo falhar no meio, nada muda.
MIGRACAO_V3 = """
BEGIN;

CREATE TABLE categorias (
    id     INTEGER PRIMARY KEY AUTOINCREMENT,
    nome   TEXT    NOT NULL UNIQUE COLLATE NOCASE CHECK (length(trim(nome)) > 0),
    ordem  INTEGER NOT NULL DEFAULT 0          -- posição na lista do cardápio
);
-- Categorias sugeridas para uma lanchonete (o proprietário pode criar outras).
INSERT INTO categorias (nome, ordem) VALUES
    ('Hambúrgueres', 1), ('Bebidas', 2), ('Refrigerantes', 3), ('Batatas fritas', 4),
    ('Porções', 5), ('Combos', 6), ('Sobremesas', 7), ('Outros', 8);

CREATE TABLE produtos (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    nome            TEXT    NOT NULL UNIQUE COLLATE NOCASE CHECK (length(trim(nome)) > 0),
    categoria_id    INTEGER NOT NULL REFERENCES categorias (id),
    preco_centavos  INTEGER NOT NULL CHECK (preco_centavos > 0),   -- preço ATUAL
    ativo           INTEGER NOT NULL DEFAULT 1 CHECK (ativo IN (0, 1)),
    criado_em       TEXT    NOT NULL,
    atualizado_em   TEXT    NOT NULL
);
CREATE INDEX ix_produtos_categoria ON produtos (categoria_id);

-- Tabela nova de pedidos, com o status "aguardando_pagamento".
CREATE TABLE pedidos_v3 (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    numero          TEXT    NOT NULL CHECK (numero GLOB '[0-9][0-9][0-9][0-9]'),
    status          TEXT    NOT NULL
                    CHECK (status IN ('aguardando_pagamento', 'preparando', 'pronto',
                                      'finalizado', 'cancelado')),
    valor_centavos  INTEGER CHECK (valor_centavos IS NULL OR valor_centavos > 0),
    criado_em       TEXT    NOT NULL,
    pronto_em       TEXT,
    finalizado_em   TEXT,
    cancelado_em    TEXT
);
INSERT INTO pedidos_v3 (id, numero, status, valor_centavos, criado_em, pronto_em,
                        finalizado_em, cancelado_em)
    SELECT id, numero, status, valor_centavos, criado_em, pronto_em, finalizado_em, cancelado_em
    FROM pedidos;
DROP TABLE pedidos;
ALTER TABLE pedidos_v3 RENAME TO pedidos;
-- Os índices foram apagados junto com a tabela antiga: são recriados aqui.
-- O número continua único entre os pedidos ATIVOS (agora incluindo os que
-- aguardam pagamento).
CREATE UNIQUE INDEX ux_pedidos_numero_ativo
    ON pedidos (numero) WHERE status IN ('aguardando_pagamento', 'preparando', 'pronto');
CREATE INDEX ix_pedidos_criado_em ON pedidos (criado_em);
CREATE INDEX ix_pedidos_numero    ON pedidos (numero);

CREATE TABLE pedido_itens (
    id                       INTEGER PRIMARY KEY AUTOINCREMENT,
    pedido_id                INTEGER NOT NULL REFERENCES pedidos (id),
    produto_id               INTEGER NOT NULL REFERENCES produtos (id),
    -- Cópias "congeladas" do momento da venda (preservam o histórico):
    nome_produto             TEXT    NOT NULL,
    categoria_id             INTEGER NOT NULL REFERENCES categorias (id),
    preco_unitario_centavos  INTEGER NOT NULL CHECK (preco_unitario_centavos > 0),
    quantidade               INTEGER NOT NULL CHECK (quantidade BETWEEN 1 AND 99),
    subtotal_centavos        INTEGER NOT NULL
                             CHECK (subtotal_centavos = quantidade * preco_unitario_centavos),
    UNIQUE (pedido_id, produto_id)      -- o mesmo produto aparece 1 vez (com a quantidade)
);
CREATE INDEX ix_itens_pedido  ON pedido_itens (pedido_id);
CREATE INDEX ix_itens_produto ON pedido_itens (produto_id);

-- Pagamento em dinheiro: quanto o cliente entregou e quanto voltou de troco.
-- (A venda continua valendo o total do pedido; o troco sai da própria gaveta.)
ALTER TABLE vendas ADD COLUMN valor_recebido_centavos INTEGER
    CHECK (valor_recebido_centavos IS NULL OR valor_recebido_centavos >= valor_centavos);
ALTER TABLE vendas ADD COLUMN troco_centavos INTEGER
    CHECK (troco_centavos IS NULL OR troco_centavos >= 0);

PRAGMA user_version = 3;
COMMIT;
"""


# Versão 4: histórico de alterações de preço dos produtos.
# O preço praticado em cada venda já fica "congelado" em pedido_itens; esta
# tabela registra QUANDO o preço do cardápio mudou e de quanto para quanto,
# para o proprietário consultar depois.
MIGRACAO_V4 = """
CREATE TABLE IF NOT EXISTS produto_precos (
    id                       INTEGER PRIMARY KEY AUTOINCREMENT,
    produto_id               INTEGER NOT NULL REFERENCES produtos (id) ON DELETE CASCADE,
    preco_anterior_centavos  INTEGER CHECK (preco_anterior_centavos IS NULL
                                            OR preco_anterior_centavos > 0),  -- NULL no cadastro
    preco_novo_centavos      INTEGER NOT NULL CHECK (preco_novo_centavos > 0),
    alterado_em              TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_precos_produto ON produto_precos (produto_id);
"""

# Versão 5: numeração AUTOMÁTICA dos pedidos e controle do expediente.
#
#   • sequencias_pedidos → o "contador" dos números de pedido. Cada sequência
#     vai de 0001 a 9999; `ultimo_numero` guarda o último número entregue.
#     O próximo pedido recebe ultimo_numero + 1, calculado DENTRO da mesma
#     transação que grava o pedido (por isso dois pedidos nunca recebem o
#     mesmo número, e a contagem continua certa depois de reiniciar o programa).
#   • pedidos.sequencia_id → a sequência de onde veio o número. O índice único
#     (sequencia_id, numero) proíbe repetir um número dentro da sequência,
#     MESMO de pedidos cancelados ou finalizados (números nunca são reutilizados).
#     Pedidos antigos, de quando o número era digitado, ficam com NULL.
#   • pedidos.caixa_id → em qual caixa (expediente) o pedido foi registrado.
#   • caixas ganha: dia do expediente, responsáveis, tipo de fechamento
#     (manual ou automático, às 01:30), total e quantidade de vendas,
#     quantidade de pedidos, pedidos pendentes no fechamento e a data da
#     conferência (contagem da gaveta feita depois de um fechamento automático).
#   • Gatilhos (TRIGGER): regras que o PRÓPRIO banco executa sozinho.
#     Impedem que um pedido seja apagado e que a numeração "volte" (o que
#     faria um número ser usado de novo).
MIGRACAO_V5 = """
CREATE TABLE sequencias_pedidos (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    iniciada_em    TEXT    NOT NULL,
    ultimo_numero  INTEGER NOT NULL DEFAULT 0 CHECK (ultimo_numero BETWEEN 0 AND 9999),
    encerrada_em   TEXT                       -- preenchida ao iniciar a sequência seguinte
);
-- Só UMA sequência pode estar em uso (encerrada_em vazio) por vez.
CREATE UNIQUE INDEX ux_uma_sequencia_ativa
    ON sequencias_pedidos ((encerrada_em IS NULL)) WHERE encerrada_em IS NULL;

ALTER TABLE pedidos ADD COLUMN sequencia_id INTEGER REFERENCES sequencias_pedidos (id);
ALTER TABLE pedidos ADD COLUMN caixa_id     INTEGER REFERENCES caixas (id);
CREATE UNIQUE INDEX ux_pedidos_sequencia_numero
    ON pedidos (sequencia_id, numero) WHERE sequencia_id IS NOT NULL;
CREATE INDEX ix_pedidos_caixa ON pedidos (caixa_id);

ALTER TABLE caixas ADD COLUMN expediente            TEXT;     -- dia em que o expediente começou
ALTER TABLE caixas ADD COLUMN aberto_por            TEXT;     -- responsável pela abertura
ALTER TABLE caixas ADD COLUMN fechado_por           TEXT;     -- responsável pelo fechamento
ALTER TABLE caixas ADD COLUMN tipo_fechamento       TEXT
    CHECK (tipo_fechamento IS NULL OR tipo_fechamento IN ('manual', 'automatico'));
ALTER TABLE caixas ADD COLUMN total_vendas_centavos INTEGER;
ALTER TABLE caixas ADD COLUMN quantidade_vendas     INTEGER;
ALTER TABLE caixas ADD COLUMN quantidade_pedidos    INTEGER;
ALTER TABLE caixas ADD COLUMN pedidos_pendentes     INTEGER;
ALTER TABLE caixas ADD COLUMN conferido_em          TEXT;     -- contagem feita após fechamento automático

-- Os caixas já fechados (versões anteriores) foram fechados manualmente.
UPDATE caixas SET
    tipo_fechamento       = 'manual',
    total_vendas_centavos = total_dinheiro_centavos + total_cartao_centavos + total_pix_centavos,
    quantidade_vendas     = (SELECT COUNT(*) FROM vendas v
                             WHERE v.caixa_id = caixas.id AND v.estornada = 0),
    quantidade_pedidos    = (SELECT COUNT(*) FROM vendas v WHERE v.caixa_id = caixas.id)
WHERE fechado_em IS NOT NULL;

CREATE TRIGGER tg_pedidos_nunca_apagados BEFORE DELETE ON pedidos
BEGIN
    SELECT RAISE(ABORT, 'Pedidos não podem ser apagados: o histórico é permanente.');
END;

CREATE TRIGGER tg_numeracao_nao_volta
BEFORE UPDATE OF ultimo_numero ON sequencias_pedidos
WHEN NEW.ultimo_numero < OLD.ultimo_numero
BEGIN
    SELECT RAISE(ABORT, 'A numeração dos pedidos não pode voltar (números não são reutilizados).');
END
"""

# Versão 6: MOLHOS, incluindo três molhos GRATUITOS (ketchup, maionese
# tradicional e mostarda).
#
# Até a versão 5, o banco exigia preço MAIOR que zero (CHECK preco > 0) em
# produtos, itens de pedido e histórico de preços. Para existir um item de
# R$ 0,00, essas regras precisam mudar. Como o SQLite não altera um CHECK já
# existente, as três tabelas são RECONSTRUÍDAS (mesma técnica da versão 3):
# cria-se a tabela nova, copiam-se os dados com os mesmos ids, apaga-se a
# antiga e a nova recebe o nome original. Tudo em UMA transação.
#
# A coluna nova `produtos.gratuito` marca os itens oferecidos de graça. A
# regra fica no próprio banco:
#     gratuito = 1  →  preço OBRIGATORIAMENTE 0
#     gratuito = 0  →  preço OBRIGATORIAMENTE maior que 0
# e dois gatilhos impedem que um produto gratuito passe a ser cobrado ou
# seja excluído. Assim o sistema NUNCA cobra pelos molhos clássicos, mesmo
# que alguém tente mudar o preço por fora do programa.
MIGRACAO_V6 = """
CREATE TABLE produtos_v6 (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    nome            TEXT    NOT NULL UNIQUE COLLATE NOCASE CHECK (length(trim(nome)) > 0),
    categoria_id    INTEGER NOT NULL REFERENCES categorias (id),
    preco_centavos  INTEGER NOT NULL CHECK (preco_centavos >= 0),   -- preço ATUAL
    gratuito        INTEGER NOT NULL DEFAULT 0 CHECK (gratuito IN (0, 1)),
    ativo           INTEGER NOT NULL DEFAULT 1 CHECK (ativo IN (0, 1)),
    criado_em       TEXT    NOT NULL,
    atualizado_em   TEXT    NOT NULL,
    -- Gratuito ⇔ preço zero. Nenhum produto pago fica com preço zero por engano.
    CHECK ((gratuito = 1 AND preco_centavos = 0) OR (gratuito = 0 AND preco_centavos > 0))
);
INSERT INTO produtos_v6 (id, nome, categoria_id, preco_centavos, gratuito, ativo, criado_em, atualizado_em)
    SELECT id, nome, categoria_id, preco_centavos, 0, ativo, criado_em, atualizado_em FROM produtos;
DROP TABLE produtos;
ALTER TABLE produtos_v6 RENAME TO produtos;
CREATE INDEX ix_produtos_categoria ON produtos (categoria_id);

CREATE TABLE pedido_itens_v6 (
    id                       INTEGER PRIMARY KEY AUTOINCREMENT,
    pedido_id                INTEGER NOT NULL REFERENCES pedidos (id),
    produto_id               INTEGER NOT NULL REFERENCES produtos (id),
    nome_produto             TEXT    NOT NULL,
    categoria_id             INTEGER NOT NULL REFERENCES categorias (id),
    -- Agora pode ser 0: molho gratuito (o preço continua "congelado" da venda).
    preco_unitario_centavos  INTEGER NOT NULL CHECK (preco_unitario_centavos >= 0),
    quantidade               INTEGER NOT NULL CHECK (quantidade BETWEEN 1 AND 99),
    subtotal_centavos        INTEGER NOT NULL
                             CHECK (subtotal_centavos = quantidade * preco_unitario_centavos),
    UNIQUE (pedido_id, produto_id)
);
INSERT INTO pedido_itens_v6 SELECT id, pedido_id, produto_id, nome_produto, categoria_id,
    preco_unitario_centavos, quantidade, subtotal_centavos FROM pedido_itens;
DROP TABLE pedido_itens;
ALTER TABLE pedido_itens_v6 RENAME TO pedido_itens;
CREATE INDEX ix_itens_pedido  ON pedido_itens (pedido_id);
CREATE INDEX ix_itens_produto ON pedido_itens (produto_id);

CREATE TABLE produto_precos_v6 (
    id                       INTEGER PRIMARY KEY AUTOINCREMENT,
    produto_id               INTEGER NOT NULL REFERENCES produtos (id) ON DELETE CASCADE,
    preco_anterior_centavos  INTEGER CHECK (preco_anterior_centavos IS NULL
                                            OR preco_anterior_centavos >= 0),
    preco_novo_centavos      INTEGER NOT NULL CHECK (preco_novo_centavos >= 0),
    alterado_em              TEXT    NOT NULL
);
INSERT INTO produto_precos_v6 SELECT id, produto_id, preco_anterior_centavos,
    preco_novo_centavos, alterado_em FROM produto_precos;
DROP TABLE produto_precos;
ALTER TABLE produto_precos_v6 RENAME TO produto_precos;
CREATE INDEX ix_precos_produto ON produto_precos (produto_id);

CREATE TRIGGER tg_gratuito_nunca_cobrado
BEFORE UPDATE OF gratuito, preco_centavos ON produtos
WHEN OLD.gratuito = 1 AND (NEW.gratuito <> 1 OR NEW.preco_centavos <> 0)
BEGIN
    SELECT RAISE(ABORT, 'Molhos gratuitos não podem passar a ser cobrados.');
END;

CREATE TRIGGER tg_gratuito_nao_excluido BEFORE DELETE ON produtos
WHEN OLD.gratuito = 1
BEGIN
    SELECT RAISE(ABORT, 'Molhos gratuitos não podem ser excluídos (podem ser desativados).');
END
"""

# ----------------------------------------------------------------------------
# Versão 7: vendas sem caixa aberto.
# Pedidos e pagamentos não dependem mais de um caixa aberto. Uma venda feita
# com o caixa fechado é gravada SEM caixa (caixa_id vazio): ela aparece no
# histórico e nos relatórios por data, mas não entra no fechamento de nenhum
# caixa. Como o SQLite não permite tirar o NOT NULL de uma coluna, a tabela
# `vendas` é reconstruída (mesmas colunas e regras, dados copiados).
# ----------------------------------------------------------------------------
MIGRACAO_V7 = """
CREATE TABLE vendas_nova (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    pedido_id        INTEGER NOT NULL UNIQUE REFERENCES pedidos (id),  -- 1 venda por pedido
    caixa_id         INTEGER REFERENCES caixas (id),     -- vazio = venda sem caixa aberto
    valor_centavos   INTEGER NOT NULL CHECK (valor_centavos > 0),
    forma_pagamento  TEXT    NOT NULL CHECK (forma_pagamento IN ('dinheiro', 'cartao', 'pix')),
    registrado_em    TEXT    NOT NULL,
    estornada        INTEGER NOT NULL DEFAULT 0 CHECK (estornada IN (0, 1)),
    estornada_em     TEXT,
    tipo_cartao      TEXT    CHECK (tipo_cartao IS NULL OR tipo_cartao IN ('debito', 'credito')),
    valor_recebido_centavos INTEGER
        CHECK (valor_recebido_centavos IS NULL OR valor_recebido_centavos >= valor_centavos),
    troco_centavos   INTEGER CHECK (troco_centavos IS NULL OR troco_centavos >= 0)
);
INSERT INTO vendas_nova (id, pedido_id, caixa_id, valor_centavos, forma_pagamento, registrado_em,
                         estornada, estornada_em, tipo_cartao, valor_recebido_centavos, troco_centavos)
    SELECT id, pedido_id, caixa_id, valor_centavos, forma_pagamento, registrado_em,
           estornada, estornada_em, tipo_cartao, valor_recebido_centavos, troco_centavos
    FROM vendas;
DROP TABLE vendas;
ALTER TABLE vendas_nova RENAME TO vendas;
CREATE INDEX ix_vendas_caixa ON vendas (caixa_id);
CREATE INDEX ix_vendas_registro ON vendas (registrado_em)
"""

# Molhos cadastrados na versão 6.
#   • Os três clássicos são GRATUITOS (preço fixo em R$ 0,00).
#   • Os demais começam com um preço sugerido, que o administrador altera em
#     Área Administrativa › Cardápio.
CATEGORIA_MOLHOS = "Molhos"
MOLHOS_GRATUITOS = ["Ketchup", "Maionese tradicional", "Mostarda"]
MOLHOS_PAGOS = [                    # (nome, preço sugerido em centavos)
    ("Maionese temperada", 300),
    ("Maionese verde", 300),
    ("Molho rosé", 300),
    ("Molho barbecue", 350),
    ("Molho de alho", 300),
    ("Molho cheddar", 450),
    ("Molho especial da casa", 400),
    ("Molho picante", 350),
    ("Molho de ervas", 300),
    ("Molho de pimenta", 250),
]

# Cardápio de exemplo de uma lanchonete, cadastrado UMA vez (na versão 4) e
# só se ainda não houver nenhum produto. Serve de ponto de partida: o
# proprietário pode editar preços, desativar ou excluir qualquer item.
# Formato: (categoria, nome, preço em centavos)
CARDAPIO_INICIAL = [
    ("Hambúrgueres", "Hambúrguer artesanal", 3290),
    ("Hambúrgueres", "X-Burger", 2290),
    ("Hambúrgueres", "X-Salada", 2490),
    ("Hambúrgueres", "X-Bacon", 2790),
    ("Hambúrgueres", "X-Tudo", 3490),
    ("Hambúrgueres", "Cheddar duplo", 3690),
    ("Bebidas", "Suco natural de laranja 400 ml", 1090),
    ("Bebidas", "Suco natural de maracujá 400 ml", 1090),
    ("Bebidas", "Água mineral 500 ml", 450),
    ("Bebidas", "Milk-shake de chocolate", 1690),
    ("Refrigerantes", "Coca-Cola lata 350 ml", 690),
    ("Refrigerantes", "Guaraná Antarctica lata 350 ml", 650),
    ("Refrigerantes", "Coca-Cola 600 ml", 950),
    ("Refrigerantes", "Fanta Laranja lata 350 ml", 650),
    ("Batatas fritas", "Batata frita pequena", 1190),
    ("Batatas fritas", "Batata frita média", 1590),
    ("Batatas fritas", "Batata frita grande", 1990),
    ("Batatas fritas", "Batata com cheddar e bacon", 2490),
    ("Porções", "Anéis de cebola", 1890),
    ("Porções", "Nuggets (10 unidades)", 1990),
    ("Combos", "Combo X-Burger + batata média + refri", 3990),
    ("Combos", "Combo artesanal + batata média + refri", 4790),
    ("Sobremesas", "Brownie com sorvete", 1590),
    ("Sobremesas", "Sundae de morango", 1190),
    ("Outros", "Molho extra", 300),
]


def dividir_comandos(script: str) -> list[str]:
    """Separa um texto com vários comandos SQL em comandos individuais.

    Não basta cortar em cada ";": os gatilhos (TRIGGER) têm ";" DENTRO do
    bloco BEGIN ... END. `sqlite3.complete_statement` é uma função do próprio
    SQLite que diz se o texto acumulado já forma um comando completo."""
    comandos, atual = [], ""
    for linha in script.splitlines(keepends=True):
        atual += linha
        if sqlite3.complete_statement(atual):
            if atual.strip():
                comandos.append(atual.strip())
            atual = ""
    if atual.strip():
        comandos.append(atual.strip())    # Último comando sem ";" no final
    return comandos


class BancoDados:
    """Abre o arquivo do banco, cria as tabelas e oferece métodos simples
    para consultar e gravar com segurança."""

    def __init__(self, caminho: Path | str):
        # Cria a pasta dados/ se ela ainda não existir (primeira execução).
        # ":memory:" é um banco temporário na memória, útil em testes.
        if str(caminho) != ":memory:":
            Path(caminho).parent.mkdir(parents=True, exist_ok=True)

        # timeout=10: se o arquivo estiver momentaneamente ocupado (ex.: pelo
        # antivírus ou pelo OneDrive), espera até 10 s em vez de falhar na hora.
        self._conexao = sqlite3.connect(str(caminho), timeout=10)

        # row_factory = sqlite3.Row faz cada linha se comportar como um
        # dicionário: linha["numero"] em vez de linha[1]. Mais legível.
        self._conexao.row_factory = sqlite3.Row

        # O SQLite só respeita as chaves estrangeiras (REFERENCES) se isto for
        # ligado em toda conexão.
        self._conexao.execute("PRAGMA foreign_keys = ON")

        self._migrar()
        log.info("Banco de dados pronto: %s", caminho)

    # ------------------------------------------------------------------
    # Estrutura (criação/atualização das tabelas)
    # ------------------------------------------------------------------
    def _migrar(self) -> None:
        """Cria as tabelas na primeira execução. O número da versão fica
        guardado no próprio arquivo (PRAGMA user_version)."""
        versao = self._conexao.execute("PRAGMA user_version").fetchone()[0]
        # Cada etapa leva o banco de uma versão para a seguinte. Um banco novo
        # passa por TODAS; um banco antigo só pelas que ainda faltam. Assim,
        # quem já usava o sistema não perde nenhum dado ao atualizar.
        if versao < 1:
            # executescript roda vários comandos SQL de uma vez.
            self._conexao.executescript(ESQUEMA_V1)
            self._conexao.execute("PRAGMA user_version = 1")
            self._conexao.commit()
        if versao < 2:
            self._conexao.executescript(MIGRACAO_V2)
            self._conexao.execute("PRAGMA user_version = 2")
            self._conexao.commit()
            log.info("Banco atualizado para a versão 2 (débito/crédito no cartão).")
        if versao < 3:
            self._migrar_v3()
        if versao < 4:
            self._migrar_v4()
        if versao < 5:
            self._migrar_v5()
        if versao < 6:
            self._migrar_v6()
        if versao < 7:
            self._migrar_v7()
        # Futuras versões entrariam aqui: `if versao < 8: ...`

    def _migrar_v3(self) -> None:
        """Aplica a versão 3 (cardápio e itens dos pedidos).

        As chaves estrangeiras são DESLIGADAS durante a reconstrução da tabela
        `pedidos` (senão o SQLite recusaria apagar a tabela antiga, que tem
        eventos e vendas ligados a ela). Ao final, `foreign_key_check` confere
        que todas as ligações continuam válidas antes de religá-las."""
        con = self._conexao
        con.execute("PRAGMA foreign_keys = OFF")
        try:
            con.executescript(MIGRACAO_V3)
            problemas = con.execute("PRAGMA foreign_key_check").fetchall()
            if problemas:
                raise sqlite3.IntegrityError(f"Ligações inválidas após a migração: {problemas[:5]}")
        except Exception:
            if con.in_transaction:
                con.rollback()      # Desfaz a migração inteira
            raise
        finally:
            con.execute("PRAGMA foreign_keys = ON")
        log.info("Banco atualizado para a versão 3 (cardápio e itens dos pedidos).")

    def _migrar_v4(self) -> None:
        """Aplica a versão 4: histórico de preços + cardápio inicial de exemplo.
        Tudo em UMA transação: ou a versão 4 inteira é aplicada, ou nada muda."""
        from app.utilidades import agora_banco   # Import local: só é usado aqui
        agora = agora_banco()
        with self.transacao() as con:
            # O módulo sqlite3 só abre transação sozinho antes de INSERT/UPDATE/
            # DELETE; um CREATE TABLE seria gravado na hora. O BEGIN explícito
            # coloca TUDO na mesma transação. (executescript faria COMMIT
            # sozinho; por isso cada comando vai separado.)
            con.execute("BEGIN")
            for comando in MIGRACAO_V4.split(";"):
                if comando.strip():
                    con.execute(comando)
            # Registra o preço atual dos produtos que já existirem, para o
            # histórico de preços começar completo.
            con.execute("""INSERT INTO produto_precos (produto_id, preco_anterior_centavos,
                                                       preco_novo_centavos, alterado_em)
                           SELECT id, NULL, preco_centavos, criado_em FROM produtos""")
            if con.execute("SELECT COUNT(*) FROM produtos").fetchone()[0] == 0:
                self._cadastrar_cardapio_inicial(con, agora)
            con.execute("PRAGMA user_version = 4")
        log.info("Banco atualizado para a versão 4 (histórico de preços e cardápio inicial).")

    def _migrar_v5(self) -> None:
        """Aplica a versão 5: numeração automática e controle do expediente.
        Cria também a PRIMEIRA sequência de numeração (o primeiro pedido
        automático será o 0001). Tudo em uma transação, como na versão 4."""
        from app.utilidades import agora_banco   # Import local: só é usado aqui
        with self.transacao() as con:
            con.execute("BEGIN")
            for comando in dividir_comandos(MIGRACAO_V5):
                con.execute(comando)
            con.execute("INSERT INTO sequencias_pedidos (iniciada_em, ultimo_numero) VALUES (?, 0)",
                        (agora_banco(),))
            con.execute("PRAGMA user_version = 5")
        log.info("Banco atualizado para a versão 5 (numeração automática e expediente).")

    def _migrar_v6(self) -> None:
        """Aplica a versão 6: permite produtos gratuitos e cadastra os molhos.

        As chaves estrangeiras são desligadas durante a reconstrução das
        tabelas (como na versão 3) e conferidas com `foreign_key_check` antes
        de confirmar. Se qualquer passo falhar, nada muda no banco."""
        from app.utilidades import agora_banco   # Import local: só é usado aqui
        con = self._conexao
        # PRAGMA foreign_keys só tem efeito FORA de uma transação.
        con.execute("PRAGMA foreign_keys = OFF")
        try:
            with self.transacao() as con:
                con.execute("BEGIN")
                for comando in dividir_comandos(MIGRACAO_V6):
                    con.execute(comando)
                self._cadastrar_molhos(con, agora_banco())
                problemas = con.execute("PRAGMA foreign_key_check").fetchall()
                if problemas:
                    raise sqlite3.IntegrityError(f"Ligações inválidas após a migração: {problemas[:5]}")
                con.execute("PRAGMA user_version = 6")
        finally:
            con.execute("PRAGMA foreign_keys = ON")
        log.info("Banco atualizado para a versão 6 (molhos, com três molhos gratuitos).")

    def _migrar_v7(self) -> None:
        """Aplica a versão 7: vendas podem ser gravadas sem caixa aberto.
        Mesma técnica da versão 6 (reconstrução com as chaves estrangeiras
        desligadas e conferidas no final). Se algo falhar, nada muda."""
        con = self._conexao
        con.execute("PRAGMA foreign_keys = OFF")
        try:
            with self.transacao() as con:
                con.execute("BEGIN")
                for comando in dividir_comandos(MIGRACAO_V7):
                    con.execute(comando)
                problemas = con.execute("PRAGMA foreign_key_check").fetchall()
                if problemas:
                    raise sqlite3.IntegrityError(f"Ligações inválidas após a migração: {problemas[:5]}")
                con.execute("PRAGMA user_version = 7")
        finally:
            con.execute("PRAGMA foreign_keys = ON")
        log.info("Banco atualizado para a versão 7 (vendas sem caixa aberto).")

    @staticmethod
    def _cadastrar_molhos(con: sqlite3.Connection, agora: str) -> None:
        """Cria a categoria "Molhos" (antes de "Outros") e os molhos.

        Se um molho com o mesmo nome já existir (o proprietário pode tê-lo
        cadastrado antes), ele é aproveitado. Os três clássicos passam a ser
        gratuitos, como manda a regra da lanchonete."""
        categoria = con.execute("SELECT id FROM categorias WHERE nome = ?", (CATEGORIA_MOLHOS,)).fetchone()
        if categoria is None:
            outros = con.execute("SELECT ordem FROM categorias WHERE nome = 'Outros'").fetchone()
            if outros is not None:
                # Abre espaço: "Outros" (e o que vier depois) desce uma posição.
                ordem = outros["ordem"]
                con.execute("UPDATE categorias SET ordem = ordem + 1 WHERE ordem >= ?", (ordem,))
            else:
                ordem = con.execute("SELECT COALESCE(MAX(ordem), 0) + 1 FROM categorias").fetchone()[0]
            categoria_id = con.execute("INSERT INTO categorias (nome, ordem) VALUES (?, ?)",
                                       (CATEGORIA_MOLHOS, ordem)).lastrowid
        else:
            categoria_id = categoria["id"]

        molhos = [(nome, 0, 1) for nome in MOLHOS_GRATUITOS] + [(n, p, 0) for n, p in MOLHOS_PAGOS]
        for nome, preco, gratuito in molhos:
            existente = con.execute("SELECT id, preco_centavos FROM produtos WHERE nome = ?",
                                    (nome,)).fetchone()
            if existente is None:
                produto_id = con.execute(
                    """INSERT INTO produtos (nome, categoria_id, preco_centavos, gratuito,
                                             criado_em, atualizado_em) VALUES (?, ?, ?, ?, ?, ?)""",
                    (nome, categoria_id, preco, gratuito, agora, agora)).lastrowid
                con.execute("""INSERT INTO produto_precos (produto_id, preco_anterior_centavos,
                                                           preco_novo_centavos, alterado_em)
                               VALUES (?, NULL, ?, ?)""", (produto_id, preco, agora))
            elif gratuito:
                con.execute("""UPDATE produtos SET gratuito = 1, preco_centavos = 0, atualizado_em = ?
                               WHERE id = ?""", (agora, existente["id"]))
                if existente["preco_centavos"] != 0:
                    con.execute("""INSERT INTO produto_precos (produto_id, preco_anterior_centavos,
                                                               preco_novo_centavos, alterado_em)
                                   VALUES (?, ?, 0, ?)""", (existente["id"], existente["preco_centavos"], agora))

    @staticmethod
    def _cadastrar_cardapio_inicial(con: sqlite3.Connection, agora: str) -> None:
        """Cadastra os produtos de CARDAPIO_INICIAL. A categoria é procurada
        pelo NOME (INSERT ... SELECT): se ela não existir, o produto é pulado."""
        for categoria, nome, preco in CARDAPIO_INICIAL:
            cursor = con.execute(
                """INSERT INTO produtos (nome, categoria_id, preco_centavos, criado_em, atualizado_em)
                   SELECT ?, id, ?, ?, ? FROM categorias WHERE nome = ?""",
                (nome, preco, agora, agora, categoria))
            if cursor.rowcount:
                con.execute("""INSERT INTO produto_precos (produto_id, preco_anterior_centavos,
                                                           preco_novo_centavos, alterado_em)
                               VALUES (?, NULL, ?, ?)""", (cursor.lastrowid, preco, agora))

    # ------------------------------------------------------------------
    # Transações
    # ------------------------------------------------------------------
    @contextmanager
    def transacao(self, imediata: bool = False) -> Iterator[sqlite3.Connection]:
        """Agrupa várias gravações em uma TRANSAÇÃO: ou todas acontecem, ou
        nenhuma acontece.

        Exemplo: cancelar um pedido muda o status do pedido, grava um evento
        e estorna a venda. Se der erro no meio, sem transação ficaríamos com
        um pedido cancelado cuja venda ainda conta no caixa. Com transação,
        o banco desfaz tudo (rollback) e os dados continuam coerentes.

        Uso:
            with banco.transacao() as con:
                con.execute("UPDATE ...")
                con.execute("INSERT ...")

        `imediata=True` começa com BEGIN IMMEDIATE: o banco fica RESERVADO
        para esta gravação desde o primeiro comando, inclusive as leituras.
        É o que torna a numeração dos pedidos segura: entre ler o último
        número e gravar o próximo, nenhum outro programa aberto no mesmo
        arquivo consegue pegar o mesmo número (ele espera a vez).
        """
        if imediata and not self._conexao.in_transaction:
            self._conexao.execute("BEGIN IMMEDIATE")
        try:
            yield self._conexao
            self._conexao.commit()      # Tudo certo: confirma as gravações
        except Exception:
            self._conexao.rollback()    # Algo falhou: desfaz tudo
            raise                       # e repassa o erro para quem chamou

    # ------------------------------------------------------------------
    # Consultas (somente leitura)
    # ------------------------------------------------------------------
    # Os "?" no SQL são PARÂMETROS: o valor é enviado separado do comando.
    # Nunca monte SQL juntando textos (f"... WHERE numero = '{numero}'"):
    # isso abre brecha para "SQL injection" e quebra com aspas no texto.
    def consultar(self, sql: str, parametros: Sequence[Any] = ()) -> list[sqlite3.Row]:
        return self._conexao.execute(sql, parametros).fetchall()

    def consultar_um(self, sql: str, parametros: Sequence[Any] = ()) -> Optional[sqlite3.Row]:
        return self._conexao.execute(sql, parametros).fetchone()

    def valor(self, sql: str, parametros: Sequence[Any] = (), padrao: Any = 0) -> Any:
        """Atalho para consultas que devolvem UM número (ex.: SELECT COUNT(*))."""
        linha = self._conexao.execute(sql, parametros).fetchone()
        return padrao if linha is None or linha[0] is None else linha[0]

    def fechar(self) -> None:
        self._conexao.close()
