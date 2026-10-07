import { useEffect, useRef } from "react";
import { AnimatePresence, motion } from "framer-motion";

// Modal confirmation for consequential actions (approve, dispatch…).
// Escape / backdrop click cancels; focus lands on the confirm button.
export default function ConfirmDialog({ open, title, description, confirmLabel = "Confirm", tone = "primary", icon: Icon, busy, onConfirm, onCancel }) {
  const confirmRef = useRef(null);

  useEffect(() => {
    if (!open) return;
    const onKey = (e) => e.key === "Escape" && onCancel();
    document.addEventListener("keydown", onKey);
    requestAnimationFrame(() => confirmRef.current?.focus());
    return () => document.removeEventListener("keydown", onKey);
  }, [open, onCancel]);

  return (
    <AnimatePresence>
      {open && (
        <motion.div className="fixed inset-0 z-[80] flex items-center justify-center p-4" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>
          <div className="absolute inset-0 bg-gray-950/40 backdrop-blur-[2px]" onClick={onCancel} aria-hidden="true" />
          <motion.div
            role="alertdialog"
            aria-modal="true"
            aria-labelledby="confirm-title"
            initial={{ opacity: 0, scale: 0.96, y: 8 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.97 }}
            transition={{ type: "spring", stiffness: 460, damping: 34 }}
            className="relative w-full max-w-md card shadow-2xl p-6"
          >
            {Icon && (
              <span className={`w-11 h-11 rounded-xl flex items-center justify-center mb-4 ${tone === "danger" ? "bg-danger/10 text-danger" : "bg-primary/10 text-primary"}`}>
                <Icon size={20} />
              </span>
            )}
            <h2 id="confirm-title" className="text-lg font-semibold text-gray-900">
              {title}
            </h2>
            {description && <p className="text-sm text-neutral mt-1.5 leading-relaxed">{description}</p>}
            <div className="mt-6 flex justify-end gap-2">
              <button onClick={onCancel} className="btn-secondary" disabled={busy}>
                Cancel
              </button>
              <button
                ref={confirmRef}
                onClick={onConfirm}
                disabled={busy}
                className={tone === "danger" ? "btn bg-danger text-white hover:bg-danger/90" : "btn-primary"}
              >
                {busy ? "Working…" : confirmLabel}
              </button>
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
