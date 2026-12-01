/** The access token lives in memory only: a script that runs on the page can
 *  still use it while the page is open, but there is nothing in localStorage to
 *  copy out and use later. The refresh token is not here at all. It is an
 *  HttpOnly cookie the browser handles and JavaScript cannot see.
 *
 *  Reloading the page loses the in-memory token; the app gets a new one from
 *  the cookie before it shows anything (see session.ts). */
let accessToken: string | null = null;

export const getAccessToken = () => accessToken;
export const setAccessToken = (token: string) => {
  accessToken = token;
};
export const clearAccessToken = () => {
  accessToken = null;
};

/** A plain "someone signed in here before" flag, so a first-time visitor to the
 *  landing page does not send a refresh request that is bound to fail. It is not
 *  a secret and grants nothing: without the cookie the server says no anyway. */
const HINT = "has-session";

export function hasSessionHint(): boolean {
  try {
    return localStorage.getItem(HINT) === "1";
  } catch {
    return false;
  }
}

export function setSessionHint() {
  try {
    localStorage.setItem(HINT, "1");
  } catch {
    // Storage blocked: the only cost is one extra request on load.
  }
}

export function clearSessionHint() {
  try {
    localStorage.removeItem(HINT);
  } catch {
    // Nothing to clean if storage is unavailable.
  }
}

// Tokens used to be kept in localStorage. Browsers that signed in before the
// move to cookies still hold them, readable by any script, so remove them on
// load instead of leaving them there until the next sign-out.
try {
  localStorage.removeItem("token");
  localStorage.removeItem("refresh");
} catch {
  // Storage unavailable: nothing was stored there either.
}
