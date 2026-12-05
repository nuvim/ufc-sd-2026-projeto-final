\connect reservas_db
SET ROLE reservas_app;

CREATE TABLE espacos (
  id SERIAL PRIMARY KEY,
  nome TEXT NOT NULL,
  tipo TEXT NOT NULL CHECK (tipo IN ('QUADRA_FUTSAL', 'QUADRA_VOLEI', 'SALA_ESTUDO', 'SALA_REUNIAO', 'LABORATORIO')),
  capacidade INT NOT NULL CHECK (capacidade > 0),
  preco_hora NUMERIC(8,2) NOT NULL CHECK (preco_hora > 0),
  abre INT NOT NULL CHECK (abre >= 0 AND abre <= 23),
  fecha INT NOT NULL CHECK (fecha >= 1 AND fecha <= 24),
  ativo BOOLEAN NOT NULL DEFAULT TRUE,
  CHECK (abre < fecha)
);

CREATE TABLE reservas (
  id SERIAL PRIMARY KEY,
  usuario_id INT NOT NULL,
  espaco_id INT NOT NULL REFERENCES espacos(id),
  data DATE NOT NULL,
  hora INT NOT NULL CHECK (hora >= 0 AND hora <= 23),
  valor NUMERIC(8,2) NOT NULL CHECK (valor > 0),
  forma_pagamento TEXT NOT NULL CHECK (forma_pagamento IN ('PIX', 'CARTAO', 'PLANO_SOCIO')),
  status TEXT NOT NULL CHECK (status IN ('PENDENTE', 'CONFIRMADA', 'RECUSADA', 'CANCELADA')) DEFAULT 'PENDENTE',
  motivo TEXT,
  dados_pagamento TEXT NOT NULL DEFAULT '',
  criado_em TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- impede duas reservas ativas no mesmo espaco, dia e hora sob concorrencia
CREATE UNIQUE INDEX uk_reserva_ativa
  ON reservas (espaco_id, data, hora)
  WHERE status IN ('PENDENTE', 'CONFIRMADA');

CREATE INDEX idx_reservas_usuario ON reservas (usuario_id, data);

CREATE TABLE eventos_outbox (
  id SERIAL PRIMARY KEY,
  routing_key TEXT NOT NULL,
  payload JSONB NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('PENDENTE', 'ENVIADO')) DEFAULT 'PENDENTE',
  tentativas INT NOT NULL DEFAULT 0,
  ultimo_erro TEXT,
  criado_em TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  enviado_em TIMESTAMPTZ
);

CREATE INDEX idx_outbox_pendentes ON eventos_outbox (status, criado_em)
  WHERE status = 'PENDENTE';

CREATE TABLE lista_espera (
  id SERIAL PRIMARY KEY,
  usuario_id INT NOT NULL,
  espaco_id INT NOT NULL REFERENCES espacos(id),
  data DATE NOT NULL,
  hora INT NOT NULL CHECK (hora >= 0 AND hora <= 23),
  status TEXT NOT NULL CHECK (status IN ('AGUARDANDO', 'NOTIFICADO', 'CANCELADO')) DEFAULT 'AGUARDANDO',
  criado_em TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- impede o mesmo usuario de entrar duas vezes na mesma vaga enquanto aguarda
CREATE UNIQUE INDEX uk_espera_ativa
  ON lista_espera (espaco_id, data, hora, usuario_id)
  WHERE status = 'AGUARDANDO';

CREATE INDEX idx_espera_fila
  ON lista_espera (espaco_id, data, hora, criado_em)
  WHERE status = 'AGUARDANDO';

INSERT INTO espacos (nome, tipo, capacidade, preco_hora, abre, fecha) VALUES
  ('Quadra de futsal 1', 'QUADRA_FUTSAL', 10, 80.00, 8, 22),
  ('Quadra de volei', 'QUADRA_VOLEI', 12, 60.00, 8, 22),
  ('Sala de estudo A', 'SALA_ESTUDO', 6, 15.00, 7, 21),
  ('Sala de estudo B', 'SALA_ESTUDO', 6, 15.00, 7, 21),
  ('Sala de reuniao', 'SALA_REUNIAO', 10, 40.00, 8, 18),
  ('Laboratorio de Redes', 'LABORATORIO', 20, 30.00, 8, 18),
  ('Laboratorio de Hardware', 'LABORATORIO', 15, 30.00, 8, 18);

RESET ROLE;
