import { useEffect, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { Download, ExternalLink, FileText, X } from "lucide-react";

// A quotation (or any PDF) shown on the page itself: the file is embedded in a modal, with Download and
// Open-in-new-tab beside it. If the browser can't embed PDFs the buttons still work.
// `url` is the inline PDF address; `?download=true` is added for the download button.
export default function PdfPreview({ open, url, title = "Quotation", onClose }) {
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    if (!open) return;
    setLoaded(false);
    const onKey = (e) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open, url, onClose]);

  const downloadUrl = url + (url.includes("?") ? "&" : "?") + "download=true";
  return (
    <AnimatePresence>
      {open && (
        <motion.div className="fixed inset-0 z-[90] flex items-center justify-center p-3 sm:p-6" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>
          <div className="absolute inset-0 bg-gray-950/60 backdrop-blur-[2px]" onClick={onClose} aria-hidden="true" />
          <motion.div
            role="dialog"
            aria-modal="true"
            aria-label={`${title} preview`}
            initial={{ opacity: 0, scale: 0.97, y: 10 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.98 }}
            className="relative w-full max-w-4xl h-[88vh] card shadow-2xl flex flex-col overflow-hidden"
          >
            <header className="flex flex-wrap items-center justify-between gap-2 px-4 py-3 border-b border-gray-200">
              <p className="flex items-center gap-2 text-sm font-semibold text-gray-900"><FileText size={16} className="text-primary" /> {title}</p>
              <div className="flex items-center gap-2">
                <a href={downloadUrl} className="btn-secondary btn-sm"><Download size={13} /> Download</a>
                <a href={url} target="_blank" rel="noreferrer" className="btn-secondary btn-sm"><ExternalLink size={13} /> Open in new tab</a>
                <button onClick={onClose} className="btn-ghost btn-sm" aria-label="Close preview"><X size={15} /></button>
              </div>
            </header>
            <div className="relative flex-1 bg-gray-100">
              {!loaded && <p className="absolute inset-0 flex items-center justify-center text-sm text-neutral">Preparing the PDF…</p>}
              <iframe title={`${title} PDF`} src={`${url}#toolbar=0&navpanes=0`} onLoad={() => setLoaded(true)} className="absolute inset-0 w-full h-full border-0" />
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
