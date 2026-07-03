import { NextResponse } from "next/server";

import { backendFetch } from "@/lib/api";

export const dynamic = "force-dynamic";

export async function GET() {
  try {
    const [kpiRes, roiRes] = await Promise.all([
      backendFetch("/metrics"),
      backendFetch("/metrics/roi"),
    ]);
    const kpis = await kpiRes.json();
    const roi = await roiRes.json();
    return NextResponse.json({ kpis, roi });
  } catch (err) {
    return NextResponse.json({ detail: "Backend unreachable." }, { status: 502 });
  }
}
