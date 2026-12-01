import { create } from "zustand";
import { hasSessionHint } from "../services/api/tokens";

/** "loading" only exists while a returning visitor's session is being restored
 *  from the cookie. Routes wait on it, so a signed-in user is never bounced to
 *  the login page for the half second it takes. Deliberately not persisted. */
export type AuthStatus = "loading" | "in" | "out";

export const useAuthStore = create<{ status: AuthStatus }>()(() => ({
  status: hasSessionHint() ? "loading" : "out",
}));
