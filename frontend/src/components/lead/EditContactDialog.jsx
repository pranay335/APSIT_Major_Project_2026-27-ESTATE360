import { useEffect, useState } from "react";
import { Loader2 } from "lucide-react";
import Modal from "../ui/Modal";
import { InlineError } from "../ui/States";
import { updateContact } from "../../api/leads";

// Correct a lead's name / email / phone. A wrong email or phone quietly blocks the shortlist, the quotation and the
// calls, and nothing else on the page could fix it. A phone or email that already belongs to another lead is refused
// by the server (and named), so two leads can't become one person by accident.
export default function EditContactDialog({ open, lead, onClose, onSaved }) {
  const [form, setForm] = useState({ name: "", email: "", phone: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    if (open && lead) {
      setForm({ name: lead.name ?? "", email: lead.email ?? "", phone: lead.phone ?? "" });
      setError(null);
    }
  }, [open, lead]);

  async function submit(e) {
    e.preventDefault();
    const changes = {};
    if (form.name.trim() !== (lead.name ?? "")) changes.name = form.name;
    if (form.email.trim() !== (lead.email ?? "")) changes.email = form.email;
    if (form.phone.trim() !== (lead.phone ?? "")) changes.phone = form.phone;
    if (!Object.keys(changes).length) {
      onClose();
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const result = await updateContact(lead.id, changes);
      onSaved?.(result);
      onClose();
    } catch (err) {
      setError(err.response?.data?.error?.message ?? "Couldn't save the change.");
    } finally {
      setBusy(false);
    }
  }

  const set = (key) => (e) => setForm((f) => ({ ...f, [key]: e.target.value }));
  return (
    <Modal open={open} onClose={onClose} title="Fix contact details" subtitle="A wrong email or phone blocks every message and call to this lead.">
      <form onSubmit={submit} className="space-y-4">
        <label className="block">
          <span className="field-label">Name</span>
          <input className="field w-full" value={form.name} onChange={set("name")} autoComplete="off" required />
        </label>
        <label className="block">
          <span className="field-label">Email</span>
          <input className="field w-full" type="email" value={form.email} onChange={set("email")} placeholder="name@example.com" autoComplete="off" />
        </label>
        <label className="block">
          <span className="field-label">Phone</span>
          <input className="field w-full" value={form.phone} onChange={set("phone")} placeholder="98765 43210" autoComplete="off" required />
          <span className="mt-1 block text-xs text-neutral">Ten digits is enough; +91 is added for you.</span>
        </label>
        <p className="text-xs text-neutral">
          If the lead is Qualified and never received their shortlist, fixing the email sends it now. A shortlist already delivered is never sent twice.
        </p>
        {error && <InlineError>{error}</InlineError>}
        <div className="flex justify-end gap-2 pt-1">
          <button type="button" className="btn-secondary" onClick={onClose} disabled={busy}>Cancel</button>
          <button type="submit" className="btn-primary inline-flex items-center gap-2" disabled={busy}>
            {busy && <Loader2 size={14} className="animate-spin" />} Save
          </button>
        </div>
      </form>
    </Modal>
  );
}
