import { useEffect, useMemo, useRef, useState } from "react";
import { Activity, AlertTriangle, ArrowDownToLine, BarChart3, CalendarDays, Check, ChevronDown, CircleHelp, ClipboardList, CookingPot, Download, FileText, FlaskConical, LayoutDashboard, LogOut, Menu as MenuIcon, Moon, Plus, ShieldCheck, SlidersHorizontal, Sun, Upload, Utensils, X } from "lucide-react";
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis, BarChart, Bar } from "recharts";

const API = (import.meta.env.VITE_API_URL || "http://localhost:8000").replace(/\/+$/, "");
type AnyRow = Record<string, any>;
type Page = "Overview" | "Recommendations" | "Daily log" | "Reconciliation" | "Censoring" | "Events" | "EDA" | "Forecast lab" | "Simulator" | "What-if" | "Traceability" | "Reports" | "Settings";
const nav: { name: Page; icon: typeof LayoutDashboard; group: string }[] = [
  { name: "Overview", icon: LayoutDashboard, group: "Workspace" },
  { name: "Recommendations", icon: CookingPot, group: "Workspace" },
  { name: "Daily log", icon: ClipboardList, group: "Workspace" },
  { name: "Reconciliation", icon: ShieldCheck, group: "Manage" },
  { name: "Censoring", icon: AlertTriangle, group: "Manage" },
  { name: "Events", icon: CalendarDays, group: "Manage" },
  { name: "EDA", icon: BarChart3, group: "Insights" },
  { name: "Forecast lab", icon: FlaskConical, group: "Insights" },
  { name: "Simulator", icon: Activity, group: "Insights" },
  { name: "What-if", icon: SlidersHorizontal, group: "Insights" },
  { name: "Traceability", icon: Check, group: "Manage" },
  { name: "Reports", icon: FileText, group: "Manage" },
  { name: "Settings", icon: CircleHelp, group: "Manage" },
];
const money = (value: number) => `₹${Number(value || 0).toLocaleString("en-IN", { maximumFractionDigits: 0 })}`;

export default function App() {
  const [token, setToken] = useState("");
  const [user, setUser] = useState<AnyRow | null>(null);
  const [page, setPage] = useState<Page>("Overview");
  const [dark, setDark] = useState(localStorage.getItem("plateful_theme") === "dark");
  const [sidebar, setSidebar] = useState(false);
  const [toast, setToast] = useState("");
  const [data, setData] = useState<Record<string, any>>({});
  const [refresh, setRefresh] = useState(0);
  const [busy, setBusy] = useState(false);
  const [loginMode, setLoginMode] = useState<"login" | "register">("login");
  const [auth, setAuth] = useState({ username: "manager", password: "canteen123" });
  const [logForm, setLogForm] = useState({ service_date: new Date().toISOString().slice(0, 10), meal_slot: "lunch", item_id: 1, units_prepared: 50, units_sold: 42, leftover_units: 8, price_band: "regular", event_flag: false, day_type: "weekday", stockout_flag: false, stockout_time: "", disposal_units: 0, notes: "" });
  const [scenario, setScenario] = useState({ item_id: 1, shortage_penalty: 3, shelf_life_hours: 6, event_cancelled: false });
  const [scenarioOutput, setScenarioOutput] = useState<AnyRow | null>(null);
  const [scenarioPreview, setScenarioPreview] = useState<AnyRow | null>(null);
  const [overrideReason, setOverrideReason] = useState<Record<number, string>>({});
  const [overrideQty, setOverrideQty] = useState<Record<number, number>>({});
  const [eventForm, setEventForm] = useState({ event_date: new Date(Date.now() + 86400000).toISOString().slice(0, 10), name: "", reason: "", status: "planned" });
  const [editingEventId, setEditingEventId] = useState<number | null>(null);
  const [replaceSynthetic, setReplaceSynthetic] = useState(false);

  const request = async (path: string, init: RequestInit = {}) => {
    const response = await fetch(`${API}${path}`, { ...init, headers: { ...(init.body instanceof FormData ? {} : { "Content-Type": "application/json" }), ...(token ? { Authorization: `Bearer ${token}` } : {}), ...init.headers } });
    if (response.status === 401 && token) { logout(); throw new Error("Your session expired. Please sign in again."); }
    if (!response.ok) {
      const body = await response.json().catch(() => ({}));
      throw new Error(body.detail || "Something went wrong. Please try again.");
    }
    return response.headers.get("content-type")?.includes("application/json") ? response.json() : response.blob();
  };
  const notify = (message: string) => { setToast(message); window.setTimeout(() => setToast(""), 3800); };
  const logout = () => { localStorage.removeItem("plateful_token"); setToken(""); setUser(null); setData({}); };

  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
    localStorage.setItem("plateful_theme", dark ? "dark" : "light");
  }, [dark]);
  useEffect(() => {
    localStorage.removeItem("plateful_token");
  }, []);
  useEffect(() => {
    if (!token) return;
    Promise.all([request("/api/auth/me"), request("/api/items")])
      .then(([profile, menuItems]) => {
        setUser(profile);
        setData((current) => ({ ...current, Settings: menuItems }));
        if (profile.role === "staff") setPage("Daily log");
      })
      .catch((e) => notify(e.message));
  }, [token]);
  useEffect(() => {
    if (!token || !user) return;
    if (user.role === "staff" && page !== "Daily log") {
      setPage("Daily log");
      return;
    }
    if (user.role === "staff") {
      setData((current) => ({ ...current, "Daily log": [] }));
      return;
    }
    const paths: Record<Page, string> = {
      Overview: "/api/dashboard", Recommendations: "/api/recommendations", "Daily log": "/api/logs",
      Reconciliation: "/api/reconciliation", Censoring: "/api/censoring", Events: "/api/events",
      EDA: "/api/eda", "Forecast lab": "/api/experiments", Simulator: "/api/simulate",
      "What-if": "/api/scenarios/evidence", Traceability: "/api/tests", Reports: "/api/items", Settings: "/api/items",
    };
    setBusy(true);
    const dataRequest = page === "Forecast lab"
      ? Promise.all([request(paths[page]), request("/api/models")]).then(([experiments, models]) => {
        setData((current) => ({ ...current, [page]: experiments, models }));
      })
      : page === "Overview"
      ? Promise.all([request(paths[page]), request("/api/recommendations")]).then(([dashboard, recommendations]) => {
        setData((current) => ({ ...current, [page]: dashboard, Recommendations: recommendations }));
      })
      : request(paths[page]).then((value) => setData((current) => ({ ...current, [page]: value })));
    dataRequest
      .catch((e) => notify(e.message)).finally(() => setBusy(false));
  }, [page, token, refresh, user]);
  const items: AnyRow[] = data.Settings || [];
  const currentItems: AnyRow[] = data.Recommendations?.items || [];
  const chartData = useMemo(() => (data.Overview?.recent_sales || []).slice().reverse().map((x: AnyRow) => ({ date: x.date.slice(5), sold: x.sold })), [data.Overview]);

  async function signIn(event: React.FormEvent) {
    event.preventDefault();
    try {
      const result = await fetch(`${API}/api/auth/${loginMode}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(auth) });
      const body = await result.json();
      if (!result.ok) throw new Error(body.detail || "Could not sign in.");
      setToken(body.token); setUser(body);
      if (body.role === "staff") setPage("Daily log");
      notify(`Welcome, ${body.username}.`);
    } catch (e) { notify((e as Error).message); }
  }
  async function submitLog(event: React.FormEvent) {
    event.preventDefault();
    try { await request("/api/logs", { method: "POST", body: JSON.stringify(logForm) }); notify("Daily entry saved."); setPage("Daily log"); setRefresh((x) => x + 1); }
    catch (e) { notify((e as Error).message); }
  }
  async function uploadCsv(file?: File) {
    if (!file) return;
    const body = new FormData(); body.append("file", file);
    const replace = replaceSynthetic && user?.role === "manager";
    try { const result = await request(`/api/logs/upload${replace ? "?replace_synthetic=true" : ""}`, { method: "POST", body }); notify(result.message); setRefresh((x) => x + 1); }
    catch (e) { notify((e as Error).message); }
  }
  async function runScenario(event: React.FormEvent) {
    event.preventDefault();
    try { const result = await request("/api/scenarios", { method: "POST", body: JSON.stringify(scenario) }); setScenarioOutput(result); setScenarioPreview(result); notify("Scenario evidence saved."); }
    catch (e) { notify((e as Error).message); }
  }
  async function previewScenario(input: AnyRow | null) {
    if (!input) { setScenarioPreview(null); setScenarioOutput(null); return; }
    try {
      const result = await request("/api/scenarios/preview", { method: "POST", body: JSON.stringify(input) });
      setScenarioPreview(result);
    } catch (e) { notify((e as Error).message); }
  }
  async function saveOverride(row: AnyRow) {
    try {
      await request("/api/overrides", { method: "POST", body: JSON.stringify({ item_id: row.item_id, service_date: new Date(Date.now() + 86400000).toISOString().slice(0, 10), model_quantity: row.recommended_quantity, chosen_quantity: overrideQty[row.item_id] ?? row.recommended_quantity, reason: overrideReason[row.item_id] || "" }) });
      notify("Override recorded in the audit log.");
    } catch (e) { notify((e as Error).message); }
  }
  async function runTests() {
    try { const result = await request("/api/tests/run", { method: "POST" }); const traceability = await request("/api/tests"); notify(result.passed ? "Acceptance tests passed." : "Some tests failed; see output below."); setData((d) => ({ ...d, testOutput: result, Traceability: traceability })); }
    catch (e) { notify((e as Error).message); }
  }
  async function trainModel() {
    try {
      const result = await request("/api/models/train", { method: "POST" });
      const [experiments, models] = await Promise.all([request("/api/experiments"), request("/api/models")]);
      setData((current) => ({ ...current, "Forecast lab": experiments, models }));
      notify(result.message);
    } catch (e) { notify((e as Error).message); }
  }
  async function activateModel(version: string) {
    try {
      const result = await request(`/api/models/${version}/activate`, { method: "POST" });
      const [experiments, models] = await Promise.all([request("/api/experiments"), request("/api/models")]);
      setData((current) => ({ ...current, "Forecast lab": experiments, models }));
      setRefresh((x) => x + 1);
      notify(result.message);
    } catch (e) { notify((e as Error).message); }
  }
  async function download(name: string) {
    try { const blob = await request(`/api/exports/${name}`); const url = URL.createObjectURL(blob); const a = document.createElement("a"); a.href = url; a.download = `${name}.csv`; a.click(); URL.revokeObjectURL(url); }
    catch (e) { notify((e as Error).message); }
  }

  if (!token || !user) return <main className="login-shell"><div className="login-art"><div className="brand brand-light"><span className="brand-icon"><Utensils size={21}/></span> plateful</div><div className="art-copy"><span className="eyebrow">A little less waste. A lot more good.</span><h1>Make every<br/>meal count.</h1><p>Thoughtful forecasting for a canteen that feeds its community — without feeding the bin.</p><div className="login-art-stats"><div><strong>9</strong><small>menu favorites</small></div><div><strong>6 weeks</strong><small>seeded example data</small></div></div></div><div className="art-orbit orbit-one"/><div className="art-orbit orbit-two"/></div><section className="login-panel"><div className="mobile-brand brand"><span className="brand-icon"><Utensils size={21}/></span> plateful</div><div className="login-card"><span className="eyebrow">CAMPUS CANTEEN PLANNER</span><h2>{loginMode === "login" ? "Welcome back" : "Create an account"}</h2><p className="muted">{loginMode === "login" ? "Sign in to see tomorrow's prep plan." : "New accounts start with staff access."}</p><form onSubmit={signIn} className="stack"><label>Username<input value={auth.username} onChange={(e) => setAuth({ ...auth, username: e.target.value })} autoComplete="username" required/></label><label>Password<input type="password" value={auth.password} onChange={(e) => setAuth({ ...auth, password: e.target.value })} autoComplete={loginMode === "login" ? "current-password" : "new-password"} required minLength={8}/></label><button className="button primary wide">{loginMode === "login" ? "Sign in" : "Register"}<ChevronDown size={16}/></button></form><p className="login-switch">{loginMode === "login" ? "New here?" : "Already have an account?"} <button className="link-button" onClick={() => setLoginMode(loginMode === "login" ? "register" : "login")}>{loginMode === "login" ? "Create an account" : "Sign in"}</button></p><div className="demo-hint"><strong>Demo manager</strong><span>manager / canteen123</span></div></div><p className="login-foot">A clear view of demand. A kinder footprint.</p></section>{toast && <Toast message={toast} onClose={() => setToast("")}/>}</main>;

  const visibleNav = user.role === "manager" ? nav : nav.filter((item) => item.name === "Daily log");
  const grouped = ["Workspace", "Insights", "Manage"];
  return <div className="app-shell">
    <aside className={`sidebar ${sidebar ? "sidebar-open" : ""}`}><div className="brand"><span className="brand-icon"><Utensils size={21}/></span> plateful <button className="close-sidebar icon-button" onClick={() => setSidebar(false)}><X size={18}/></button></div><div className="workspace-switch"><span className="workspace-avatar">N</span><span><strong>North Campus</strong><small>Dining services</small></span><ChevronDown size={15}/></div><nav>{grouped.map((group) => <div className="nav-group" key={group}>{visibleNav.some((item) => item.group === group) && <span className="nav-label">{group}</span>}{visibleNav.filter((item) => item.group === group).map(({ name, icon: Icon }) => <button key={name} className={`nav-item ${page === name ? "active" : ""}`} onClick={() => { setPage(name); setSidebar(false); }}><Icon size={17}/><span>{name}</span>{name === "Reconciliation" && data.Overview?.alerts > 0 && <span className="nav-badge">{data.Overview.alerts}</span>}</button>)}</div>)}</nav><div className="sidebar-bottom">{user.role === "manager" && <div className="model-mini"><span className="status-dot"/><span><strong>Model active</strong><small>{data.Overview?.model_version || "baseline-v1"}</small></span></div>}<button className="nav-item" onClick={logout}><LogOut size={17}/><span>Sign out</span></button></div></aside>
    {sidebar && <button className="mobile-scrim" onClick={() => setSidebar(false)} aria-label="Close menu"/>}
    <main className="main-area"><header className="topbar"><div className="top-left"><button className="mobile-menu icon-button" onClick={() => setSidebar(true)}><MenuIcon size={20}/></button><span className="breadcrumb">North Campus <span>/</span> <strong>{page}</strong></span></div><div className="top-actions"><span className="today-label">{new Date().toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short" })}</span><button className="icon-button theme-toggle" title="Toggle color theme" onClick={() => setDark(!dark)}>{dark ? <Sun size={18}/> : <Moon size={18}/>}</button><span className="avatar">{(user.username || "M")[0].toUpperCase()}</span></div></header>
      <div className="content"><div className="page-heading"><div><span className="eyebrow">{page === "Overview" ? "TUESDAY · LUNCH SERVICE" : "CANTEEN OPERATIONS"}</span><h1>{page === "Overview" ? "Good morning, " + (user.username || "Manager") : page}</h1><p>{pageDescription(page)}</p></div>{page === "Overview" && <button className="button primary" onClick={() => setPage("Recommendations")}><CookingPot size={17}/> View prep plan</button>}</div>
        {busy && !data[page] ? <div className="loading-card"><span className="spinner"/> Loading your canteen data…</div> : null}
        {page === "Overview" && <Overview data={data.Overview} recommendations={currentItems} chartData={chartData} navigate={setPage}/>}
        {page === "Recommendations" && <Recommendations rows={currentItems} role={user.role} onSave={saveOverride} overrideReason={overrideReason} setOverrideReason={setOverrideReason} overrideQty={overrideQty} setOverrideQty={setOverrideQty}/>}
        {page === "Daily log" && <DailyLog rows={data["Daily log"] || []} items={items} form={logForm} setForm={setLogForm} role={user.role} replaceSynthetic={replaceSynthetic} setReplaceSynthetic={setReplaceSynthetic} onSubmit={submitLog} onUpload={uploadCsv} onDownload={download}/>}
        {page === "Reconciliation" && <Reconciliation result={data.Reconciliation} onExplain={async (id: number, explanation: string) => { try { await request(`/api/logs/${id}/explanation`, { method: "PUT", body: JSON.stringify({ explanation }) }); notify("Explanation saved."); } catch (e) { notify((e as Error).message); } }}/>}
        {page === "Censoring" && <Censoring rows={data.Censoring || []} onCompare={async () => { try { const result = await request("/api/censoring?aware=false"); setData((d) => ({ ...d, uncensored: result })); } catch (e) { notify((e as Error).message); } } } alternative={data.uncensored}/>}
        {page === "Events" && <Events events={data.Events || []} form={eventForm} setForm={setEventForm} role={user.role} editingId={editingEventId} onEdit={(event: AnyRow) => { setEditingEventId(event.id); setEventForm({ event_date: event.event_date, name: event.name, reason: event.reason, status: event.status }); }} onSave={async (event: AnyRow) => { try { await request(editingEventId ? `/api/events/${editingEventId}` : "/api/events", { method: editingEventId ? "PUT" : "POST", body: JSON.stringify(event) }); notify(editingEventId ? "Calendar event updated." : "Calendar event added."); setEditingEventId(null); setRefresh((x) => x + 1); } catch (e) { notify((e as Error).message); } }} onCancelEdit={() => { setEditingEventId(null); setEventForm({ event_date: new Date(Date.now() + 86400000).toISOString().slice(0, 10), name: "", reason: "", status: "planned" }); }} onCancel={async (id: number) => { try { await request(`/api/events/${id}`, { method: "DELETE" }); notify("Event cancelled; audit history retained."); setRefresh((x) => x + 1); } catch (e) { notify((e as Error).message); } }}/>}
        {page === "EDA" && <EDA data={data.EDA} notify={notify}/>}
        {page === "Forecast lab" && <ForecastLab data={data["Forecast lab"]} models={data.models || []} role={user.role} onTrain={trainModel} onActivate={activateModel}/>}
        {page === "Simulator" && <Simulator data={data.Simulator}/>}
        {page === "What-if" && <WhatIf items={items} scenario={scenario} setScenario={setScenario} onPreview={previewScenario} onRun={runScenario} result={scenarioPreview || scenarioOutput} evidence={data["What-if"] || []}/>}
        {page === "Traceability" && <Traceability data={data.Traceability} onRun={runTests} output={data.testOutput}/>}
        {page === "Reports" && <Reports onDownload={download}/>}
        {page === "Settings" && <Settings items={items} role={user.role} request={request} notify={notify}/>}
      </div>
      <footer className="app-footer"><span>Plateful · Planning with care</span><span>Data includes labeled synthetic examples</span></footer>
    </main>
    {toast && <Toast message={toast} onClose={() => setToast("")}/>}
    <nav className="bottom-nav">{visibleNav.map(({ name, icon: Icon }) => <button key={name} className={page === name ? "selected" : ""} onClick={() => setPage(name)}><Icon size={19}/><span>{name === "Recommendations" ? "Plan" : name === "Daily log" ? "Log" : name}</span></button>)}{user.role === "manager" && <button onClick={() => setSidebar(true)}><MenuIcon size={19}/><span>More</span></button>}</nav>
  </div>;
}

function pageDescription(page: Page) {
  const copy: Partial<Record<Page, string>> = { Overview: "Here’s a calm, clear start to the next service.", Recommendations: "A practical prep plan, with uncertainty and costs in view.", "Daily log": "Record what was prepared, sold and left over.", Reconciliation: "Keep a transparent record of every unit.", Censoring: "Sell-outs are lower bounds on demand — not demand itself.", Events: "Plan for campus events, closures and unusual demand.", EDA: "Get to know the shape and quality of your data.", "Forecast lab": "Compare simple, time-aware models before relying on them.", Simulator: "See how different prep policies perform on recent services.", "What-if": "Change an assumption and see how the recommendation responds.", Traceability: "Follow each requirement to its test evidence.", Reports: "Take your operational data with you.", Settings: "Review costs, account access and data assumptions." };
  return copy[page] || "";
}

function Card({ children, className = "" }: { children: React.ReactNode; className?: string }) { return <section className={`card ${className}`}>{children}</section>; }
function SectionTitle({ title, note, action }: { title: string; note?: string; action?: React.ReactNode }) { return <div className="section-title"><div><h2>{title}</h2>{note && <p>{note}</p>}</div>{action}</div>; }
function Overview({ data, recommendations, chartData, navigate }: AnyRow) {
  if (!data) return <EmptyState text="Your canteen overview is on its way." />;
  return <><div className="kpi-grid"><Kpi title="Leftover rate" value={`${data.waste_percent}%`} note="unsold units incl. disposal / prep" icon={Utensils} trend="Track the trend" tone="orange"/><Kpi title="Censored rows" value={`${data.stockout_rate}%`} note="zero-leftover or recorded stock-out" icon={Activity} trend="Sales are lower bounds" tone="blue"/><Kpi title="Waste at cost" value={money(data.waste_cost)} note="historical waste × current cost sheet" icon={ArrowDownToLine} trend="Assumptions in Settings" tone="green"/><Kpi title="Ledger alerts" value={data.alerts} note="entries need a second look" icon={AlertTriangle} trend={data.alerts ? "Review ledger" : "All clear"} tone="purple"/></div><div className="overview-grid"><Card className="chart-card"><SectionTitle title="Service activity" note="Units sold across recent services"/><div className="chart-wrap">{chartData?.length ? <ResponsiveContainer width="100%" height="100%"><AreaChart data={chartData}><defs><linearGradient id="salesFill" x1="0" x2="0" y1="0" y2="1"><stop offset="0%" stopColor="#16765b" stopOpacity={0.19}/><stop offset="100%" stopColor="#16765b" stopOpacity={0}/></linearGradient></defs><CartesianGrid strokeDasharray="3 4" vertical={false} stroke="var(--line)"/><XAxis dataKey="date" tickLine={false} axisLine={false} tick={{ fill: "var(--muted)", fontSize: 11 }}/><YAxis tickLine={false} axisLine={false} tick={{ fill: "var(--muted)", fontSize: 11 }}/><Tooltip/><Area type="monotone" dataKey="sold" stroke="#16765b" fill="url(#salesFill)" strokeWidth={2.5}/></AreaChart></ResponsiveContainer> : <EmptyState text="Add a few daily logs to see service trends."/>}</div></Card><Card className="alerts-card"><SectionTitle title="Worth a look" note="Small checks that make forecasts better"/><div className="alert-item"><span className="alert-icon yellow"><AlertTriangle size={17}/></span><div><strong>{data.alerts ? `${data.alerts} reconciliation gaps` : "Reconciliation is up to date"}</strong><p>Prepared should equal sold + leftover + disposal.</p></div><button className="text-arrow" onClick={() => navigate("Reconciliation")}>Review <span>→</span></button></div><div className="alert-item"><span className="alert-icon green"><Activity size={17}/></span><div><strong>Sell-outs are demand signals</strong><p>Sales on stock-out days are treated as lower bounds.</p></div><button className="text-arrow" onClick={() => navigate("Censoring")}>Explore <span>→</span></button></div><div className="alert-item"><span className="alert-icon blue"><CalendarDays size={17}/></span><div><strong>Make tomorrow count</strong><p>Check campus events before confirming prep.</p></div><button className="text-arrow" onClick={() => navigate("Events")}>Calendar <span>→</span></button></div></Card></div><Card className="recommend-preview"><SectionTitle title="Tomorrow’s first look" note="A starting point, not a promise." action={<button className="button secondary small" onClick={() => navigate("Recommendations")}>Full prep plan <span>→</span></button>}/><div className="mini-recs">{(recommendations || []).slice(0, 4).map((r: AnyRow) => <div className="mini-rec" key={r.item_id}><span className="food-avatar">{r.item.slice(0, 1)}</span><div className="mini-rec-name"><strong>{r.item}</strong><small>Forecast {r.point} · 80% range {r.lower80}–{r.upper80}</small></div><strong className="qty">{r.recommended_quantity}<small> portions</small></strong></div>)}</div></Card></>;
}
function Kpi({ title, value, note, icon: Icon, trend, tone }: AnyRow) { return <Card className={`kpi-card tone-${tone}`}><div className="kpi-top"><span>{title}</span><span className="kpi-icon"><Icon size={17}/></span></div><strong className="kpi-value">{value}</strong><span className="kpi-note">{note}</span><span className="kpi-trend">{trend}</span></Card>; }
function Recommendations({ rows, role, onSave, overrideReason, setOverrideReason, overrideQty, setOverrideQty }: AnyRow) {
  return <><div className="notice-banner"><span className="notice-icon"><ShieldCheck size={18}/></span><div><strong>A guide for a human decision</strong><p>This tool makes no automated food-safety judgments. Check shelf life and local food-handling guidance before service.</p></div></div><Card><SectionTitle title="Next service quantities" note="Point forecast, prediction range and estimated cost trade-off." action={<span className="badge badge-green">● &nbsp;{rows?.[0]?.model_version || "baseline-v1"}</span>}/>{rows?.length ? <div className="table-scroll"><table><thead><tr><th>Menu item</th><th>Forecast · 80% range</th><th>95% range</th><th>Waste cost*</th><th>Lost-sales cost*</th><th>Prep quantity</th><th>Cost assumptions · next service</th></tr></thead><tbody>{rows.map((r: AnyRow) => <tr key={r.item_id}><td><span className="item-cell"><span className="food-avatar">{r.item.slice(0, 1)}</span><strong>{r.item}</strong></span>{r.service_closed && <span className="table-sub">Campus closure · no prep</span>}</td><td><strong>{r.point}</strong><span className="table-sub"> {r.lower80}–{r.upper80}</span></td><td>{r.lower95}–{r.upper95}</td><td>{money(r.expected_waste_cost)}</td><td>{money(r.expected_lost_sales_cost)}</td><td><span className="qty-pill">{r.recommended_quantity} portions</span></td><td><span className="table-sub">Waste {money(r.assumptions.waste_cost)} / unit · Shortage {money(r.assumptions.shortage_penalty)} / unit</span><span className="table-sub">Shelf life {r.assumptions.shelf_life_hours}h · Max {r.assumptions.max_prep}</span></td></tr>)}</tbody></table></div> : <EmptyState text="No forecast yet. Add daily logs to create a recommendation."/>}<p className="table-foot">*Illustrative per-service estimates. Every row uses the current item cost sheet, shelf-life setting and max-prep cap.</p></Card><Card className="override-card"><SectionTitle title="Manager override" note="If context changes the call, record the reason so the next forecast can learn."/><div className="override-list">{(rows || []).map((r: AnyRow) => <div className="override-row" key={r.item_id}><strong>{r.item}</strong><input aria-label={`Quantity for ${r.item}`} type="number" min="0" max={r.assumptions.max_prep} value={overrideQty[r.item_id] ?? r.recommended_quantity} onChange={(e) => setOverrideQty({ ...overrideQty, [r.item_id]: Number(e.target.value) })} disabled={role !== "manager"}/><input aria-label={`Reason for ${r.item}`} placeholder="Reason required for a change" value={overrideReason[r.item_id] || ""} onChange={(e) => setOverrideReason({ ...overrideReason, [r.item_id]: e.target.value })} disabled={role !== "manager"}/><button className="button secondary small" disabled={role !== "manager"} onClick={() => onSave(r)}>Save choice</button></div>)}</div>{role !== "manager" && <p className="table-foot">Only managers can override the model recommendation.</p>}</Card></>;
}
function DailyLog({ rows, items, form, setForm, role, replaceSynthetic, setReplaceSynthetic, onSubmit, onUpload, onDownload }: AnyRow) {
  return <div className="two-column"><Card><SectionTitle title="Add a service record" note="Every entry is kept in the raw log and validated into the cleaned table."/><form className="form-grid" onSubmit={onSubmit}><label>Service date<input type="date" value={form.service_date} onChange={(e) => setForm({ ...form, service_date: e.target.value })} required/></label><label>Meal slot<select value={form.meal_slot} onChange={(e) => setForm({ ...form, meal_slot: e.target.value })}><option>lunch</option><option>breakfast</option><option>dinner</option></select></label><label>Menu item<select value={form.item_id} onChange={(e) => setForm({ ...form, item_id: Number(e.target.value) })}>{(items || []).map((i: AnyRow) => <option value={i.id} key={i.id}>{i.name}</option>)}</select></label><label>Units prepared<input type="number" min="0" value={form.units_prepared} onChange={(e) => setForm({ ...form, units_prepared: Number(e.target.value) })}/></label><label>Units sold<input type="number" min="0" value={form.units_sold} onChange={(e) => setForm({ ...form, units_sold: Number(e.target.value) })}/></label><label>Leftover units<input type="number" min="0" value={form.leftover_units} onChange={(e) => setForm({ ...form, leftover_units: Number(e.target.value) })}/></label><label>Documented disposal<input type="number" min="0" value={form.disposal_units} onChange={(e) => setForm({ ...form, disposal_units: Number(e.target.value) })}/></label><label>Price band<select value={form.price_band} onChange={(e) => setForm({ ...form, price_band: e.target.value })}><option>regular</option><option>discount</option><option>special</option></select></label><label>Day type<select value={form.day_type} onChange={(e) => setForm({ ...form, day_type: e.target.value })}><option>weekday</option><option>weekend</option><option>closure</option><option>unusual</option></select></label><label className="check-label"><input type="checkbox" checked={form.event_flag} onChange={(e) => setForm({ ...form, event_flag: e.target.checked })}/> Campus event day</label><label className="check-label"><input type="checkbox" checked={form.stockout_flag} onChange={(e) => setForm({ ...form, stockout_flag: e.target.checked })}/> Recorded stock-out</label>{form.stockout_flag && <label>Stock-out time<input type="time" value={form.stockout_time} onChange={(e) => setForm({ ...form, stockout_time: e.target.value })}/></label>}<label className="wide-field">Notes<textarea rows={2} value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })}/></label><button className="button primary form-submit"><Plus size={16}/> Save daily record</button></form></Card><div className="stack"><Card className="upload-card"><span className="upload-icon"><Upload size={19}/></span><h3>Bring in a canteen CSV</h3><p>Required: service_date, meal_slot, item_id, units_prepared, units_sold, leftover_units, price_band, event_flag, day_type. Stock-out, disposal and notes are optional.</p>{role === "manager" && <label className="check-label replace-check"><input type="checkbox" checked={replaceSynthetic} onChange={(e) => setReplaceSynthetic(e.target.checked)}/> Replace synthetic data in active analysis</label>}<label className="button secondary file-button">Choose CSV<input type="file" accept=".csv,text/csv" onChange={(e) => { onUpload(e.target.files?.[0]); e.target.value = ""; }}/></label>{role === "manager" && <button className="link-button manifest-link" onClick={() => onDownload("manifest")}>Download data source manifest</button>}</Card><Card><SectionTitle title="Recent entries" note="Synthetic examples are labeled."/><div className="recent-list">{(rows || []).slice(0, 5).map((r: AnyRow) => <div className="recent-row" key={r.id}><span className="food-avatar">{r.item.slice(0, 1)}</span><div><strong>{r.item}</strong><small>{r.service_date} · {r.data_origin}</small></div><span>{r.units_sold} sold</span></div>)}</div></Card></div></div>;
}
function Reconciliation({ result, onExplain }: AnyRow) {
  const mismatches = (result?.rows || []).filter((x: AnyRow) => !x.matches);
  return <><div className="kpi-grid compact"><Kpi title="Entries checked" value={result?.rows?.length || 0} note="raw records" icon={ClipboardList} trend="Immutable raw history" tone="blue"/><Kpi title="Mismatches" value={result?.mismatches || 0} note="gap after documented disposal" icon={AlertTriangle} trend={mismatches.length ? "Explanation recommended" : "All balanced"} tone={mismatches.length ? "orange" : "green"}/></div><Card><SectionTitle title="Inventory ledger" note="Prepared = sold + leftover + documented disposal. Gaps remain visible and explainable." action={<span className="badge">FR-01</span>}/><div className="table-scroll"><table><thead><tr><th>Date / item</th><th>Prepared</th><th>Sold</th><th>Leftover</th><th>Disposal</th><th>Gap</th><th>Explanation</th></tr></thead><tbody>{(result?.rows || []).slice(0, 30).map((r: AnyRow) => <tr key={r.id}><td><strong>{r.item}</strong><span className="table-sub">{r.service_date}</span></td><td>{r.units_prepared}</td><td>{r.units_sold}</td><td>{r.leftover_units}</td><td>{r.disposal_units}</td><td><span className={`status ${r.matches ? "pass" : "warn"}`}>{r.gap}</span></td><td><input className="explain-input" defaultValue={r.explanation} placeholder="Add a note…" onBlur={(e) => !r.matches && e.target.value !== r.explanation && onExplain(r.id, e.target.value)}/></td></tr>)}</tbody></table></div><p className="table-foot">Showing latest 30 entries · <a href={`${API}/api/exports/ledger`} className="inline-link">Export reconciled ledger CSV</a></p></Card></>;
}
function Censoring({ rows, onCompare, alternative }: AnyRow) { return <><div className="notice-banner warning"><span className="notice-icon"><AlertTriangle size={18}/></span><div><strong>A sell-out is a censored observation</strong><p>Recorded sales are only a lower bound when stock reaches zero. The baseline uses a conservative, explicit 15% uplift — compare with days excluded.</p></div><button className="button secondary small" onClick={onCompare}>Compare excluding sell-outs</button></div><Card><SectionTitle title="Censored demand records" note={`${rows.length} days with zero leftovers or a recorded stock-out.`}/><div className="table-scroll"><table><thead><tr><th>Service date</th><th>Item</th><th>Observed sales · lower bound</th><th>Demand estimate</th><th>Handling</th></tr></thead><tbody>{rows.slice(0, 40).map((r: AnyRow, i: number) => <tr key={i}><td>{r.date}</td><td>{r.item}</td><td><strong>{r.sales_lower_bound}</strong></td><td>{r.estimated_demand}</td><td><span className="badge badge-orange">{r.handling}</span></td></tr>)}</tbody></table></div>{alternative && <p className="table-foot">The exclusion comparison omits these {alternative.length} censored observations from demand fitting; their recorded sales remain lower bounds.</p>}</Card></>; }
function Events({ events, form, setForm, role, editingId, onEdit, onSave, onCancelEdit, onCancel }: AnyRow) { return <div className="two-column"><Card><SectionTitle title="Event calendar" note="Plan events, closures and unusual demand with a reason."/><div className="event-list">{events.length ? events.map((e: AnyRow) => <div className="event-row" key={e.id}><span className="calendar-date"><strong>{new Date(`${e.event_date}T12:00:00`).getDate()}</strong><small>{new Date(`${e.event_date}T12:00:00`).toLocaleDateString("en", { month: "short" })}</small></span><div><strong>{e.name}</strong><small>{e.event_date} · {e.reason || "No notes"} </small></div><span className={`badge ${e.status === "cancelled" ? "badge-gray" : "badge-green"}`}>{e.status}</span>{e.status !== "cancelled" && role === "manager" && <><button className="button secondary small" onClick={() => onEdit(e)}>Edit</button><button className="icon-button" title="Cancel event" onClick={() => onCancel(e.id)}><X size={16}/></button></>}</div>) : <EmptyState text="No campus events are on the calendar."/>}</div></Card><Card><SectionTitle title={editingId ? "Edit calendar entry" : "Add an unusual day"} note="Include a short reason so future teams understand the context."/><form className="stack" onSubmit={(e) => { e.preventDefault(); onSave(form); }}><label>Date<input type="date" value={form.event_date} onChange={(e) => setForm({ ...form, event_date: e.target.value })} required/></label><label>Event or unusual day<input placeholder="e.g. Open day, campus closure" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required/></label><label>Type<select value={form.status} onChange={(e) => setForm({ ...form, status: e.target.value })}><option value="planned">Campus event</option><option value="closure">Closure day</option><option value="unusual">Unusual demand</option></select></label><label>Reason / demand context<textarea rows={3} required={form.status === "closure" || form.status === "unusual"} placeholder="Why might demand be different?" value={form.reason} onChange={(e) => setForm({ ...form, reason: e.target.value })}/></label><div className="form-actions"><button className="button primary" disabled={role !== "manager"}><Plus size={16}/>{editingId ? "Save changes" : "Add to calendar"}</button>{editingId && <button type="button" className="button secondary" onClick={onCancelEdit}>Stop editing</button>}</div>{role !== "manager" && <small className="muted">Manager access is needed to edit events.</small>}</form></Card></div>; }
function downloadChartPng(id: string, filename: string, notify: (message: string) => void) {
  const svg = document.querySelector<SVGSVGElement>(`#${id} svg`);
  if (!svg) { notify("The chart is not ready to export yet."); return; }
  const bounds = svg.getBoundingClientRect();
  const clone = svg.cloneNode(true) as SVGSVGElement;
  clone.setAttribute("xmlns", "http://www.w3.org/2000/svg");
  clone.setAttribute("width", String(Math.ceil(bounds.width)));
  clone.setAttribute("height", String(Math.ceil(bounds.height)));
  const source = new XMLSerializer().serializeToString(clone);
  const imageUrl = URL.createObjectURL(new Blob([source], { type: "image/svg+xml;charset=utf-8" }));
  const image = new Image();
  image.onerror = () => { URL.revokeObjectURL(imageUrl); notify("Could not export this chart as a PNG."); };
  image.onload = () => {
    const canvas = document.createElement("canvas");
    canvas.width = Math.ceil(bounds.width * devicePixelRatio);
    canvas.height = Math.ceil(bounds.height * devicePixelRatio);
    const context = canvas.getContext("2d");
    if (!context) { URL.revokeObjectURL(imageUrl); notify("PNG export is unavailable in this browser."); return; }
    context.scale(devicePixelRatio, devicePixelRatio);
    context.fillStyle = getComputedStyle(document.body).backgroundColor || "#ffffff";
    context.fillRect(0, 0, bounds.width, bounds.height);
    context.drawImage(image, 0, 0, bounds.width, bounds.height);
    canvas.toBlob((blob) => {
      URL.revokeObjectURL(imageUrl);
      if (!blob) { notify("Could not export this chart as a PNG."); return; }
      const link = document.createElement("a");
      link.href = URL.createObjectURL(blob);
      link.download = filename;
      link.click();
      URL.revokeObjectURL(link.href);
    }, "image/png");
  };
  image.src = imageUrl;
}
function EDA({ data, notify }: AnyRow) {
  if (!data) return <EmptyState text="Loading exploration…"/>;
  const pngAction = (id: string, filename: string) => <button className="button secondary small" onClick={() => downloadChartPng(id, filename, notify)}><Download size={14}/> PNG</button>;
  return <><div className="kpi-grid compact"><Kpi title="Records" value={data.row_count} note="service-item entries" icon={ClipboardList} trend="Time ordered" tone="blue"/><Kpi title="Missing values" value={data.missing_values} note="required fields" icon={Check} trend="Validated on entry" tone="green"/><Kpi title="Potential outliers" value={data.outliers} note="sales above 100 units" icon={Activity} trend="Review context" tone="orange"/></div>
    <div className="two-column"><Card><SectionTitle title="Daily unit sales" note="Time ordering is preserved." action={pngAction("eda-daily", "daily-sales.png")}/><div className="chart-wrap chart-medium" id="eda-daily"><ResponsiveContainer width="100%" height="100%"><AreaChart data={data.daily_sales}><CartesianGrid strokeDasharray="3 4" vertical={false} stroke="var(--line)"/><XAxis dataKey="date" hide/><YAxis tickLine={false} axisLine={false}/><Tooltip/><Area type="monotone" dataKey="sales" name="Units sold" stroke="#16765b" fill="#e1f1e8"/></AreaChart></ResponsiveContainer></div></Card>
    <Card><SectionTitle title="Sales by menu item" note="Aggregated across the sample period." action={pngAction("eda-items", "item-sales.png")}/><div className="chart-wrap chart-medium" id="eda-items"><ResponsiveContainer width="100%" height="100%"><BarChart data={data.item_sales} layout="vertical"><CartesianGrid strokeDasharray="3 4" horizontal={false} stroke="var(--line)"/><XAxis type="number" name="Units sold" hide/><YAxis type="category" dataKey="item" width={95} tick={{ fontSize: 11 }} axisLine={false} tickLine={false}/><Tooltip/><Bar dataKey="sales" name="Units sold" fill="#16765b" radius={[0, 5, 5, 0]}/></BarChart></ResponsiveContainer></div></Card></div>
    <div className="two-column"><Card><SectionTitle title="Sales distribution" note="Rows by observed sales range." action={pngAction("eda-distribution", "sales-distribution.png")}/><div className="chart-wrap chart-medium" id="eda-distribution"><ResponsiveContainer width="100%" height="100%"><BarChart data={data.sales_distribution}><CartesianGrid strokeDasharray="3 4" vertical={false} stroke="var(--line)"/><XAxis dataKey="range" tick={{ fontSize: 10 }}/><YAxis allowDecimals={false}/><Tooltip/><Bar dataKey="rows" name="Log rows" fill="#66a889" radius={[5, 5, 0, 0]}/></BarChart></ResponsiveContainer></div><p className="table-foot">Day-type groups: {data.grouped_by_day_type.map((x: AnyRow) => `${x.group} ${x.sales}`).join(" · ") || "none"}<br/>Meal-slot groups: {data.grouped_by_meal_slot.map((x: AnyRow) => `${x.group} ${x.sales}`).join(" · ") || "none"}</p></Card>
    <Card><SectionTitle title="Leakage-risk checklist" note="Review before interpreting model metrics."/><div className="checklist">{data.leakage_checklist.map((x: string) => <div key={x}><Check size={16}/>{x}</div>)}</div><p className="muted small-copy">A stock-out's sales are a lower bound, not a fully observed demand value.</p></Card></div></>;
}
function ForecastLab({ data, models, role, onTrain, onActivate }: AnyRow) { return <><div className="notice-banner"><span className="notice-icon"><FlaskConical size={18}/></span><div><strong>Chronological model evaluation</strong><p>Models train on earlier service dates, compare on a later validation period, then report a final holdout. Sell-out days remain labeled as censored lower bounds.</p></div>{role === "manager" && <button className="button secondary small" onClick={onTrain}>Run experiments</button>}</div><Card><SectionTitle title="Experiment journal" note="Version, settings and holdout metrics."/><div className="table-scroll"><table><thead><tr><th>Candidate</th><th>Validation</th><th>MAE</th><th>RMSE</th><th>WAPE</th><th>Bias</th><th>Interval coverage</th><th>Version / action</th></tr></thead><tbody>{(data || []).map((r: AnyRow, i: number) => <tr key={`${r.version}-${r.name}-${i}`}><td><strong>{r.name}</strong></td><td>{r.validation || "—"}</td><td>{r.MAE ?? "—"}</td><td>{r.RMSE ?? "—"}</td><td>{r.WAPE ?? "—"}</td><td>{r.bias ?? "—"}</td><td>{r.interval_coverage == null ? "—" : `${Math.round(r.interval_coverage * 100)}%`}</td><td><span className={`badge ${r.status === "active" ? "badge-green" : ""}`}>{r.status} · {r.version}</span>{role === "manager" && r.status !== "active" && r.is_candidate_model && <button className="text-arrow" onClick={() => onActivate(r.version)}>Activate</button>}</td></tr>)}</tbody></table></div>{models?.length > 0 && <p className="table-foot">Saved versions: {models.map((model: AnyRow) => `${model.version}${model.active ? " (active)" : ""}`).join(" · ")}</p>}<p className="table-foot">Seed 42 · Time-ordered splits · Holdout errors and per-item MAE are available in the saved experiment metrics.</p></Card><Card><SectionTitle title="Model behavior" note="Active model version changes on Recommendations after activation."/><div className="checklist"><div><Check size={16}/> Baselines: same-weekday last week and rolling means (7 / 14 days).</div><div><Check size={16}/> ML candidates: Ridge, Poisson, Gradient Boosting and q80 Quantile Gradient Boosting.</div><div><Check size={16}/> Holdout split remains untouched during candidate selection.</div></div></Card></>; }
function Simulator({ data }: AnyRow) { if (!data) return <EmptyState text="Loading simulation…"/>; const aggregates = Object.entries((data.results || []).reduce((acc: AnyRow, r: AnyRow) => { const x = acc[r.policy] || { policy: r.policy, cost: 0, waste: 0, lost: 0, service: 0, count: 0 }; x.cost += r.total_cost; x.waste += r.waste_units; x.lost += r.lost_sales_units; x.service += r.service_level; x.count++; acc[r.policy] = x; return acc; }, {})).map(([, r]: any) => r); return <><div className="notice-banner"><span className="notice-icon"><Activity size={18}/></span><div><strong>Backtest assumptions</strong><p>{data.assumptions}</p></div></div><Card><SectionTitle title="Policy comparison" note="Recent 14 service days · costs use the current item assumptions."/><div className="table-scroll"><table><thead><tr><th>Policy</th><th>Total cost</th><th>Waste units</th><th>Lost sales</th><th>Service level</th></tr></thead><tbody>{aggregates.map((r: AnyRow) => <tr key={r.policy}><td><strong>{r.policy}</strong></td><td>{money(r.cost)}</td><td>{r.waste}</td><td>{r.lost}</td><td>{(r.service / r.count * 100).toFixed(1)}%</td></tr>)}</tbody></table></div><p className="table-foot">The simulation estimates trade-offs; it is not a guarantee of future demand or safety.</p></Card><Card><SectionTitle title="Per-item results" note="Full detail, with each item and policy kept separate."/><div className="table-scroll"><table><thead><tr><th>Item</th><th>Policy</th><th>Total cost</th><th>Waste</th><th>Lost sales</th><th>Service level</th><th>Horizon</th></tr></thead><tbody>{(data.results || []).slice(0, 45).map((r: AnyRow, i: number) => <tr key={i}><td>{r.item}</td><td>{r.policy}</td><td>{money(r.total_cost)}</td><td>{r.waste_units}</td><td>{r.lost_sales_units}</td><td>{(r.service_level * 100).toFixed(0)}%</td><td>{r.horizon}</td></tr>)}</tbody></table></div></Card></>; }
function WhatIf({ items, scenario, setScenario, onPreview, onRun, result, evidence }: AnyRow) {
  const timer = useRef<number | undefined>(undefined);
  const update = (patch: AnyRow) => {
    const next = { ...scenario, ...patch };
    setScenario(next);
    onPreview(null);
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => onPreview(next), 220);
  };
  useEffect(() => () => window.clearTimeout(timer.current), []);
  return <div className="two-column"><Card><SectionTitle title="Change the assumptions" note="Prep quantity and cost trade-offs update live; save only the scenarios you want to keep."/><form className="stack scenario-form" onSubmit={onRun}><label>Menu item<select value={scenario.item_id} onChange={(e) => update({ item_id: Number(e.target.value) })}>{items.map((i: AnyRow) => <option value={i.id} key={i.id}>{i.name}</option>)}</select></label><label>Shortage penalty <strong>{money(scenario.shortage_penalty)}</strong><input type="range" min="0" max="15" step="0.5" value={scenario.shortage_penalty} onChange={(e) => update({ shortage_penalty: Number(e.target.value) })}/><span className="range-hint"><span>Lower shortage cost</span><span>Higher shortage cost</span></span></label><label>Shelf life (hours) <strong>{scenario.shelf_life_hours}h</strong><input type="range" min="1" max="24" step="1" value={scenario.shelf_life_hours} onChange={(e) => update({ shelf_life_hours: Number(e.target.value) })}/><span className="range-hint"><span>Shorter</span><span>Longer</span></span></label><label className="check-label"><input type="checkbox" checked={scenario.event_cancelled} onChange={(e) => update({ event_cancelled: e.target.checked })}/> Cancel planned event</label><button className="button primary"><Activity size={16}/> Save scenario evidence</button><small className="muted">Live previews are not saved. Evidence includes inputs, outputs and the timestamp.</small></form>{result && <div className="scenario-result"><div className="result-quantities"><div><small>Before</small><strong>{result.outputs.before_quantity}</strong></div><span>→</span><div><small>After</small><strong>{result.outputs.after_quantity}</strong></div></div><p>Forecast point: {result.outputs.before_point} → {result.outputs.after_point} demand units.</p><p>Expected waste cost: {money(result.outputs.before_expected_waste_cost)} → {money(result.outputs.after_expected_waste_cost)}</p><p>Expected lost-sales cost: {money(result.outputs.before_expected_lost_sales_cost)} → {money(result.outputs.after_expected_lost_sales_cost)}</p><p>{result.outputs.stockout_demand_handling}</p><span className={`badge ${result.saved ? "badge-green" : ""}`}>{result.saved ? "Evidence saved" : "Live preview · not saved"}</span></div>}</Card><Card><SectionTitle title="Saved scenario evidence" note="Keep a history of what-if decisions."/><div className="evidence-list">{evidence.length ? evidence.slice(0, 8).map((e: AnyRow) => <div className="evidence-entry" key={e.id}><span className="status pass"><Check size={13}/></span><div><strong>{e.inputs.item_id ? items.find((i: AnyRow) => i.id === e.inputs.item_id)?.name : e.scenario}</strong><small>{new Date(e.created_at).toLocaleString()} · penalty {money(e.inputs.shortage_penalty)}</small><p>Prep: {e.outputs.before_quantity} → {e.outputs.after_quantity} · {e.outputs.stockout_demand_handling}</p></div></div>) : <EmptyState text="Saved scenario evidence will appear here."/>}</div><div className="acceptance-box"><strong>Acceptance scenarios</strong><ul><li>Sell-outs stay labeled as censored lower bounds.</li><li>Cancel a planned event to compare its prep effect.</li><li>Adjust penalty and shelf life live; save evidence.</li></ul></div></Card></div>;
}
function Traceability({ data, onRun, output }: AnyRow) { return <><Card><SectionTitle title="Requirement evidence" note={data?.latest_run ? `Latest run: ${new Date(data.latest_run).toLocaleString()}` : "Tests have not been run in this workspace yet."} action={<button className="button primary small" onClick={onRun}><Activity size={15}/> Run acceptance tests</button>}/><div className="table-scroll"><table><thead><tr><th>ID</th><th>Feature</th><th>Test evidence</th><th>Latest</th></tr></thead><tbody>{(data?.requirements || []).map((r: AnyRow) => <tr key={r.id}><td><span className="badge">{r.id}</span></td><td><strong>{r.feature}</strong></td><td><code>{r.test}</code></td><td>{r.latest === "pass" ? <span className="status pass"><Check size={13}/> pass</span> : <span className={`status ${r.latest === "fail" ? "warn" : ""}`}>{r.latest}</span>}</td></tr>)}</tbody></table></div></Card>{output && <Card><SectionTitle title="Latest pytest output" note={`Exit code ${output.exit_code}`}/><pre className="test-output">{output.output}</pre></Card>}</>; }
function Reports({ onDownload }: AnyRow) { const options = [["ledger", "Reconciled ledger", "Raw service rows with gaps, origin and explanations."], ["forecast", "Forecast recommendations", "Point estimates, ranges and next-service quantities."], ["holdout", "Holdout error examples", "Worst errors from the active model's holdout, if available."], ["costs", "Cost assumption sheet", "Versioned item costs and shelf-life constraints."], ["manifest", "Data source manifest", "Source, license and data-origin statement."]]; return <><Card><SectionTitle title="Exports" note="Download reviewable CSV data for your records."/><div className="report-grid">{options.map(([key, title, note]) => <div className="report-tile" key={key}><span className="report-icon"><FileText size={18}/></span><div><strong>{title}</strong><p>{note}</p></div><button className="icon-button" title={`Download ${title}`} onClick={() => onDownload(key)}><Download size={17}/></button></div>)}</div></Card><Card><SectionTitle title="Print-ready manager dashboard" note="Use your browser’s print dialog to save this overview as a PDF."/><button className="button secondary" onClick={() => window.print()}><Download size={16}/> Print / save as PDF</button></Card></>; }
function Settings({ items, role, request, notify }: AnyRow) { const [currentPassword, setCurrentPassword] = useState(""); const [password, setPassword] = useState(""); return <div className="two-column"><Card><SectionTitle title="Cost assumptions" note="Changes are versioned and used in future recommendations."/><div className="cost-list">{items.map((item: AnyRow) => <CostEditor key={item.id} item={item} role={role} request={request} notify={notify}/>)}</div></Card><div className="stack"><Card><SectionTitle title="Account" note={`Signed in as ${role}.`}/><form className="stack" onSubmit={async (e) => { e.preventDefault(); try { await request("/api/auth/change-password", { method: "POST", body: JSON.stringify({ current_password: currentPassword, new_password: password }) }); notify("Password updated."); setCurrentPassword(""); setPassword(""); } catch (err) { notify((err as Error).message); } }}><label>Current password<input type="password" autoComplete="current-password" value={currentPassword} onChange={(e) => setCurrentPassword(e.target.value)} required/></label><label>New password<input type="password" autoComplete="new-password" minLength={8} value={password} onChange={(e) => setPassword(e.target.value)} placeholder="At least 8 characters" required/></label><button className="button secondary">Change password</button></form></Card><Card><SectionTitle title="Data & transparency"/><p className="muted small-copy">Seed data is generated in-project and labeled synthetic. Never interpret it as observed sales. Imported real data must be authorized for your use.</p><p className="muted small-copy">Model: baseline-v1 · Training seed: 42 · No external AI service is used.</p><p className="muted small-copy">This tool makes no automated food-safety judgments.</p></Card></div></div>; }
function CostEditor({ item, role, request, notify }: AnyRow) {
  const [values, setValues] = useState(item);
  const [history, setHistory] = useState<AnyRow[] | null>(null);
  useEffect(() => setValues(item), [item]);
  return <><form className="cost-row" onSubmit={async (e) => {
    e.preventDefault();
    try {
      const { name, ...payload } = values;
      const result = await request(`/api/items/${item.id}/costs`, { method: "PUT", body: JSON.stringify({ ...payload, name }) });
      setValues({ ...values, cost_version: result.cost_version });
      setHistory(null);
      notify(`${item.name} cost sheet saved at version ${result.cost_version}.`);
    } catch (err) { notify((err as Error).message); }
  }}><div className="cost-item"><span className="food-avatar">{item.name.slice(0, 1)}</span><div><strong>{item.name}</strong><small>Cost sheet v{values.cost_version}</small></div></div>
    <label>Unit cost<input type="number" min="0" step="0.1" value={values.unit_cost} onChange={(e) => setValues({ ...values, unit_cost: Number(e.target.value) })}/></label>
    <label>Sell price<input type="number" min="0" step="0.1" value={values.selling_price} onChange={(e) => setValues({ ...values, selling_price: Number(e.target.value) })}/></label>
    <label>Shortage cost<input type="number" min="0" step="0.1" value={values.shortage_penalty} onChange={(e) => setValues({ ...values, shortage_penalty: Number(e.target.value) })}/></label>
    <label>Shelf life h<input type="number" min="0.5" step="0.5" value={values.shelf_life_hours} onChange={(e) => setValues({ ...values, shelf_life_hours: Number(e.target.value) })}/></label>
    <label>Max prep<input type="number" min="0" step="1" value={values.max_prep} onChange={(e) => setValues({ ...values, max_prep: Number(e.target.value) })}/></label>
    <button className="button secondary small" disabled={role !== "manager"}>Save</button>
    <button type="button" className="button secondary small" disabled={role !== "manager"} onClick={async () => {
      if (history) { setHistory(null); return; }
      try { setHistory(await request(`/api/items/${item.id}/costs/history`)); }
      catch (err) { notify((err as Error).message); }
    }}>History</button>
  </form>{history && <div className="version-history">{history.length ? history.map((entry: AnyRow) => <div key={entry.version}><strong>v{entry.version}</strong><span>{new Date(entry.created_at).toLocaleString()} · {entry.changed_by}</span><small>Unit {money(entry.snapshot.unit_cost)} · shortage {money(entry.snapshot.shortage_penalty)} · shelf {entry.snapshot.shelf_life_hours}h</small></div>) : <span>No saved versions yet.</span>}</div>}</>;
}
function EmptyState({ text }: { text: string }) { return <div className="empty-state"><span><ClipboardList size={19}/></span><p>{text}</p></div>; }
function Toast({ message, onClose }: { message: string; onClose: () => void }) { return <div className="toast"><span className="toast-dot"/>{message}<button className="icon-button" onClick={onClose}><X size={15}/></button></div>; }
