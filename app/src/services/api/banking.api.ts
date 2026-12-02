import type {
  BankAccount,
  BankConnection,
  BankTransaction,
  InboxSummary,
  MerchantRule,
  ReviewRow,
} from "../../types";
import { apiRequest, apiRequestAll } from "./apiClient";

export async function getBanks(country: string) {
  return apiRequest<{ name: string; country: string }[]>({
    url: "/api/banking/banks/",
    method: "GET",
    params: { country },
  });
}

export async function startBankConnection(bank_name: string, country: string) {
  return apiRequest<{ url: string }>({
    url: "/api/banking/connect/",
    method: "POST",
    data: { bank_name, country },
  });
}

export async function finishBankConnection(code: string, state: string) {
  return apiRequest<BankConnection>({
    url: "/api/banking/callback/",
    method: "POST",
    data: { code, state },
  });
}

export async function getBankConnections() {
  return apiRequest<BankConnection[]>({
    url: "/api/banking/connections/",
    method: "GET",
  });
}

export async function removeBankConnection(id: string) {
  return apiRequest<void>({
    url: `/api/banking/connections/${id}/`,
    method: "DELETE",
  });
}

export async function setAccountWallet(id: string, wallet: string | null) {
  return apiRequest<BankAccount>({
    url: `/api/banking/accounts/${id}/`,
    method: "PATCH",
    data: { wallet },
  });
}

export async function syncAccount(id: string) {
  return apiRequest<{ new: number; auto_booked: number }>({
    url: `/api/banking/accounts/${id}/sync/`,
    method: "POST",
  });
}

export async function getInbox() {
  return apiRequestAll<BankTransaction>({
    url: "/api/banking/inbox/",
    method: "GET",
  });
}

export async function acceptBankTransaction(
  id: string,
  category: string,
  rememberPattern?: string,
) {
  return apiRequest<BankTransaction>({
    url: `/api/banking/inbox/${id}/accept/`,
    method: "POST",
    data: rememberPattern
      ? { category, remember_pattern: rememberPattern }
      : { category },
  });
}

export async function acceptSuggested() {
  return apiRequest<{ accepted: number; skipped: number }>({
    url: "/api/banking/inbox/accept-suggested/",
    method: "POST",
  });
}

export async function getMerchantRules() {
  return apiRequest<MerchantRule[]>({
    url: "/api/banking/rules/",
    method: "GET",
  });
}

export async function createMerchantRule(data: {
  pattern: string;
  direction: "out" | "in";
  category: string;
}) {
  return apiRequest<MerchantRule>({
    url: "/api/banking/rules/",
    method: "POST",
    data,
  });
}

export async function updateMerchantRule(
  id: string,
  data: { pattern: string; category: string },
) {
  return apiRequest<MerchantRule>({
    url: `/api/banking/rules/${id}/`,
    method: "PATCH",
    data,
  });
}

export async function deleteMerchantRule(id: string) {
  return apiRequest<void>({
    url: `/api/banking/rules/${id}/`,
    method: "DELETE",
  });
}

export async function previewMerchantRule(
  pattern: string,
  direction: "out" | "in",
) {
  return apiRequest<{ matches: number }>({
    url: "/api/banking/rules/preview/",
    method: "GET",
    params: { pattern, direction },
  });
}

export async function ignoreBankTransaction(id: string) {
  return apiRequest<BankTransaction>({
    url: `/api/banking/inbox/${id}/ignore/`,
    method: "POST",
  });
}

export async function getReview() {
  return apiRequest<ReviewRow[]>({
    url: "/api/banking/review/",
    method: "GET",
  });
}

export async function confirmReview(id: string) {
  return apiRequest<void>({
    url: `/api/banking/review/${id}/confirm/`,
    method: "POST",
  });
}

export async function confirmAllReview() {
  return apiRequest<{ confirmed: number }>({
    url: "/api/banking/review/confirm-all/",
    method: "POST",
  });
}

export async function removeAllReview() {
  return apiRequest<{ removed: number }>({
    url: "/api/banking/review/remove-all/",
    method: "POST",
  });
}

export async function ignoreAllBankTransactions() {
  return apiRequest<{ skipped: number }>({
    url: "/api/banking/inbox/ignore-all/",
    method: "POST",
  });
}

export async function changeReviewCategory(id: string, category: string) {
  return apiRequest<ReviewRow>({
    url: `/api/banking/review/${id}/category/`,
    method: "POST",
    data: { category },
  });
}

export async function undoReview(id: string) {
  return apiRequest<void>({
    url: `/api/banking/review/${id}/undo/`,
    method: "POST",
  });
}

export async function getInboxSummary() {
  return apiRequest<InboxSummary>({
    url: "/api/banking/summary/",
    method: "GET",
  });
}
