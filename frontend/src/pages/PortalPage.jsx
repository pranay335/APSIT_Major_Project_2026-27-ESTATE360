import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { CheckCircle2, Star } from "lucide-react";
import Logo from "../components/brand/Logo";
import { getPortalForm, submitPortalForm } from "../api/portal";

// The public page behind a link we sent a lead (follow-up reply, visit feedback,
// quotation response, booking form …). No login — the token is the credential.
// It renders ANY form the backend describes, so new link types need no change here.

function problem(err, fallback) {
  const e = err.response?.data?.detail?.error;
  return { status: err.response?.status, message: e?.message ?? fallback, fields: e?.fields ?? {} };
}

function Field({ field, value, onChange, error }) {
  const base = "field w-full";
  let control;
  if (field.type === "radio") {
    control = (
      <div className="space-y-2">
        {field.options.map((o) => (
          <label
            key={o.value}
            className={`flex items-center gap-3 rounded-xl border px-4 py-3 text-sm cursor-pointer transition-colors ${
              value === o.value ? "border-primary bg-primary/5" : "border-gray-200 hover:border-gray-300"
            }`}
          >
            <input type="radio" name={field.name} value={o.value} checked={value === o.value} onChange={() => onChange(o.value)} className="accent-primary" />
            {o.label}
          </label>
        ))}
      </div>
    );
  } else if (field.type === "select") {
    control = (
      <select className={base} value={value ?? ""} onChange={(e) => onChange(e.target.value)}>
        <option value="">Select…</option>
        {field.options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
      </select>
    );
  } else if (field.type === "rating") {
    const max = field.max ?? 5;
    control = (
      <div className="flex gap-1" role="radiogroup" aria-label={field.label}>
        {Array.from({ length: max }, (_, i) => i + 1).map((n) => (
          <button
            key={n}
            type="button"
            role="radio"
            aria-checked={Number(value) === n}
            aria-label={`${n} of ${max}`}
            onClick={() => onChange(n)}
            className="p-1"
          >
            <Star size={28} className={Number(value) >= n ? "fill-warning text-warning" : "text-gray-300"} />
          </button>
        ))}
      </div>
    );
  } else if (field.type === "textarea") {
    control = <textarea className={`${base} min-h-[96px] py-2`} value={value ?? ""} placeholder={field.placeholder ?? ""} onChange={(e) => onChange(e.target.value)} maxLength={2000} />;
  } else if (field.type === "checkbox") {
    control = (
      <label className="flex items-start gap-3 text-sm cursor-pointer">
        <input type="checkbox" checked={!!value} onChange={(e) => onChange(e.target.checked)} className="mt-0.5 accent-primary" />
        <span>{field.label}</span>
      </label>
    );
  } else {
    const type = field.type === "number" ? "number" : field.type === "date" ? "date" : "text";
    control = <input className={base} type={type} value={value ?? ""} min={field.min ?? undefined} max={field.max ?? undefined} placeholder={field.placeholder ?? ""} onChange={(e) => onChange(e.target.value)} />;
  }

  return (
    <div>
      {field.type !== "checkbox" && <label className="block text-sm font-medium text-gray-900 mb-1.5">{field.label}{field.required ? "" : " (optional)"}</label>}
      {control}
      {field.help && <p className="mt-1 text-xs text-neutral">{field.help}</p>}
      {error && <p className="mt-1 text-xs text-danger">{error}</p>}
    </div>
  );
}

export default function PortalPage() {
  const { token } = useParams();
  const [form, setForm] = useState(null);
  const [answers, setAnswers] = useState({});
  const [loadError, setLoadError] = useState(null);
  const [fieldErrors, setFieldErrors] = useState({});
  const [submitError, setSubmitError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [doneMessage, setDoneMessage] = useState(null);

  useEffect(() => {
    getPortalForm(token)
      .then(setForm)
      .catch((err) => setLoadError(problem(err, "This link isn't valid.")));
  }, [token]);

  async function handleSubmit(e) {
    e.preventDefault();
    setBusy(true);
    setFieldErrors({});
    setSubmitError(null);
    try {
      const res = await submitPortalForm(token, answers);
      setDoneMessage(res.message);
    } catch (err) {
      const p = problem(err, "Something went wrong. Please try again.");
      if (p.status === 422) setFieldErrors(p.fields);
      else if (p.status === 410) setLoadError(p);
      else setSubmitError(p.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="min-h-screen flex flex-col items-center px-4 py-10">
      <div className="mb-6"><Logo size={30} /></div>
      <main className="w-full max-w-lg card p-6 sm:p-8">
        {loadError ? (
          <div className="text-center py-6">
            <h1 className="text-lg font-semibold text-gray-900">{loadError.status === 410 ? "This link is no longer active" : "Link not found"}</h1>
            <p className="mt-2 text-sm text-neutral">{loadError.message}</p>
          </div>
        ) : doneMessage ? (
          <div className="text-center py-6">
            <CheckCircle2 size={40} className="mx-auto text-success" />
            <h1 className="mt-3 text-lg font-semibold text-gray-900">Thank you{form ? `, ${form.lead_first_name}` : ""}!</h1>
            <p className="mt-2 text-sm text-neutral">{doneMessage}</p>
          </div>
        ) : !form ? (
          <p className="text-sm text-neutral text-center py-6">Loading…</p>
        ) : (
          <form onSubmit={handleSubmit} className="space-y-5">
            <div>
              <p className="text-sm text-neutral">Hi {form.lead_first_name},</p>
              <h1 className="text-xl font-semibold text-gray-900">{form.title}</h1>
              {form.description && <p className="mt-1 text-sm text-neutral">{form.description}</p>}
            </div>
            {form.details?.length > 0 && (
              <dl className="rounded-xl border border-gray-200 divide-y divide-gray-100 text-sm">
                {form.details.map((d) => (
                  <div key={d.label} className={`flex justify-between gap-4 px-4 py-2.5 ${d.emphasis ? "font-semibold text-gray-900 bg-gray-50" : ""}`}>
                    <dt className={d.emphasis ? "" : "text-neutral"}>{d.label}</dt>
                    <dd className="text-right tabular-nums">{d.value}</dd>
                  </div>
                ))}
              </dl>
            )}
            {form.file_label && (
              <a href={`/api/v1/portal/${encodeURIComponent(token)}/file`} target="_blank" rel="noreferrer" className="btn-secondary w-full justify-center">
                {form.file_label}
              </a>
            )}
            {form.fields.map((f) => (
              <Field key={f.name} field={f} value={answers[f.name]} error={fieldErrors[f.name]} onChange={(v) => setAnswers((a) => ({ ...a, [f.name]: v }))} />
            ))}
            {submitError && <p className="text-sm text-danger">{submitError}</p>}
            <button type="submit" disabled={busy} className="btn-primary w-full">{busy ? "Sending…" : form.submit_label}</button>
          </form>
        )}
      </main>
      <p className="mt-6 text-xs text-neutral">{form?.company ?? "Vastu Realty"}</p>
    </div>
  );
}
