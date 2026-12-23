import { DatabaseSync } from 'node:sqlite';
import schema from '../core/schema.js';

export function createLocalDB({ filename }) {
  const db = new DatabaseSync(filename);
  if (!db.prepare('SELECT name FROM sqlite_master WHERE name=?').get('kh_boards')) db.exec(schema);
  return {
    prepare(query) {
      const statement = db.prepare(query);
      return { bind: (...args) => ({ first: () => statement.get(...args) }) };
    },
    close: () => db.close()
  };
}
