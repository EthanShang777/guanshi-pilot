import initSQLite from 'sql.js';
import schema from './schema.js';

// Preserve the editor's conditional writes across tabs. A read, SQL statement
// and any changed image commit together. Large documents live in a separate store.
let opening, sqlite;
function open() {
  return opening ??= new Promise((resolve, reject) => {
    const req = indexedDB.open('guanshi-research-canvas', 1);
    req.onupgradeneeded = () => {
      req.result.createObjectStore('studio');
      req.result.createObjectStore('files');
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}
async function transaction(store, key, writing, action) {
  const db = await open();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(store, writing ? 'readwrite' : 'readonly');
    const table = tx.objectStore(store);
    const req = table.get(key);
    let result;
    req.onsuccess = () => {
      try { result = action(req.result, value => table.put(value, key)); }
      catch (error) { tx.abort(); reject(error); }
    };
    tx.oncomplete = () => resolve(result);
    tx.onabort = () => reject(tx.error || Error('本机存储写入失败，请导出备份。'));
  });
}
class Statement {
  constructor(query, args = []) { this.query = query; this.args = args; }
  bind(...args) { return new Statement(this.query, args); }
  async all() {
    const SQL = await (sqlite ??= initSQLite({locateFile: () => 'canvas/sql-wasm.wasm'}));
    const writing = !/^\s*SELECT\b/i.test(this.query);
    return transaction('studio', 'v1', writing, (bytes, commit) => {
      const db = new SQL.Database(bytes);
      try {
        if (!bytes) db.run(schema);
        const stmt = db.prepare(this.query);
        const results = [];
        try {
          stmt.bind(this.args);
          while (stmt.step()) results.push(stmt.getAsObject());
        } finally { stmt.free(); }
        const changes = writing ? db.getRowsModified() : 0;
        if (changes) commit(db.export());
        return { success: true, results, meta: { changes } };
      } finally { db.close(); }
    });
  }
  async first() { return (await this.all()).results[0] ?? null; }
  run() { return this.all(); }
}
export const DB = { prepare: query => new Statement(query) };
export const BUCKET = {
  put(key, bytes, {customMetadata}) {
    return transaction('files', key, true, (_, commit) => {
      commit({blob:new Blob([bytes]), customMetadata});
    });
  },
  head(key) {
    return transaction('files', key, false, item => item && ({size:item.blob.size, customMetadata:item.customMetadata}));
  },
  get(key) {
    return transaction('files', key, false, item => item && ({
      size:item.blob.size, get body() { return item.blob.stream(); }, arrayBuffer: () => item.blob.arrayBuffer()
    }));
  }
};
