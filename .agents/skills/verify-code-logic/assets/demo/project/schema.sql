CREATE TABLE member (name TEXT CHECK (length(name) BETWEEN 1 AND 50));
