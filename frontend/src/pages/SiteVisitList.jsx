import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { AnimatePresence, motion } from "framer-motion";
import { CalendarCheck, ChevronLeft, ChevronRight, Clock, Building2, UserRound, Check, X, MessageSquare, CalendarX2 } from "lucide-react";
import { listSiteVisits, markAttendance } from "../api/siteVisits";
import { getLead } from "../api/leads";
import { listUnits } from "../api/properties";
import PageHeader from "../components/ui/PageHeader";
import SegmentedControl from "../components/ui/SegmentedControl";
import Avatar from "../components/ui/Avatar";
import { useToast } from "../components/ui/Toast";
import { EmptyState, ErrorState, Skeleton } from "../components/ui/States";
import { EASE } from "../components/animations/motion";

// Site Visit management — API_Specification_V1.md §8. Bookings themselves
// happen from the Deal card on Lead Detail (the point in the workflow
// where a visit is actually being scheduled); this page is the
// operational calendar + list for tracking every visit across leads.
const ATTENDANCE_FILTERS = [
  { value: "", label: "All" },
  { value: "pending", label: "Pending" },
  { value: "attended", label: "Attended" },
  { value: "not_attended", label: "No-show" },
];

const toKey = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

function visitStatus(v) {
  if (v.attended === true) return { label: "Completed", cls: "pill-success" };
  if (v.attended === false) return { label: "No-show", cls: "pill-danger" };
  return new Date(v.scheduled_at) > new Date()
    ? { label: "Scheduled", cls: "pill-primary" }
    : { label: "Awaiting attendance", cls: "pill-warning" };
}

export default function SiteVisitList() {
  const { notify } = useToast();
  const [visits, setVisits] = useState([]);
  const [allVisits, setAllVisits] = useState([]);
  const [leadNames, setLeadNames] = useState({});
  const [unitsById, setUnitsById] = useState({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [dateFilter, setDateFilter] = useState("");
  const [attendanceFilter, setAttendanceFilter] = useState("");
  const [actioningId, setActioningId] = useState(null);
  const [month, setMonth] = useState(() => {
    const d = new Date();
    return new Date(d.getFullYear(), d.getMonth(), 1);
  });

  function reload() {
    setLoading(true);
    listSiteVisits({ date: dateFilter || undefined })
      .then(async (data) => {
        setVisits(data);
        setError(null);

        const uniqueLeadIds = [...new Set(data.map((v) => v.lead_id))].filter((id) => !(id in leadNames));
        const pairs = await Promise.all(uniqueLeadIds.map((id) => getLead(id).then((l) => [id, l.name]).catch(() => [id, null])));
        setLeadNames((prev) => ({ ...prev, ...Object.fromEntries(pairs) }));
      })
      .catch(() => setError("Unable to load site visits."))
      .finally(() => setLoading(false));
  }

  useEffect(reload, [dateFilter]);

  // Unfiltered list powers the calendar's per-day markers.
  useEffect(() => {
    listSiteVisits().then(setAllVisits).catch(() => {});
    listUnits()
      .then((units) => setUnitsById(Object.fromEntries(units.map((u) => [u.id, u]))))
      .catch(() => {});
  }, []);

  async function handleMarkAttendance(visitId, attended) {
    setActioningId(visitId);
    try {
      const updated = await markAttendance(visitId, attended);
      setVisits((vs) => vs.map((v) => (v.id === visitId ? updated : v)));
      setAllVisits((vs) => vs.map((v) => (v.id === visitId ? updated : v)));
      notify(attended ? "Marked as attended" : "Marked as no-show");
    } catch {
      notify("Couldn't update attendance. Please try again.", { tone: "error" });
    } finally {
      setActioningId(null);
    }
  }

  const filtered = visits
    .filter((v) => {
      if (attendanceFilter === "pending") return v.attended === null;
      if (attendanceFilter === "attended") return v.attended === true;
      if (attendanceFilter === "not_attended") return v.attended === false;
      return true;
    })
    .sort((a, b) => new Date(a.scheduled_at) - new Date(b.scheduled_at));

  const grouped = useMemo(() => {
    const map = new Map();
    filtered.forEach((v) => {
      const key = toKey(new Date(v.scheduled_at));
      if (!map.has(key)) map.set(key, []);
      map.get(key).push(v);
    });
    return [...map.entries()];
  }, [filtered]);

  const counts = useMemo(() => {
    const now = new Date();
    return {
      upcoming: allVisits.filter((v) => v.attended === null && new Date(v.scheduled_at) > now).length,
      awaiting: allVisits.filter((v) => v.attended === null && new Date(v.scheduled_at) <= now).length,
      completed: allVisits.filter((v) => v.attended === true).length,
      noShow: allVisits.filter((v) => v.attended === false).length,
    };
  }, [allVisits]);

  return (
    <div className="page">
      <PageHeader
        eyebrow="Pipeline"
        title="Site Visits"
        description="Visits are booked from a lead's deal — this is the operational calendar across every lead."
        actions={<SegmentedControl options={ATTENDANCE_FILTERS} value={attendanceFilter} onChange={setAttendanceFilter} ariaLabel="Filter by attendance" size="sm" />}
      />

      <div className="grid lg:grid-cols-[320px_1fr] gap-5 items-start">
        <aside className="space-y-4 lg:sticky lg:top-24">
          <MonthCalendar month={month} setMonth={setMonth} visits={allVisits} selected={dateFilter} onSelect={(key) => setDateFilter(key === dateFilter ? "" : key)} />
          <div className="card p-4 grid grid-cols-2 gap-3">
            <Count label="Upcoming" value={counts.upcoming} dot="bg-primary" />
            <Count label="Awaiting" value={counts.awaiting} dot="bg-warning" />
            <Count label="Completed" value={counts.completed} dot="bg-success" />
            <Count label="No-show" value={counts.noShow} dot="bg-danger" />
          </div>
        </aside>

        <section aria-label="Visits">
          {dateFilter && (
            <div className="flex items-center justify-between mb-3">
              <p className="text-sm text-gray-700">
                Showing visits on <span className="font-medium">{new Date(`${dateFilter}T00:00`).toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" })}</span>
              </p>
              <button onClick={() => setDateFilter("")} className="btn-ghost btn-sm">
                <X size={13} /> Clear date
              </button>
            </div>
          )}

          {loading && (
            <div className="space-y-3">
              {[0, 1, 2, 3].map((i) => (
                <div key={i} className="card p-4 flex gap-4 items-center">
                  <Skeleton className="w-10 h-10 rounded-full" />
                  <div className="flex-1 space-y-2">
                    <Skeleton className="h-4 w-40" />
                    <Skeleton className="h-3 w-64" />
                  </div>
                </div>
              ))}
            </div>
          )}
          {!loading && error && <ErrorState description={error} onRetry={reload} />}
          {!loading && !error && filtered.length === 0 && (
            <EmptyState
              icon={CalendarX2}
              title="No site visits found"
              description={dateFilter ? "Nothing is scheduled on this day." : "Visits appear here once they're booked from a lead's deal."}
            />
          )}

          {!loading && !error && (
            <div className="space-y-6">
              {grouped.map(([key, dayVisits]) => (
                <div key={key}>
                  <p className="eyebrow mb-2.5">
                    {new Date(`${key}T00:00`).toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short", year: "numeric" })}
                  </p>
                  <ul className="space-y-3">
                    <AnimatePresence initial={false}>
                      {dayVisits.map((v, i) => (
                        <VisitCard
                          key={v.id}
                          v={v}
                          index={i}
                          leadName={leadNames[v.lead_id]}
                          unit={v.unit_id ? unitsById[v.unit_id] : null}
                          busy={actioningId === v.id}
                          onMark={handleMarkAttendance}
                        />
                      ))}
                    </AnimatePresence>
                  </ul>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}

function VisitCard({ v, index, leadName, unit, busy, onMark }) {
  const status = visitStatus(v);
  const when = new Date(v.scheduled_at);
  return (
    <motion.li
      layout
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.3, delay: index * 0.04, ease: EASE }}
      className="card card-hover p-4 flex flex-col sm:flex-row sm:items-center gap-4"
    >
      <div className="flex items-center gap-3 flex-1 min-w-0">
        <div className="shrink-0 w-14 text-center rounded-xl bg-gray-50 border border-gray-100 py-1.5">
          <p className="text-[10px] uppercase tracking-wide text-neutral">{when.toLocaleDateString(undefined, { month: "short" })}</p>
          <p className="text-lg font-semibold text-gray-900 leading-tight tabular-nums">{when.getDate()}</p>
        </div>
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <Link to={`/leads/${v.lead_id}#deal`} className="flex items-center gap-2 font-medium text-gray-900 hover:text-primary transition-colors">
              <Avatar name={leadName ?? "?"} size={22} />
              {leadName ?? v.lead_id}
            </Link>
            <motion.span key={status.label} initial={{ scale: 0.9, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} className={status.cls}>
              {status.label}
            </motion.span>
          </div>
          <p className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-neutral">
            <span className="flex items-center gap-1">
              <Clock size={12} /> {when.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" })}
            </span>
            <span className="flex items-center gap-1">
              <Building2 size={12} /> {unit ? `${unit.project_name} · ${unit.unit_number}` : "Unit not set"}
            </span>
            <span className="flex items-center gap-1">
              <UserRound size={12} /> {v.assigned_agent_id}
            </span>
            {v.feedback?.sentiment && (
              <span className="flex items-center gap-1 capitalize">
                <MessageSquare size={12} /> {v.feedback.sentiment}
              </span>
            )}
          </p>
        </div>
      </div>
      {v.attended === null && (
        <div className="flex gap-2 shrink-0">
          <button onClick={() => onMark(v.id, true)} disabled={busy} className="btn-secondary btn-sm hover:!border-success/40 hover:!text-success">
            <Check size={13} /> Attended
          </button>
          <button onClick={() => onMark(v.id, false)} disabled={busy} className="btn-secondary btn-sm hover:!border-danger/40 hover:!text-danger">
            <X size={13} /> No-show
          </button>
        </div>
      )}
    </motion.li>
  );
}

function MonthCalendar({ month, setMonth, visits, selected, onSelect }) {
  const byDay = useMemo(() => {
    const m = new Map();
    visits.forEach((v) => {
      const k = toKey(new Date(v.scheduled_at));
      m.set(k, (m.get(k) ?? 0) + 1);
    });
    return m;
  }, [visits]);

  const first = new Date(month);
  const startOffset = (first.getDay() + 6) % 7; // Monday-first
  const daysInMonth = new Date(month.getFullYear(), month.getMonth() + 1, 0).getDate();
  const cells = [...Array(startOffset).fill(null), ...Array.from({ length: daysInMonth }, (_, i) => new Date(month.getFullYear(), month.getMonth(), i + 1))];
  const todayKey = toKey(new Date());

  return (
    <div className="card p-4">
      <div className="flex items-center justify-between mb-3">
        <p className="text-sm font-semibold text-gray-900 flex items-center gap-2">
          <CalendarCheck size={15} className="text-primary" />
          {month.toLocaleDateString(undefined, { month: "long", year: "numeric" })}
        </p>
        <div className="flex">
          <button className="icon-btn w-8 h-8" onClick={() => setMonth(new Date(month.getFullYear(), month.getMonth() - 1, 1))} aria-label="Previous month">
            <ChevronLeft size={16} />
          </button>
          <button className="icon-btn w-8 h-8" onClick={() => setMonth(new Date(month.getFullYear(), month.getMonth() + 1, 1))} aria-label="Next month">
            <ChevronRight size={16} />
          </button>
        </div>
      </div>
      <div className="grid grid-cols-7 gap-1 text-center">
        {["M", "T", "W", "T", "F", "S", "S"].map((d, i) => (
          <span key={i} className="text-[10px] font-medium text-neutral py-1">
            {d}
          </span>
        ))}
        {cells.map((d, i) => {
          if (!d) return <span key={`e${i}`} />;
          const key = toKey(d);
          const count = byDay.get(key) ?? 0;
          const isSel = key === selected;
          const isToday = key === todayKey;
          return (
            <button
              key={key}
              onClick={() => onSelect(key)}
              aria-pressed={isSel}
              aria-label={`${d.toDateString()}${count ? `, ${count} visit${count > 1 ? "s" : ""}` : ""}`}
              className={`relative h-9 rounded-lg text-xs tabular-nums transition-colors ${
                isSel ? "bg-primary text-white font-semibold" : isToday ? "bg-primary/10 text-primary font-semibold" : "text-gray-700 hover:bg-gray-100"
              }`}
            >
              {d.getDate()}
              {count > 0 && <span className={`absolute bottom-1 left-1/2 -translate-x-1/2 w-1 h-1 rounded-full ${isSel ? "bg-white" : "bg-info"}`} />}
            </button>
          );
        })}
      </div>
    </div>
  );
}

function Count({ label, value, dot }) {
  return (
    <div>
      <p className="flex items-center gap-1.5 text-xs text-neutral">
        <span className={`w-1.5 h-1.5 rounded-full ${dot}`} /> {label}
      </p>
      <p className="text-lg font-semibold text-gray-900 tabular-nums">{value}</p>
    </div>
  );
}
