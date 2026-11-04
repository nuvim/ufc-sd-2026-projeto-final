-- usuarios e bancos separados por microsservico
CREATE USER users_app WITH PASSWORD 'users_dev';
CREATE USER reservas_app WITH PASSWORD 'reservas_dev';
CREATE USER notificacoes_app WITH PASSWORD 'notificacoes_dev';

CREATE DATABASE users_db OWNER users_app;
CREATE DATABASE reservas_db OWNER reservas_app;
CREATE DATABASE notificacoes_db OWNER notificacoes_app;

REVOKE ALL ON DATABASE users_db FROM PUBLIC;
REVOKE ALL ON DATABASE reservas_db FROM PUBLIC;
REVOKE ALL ON DATABASE notificacoes_db FROM PUBLIC;

GRANT CONNECT ON DATABASE users_db TO users_app;
GRANT CONNECT ON DATABASE reservas_db TO reservas_app;
GRANT CONNECT ON DATABASE notificacoes_db TO notificacoes_app;
