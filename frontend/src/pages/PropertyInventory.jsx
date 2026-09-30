import { useEffect, useState } from "react";
import { createProject, createUnit, listProjects, listUnits, updateUnitAvailability, updateUnitPrice } from "../api/properties";
import { formatCurrency } from "../utils/format";

// Property Inventory — Database_Design_V1.md §4.5, FR-INV-001-006. Real
// data entry for the Property Matching Agent to match against; no vector
// search UI here (Qdrant sync needs an embedding provider, not configured
// yet — see agent_runtime/matching.py).
const CONFIGURATIONS = ["1BHK", "2BHK", "3BHK", "Villa", "Studio"];
const AVAILABILITY_STYLES = {
  Available: "bg-success/10 text-success",
  Booked: "bg-danger/10 text-danger",
  Reserved: "bg-warning/10 text-warning",
  OnHold: "bg-gray-100 text-gray-700",
};
const AVAILABILITY_CARD_STYLES = {
  Available: "border-success/30 bg-success/5 text-success",
  Booked: "border-danger/30 bg-danger/5 text-danger",
  Reserved: "border-warning/30 bg-warning/5 text-warning",
  OnHold: "border-gray-200 bg-gray-50 text-gray-700",
};

const UNASSIGNED_TOWER = "Unassigned Tower";
const UNSPECIFIED_FLOOR = "unspecified";

export default function PropertyInventory() {
  const [projects, setProjects] = useState([]);
  const [units, setUnits] = useState([]);
  const [configFilter, setConfigFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [showProjectForm, setShowProjectForm] = useState(false);
  const [showUnitForm, setShowUnitForm] = useState(false);
  const [selectedProjectId, setSelectedProjectId] = useState(null);
  const [selectedTower, setSelectedTower] = useState(null);
  const [selectedUnit, setSelectedUnit] = useState(null);

  function reload() {
    setLoading(true);
    Promise.all([listProjects(), listUnits({ configuration: configFilter || undefined })])
      .then(([projectData, unitData]) => {
        setProjects(projectData);
        setUnits(unitData);
        setError(null);
      })
      .catch((err) => setError(err.response?.data?.error?.message ?? "Failed to load inventory"))
      .finally(() => setLoading(false));
  }

  useEffect(reload, [configFilter]);

  const selectedProject = projects.find((p) => p.id === selectedProjectId) ?? null;

  return (
    <div className="max-w-5xl mx-auto px-6 py-8 space-y-6">
      <div className="flex items-start justify-between">
        <div>
          <h1 className="text-2xl font-semibold text-gray-900">Property Inventory</h1>
          <p className="text-sm text-neutral mt-1">
            Real inventory the Property Matching Agent shortlists from once a Lead's preferences are captured.
          </p>
        </div>
        <div className="flex gap-2">
          <button
            onClick={() => setShowProjectForm((s) => !s)}
            className="text-sm border border-gray-300 rounded px-3 py-1.5 text-gray-700"
          >
            + Project
          </button>
          <button
            onClick={() => setShowUnitForm((s) => !s)}
            disabled={projects.length === 0}
            className="text-sm bg-primary text-white rounded px-3 py-1.5 disabled:opacity-50"
          >
            + Unit
          </button>
        </div>
      </div>

      {showProjectForm && (
        <ProjectForm
          onCreated={() => {
            setShowProjectForm(false);
            reload();
          }}
        />
      )}
      {showUnitForm && (
        <UnitForm
          projects={projects}
          onCreated={() => {
            setShowUnitForm(false);
            reload();
          }}
        />
      )}

      <div className="flex items-center justify-between">
        <Breadcrumb
          project={selectedProject}
          tower={selectedTower}
          onProjectsClick={() => {
            setSelectedProjectId(null);
            setSelectedTower(null);
          }}
          onProjectClick={() => setSelectedTower(null)}
        />
        <select
          className="border rounded px-2 py-1 text-sm"
          value={configFilter}
          onChange={(e) => setConfigFilter(e.target.value)}
        >
          <option value="">All configurations</option>
          {CONFIGURATIONS.map((c) => (
            <option key={c} value={c}>{c}</option>
          ))}
        </select>
      </div>

      {loading && <p className="text-neutral text-sm">Loading...</p>}
      {error && <p className="text-danger text-sm">{error}</p>}
      {!loading && !error && units.length === 0 && (
        <p className="text-neutral text-sm">No units in inventory yet.</p>
      )}

      {!loading && !error && units.length > 0 && !selectedProjectId && (
        <ProjectGrid
          projects={projects}
          units={units}
          onSelect={(projectId) => setSelectedProjectId(projectId)}
        />
      )}

      {!loading && !error && selectedProjectId && !selectedTower && (
        <TowerGrid
          units={units.filter((u) => u.project_id === selectedProjectId)}
          onSelect={(tower) => setSelectedTower(tower)}
        />
      )}

      {!loading && !error && selectedProjectId && selectedTower && (
        <FloorRows
          units={units.filter((u) => u.project_id === selectedProjectId && (u.tower || UNASSIGNED_TOWER) === selectedTower)}
          onSelectUnit={(unit) => setSelectedUnit(unit)}
        />
      )}

      {selectedUnit && (
        <UnitDetailModal
          unit={selectedUnit}
          onClose={() => setSelectedUnit(null)}
          onUpdated={(updated) => {
            setSelectedUnit(updated);
            reload();
          }}
        />
      )}
    </div>
  );
}

function Breadcrumb({ project, tower, onProjectsClick, onProjectClick }) {
  return (
    <div className="flex items-center gap-1.5 text-sm">
      <button onClick={onProjectsClick} className={project ? "text-primary" : "text-gray-900 font-medium"}>
        All Projects
      </button>
      {project && (
        <>
          <span className="text-gray-300">/</span>
          <button onClick={onProjectClick} className={tower ? "text-primary" : "text-gray-900 font-medium"}>
            {project.name}
          </button>
        </>
      )}
      {tower && (
        <>
          <span className="text-gray-300">/</span>
          <span className="text-gray-900 font-medium">{tower}</span>
        </>
      )}
    </div>
  );
}

function ProjectGrid({ projects, units, onSelect }) {
  const projectsWithUnits = projects.filter((p) => units.some((u) => u.project_id === p.id));

  if (projectsWithUnits.length === 0) {
    return <p className="text-neutral text-sm">No units match this filter.</p>;
  }

  return (
    <div className="grid grid-cols-3 gap-4">
      {projectsWithUnits.map((p) => {
        const projectUnits = units.filter((u) => u.project_id === p.id);
        const towerCount = new Set(projectUnits.map((u) => u.tower || UNASSIGNED_TOWER)).size;
        const availableCount = projectUnits.filter((u) => u.availability_status === "Available").length;
        return (
          <button
            key={p.id}
            onClick={() => onSelect(p.id)}
            className="border border-gray-200 rounded-xl p-4 bg-white text-left hover:border-primary hover:shadow-sm transition"
          >
            <p className="font-semibold text-gray-900">{p.name}</p>
            <p className="text-xs text-neutral mt-0.5">{p.location}</p>
            <div className="flex items-center gap-3 mt-3 text-xs text-neutral">
              <span>{towerCount} tower{towerCount === 1 ? "" : "s"}</span>
              <span>·</span>
              <span>{projectUnits.length} unit{projectUnits.length === 1 ? "" : "s"}</span>
              <span>·</span>
              <span className="text-success">{availableCount} available</span>
            </div>
          </button>
        );
      })}
    </div>
  );
}

function TowerGrid({ units, onSelect }) {
  const towers = [...new Set(units.map((u) => u.tower || UNASSIGNED_TOWER))].sort();

  if (towers.length === 0) {
    return <p className="text-neutral text-sm">No units match this filter.</p>;
  }

  return (
    <div className="grid grid-cols-4 gap-4">
      {towers.map((tower) => {
        const towerUnits = units.filter((u) => (u.tower || UNASSIGNED_TOWER) === tower);
        const floorCount = new Set(towerUnits.map((u) => u.floor ?? UNSPECIFIED_FLOOR)).size;
        const availableCount = towerUnits.filter((u) => u.availability_status === "Available").length;
        return (
          <button
            key={tower}
            onClick={() => onSelect(tower)}
            className="border border-gray-200 rounded-xl p-4 bg-white text-left hover:border-primary hover:shadow-sm transition"
          >
            <p className="font-semibold text-gray-900">{tower}</p>
            <div className="flex flex-col gap-0.5 mt-2 text-xs text-neutral">
              <span>{floorCount} floor{floorCount === 1 ? "" : "s"}</span>
              <span>{towerUnits.length} unit{towerUnits.length === 1 ? "" : "s"}</span>
              <span className="text-success">{availableCount} available</span>
            </div>
          </button>
        );
      })}
    </div>
  );
}

function FloorRows({ units, onSelectUnit }) {
  const floors = [...new Set(units.map((u) => u.floor ?? UNSPECIFIED_FLOOR))].sort((a, b) => {
    if (a === UNSPECIFIED_FLOOR) return 1;
    if (b === UNSPECIFIED_FLOOR) return -1;
    return b - a; // higher floors first, like a real building
  });

  if (floors.length === 0) {
    return <p className="text-neutral text-sm">No units match this filter.</p>;
  }

  return (
    <div className="space-y-3">
      {floors.map((floor) => {
        const floorUnits = units
          .filter((u) => (u.floor ?? UNSPECIFIED_FLOOR) === floor)
          .sort((a, b) => a.unit_number.localeCompare(b.unit_number));
        return (
          <div key={floor} className="border border-gray-200 rounded-xl p-4 bg-white">
            <p className="text-xs font-semibold text-neutral mb-3">
              {floor === UNSPECIFIED_FLOOR ? "Floor not specified" : `Floor ${floor}`}
            </p>
            <div className="flex flex-wrap gap-2">
              {floorUnits.map((u) => (
                <button
                  key={u.id}
                  onClick={() => onSelectUnit(u)}
                  className={`w-28 rounded-lg border p-2.5 text-left hover:shadow-sm transition ${AVAILABILITY_CARD_STYLES[u.availability_status] ?? "border-gray-200 bg-white"}`}
                >
                  <p className="text-sm font-semibold text-gray-900">{u.unit_number}</p>
                  <p className="text-xs">{u.configuration}</p>
                  <p className="text-xs mt-1 font-medium">{u.availability_status}</p>
                </button>
              ))}
            </div>
          </div>
        );
      })}
    </div>
  );
}

const AVAILABILITY_OPTIONS = ["Available", "Booked", "Reserved", "OnHold"];

function UnitDetailModal({ unit, onClose, onUpdated }) {
  const [priceInput, setPriceInput] = useState(unit.base_price);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);

  async function handleSavePrice(e) {
    e.preventDefault();
    setSaving(true);
    setError(null);
    try {
      const updated = await updateUnitPrice(unit.id, Number(priceInput));
      onUpdated(updated);
    } catch (err) {
      setError(err.response?.data?.error?.message ?? "Failed to update price");
    } finally {
      setSaving(false);
    }
  }

  async function handleChangeAvailability(status) {
    setSaving(true);
    setError(null);
    try {
      const updated = await updateUnitAvailability(unit.id, status);
      onUpdated(updated);
    } catch (err) {
      setError(err.response?.data?.error?.message ?? "Failed to update availability");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="fixed inset-0 bg-black/40 flex items-center justify-center z-50 p-4" onClick={onClose}>
      <div
        className="bg-white rounded-xl p-6 max-w-md w-full space-y-4 max-h-[90vh] overflow-y-auto"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between">
          <div>
            <h2 className="text-lg font-semibold text-gray-900">{unit.unit_number}</h2>
            <p className="text-sm text-neutral">{unit.project_name} · {unit.project_location}</p>
          </div>
          <select
            className={`text-xs font-medium px-2 py-0.5 rounded-full border-0 ${AVAILABILITY_STYLES[unit.availability_status] ?? ""}`}
            value={unit.availability_status}
            disabled={saving}
            onChange={(e) => handleChangeAvailability(e.target.value)}
          >
            {AVAILABILITY_OPTIONS.map((s) => (
              <option key={s} value={s}>{s}</option>
            ))}
          </select>
        </div>

        <dl className="text-sm divide-y divide-gray-100">
          <DetailRow label="Configuration" value={unit.configuration} />
          <DetailRow label="Carpet Area" value={`${unit.carpet_area} sq.ft.`} />
          <DetailRow label="Tower" value={unit.tower ?? UNASSIGNED_TOWER} />
          <DetailRow label="Floor" value={unit.floor ?? "Not specified"} />
          <DetailRow label="Facing" value={unit.facing ?? "—"} />
          <DetailRow
            label="Amenities"
            value={unit.amenities.length > 0 ? unit.amenities.join(", ") : "—"}
          />
          <DetailRow label="Last Updated" value={new Date(unit.updated_at).toLocaleString()} />
        </dl>

        <form onSubmit={handleSavePrice} className="space-y-2">
          <p className="text-xs font-semibold text-neutral">Base Price</p>
          <div className="flex items-center gap-2">
            <input
              type="number" min="0"
              className="border rounded px-2 py-1.5 text-sm flex-1"
              value={priceInput}
              onChange={(e) => setPriceInput(e.target.value)}
            />
            <button type="submit" disabled={saving || Number(priceInput) === unit.base_price} className="text-sm border border-gray-300 rounded px-3 py-1.5 text-gray-700 disabled:opacity-50">
              Update Price
            </button>
          </div>
          {error && <p className="text-danger text-xs">{error}</p>}
        </form>

        {unit.price_history.length > 1 && (
          <div>
            <p className="text-xs font-semibold text-neutral mb-1">Price History</p>
            <ul className="text-xs text-neutral space-y-1">
              {[...unit.price_history].reverse().map((p, i) => (
                <li key={i} className="flex items-center justify-between">
                  <span>{formatCurrency(p.price)}</span>
                  <span>
                    from {new Date(p.effective_from).toLocaleDateString()}
                    {p.effective_to ? ` to ${new Date(p.effective_to).toLocaleDateString()}` : " (current)"}
                  </span>
                </li>
              ))}
            </ul>
          </div>
        )}

        <button onClick={onClose} className="text-sm border border-gray-300 rounded px-3 py-1.5 text-gray-700 w-full">
          Close
        </button>
      </div>
    </div>
  );
}

function DetailRow({ label, value }) {
  return (
    <div className="flex items-center justify-between py-2">
      <dt className="text-neutral">{label}</dt>
      <dd className="font-medium text-gray-900">{value}</dd>
    </div>
  );
}

function ProjectForm({ onCreated }) {
  const [form, setForm] = useState({ name: "", location: "", reraRegistrationNumber: "", possessionDate: "" });
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState(null);

  async function handleSubmit(e) {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      await createProject({
        name: form.name,
        location: form.location,
        rera_registration_number: form.reraRegistrationNumber,
        possession_date: form.possessionDate || null,
      });
      onCreated();
    } catch (err) {
      setError(err.response?.data?.error?.message ?? "Failed to create project");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form onSubmit={handleSubmit} className="border border-gray-200 rounded-xl p-4 bg-white space-y-3">
      <h2 className="text-sm font-semibold text-gray-900">New Property Project</h2>
      <div className="grid grid-cols-2 gap-3">
        <input className="border rounded px-3 py-2 text-sm" placeholder="Project Name" value={form.name}
          onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))} required />
        <input className="border rounded px-3 py-2 text-sm" placeholder="Location" value={form.location}
          onChange={(e) => setForm((f) => ({ ...f, location: e.target.value }))} required />
        <input className="border rounded px-3 py-2 text-sm" placeholder="RERA Registration Number" value={form.reraRegistrationNumber}
          onChange={(e) => setForm((f) => ({ ...f, reraRegistrationNumber: e.target.value }))} required />
        <input type="date" className="border rounded px-3 py-2 text-sm" value={form.possessionDate}
          onChange={(e) => setForm((f) => ({ ...f, possessionDate: e.target.value }))} />
      </div>
      {error && <p className="text-danger text-xs">{error}</p>}
      <button type="submit" disabled={submitting} className="text-sm bg-primary text-white rounded px-3 py-1.5 disabled:opacity-50">
        {submitting ? "Creating..." : "Create Project"}
      </button>
    </form>
  );
}

function UnitForm({ projects, onCreated }) {
  const [form, setForm] = useState({
    projectId: projects[0]?.id ?? "", tower: "", floor: "", unitNumber: "",
    carpetArea: "", facing: "", configuration: "2BHK", basePrice: "",
  });
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState(null);

  async function handleSubmit(e) {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      await createUnit({
        project_id: form.projectId,
        tower: form.tower || null,
        floor: form.floor === "" ? null : Number(form.floor),
        unit_number: form.unitNumber,
        carpet_area: Number(form.carpetArea),
        facing: form.facing || null,
        configuration: form.configuration,
        base_price: Number(form.basePrice),
      });
      onCreated();
    } catch (err) {
      setError(err.response?.data?.error?.message ?? "Failed to create unit");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form onSubmit={handleSubmit} className="border border-gray-200 rounded-xl p-4 bg-white space-y-3">
      <h2 className="text-sm font-semibold text-gray-900">New Property Unit</h2>
      <div className="grid grid-cols-3 gap-3">
        <select className="border rounded px-3 py-2 text-sm" value={form.projectId}
          onChange={(e) => setForm((f) => ({ ...f, projectId: e.target.value }))} required>
          {projects.map((p) => (
            <option key={p.id} value={p.id}>{p.name}</option>
          ))}
        </select>
        <input className="border rounded px-3 py-2 text-sm" placeholder="Unit Number (e.g. A-101)" value={form.unitNumber}
          onChange={(e) => setForm((f) => ({ ...f, unitNumber: e.target.value }))} required />
        <select className="border rounded px-3 py-2 text-sm" value={form.configuration}
          onChange={(e) => setForm((f) => ({ ...f, configuration: e.target.value }))}>
          {CONFIGURATIONS.map((c) => (
            <option key={c} value={c}>{c}</option>
          ))}
        </select>
        <input type="number" min="0" className="border rounded px-3 py-2 text-sm" placeholder="Carpet Area (sq.ft.)" value={form.carpetArea}
          onChange={(e) => setForm((f) => ({ ...f, carpetArea: e.target.value }))} required />
        <input type="number" min="0" className="border rounded px-3 py-2 text-sm" placeholder="Base Price (₹)" value={form.basePrice}
          onChange={(e) => setForm((f) => ({ ...f, basePrice: e.target.value }))} required />
        <input type="number" className="border rounded px-3 py-2 text-sm" placeholder="Floor (optional)" value={form.floor}
          onChange={(e) => setForm((f) => ({ ...f, floor: e.target.value }))} />
        <input className="border rounded px-3 py-2 text-sm" placeholder="Tower (optional)" value={form.tower}
          onChange={(e) => setForm((f) => ({ ...f, tower: e.target.value }))} />
        <input className="border rounded px-3 py-2 text-sm" placeholder="Facing (optional)" value={form.facing}
          onChange={(e) => setForm((f) => ({ ...f, facing: e.target.value }))} />
      </div>
      {error && <p className="text-danger text-xs">{error}</p>}
      <button type="submit" disabled={submitting} className="text-sm bg-primary text-white rounded px-3 py-1.5 disabled:opacity-50">
        {submitting ? "Creating..." : "Create Unit"}
      </button>
    </form>
  );
}
