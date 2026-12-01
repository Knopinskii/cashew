import axios from "axios";
import type { AxiosError, AxiosRequestConfig } from "axios";
import { useAuthStore } from "../../store/useAuthStore";
import { clearAccessToken, clearSessionHint, getAccessToken, setAccessToken } from "./tokens";
import type { Paginated } from "../../types";

const API_URL = import.meta.env.VITE_API_URL;
// VITE_API_URL may or may not end in a slash, and the refresh call builds its
// URL by hand rather than going through the client's baseURL.
const API_ROOT = (API_URL ?? "").replace(/\/+$/, "");

const apiClient = axios.create({
  baseURL: API_URL,
  headers: { "Content-Type": "application/json" },
  // The refresh token is a cookie; the browser attaches it to cross-origin
  // requests only when asked to.
  withCredentials: true,
});

apiClient.interceptors.request.use((config) => {
  const token = getAccessToken();
  if (token) {
    config.headers.Authorization = `JWT ${token}`;
  }
  return config;
});

/** Requests whose own 401 means "wrong credentials", not "token expired".
 *  Trying to refresh on these would loop. */
const AUTH_ENDPOINTS = ["/api/auth/jwt/create/", "/api/auth/jwt/refresh/"];

/** In flight refresh, shared by everything that asks at the same moment.
 *  Refresh tokens are single use now: two refreshes in parallel would send the
 *  same cookie twice, the second would be refused as already used, and the user
 *  would be signed out for nothing. Page load, the dashboard's two requests and
 *  a React effect that runs twice in development can all ask at once. */
let refreshInFlight: Promise<string> | null = null;

export function refreshAccessToken(): Promise<string> {
  // Deliberately a bare axios call: going through apiClient would send this
  // request back through the interceptor below and recurse on its own failure.
  // No body: the token is in the cookie, which JavaScript cannot read.
  refreshInFlight ??= axios
    .post<{ access: string }>(`${API_ROOT}/api/auth/jwt/refresh/`, null, {
      withCredentials: true,
    })
    .then(({ data }) => {
      setAccessToken(data.access);
      return data.access;
    })
    .finally(() => {
      refreshInFlight = null;
    });
  return refreshInFlight;
}

type RetriableConfig = AxiosRequestConfig & { _retried?: boolean };

apiClient.interceptors.response.use(
  (response) => response,
  async (error: AxiosError) => {
    const original = error.config as RetriableConfig | undefined;
    const isAuthCall = AUTH_ENDPOINTS.some((url) => original?.url?.includes(url));

    if (
      error.response?.status !== 401 ||
      !original ||
      original._retried ||
      isAuthCall
    ) {
      return Promise.reject(error);
    }

    original._retried = true;

    try {
      const access = await refreshAccessToken();
      original.headers = { ...original.headers, Authorization: `JWT ${access}` };
      return apiClient(original);
    } catch {
      // The cookie is gone, expired or already used: this is a real sign out.
      clearAccessToken();
      clearSessionHint();
      useAuthStore.setState({ status: "out" });
      window.location.href = "/login";
      return Promise.reject(error);
    }
  },
);

export async function apiRequest<T>(config: AxiosRequestConfig): Promise<T> {
  const response = await apiClient(config);
  return response.data;
}

/** Fetches a paginated endpoint to the end and returns the rows.
 *
 *  Reading `results` and ignoring `next` would silently drop everything past
 *  the first page — no error, just a month that quietly loses its last ten
 *  transactions and reports the wrong total. Wrong numbers that look right are
 *  the worst failure a budgeting app has.
 *
 *  Following the pages keeps callers unaware that pagination exists, while the
 *  server still never has to serialise an unbounded list in one response.
 */
export async function apiRequestAll<T>(
  config: AxiosRequestConfig,
): Promise<T[]> {
  const first = await apiRequest<Paginated<T>>(config);
  const rows = [...first.results];

  let next = first.next;
  while (next) {
    // `next` is an absolute URL from the server, so it replaces both baseURL
    // and params rather than being merged with them.
    const page = await apiRequest<Paginated<T>>({
      method: "GET",
      url: next,
      baseURL: undefined,
    });
    rows.push(...page.results);
    next = page.next;
  }

  return rows;
}
