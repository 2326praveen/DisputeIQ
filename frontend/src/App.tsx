import { useCallback, useEffect, useState } from "react";
import { ApiError, api } from "./api";
import CaseViewScreen from "./components/CaseViewScreen";
import CompareScreen from "./components/CompareScreen";
import EvaluationScreen from "./components/EvaluationScreen";
import InboxScreen from "./components/InboxScreen";
import TimelineScreen from "./components/TimelineScreen";
import type { DisputeSummary, HealthStatus, ScreenKey } from "./types";

const ACCESS_STORAGE_KEY = "disputeiq_access_code";

export default function App() {
  const [screen, setScreen] = useState<ScreenKey>("inbox");
  const [datasetSplit, setDatasetSplit] = useState<"demo_inbox" | "seed_history">("demo_inbox");
  const [disputes, setDisputes] = useState<DisputeSummary[]>([]);
  const [inboxLoading, setInboxLoading] = useState(true);
  const [inboxError, setInboxError] = useState<string | null>(null);
  const [selectedDisputeId, setSelectedDisputeId] = useState<string | null>(null);

  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [accessCode, setAccessCode] = useState<string>(
    () => window.sessionStorage.getItem(ACCESS_STORAGE_KEY) ?? "",
  );
  const [resetting, setResetting] = useState(false);
  const [bannerMessage, setBannerMessage] = useState<string | null>(null);

  const loadDisputes = useCallback(async (split: "demo_inbox" | "seed_history") => {
    setInboxLoading(true);
    setInboxError(null);
    try {
      const list = await api.listDisputes(split);
      setDisputes(list);
      setSelectedDisputeId((prev) => prev ?? list[0]?.id ?? null);
    } catch (err) {
      setInboxError(err instanceof Error ? err.message : "Backend unreachable");
    } finally {
      setInboxLoading(false);
    }
  }, []);

  useEffect(() => {
    void api
      .getHealth()
      .then(setHealth)
      .catch(() => setHealth(null));
  }, []);

  useEffect(() => {
    void loadDisputes(datasetSplit);
  }, [datasetSplit, loadDisputes]);

  function handleAccessCodeChange(next: string) {
    setAccessCode(next);
    window.sessionStorage.setItem(ACCESS_STORAGE_KEY, next);
  }

  async function handleDemoReset() {
    setResetting(true);
    setBannerMessage(null);
    try {
      const res = await api.resetDemo(accessCode, true);
      const hindsightNote = res.hindsight_synced
        ? `Hindsight synced (${res.hindsight_retained_count} seed cases).`
        : (res.degraded_reason ?? "Hindsight sync skipped.");
      setBannerMessage(
        `Demo reset complete: ${res.seed_summary.inserted ?? 0} disputes loaded. ${hindsightNote}`,
      );
      setDatasetSplit("demo_inbox");
      await loadDisputes("demo_inbox");
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        setBannerMessage("Demo reset requires a valid Demo Access Code.");
      } else {
        setBannerMessage(err instanceof Error ? err.message : "Demo reset failed.");
      }
    } finally {
      setResetting(false);
    }
  }

  const navItems: { key: ScreenKey; label: string }[] = [
    { key: "inbox", label: "1. Inbox" },
    { key: "case", label: "2. Case View" },
    { key: "compare", label: "3. Compare" },
    { key: "timeline", label: "4. Learning Timeline" },
    { key: "evaluation", label: "5. Evaluation" },
  ];

  return (
    <div className="shell">
      <div className="sim-banner" role="note">
        Simulated Environment: All orders, customers, issuing banks, INR amounts, and chargeback
        outcomes are simulated. Nothing is sent to any real bank.
      </div>

      <header className="topbar">
        <div className="brand">
          <h1>DisputeIQ</h1>
          <span className="subtitle">
            Seller Workspace: <strong>Ananya Rao</strong> (Ops Lead, CraftCart India) ·{" "}
            {health?.groq_model ?? "openai/gpt-oss-120b"} + Hindsight
          </span>
        </div>

        <div className="top-controls">
          <label className="access-field">
            <span>Access Code</span>
            <input
              type="password"
              value={accessCode}
              onChange={(e) => handleAccessCodeChange(e.target.value)}
              placeholder="disputeiq-demo"
              aria-label="Demo access code"
            />
          </label>
          <button
            type="button"
            className="btn-secondary"
            onClick={handleDemoReset}
            disabled={resetting}
          >
            {resetting ? "Resetting..." : "Reset Demo"}
          </button>
        </div>
      </header>

      <nav className="nav-tabs" aria-label="Primary screens">
        {navItems.map((item) => (
          <button
            key={item.key}
            type="button"
            className={screen === item.key ? "nav-tab nav-tab-active" : "nav-tab"}
            onClick={() => setScreen(item.key)}
          >
            {item.label}
          </button>
        ))}
      </nav>

      {bannerMessage && (
        <div className="state-box state-info" role="status">
          <span>{bannerMessage}</span>
          <button type="button" className="btn-link" onClick={() => setBannerMessage(null)}>
            Dismiss
          </button>
        </div>
      )}

      {health && (!health.hindsight_configured || !health.groq_configured) && (
        <div className="state-box state-warn">
          {!health.hindsight_configured && "Hindsight API key not configured. "}
          {!health.groq_configured && "Groq API key not configured. "}
          Check backend <code>.env</code> configuration.
        </div>
      )}

      <main>
        {screen === "inbox" && (
          <InboxScreen
            disputes={disputes}
            datasetSplit={datasetSplit}
            onChangeSplit={setDatasetSplit}
            loading={inboxLoading}
            error={inboxError}
            onRefresh={() => void loadDisputes(datasetSplit)}
            onOpenCase={(id) => {
              setSelectedDisputeId(id);
              setScreen("case");
            }}
            onOpenCompare={(id) => {
              setSelectedDisputeId(id);
              setScreen("compare");
            }}
          />
        )}

        {screen === "case" && (
          <CaseViewScreen
            disputeId={selectedDisputeId}
            accessCode={accessCode}
            onOutcomeRecorded={() => void loadDisputes(datasetSplit)}
            onGoInbox={() => setScreen("inbox")}
            onOpenCompare={(id) => {
              setSelectedDisputeId(id);
              setScreen("compare");
            }}
          />
        )}

        {screen === "compare" && (
          <CompareScreen
            disputes={disputes}
            selectedId={selectedDisputeId}
            accessCode={accessCode}
            onSelectId={setSelectedDisputeId}
            onOpenCase={(id) => {
              setSelectedDisputeId(id);
              setScreen("case");
            }}
          />
        )}

        {screen === "timeline" && <TimelineScreen />}

        {screen === "evaluation" && <EvaluationScreen />}
      </main>
    </div>
  );
}
