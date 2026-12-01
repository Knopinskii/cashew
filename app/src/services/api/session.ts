import { useAuthStore } from "../../store/useAuthStore";
import { apiRequest, refreshAccessToken } from "./apiClient";
import {
  clearAccessToken,
  clearSessionHint,
  setAccessToken,
  setSessionHint,
} from "./tokens";

/** Called once when the app starts. A returning visitor has an HttpOnly refresh
 *  cookie but no access token in memory (reloading cleared it), so trade one for
 *  the other before showing anything that needs a login. */
export function restoreSession(): Promise<void> {
  if (useAuthStore.getState().status !== "loading") return Promise.resolve();
  return refreshAccessToken().then(
    () => useAuthStore.setState({ status: "in" }),
    () => {
      clearSessionHint();
      useAuthStore.setState({ status: "out" });
    },
  );
}

export function signIn(access: string) {
  setAccessToken(access);
  setSessionHint();
  useAuthStore.setState({ status: "in" });
}

/** The server call matters: it revokes the refresh token, so a copy someone
 *  took earlier stops working. Clearing only this browser would not do that. */
export async function signOut() {
  try {
    await apiRequest<void>({ url: "/api/auth/jwt/logout/", method: "POST" });
  } catch {
    // Offline or the server is down: still sign out locally. The cookie then
    // expires on its own schedule.
  }
  clearAccessToken();
  clearSessionHint();
  useAuthStore.setState({ status: "out" });
}
