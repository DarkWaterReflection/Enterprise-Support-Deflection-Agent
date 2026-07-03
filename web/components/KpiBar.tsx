"use client";

import { useEffect, useState } from "react";

interface Kpis {
  total_conversations: number;
  deflection_rate: number;
  escalation_rate: number;
  refund_automation_rate: number;
  avg_cost_per_conversation_usd: number;
}
interface Roi {
  net_savings_usd_per_month: number;
}

export function KpiBar({ refreshKey }: { refreshKey: number }) {
  const [kpis, setKpis] = useState<Kpis | null>(null);
  const [roi, setRoi] = useState<Roi | null>(null);

  useEffect(() => {
    let cancelled = false;
    fetch("/api/metrics")
      .then((r) => r.json())
      .then((d) => {
        if (cancelled) return;
        setKpis(d.kpis ?? null);
        setRoi(d.roi ?? null);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [refreshKey]);

  const pct = (x?: number) => (x == null ? "—" : `${Math.round(x * 100)}%`);

  return (
    <div className="kpis">
      <div className="kpi">
        <div className="label">Deflection</div>
        <div className="value">{pct(kpis?.deflection_rate)}</div>
      </div>
      <div className="kpi">
        <div className="label">Escalation</div>
        <div className="value">{pct(kpis?.escalation_rate)}</div>
      </div>
      <div className="kpi">
        <div className="label">Refund auto</div>
        <div className="value">{pct(kpis?.refund_automation_rate)}</div>
      </div>
      <div className="kpi">
        <div className="label">$/conv</div>
        <div className="value">
          {kpis ? `$${kpis.avg_cost_per_conversation_usd.toFixed(4)}` : "—"}
        </div>
      </div>
      <div className="kpi">
        <div className="label">Convs</div>
        <div className="value">{kpis?.total_conversations ?? "—"}</div>
      </div>
      <div className="kpi">
        <div className="label">Net $/mo</div>
        <div className="value">
          {roi ? `$${Math.round(roi.net_savings_usd_per_month).toLocaleString()}` : "—"}
        </div>
      </div>
    </div>
  );
}
