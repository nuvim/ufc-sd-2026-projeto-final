\connect notificacoes_db
SET ROLE notificacoes_app;

CREATE TABLE notificacoes (
  id SERIAL PRIMARY KEY,
  usuario_id INT NOT NULL,
  reserva_id INT NOT NULL,
  status TEXT NOT NULL,
  mensagem TEXT NOT NULL,
  criada_em TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_notificacoes_usuario ON notificacoes (usuario_id, criada_em DESC);

RESET ROLE;
