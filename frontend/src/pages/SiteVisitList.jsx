import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { listSiteVisits, markAttendance } from "../api/siteVisits";
import { getLead } from "../api/leads";
import { listUnits } from "../api/properties";

// Site Visit management — API_Specification_V1.md §8. Bookings themselves
// happen from the Deal card on Lead Detail (the point in the workflow
// where a visit is actually being scheduled); this page is the
// operational list for a staff member tracking every visit across leads.
const ATTENDANCE_FILTERS = [
  { value: "", label: "All" },
  { value: "pending", label: "Pending" },
  { value: "attended", label: "Attended" },
  { value: "not_attended", label: "Not Attended" },
];

export default function SiteVisitList() {
  const [visits, setVisits] = useState([]);
  const [leadNames, setLeadNames] = useState({});
  const [unitsById, setUnitsById] = useState({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [dateFilter, setDateFilter] = useState("");
  const [attendanceFilter, setAttendanceFilter] = useState("");
  const [actioningId, setActioningId] = useState(null);

  function reload() {
    setLoading(true);
    listSiteVisits({ date: dateFilter || undefined })
      .then(async (data) => {
        setVisits(data);
        setError(null);

        const uniqueLeadIds = [...new Set(data.map((v) => v.lead_id))];
        const pairs = await Promise.all(
          uniqueLeadIds.map((id) => getLead(id).then((l) => [id, l.name]).catch(() => [id, null]))
        );
        setLeadNames(Object.fromEntries(pairs));
      })
      .catch((err) => setError(err.response?.data?.error?.message ?? "Failed to load site visits"))
      .finally(() => setLoading(false));
  }

  useEffect(reload, [dateFilter]);

  useEffect(() => {
    listUnits().then((units) => setUnitsById(Object.fromEntries(units.map((u) => [u.id, u])))).catch(() => {});
  }, []);

  async function handleMarkAttendance(visitId, attended) {
    setActioningId(visitId);
    try {
      const updated = await markAttendance(visitId, attended);
      setVisits((vs) => vs.map((v) => (v.id === visitId ? updated : v)));
    } catch {
      // surfaced implicitly by the row staying in its prior state
    } finally {
      setActioningId(null);
    }
  }

  const filtered = visits.filter((v) => {
    if (attendanceFilter === "pending") return v.attended === null;
    if (attendanceFilter === "attended") return v.attended === true;
    if (attendanceFilter === "not_attended") return v.attended === false;
    return true;
  });

  return (
    <div className="max-w-6xl mx-auto px-6 py-8">
      <div className="flex items-start justify-between mb-6">
        <div className="flex items-start gap-3">
          <span className="w-11 h-11 rounded-xl bg-purple-50 text-purple-600 flex items-center justify-center text-lg shrink-0">
            📅
          </span>
          <div>
            <h1 className="text-2xl font-semibold text-gray-900">Site Visits</h1>
            <p className="text-sm text-neutral mt-1">
              Booked via a Lead's Deal — this is the operational list across every Lead.
            </p>
          </div>
        </div>
      </div>

      <div className="flex gap-3 mb-4">
        <input
          type="date"
          className="border rounded-lg px-3 py-2.5 text-sm"
          value={dateFilter}
          onChange={(e) => setDateFilter(e.target.value)}
        />
        <select
          className="border rounded-lg px-3 py-2.5 text-sm min-w-[9rem]"
          value={attendanceFilter}
          onChange={(e) => setAttendanceFilter(e.target.value)}
        >
          {ATTENDANCE_FILTERS.map((f) => (
            <option key={f.value} value={f.value}>{f.label}</option>
          ))}
        </select>
      </div>

      {loading && <p className="text-neutral text-sm">Loading...</p>}
      {error && <p className="text-danger text-sm">{error}</p>}
      {!loading && !error && filtered.length === 0 && (
        <p className="text-neutral text-sm">No site visits found.</p>
      )}

      {!loading && filtered.length > 0 && (
        <div className="border border-gray-200 rounded-xl overflow-hidden bg-white">
          <table className="w-full text-sm border-collapse">
            <thead>
              <tr className="text-left border-b border-gray-100 text-neutral bg-gray-50/50">
                <th className="py-3 px-4 font-medium">Lead</th>
                <th className="py-3 px-4 font-medium">Scheduled</th>
                <th className="py-3 px-4 font-medium">Unit</th>
                <th className="py-3 px-4 font-medium">Attendance</th>
                <th className="py-3 px-4 font-medium">Feedback</th>
                <th className="py-3 px-4 w-48" />
              </tr>
            </thead>
            <tbody>
              {filtered.map((v) => {
                const unit = v.unit_id ? unitsById[v.unit_id] : null;
                return (
                  <tr key={v.id} className="border-b border-gray-50 last:border-b-0 hover:bg-gray-50">
                    <td className="py-3 px-4">
                      <Link to={`/leads/${v.lead_id}#deal`} className="text-primary font-medium">
                        {leadNames[v.lead_id] ?? v.lead_id}
                      </Link>
                    </td>
                    <td className="py-3 px-4 text-gray-700">{new Date(v.scheduled_at).toLocaleString()}</td>
                    <td className="py-3 px-4 text-neutral">
                      {unit ? `${unit.project_name} · ${unit.unit_number}` : "—"}
                    </td>
                    <td className="py-3 px-4">
                      <AttendancePill attended={v.attended} />
                    </td>
                    <td className="py-3 px-4 text-neutral">
                      {v.feedback?.sentiment ?? "—"}
                    </td>
                    <td className="py-3 px-4">
                      {v.attended === null && (
                        <div className="flex gap-1.5">
                          <button
                            onClick={() => handleMarkAttendance(v.id, true)}
                            disabled={actioningId === v.id}
                            className="text-xs border border-gray-300 rounded px-2 py-1 text-gray-700 disabled:opacity-50"
                          >
                            Attended
                          </button>
                          <button
                            onClick={() => handleMarkAttendance(v.id, false)}
                            disabled={actioningId === v.id}
                            className="text-xs border border-gray-300 rounded px-2 py-1 text-gray-700 disabled:opacity-50"
                          >
                            No-show
                          </button>
                        </div>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

function AttendancePill({ attended }) {
  if (attended === null) {
    return <span className="text-xs font-medium px-2 py-0.5 rounded-full bg-warning/10 text-warning">Pending</span>;
  }
  return attended ? (
    <span className="text-xs font-medium px-2 py-0.5 rounded-full bg-success/10 text-success">Attended</span>
  ) : (
    <span className="text-xs font-medium px-2 py-0.5 rounded-full bg-danger/10 text-danger">Not Attended</span>
  );
}
