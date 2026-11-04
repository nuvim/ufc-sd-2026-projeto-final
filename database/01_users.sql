\connect users_db
SET ROLE users_app;

CREATE TABLE usuarios (
  id SERIAL PRIMARY KEY,
  nome TEXT NOT NULL,
  email TEXT UNIQUE NOT NULL,
  senha_hash TEXT NOT NULL,
  papel TEXT NOT NULL CHECK (papel IN ('CLIENTE', 'ADMIN')) DEFAULT 'CLIENTE',
  plano TEXT NOT NULL CHECK (plano IN ('NENHUM', 'BASICO', 'PREMIUM')) DEFAULT 'NENHUM',
  pendencia BOOLEAN NOT NULL DEFAULT FALSE,
  criado_em TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE sessoes (
  token TEXT PRIMARY KEY,
  usuario_id INT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
  expira_em TIMESTAMPTZ NOT NULL
);

CREATE INDEX idx_sessoes_usuario ON sessoes (usuario_id);

-- contas iniciais para demonstracao com senha padrao 123456
INSERT INTO usuarios (nome, email, senha_hash, papel, plano, pendencia) VALUES
  ('Gusttavo', 'gusttavo@reservas.local', '$2b$12$CJcoJC1v/GsRsjwGWnXYaujauPjMunGdIOUS1ef.c8n4KyvhwSsw.', 'ADMIN', 'PREMIUM', FALSE),
  ('Ana', 'ana@reservas.local', '$2b$12$CJcoJC1v/GsRsjwGWnXYaujauPjMunGdIOUS1ef.c8n4KyvhwSsw.', 'CLIENTE', 'NENHUM', FALSE),
  ('Bruno', 'bruno@reservas.local', '$2b$12$CJcoJC1v/GsRsjwGWnXYaujauPjMunGdIOUS1ef.c8n4KyvhwSsw.', 'CLIENTE', 'BASICO', FALSE),
  ('Carla', 'carla@reservas.local', '$2b$12$CJcoJC1v/GsRsjwGWnXYaujauPjMunGdIOUS1ef.c8n4KyvhwSsw.', 'CLIENTE', 'PREMIUM', FALSE),
  ('Davi', 'davi@reservas.local', '$2b$12$CJcoJC1v/GsRsjwGWnXYaujauPjMunGdIOUS1ef.c8n4KyvhwSsw.', 'CLIENTE', 'BASICO', TRUE);

RESET ROLE;
