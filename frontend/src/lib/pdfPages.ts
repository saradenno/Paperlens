// Counts the pages of a PDF in the browser before anything is sent (app v1.8), so a PDF over the
// page limit can be offered a choice of pages instead of being refused. PDF.js loads only when used.
export async function countPages(data: ArrayBuffer): Promise<number> {
  const [pdfjs, worker] = await Promise.all([import('pdfjs-dist'), import('pdfjs-dist/build/pdf.worker.min.mjs?url')]);
  if (!pdfjs.GlobalWorkerOptions.workerSrc) pdfjs.GlobalWorkerOptions.workerSrc = worker.default;
  const task = pdfjs.getDocument({ data: new Uint8Array(data.slice(0)) });
  try { return (await task.promise).numPages; } finally { void task.destroy(); }
}
