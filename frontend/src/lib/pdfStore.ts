// Uploaded PDFs kept in this browser (app v1.6), so a passage can be shown in the original PDF.
// IndexedDB, one record per uploaded paper; the server never stores the PDF. If the browser has
// no copy (another browser, cleared storage, a paper uploaded before v1.6), the reader asks for
// the same PDF again and checks it against the fingerprint saved at upload time.
const DB = 'paperlens-pdfs';
const STORE = 'pdfs';

function open(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB, 1);
    req.onupgradeneeded = () => req.result.createObjectStore(STORE);
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

async function tx<T>(mode: IDBTransactionMode, run: (s: IDBObjectStore) => IDBRequest<T>): Promise<T> {
  const db = await open();
  return new Promise((resolve, reject) => {
    const req = run(db.transaction(STORE, mode).objectStore(STORE));
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

export async function savePdf(paperId: string, data: ArrayBuffer): Promise<boolean> {
  try { await tx('readwrite', (s) => s.put(data, paperId)); return true; } catch { return false; }
}

export async function loadPdf(paperId: string): Promise<ArrayBuffer | null> {
  try { return (await tx<ArrayBuffer | undefined>('readonly', (s) => s.get(paperId))) ?? null; } catch { return null; }
}

export async function deletePdfs(paperIds: string[]): Promise<void> {
  for (const id of paperIds) { try { await tx('readwrite', (s) => s.delete(id)); } catch { /* nothing to remove */ } }
}

export async function fingerprint(data: ArrayBuffer): Promise<string> {
  const digest = await crypto.subtle.digest('SHA-256', data);
  return Array.from(new Uint8Array(digest)).map((b) => b.toString(16).padStart(2, '0')).join('');
}
