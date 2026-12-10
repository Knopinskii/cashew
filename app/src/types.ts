/** DRF's page envelope. `next` is a full URL, or null on the last page. */
export interface Paginated<T> {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
}

export interface User {
  id: string;
  email: string;
  username: string;
}

export interface IncomeCategory {
  id: string;
  name: string;
}

export type CategoryType = "stable" | "floating";

export interface ExpenseCategory {
  id: string;
  name: string;
  monthly_limit: string | null;
  category_type: CategoryType;
}

export interface Income {
  id: string;
  category: string;
  category_detail: IncomeCategory;
  amount: string;
  note: string;
  date: string;
  user: string;
  wallet: string;
}

export interface Transaction {
  id: string;
  category: string;
  amount: string;
  note: string;
  date: string;
  user: string;
  category_detail: ExpenseCategory;
  wallet: string;
}

export interface LoginRequest {
  email: string;
  password: string;
}

export interface LoginResponse {
  // The refresh token is an HttpOnly cookie and never appears in the body.
  access: string;
}

export interface CreateIncomeRequest {
  category: string;
  amount: string;
  note: string;
  date: string;
  wallet: string;
}

export interface CreateExpenseRequest {
  category: string;
  amount: string;
  note: string;
  date: string;
  wallet: string;
}

export interface RegisterUser {
  email: string;
  username: string;
  password: string;
}

export interface CreateWalletRequest {
  name: string;
  currency: string;
}

export interface Wallet {
  name: string;
  currency: string;
  id: string;
}

export interface IncomeSource {
  id: string;
  name: string;
  planned: number | null;
  usual: number | null;
  overridden: boolean;
  actual: number;
  counted: number;
}

export interface PlanSummary {
  month_over: boolean;
  sources: IncomeSource[];
  income_planned: number;
  income_received: number;
  forecast: number;
  income: number;
  savings: number;
  fixed: number;
  varying: number;
  overspent: { name: string; over: number }[];
  /** How much of that overspending the remainder took on as spending. */
  absorbed: number;
  auto_unexpected: number;
  manual_unexpected: number | null;
  spent: number;
  saved: number;
}

export interface PlanData {
  categories: Stats[];
  summary: PlanSummary | null;
}

export interface Stats {
  id: string;
  default_limit: number | null;
  overridden: boolean;
  note: string;
  is_remainder: boolean;
  category_name: string;
  category_type: CategoryType;
  // The stats endpoint returns plain numbers, not the strings DRF serializers
  // produce for Decimal fields elsewhere. spent falls back to 0 server-side.
  monthly_limit: number | null;
  // 1, 2, 3... come first in that order; 0 means no preference.
  position: number;
  /** Counted against this category's limit: capped at it when it went over,
   *  because the excess is spent from the remainder instead. */
  spent: number;
  /** What the category really cost, before any of it was moved. */
  actual_spent: number;
  /** How much of it went to the remainder. 0 when nothing did. */
  moved_out: number;
}

export interface BankAccount {
  id: string;
  name: string;
  currency: string;
  wallet: string | null;
  last_synced_at: string | null;
}

export interface BankConnection {
  id: string;
  aspsp_name: string;
  aspsp_country: string;
  valid_until: string;
  status: "active" | "expired";
  accounts: BankAccount[];
}

export interface BankTransaction {
  id: string;
  account: string;
  // Name of the bank it came from.
  bank: string;
  booked_on: string;
  amount: string;
  currency: string;
  direction: "in" | "out";
  counterparty: string;
  description: string;
  mcc: string;
  status: "pending" | "accepted" | "ignored";
  // Set by the inbox endpoint for money-out rows: the category a remembered
  // shop already points to, or a suggested beginning of the name to remember.
  suggested_category?: string | null;
  suggested_pattern?: string | null;
}

// Something a remembered name booked by itself, shown so the user can check it.
export interface ReviewRow {
  id: string;
  bank: string;
  booked_on: string;
  amount: string;
  currency: string;
  direction: "in" | "out";
  counterparty: string;
  description: string;
  category: string | null;
  category_name: string | null;
}

export interface InboxSummary {
  pending: number;
  to_check: number;
}

export interface MerchantRule {
  id: string;
  // A rule for money going out points at an expense category, one for money
  // coming in at an income category.
  direction: "out" | "in";
  pattern: string;
  category: string;
  category_name: string;
}
