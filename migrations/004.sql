CREATE TABLE delivery_account (
    id integer PRIMARY KEY CHECK (id=1),
    credentials text NOT NULL,
    telegram_id bigint NOT NULL,
    username text
);
