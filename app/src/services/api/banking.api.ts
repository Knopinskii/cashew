import type {
  BankAccount,
  BankConnection,
  BankTransaction,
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

export async function setAccountWallet(id: string, wallet: string | null) {
  return apiRequest<BankAccount>({
    url: `/api/banking/accounts/${id}/`,
    method: "PATCH",
    data: { wallet },
  });
}

export async function syncAccount(id: string) {
  return apiRequest<{ new: number }>({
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

export async function acceptBankTransaction(id: string, category: string) {
  return apiRequest<BankTransaction>({
    url: `/api/banking/inbox/${id}/accept/`,
    method: "POST",
    data: { category },
  });
}

export async function ignoreBankTransaction(id: string) {
  return apiRequest<BankTransaction>({
    url: `/api/banking/inbox/${id}/ignore/`,
    method: "POST",
  });
}
