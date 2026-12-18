import { ApiError, UnauthorizedError } from "../api.js";

// Turns an error from api.js into text for the UI. The server's own detail wins when it sent one.
export function errorText(intl, e) {
  if (e instanceof UnauthorizedError) return e.detail || intl.formatMessage({ id: "error.signInRequired" });
  if (e instanceof ApiError) return e.detail || intl.formatMessage({ id: "error.requestFailed" }, { status: e.status });
  return intl.formatMessage({ id: "error.network" });
}
