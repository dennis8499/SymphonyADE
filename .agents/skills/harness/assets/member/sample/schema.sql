CREATE TABLE members (
    id INTEGER PRIMARY KEY,
    display_name VARCHAR(50) NOT NULL CHECK (length(display_name) BETWEEN 1 AND 50)
);
INSERT INTO members (id, display_name) VALUES (1, '小明'), (2, '小美');
