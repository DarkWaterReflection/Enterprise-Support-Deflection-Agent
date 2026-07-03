import { NextRequest, NextResponse } from "next/server";

import { backendFetch } from "@/lib/api";

export const dynamic = "force-dynamic";

export async function POST(req: NextRequest) {
  const body = await req.json();
  try {
    const res = await backendFetch("/approve", {
      method: "POST",
      body: JSON.stringify(body),
    });
    const data = await res.json();
    return NextResponse.json(data, { status: res.status });
  } catch (err) {
    return NextResponse.json(
      { detail: "Backend unreachable. Is the API running?" },
      { status: 502 },
    );
  }
}
