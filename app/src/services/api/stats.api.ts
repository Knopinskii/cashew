import type { PlanData } from "../../types";
import { apiRequest } from "./apiClient";

export async function getStats(
  walletId?: string,
  month?: number,
  year?: number
) {
  return apiRequest<PlanData>({
    url: "/api/finance/stats/",
    method: "GET",
    params: { wallet_id: walletId, month, year },
  });
}

export async function setMonthPlan(data: {
  wallet: string;
  month: number;
  year: number;
  savings?: number | null;
  unexpected?: number | null;
}) {
  return apiRequest<void>({ url: "/api/finance/plan/", method: "PUT", data });
}

export async function setMonthLimit(data: {
  category: string;
  month: number;
  year: number;
  amount: number | null;
  note?: string;
}) {
  return apiRequest<void>({ url: "/api/finance/plan/limit/", method: "PUT", data });
}

export async function setMonthIncome(data: {
  category: string;
  month: number;
  year: number;
  amount: number | null;
  every_month?: boolean;
}) {
  return apiRequest<void>({ url: "/api/finance/plan/income/", method: "PUT", data });
}
