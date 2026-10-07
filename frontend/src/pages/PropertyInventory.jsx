import { useEffect, useMemo, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { Building2, CalendarDays, ChevronRight, Layers, MapPin, Plus, Ruler, Compass, Home as HomeIcon } from "lucide-react";
import { createProject, createUnit, listProjects, listUnits, updateUnitAvailability, updateUnitPrice } from "../api/properties";
import PageHeader from "../components/ui/PageHeader";
import Modal from "../components/ui/Modal";
import SegmentedControl from "../components/ui/SegmentedControl";
import { useToast } from "../components/ui/Toast";
import { CardGridSkeleton, EmptyState, ErrorState, InlineError } from "../components/ui/States";
import { EASE } from "../components/animations/motion";
import { formatCurrency, formatCurrencyCompact } from "../utils/format";

// Property Inventory — Database_Design_V1.md §4.5, FR-INV-001-006. Real
// data entry for the Property Matching Agent to match against; no vector
// search UI here (Qdrant sync needs an embedding provider, not configured
// yet — see agent_runtime/matching.py). Per-lead match scores live on the
// Lead Detail page, where a lead's preferences exist to match against.
const CONFIGURATIONS = ["1BHK", "2BHK", "3BHK", "Villa", "Studio"];
const AVAILABILITY_OPTIONS = ["Available", "Booked", "Reserved", "OnHold"];
const AVAILABILITY = {
  Available: { pill: "pill-success", tile: "border-success/30 bg-success/[0.06] hover:border-success/60", bar: "bg-success", label: "Available" },
  Reserved: { pill: "pill-warning", tile: "border-warning/30 bg-warning/[0.06] hover:border-warning/60", bar: "bg-warning", label: "Reserved" },
  Booked: { pill: "pill-danger", tile: "border-danger/25 bg-danger/[0.05] hover:border-danger/50", bar: "bg-danger/80", label: "Booked" },
  OnHold: { pill: "pill-neutral", tile: "border-gray-200 bg-gray-50 hover:border-gray-300", bar: "bg-gray-400", label: "On hold" },
};

const UNASSIGNED_TOWER = "Unassigned Tower";
const UNSPECIFIED_FLOOR = "unspecified";

export default function PropertyInventory() {
  const { notify } = useToast();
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
      .catch(() => setError("Unable to load inventory."))
      .finally(() => setLoading(false));
  }

  useEffect(reload, [configFilter]);

  const selectedProject = projects.find((p) => p.id === selectedProjectId) ?? null;
  const totals = useMemo(
    () => Object.fromEntries(AVAILABILITY_OPTIONS.map((s) => [s, units.filter((u) => u.availability_status === s).length])),
    [units]
  );

  return (
    <div className="page">
      <PageHeader
        eyebrow="Inventory"
        title="Property Inventory"
        description="Real inventory the Property Matching Agent shortlists from once a lead's preferences are captured."
        actions={
          <>
            <button onClick={() => setShowProjectForm(true)} className="btn-secondary">
              <Plus size={15} /> Project
            </button>
            <button onClick={() => setShowUnitForm(true)} disabled={projects.length === 0} className="btn-primary btn-shine">
              <Plus size={15} /> Unit
            </button>
          </>
        }
      />

      {!loading && !error && units.length > 0 && (
        <div className="card p-4 mb-5">
          <div className="flex flex-wrap items-center justify-between gap-3 mb-3">
            <p className="text-sm text-gray-700">
              <span className="font-semibold text-gray-900 tabular-nums">{units.length}</span> unit{units.length === 1 ? "" : "s"} across{" "}
              <span className="font-semibold text-gray-900 tabular-nums">{projects.length}</span> project{projects.length === 1 ? "" : "s"}
            </p>
            <div className="flex flex-wrap gap-3 text-xs">
              {AVAILABILITY_OPTIONS.map((s) => (
                <span key={s} className="flex items-center gap-1.5 text-neutral">
                  <span className={`w-2 h-2 rounded-full ${AVAILABILITY[s].bar}`} />
                  {AVAILABILITY[s].label} <span className="font-semibold text-gray-900 tabular-nums">{totals[s]}</span>
                </span>
              ))}
            </div>
          </div>
          <AvailabilityBar units={units} height="h-2" />
        </div>
      )}

      <div className="flex flex-col md:flex-row md:items-center justify-between gap-3 mb-5">
        <Breadcrumb
          project={selectedProject}
          tower={selectedTower}
          onProjectsClick={() => {
            setSelectedProjectId(null);
            setSelectedTower(null);
          }}
          onProjectClick={() => setSelectedTower(null)}
        />
        <div className="overflow-x-auto -mx-1 px-1">
          <SegmentedControl
            options={[{ value: "", label: "All" }, ...CONFIGURATIONS.map((c) => ({ value: c, label: c }))]}
            value={configFilter}
            onChange={setConfigFilter}
            ariaLabel="Filter by configuration"
            size="sm"
          />
        </div>
      </div>

      {loading && <CardGridSkeleton count={6} />}
      {!loading && error && <ErrorState description={error} onRetry={reload} />}
      {!loading && !error && units.length === 0 && (
        <EmptyState
          icon={Building2}
          title={configFilter ? `No ${configFilter} units` : "No units in inventory yet"}
          description={configFilter ? "Try another configuration." : "Add a project, then add units to make them matchable."}
          action={
            !configFilter && (
              <button onClick={() => setShowProjectForm(true)} className="btn-primary">
                <Plus size={15} /> Add project
              </button>
            )
          }
        />
      )}

      <AnimatePresence mode="wait">
        {!loading && !error && units.length > 0 && !selectedProjectId && (
          <motion.div key="projects" {...levelMotion}>
            <ProjectGrid projects={projects} units={units} onSelect={(projectId) => setSelectedProjectId(projectId)} />
          </motion.div>
        )}

        {!loading && !error && selectedProjectId && !selectedTower && (
          <motion.div key="towers" {...levelMotion}>
            <TowerGrid units={units.filter((u) => u.project_id === selectedProjectId)} onSelect={(tower) => setSelectedTower(tower)} />
          </motion.div>
        )}

        {!loading && !error && selectedProjectId && selectedTower && (
          <motion.div key="floors" {...levelMotion}>
            <FloorRows
              units={units.filter((u) => u.project_id === selectedProjectId && (u.tower || UNASSIGNED_TOWER) === selectedTower)}
              onSelectUnit={(unit) => setSelectedUnit(unit)}
            />
          </motion.div>
        )}
      </AnimatePresence>

      <Modal open={!!selectedUnit} onClose={() => setSelectedUnit(null)} title={selectedUnit?.unit_number} subtitle={selectedUnit && `${selectedUnit.project_name} · ${selectedUnit.project_location}`}>
        {selectedUnit && (
          <UnitDetail
            unit={selectedUnit}
            onUpdated={(updated, message) => {
              setSelectedUnit(updated);
              notify(message);
              reload();
            }}
          />
        )}
      </Modal>

      <Modal open={showProjectForm} onClose={() => setShowProjectForm(false)} title="New property project" subtitle="Projects group towers and units.">
        <ProjectForm
          onCreated={() => {
            setShowProjectForm(false);
            notify("Project created");
            reload();
          }}
        />
      </Modal>

      <Modal open={showUnitForm} onClose={() => setShowUnitForm(false)} title="New property unit" subtitle="Units become matchable to leads immediately." maxWidth="max-w-2xl">
        <UnitForm
          projects={projects}
          onCreated={() => {
            setShowUnitForm(false);
            notify("Unit created");
            reload();
          }}
        />
      </Modal>
    </div>
  );
}

const levelMotion = {
  initial: { opacity: 0, y: 8 },
  animate: { opacity: 1, y: 0, transition: { duration: 0.28, ease: EASE } },
  exit: { opacity: 0, y: -4, transition: { duration: 0.12 } },
};

function AvailabilityBar({ units, height = "h-1.5" }) {
  const total = units.length || 1;
  return (
    <div className={`${height} rounded-full bg-gray-100 overflow-hidden flex`}>
      {AVAILABILITY_OPTIONS.map((s) => {
        const n = units.filter((u) => u.availability_status === s).length;
        return n > 0 ? (
          <motion.span key={s} className={`h-full ${AVAILABILITY[s].bar}`} initial={{ width: 0 }} animate={{ width: `${(n / total) * 100}%` }} transition={{ duration: 0.8, ease: EASE }} title={`${AVAILABILITY[s].label}: ${n}`} />
        ) : null;
      })}
    </div>
  );
}

function Breadcrumb({ project, tower, onProjectsClick, onProjectClick }) {
  return (
    <nav aria-label="Inventory breadcrumb" className="flex items-center gap-1 text-sm min-w-0">
      <button onClick={onProjectsClick} className={`px-2 h-8 rounded-lg ${project ? "text-neutral hover:text-gray-900 hover:bg-gray-100" : "text-gray-900 font-semibold"}`}>
        All projects
      </button>
      {project && (
        <>
          <ChevronRight size={14} className="text-gray-300 shrink-0" />
          <button onClick={onProjectClick} className={`px-2 h-8 rounded-lg truncate ${tower ? "text-neutral hover:text-gray-900 hover:bg-gray-100" : "text-gray-900 font-semibold"}`}>
            {project.name}
          </button>
        </>
      )}
      {tower && (
        <>
          <ChevronRight size={14} className="text-gray-300 shrink-0" />
          <span className="px-2 text-gray-900 font-semibold truncate">{tower}</span>
        </>
      )}
    </nav>
  );
}

// Deterministic abstract skyline per project — no stock photography.
function Skyline({ seed, floors = 0 }) {
  const hash = [...seed].reduce((h, c) => (h * 33 + c.charCodeAt(0)) >>> 0, 5381);
  const hue = 215 + (hash % 50);
  const towers = Array.from({ length: 5 }, (_, i) => 30 + ((hash >> (i * 3)) % 55));
  return (
    <svg viewBox="0 0 200 100" preserveAspectRatio="xMidYMax slice" className="absolute inset-0 w-full h-full" aria-hidden="true">
      <defs>
        <linearGradient id={`sky-${hash}`} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor={`hsl(${hue} 85% 60%)`} stopOpacity="0.22" />
          <stop offset="1" stopColor={`hsl(${hue + 40} 80% 60%)`} stopOpacity="0.14" />
        </linearGradient>
      </defs>
      <rect width="200" height="100" fill={`url(#sky-${hash})`} />
      {towers.map((h, i) => (
        <g key={i} className="transition-transform duration-500 group-hover:-translate-y-1" style={{ transitionDelay: `${i * 40}ms` }}>
          <rect x={18 + i * 34} y={100 - h} width="26" height={h} rx="2" fill={`hsl(${hue} 70% 55%)`} fillOpacity={0.18 + (i % 2) * 0.1} stroke={`hsl(${hue} 70% 55%)`} strokeOpacity="0.45" />
          {Array.from({ length: Math.floor(h / 10) }).map((_, r) => (
            <line key={r} x1={22 + i * 34} x2={40 + i * 34} y1={104 - h + r * 10} y2={104 - h + r * 10} stroke={`hsl(${hue} 70% 55%)`} strokeOpacity="0.25" />
          ))}
        </g>
      ))}
      {floors > 0 && <text x="192" y="14" textAnchor="end" fontSize="9" className="fill-gray-500">{floors} floors</text>}
    </svg>
  );
}

function ProjectGrid({ projects, units, onSelect }) {
  const projectsWithUnits = projects.filter((p) => units.some((u) => u.project_id === p.id));

  if (projectsWithUnits.length === 0) {
    return <EmptyState icon={Building2} title="No units match this filter" description="Try another configuration." />;
  }

  return (
    <div className="grid sm:grid-cols-2 xl:grid-cols-3 gap-4">
      {projectsWithUnits.map((p, i) => {
        const projectUnits = units.filter((u) => u.project_id === p.id);
        const towerCount = new Set(projectUnits.map((u) => u.tower || UNASSIGNED_TOWER)).size;
        const availableCount = projectUnits.filter((u) => u.availability_status === "Available").length;
        const prices = projectUnits.map((u) => u.base_price).filter((x) => x != null);
        const configs = [...new Set(projectUnits.map((u) => u.configuration))];
        return (
          <motion.button
            key={p.id}
            initial={{ opacity: 0, y: 12 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.35, delay: i * 0.05, ease: EASE }}
            onClick={() => onSelect(p.id)}
            className="group card card-hover hover:-translate-y-1 text-left overflow-hidden"
          >
            <div className="relative h-32 border-b border-gray-100 overflow-hidden">
              <Skyline seed={p.id + p.name} />
              <span className="absolute top-3 left-3 pill bg-surface/90 backdrop-blur text-gray-700 shadow-xs">
                <Building2 size={11} /> {towerCount} tower{towerCount === 1 ? "" : "s"}
              </span>
              <span className="absolute top-3 right-3 pill-success bg-surface/90 backdrop-blur shadow-xs">{availableCount} available</span>
            </div>
            <div className="p-5">
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <p className="font-semibold text-gray-900 truncate group-hover:text-primary transition-colors">{p.name}</p>
                  <p className="text-xs text-neutral mt-0.5 flex items-center gap-1 truncate">
                    <MapPin size={11} /> {p.location}
                  </p>
                </div>
                <ChevronRight size={16} className="text-gray-300 group-hover:text-primary group-hover:translate-x-0.5 transition-all shrink-0 mt-1" />
              </div>
              <p className="mt-3 text-lg font-semibold text-gray-900 tabular-nums">
                {!prices.length
                  ? "—"
                  : Math.min(...prices) === Math.max(...prices)
                    ? formatCurrencyCompact(prices[0])
                    : `${formatCurrencyCompact(Math.min(...prices))} – ${formatCurrencyCompact(Math.max(...prices))}`}
              </p>
              <div className="mt-2 flex flex-wrap gap-1.5">
                {configs.map((c) => (
                  <span key={c} className="pill-neutral">
                    {c}
                  </span>
                ))}
              </div>
              <div className="mt-4">
                <AvailabilityBar units={projectUnits} />
                <p className="text-[11px] text-neutral mt-1.5 tabular-nums">
                  {projectUnits.length} unit{projectUnits.length === 1 ? "" : "s"}
                </p>
              </div>
            </div>
          </motion.button>
        );
      })}
    </div>
  );
}

function TowerGrid({ units, onSelect }) {
  const towers = [...new Set(units.map((u) => u.tower || UNASSIGNED_TOWER))].sort();

  if (towers.length === 0) {
    return <EmptyState icon={Building2} title="No units match this filter" description="Try another configuration." />;
  }

  return (
    <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-4 gap-4">
      {towers.map((tower, i) => {
        const towerUnits = units.filter((u) => (u.tower || UNASSIGNED_TOWER) === tower);
        const floorCount = new Set(towerUnits.map((u) => u.floor ?? UNSPECIFIED_FLOOR)).size;
        const availableCount = towerUnits.filter((u) => u.availability_status === "Available").length;
        return (
          <motion.button
            key={tower}
            initial={{ opacity: 0, y: 12 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.3, delay: i * 0.04, ease: EASE }}
            onClick={() => onSelect(tower)}
            className="group card card-hover hover:-translate-y-1 p-4 text-left"
          >
            <div className="flex items-end gap-1 h-12 mb-3" aria-hidden="true">
              {Array.from({ length: Math.min(floorCount, 8) }).map((_, f) => (
                <span key={f} className="w-full rounded-sm bg-gradient-to-t from-primary/30 to-info/20 group-hover:from-primary/50 transition-colors" style={{ height: `${30 + ((f * 37) % 70)}%` }} />
              ))}
            </div>
            <p className="font-semibold text-gray-900 group-hover:text-primary transition-colors">{tower}</p>
            <p className="text-xs text-neutral mt-1">
              {floorCount} floor{floorCount === 1 ? "" : "s"} · {towerUnits.length} unit{towerUnits.length === 1 ? "" : "s"}
            </p>
            <p className="text-xs text-success font-medium mt-0.5">{availableCount} available</p>
            <div className="mt-3">
              <AvailabilityBar units={towerUnits} />
            </div>
          </motion.button>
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
    return <EmptyState icon={Building2} title="No units match this filter" description="Try another configuration." />;
  }

  return (
    <div className="card overflow-hidden">
      {floors.map((floor, fi) => {
        const floorUnits = units.filter((u) => (u.floor ?? UNSPECIFIED_FLOOR) === floor).sort((a, b) => a.unit_number.localeCompare(b.unit_number));
        return (
          <motion.div
            key={floor}
            initial={{ opacity: 0, x: -8 }}
            animate={{ opacity: 1, x: 0 }}
            transition={{ duration: 0.3, delay: fi * 0.04, ease: EASE }}
            className="flex flex-col sm:flex-row gap-3 sm:items-center px-4 py-3 border-b border-gray-100 last:border-b-0"
          >
            <p className="sm:w-24 shrink-0 text-xs font-semibold text-neutral flex items-center gap-1.5">
              <Layers size={12} />
              {floor === UNSPECIFIED_FLOOR ? "Unspecified" : `Floor ${floor}`}
            </p>
            <div className="flex flex-wrap gap-2">
              {floorUnits.map((u) => {
                const a = AVAILABILITY[u.availability_status] ?? AVAILABILITY.OnHold;
                return (
                  <button key={u.id} onClick={() => onSelectUnit(u)} className={`w-32 rounded-xl border p-2.5 text-left transition-all hover:-translate-y-0.5 hover:shadow-card ${a.tile}`}>
                    <div className="flex items-center justify-between">
                      <p className="text-sm font-semibold text-gray-900">{u.unit_number}</p>
                      <span className={`w-2 h-2 rounded-full ${a.bar}`} title={a.label} />
                    </div>
                    <p className="text-xs text-gray-600">{u.configuration}</p>
                    <p className="text-xs mt-1 font-medium text-gray-900 tabular-nums">{formatCurrencyCompact(u.base_price)}</p>
                  </button>
                );
              })}
            </div>
          </motion.div>
        );
      })}
    </div>
  );
}

function UnitDetail({ unit, onUpdated }) {
  const [priceInput, setPriceInput] = useState(unit.base_price);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => setPriceInput(unit.base_price), [unit.base_price]);

  async function handleSavePrice(e) {
    e.preventDefault();
    setSaving(true);
    setError(null);
    try {
      const updated = await updateUnitPrice(unit.id, Number(priceInput));
      onUpdated(updated, "Price updated");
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
      onUpdated(updated, `Marked as ${AVAILABILITY[status]?.label ?? status}`);
    } catch (err) {
      setError(err.response?.data?.error?.message ?? "Failed to update availability");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="space-y-5">
      <div>
        <p className="field-label">Availability</p>
        <div className="grid grid-cols-4 gap-1.5">
          {AVAILABILITY_OPTIONS.map((s) => {
            const active = unit.availability_status === s;
            return (
              <button
                key={s}
                onClick={() => !active && handleChangeAvailability(s)}
                disabled={saving}
                aria-pressed={active}
                className={`h-9 rounded-lg text-xs font-medium border transition-colors ${active ? `${AVAILABILITY[s].pill} !rounded-lg justify-center border-transparent` : "border-gray-200 text-gray-600 hover:bg-gray-50"}`}
              >
                {AVAILABILITY[s].label}
              </button>
            );
          })}
        </div>
      </div>

      <dl className="grid grid-cols-2 gap-3">
        <DetailTile icon={HomeIcon} label="Configuration" value={unit.configuration} />
        <DetailTile icon={Ruler} label="Carpet area" value={`${unit.carpet_area} sq.ft.`} />
        <DetailTile icon={Building2} label="Tower" value={unit.tower ?? UNASSIGNED_TOWER} />
        <DetailTile icon={Layers} label="Floor" value={unit.floor ?? "Not specified"} />
        <DetailTile icon={Compass} label="Facing" value={unit.facing ?? "—"} />
        <DetailTile icon={CalendarDays} label="Last updated" value={new Date(unit.updated_at).toLocaleDateString()} />
      </dl>
      {unit.amenities.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {unit.amenities.map((a) => (
            <span key={a} className="pill-neutral">
              {a}
            </span>
          ))}
        </div>
      )}

      <form onSubmit={handleSavePrice}>
        <label className="field-label" htmlFor="unit-price">
          Base price
        </label>
        <div className="flex items-center gap-2">
          <div className="relative flex-1">
            <span className="absolute left-3 top-1/2 -translate-y-1/2 text-sm text-gray-400">₹</span>
            <input id="unit-price" type="number" min="0" className="field pl-7 tabular-nums" value={priceInput} onChange={(e) => setPriceInput(e.target.value)} />
          </div>
          <button type="submit" disabled={saving || Number(priceInput) === unit.base_price} className="btn-primary h-10">
            Update price
          </button>
        </div>
        {error && (
          <div className="mt-2">
            <InlineError>{error}</InlineError>
          </div>
        )}
      </form>

      {unit.price_history.length > 1 && (
        <div>
          <p className="field-label">Price history</p>
          <ol className="relative space-y-2.5 pl-4 before:absolute before:left-[3px] before:top-1.5 before:bottom-1.5 before:w-px before:bg-gray-200">
            {[...unit.price_history].reverse().map((p, i) => (
              <li key={i} className="relative flex items-center justify-between text-xs">
                <span className={`absolute -left-4 top-1 w-[7px] h-[7px] rounded-full ${i === 0 ? "bg-primary" : "bg-gray-300"}`} />
                <span className={`font-medium tabular-nums ${i === 0 ? "text-gray-900" : "text-neutral"}`}>{formatCurrency(p.price)}</span>
                <span className="text-neutral">
                  {new Date(p.effective_from).toLocaleDateString()}
                  {p.effective_to ? ` → ${new Date(p.effective_to).toLocaleDateString()}` : " · current"}
                </span>
              </li>
            ))}
          </ol>
        </div>
      )}
    </div>
  );
}

function DetailTile({ icon: Icon, label, value }) {
  return (
    <div className="rounded-xl bg-gray-50 border border-gray-100 px-3 py-2.5">
      <dt className="text-[11px] text-neutral flex items-center gap-1">
        <Icon size={11} /> {label}
      </dt>
      <dd className="text-sm font-medium text-gray-900 mt-0.5 truncate">{value}</dd>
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

  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));

  return (
    <form onSubmit={handleSubmit} className="space-y-4">
      <div className="grid sm:grid-cols-2 gap-4">
        <Field label="Project name">
          <input className="field" value={form.name} onChange={set("name")} required />
        </Field>
        <Field label="Location">
          <input className="field" value={form.location} onChange={set("location")} required />
        </Field>
        <Field label="RERA registration number">
          <input className="field" value={form.reraRegistrationNumber} onChange={set("reraRegistrationNumber")} required />
        </Field>
        <Field label="Possession date (optional)">
          <input type="date" className="field" value={form.possessionDate} onChange={set("possessionDate")} />
        </Field>
      </div>
      {error && <InlineError>{error}</InlineError>}
      <div className="flex justify-end">
        <button type="submit" disabled={submitting} className="btn-primary">
          {submitting ? "Creating…" : "Create project"}
        </button>
      </div>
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

  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));

  return (
    <form onSubmit={handleSubmit} className="space-y-4">
      <div className="grid sm:grid-cols-3 gap-4">
        <Field label="Project">
          <select className="field" value={form.projectId} onChange={set("projectId")} required>
            {projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Unit number">
          <input className="field" placeholder="e.g. A-101" value={form.unitNumber} onChange={set("unitNumber")} required />
        </Field>
        <Field label="Configuration">
          <select className="field" value={form.configuration} onChange={set("configuration")}>
            {CONFIGURATIONS.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Carpet area (sq.ft.)">
          <input type="number" min="0" className="field" value={form.carpetArea} onChange={set("carpetArea")} required />
        </Field>
        <Field label="Base price (₹)">
          <input type="number" min="0" className="field" value={form.basePrice} onChange={set("basePrice")} required />
        </Field>
        <Field label="Floor (optional)">
          <input type="number" className="field" value={form.floor} onChange={set("floor")} />
        </Field>
        <Field label="Tower (optional)">
          <input className="field" value={form.tower} onChange={set("tower")} />
        </Field>
        <Field label="Facing (optional)">
          <input className="field" value={form.facing} onChange={set("facing")} />
        </Field>
      </div>
      {error && <InlineError>{error}</InlineError>}
      <div className="flex justify-end">
        <button type="submit" disabled={submitting} className="btn-primary">
          {submitting ? "Creating…" : "Create unit"}
        </button>
      </div>
    </form>
  );
}

function Field({ label, children }) {
  return (
    <label className="block">
      <span className="field-label">{label}</span>
      {children}
    </label>
  );
}
