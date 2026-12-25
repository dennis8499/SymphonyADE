import { DatabaseSync } from "node:sqlite";
import { readFileSync } from "node:fs";

export function saveName(name: string) {
    if (!name || name.length > 100) return [422, 0];
    const db = new DatabaseSync(":memory:");
    try {
        db.exec(readFileSync("schema.sql", "utf8"));
        db.prepare("INSERT INTO member VALUES (?)").run(name);
        return [200, Number(db.prepare("SELECT count(*) AS n FROM member").get().n)];
    } catch (error) {
        if (error.errcode === 275) return [409, 0];
        throw error;
    } finally {
        db.close();
    }
}
