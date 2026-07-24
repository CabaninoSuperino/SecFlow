const ACCESS_KEY = "secflow.access";
const REFRESH_KEY = "secflow.refresh";
let refreshPromise = null;

export class ApiError extends Error {
    constructor(message, status = 0, payload = null) {
        super(message);
        this.name = "ApiError";
        this.status = status;
        this.payload = payload;
    }
}

function sameOriginUrl(path) {
    const url = new URL(path, window.location.origin);
    if (url.origin !== window.location.origin) {
        throw new ApiError("Only same-origin API requests are allowed.");
    }
    return url;
}

function responseMessage(payload, fallback) {
    if (!payload) return fallback;
    if (typeof payload === "string") return payload;
    if (typeof payload.detail === "string") return payload.detail;

    const messages = [];
    const fieldLabels = {
        resolution_reason: "Resolution reason",
        accepted_risk_expires_at: "Risk acceptance expiration",
        status: "Status",
        version: "Version",
        assigned_to_id: "Assignee",
        due_at: "Due date",
        body: "Comment",
    };
    const collect = (value, path = "") => {
        if (typeof value === "string") {
            messages.push(path ? `${fieldLabels[path] || path}: ${value}` : value);
            return;
        }
        if (Array.isArray(value)) {
            value.forEach((item) => collect(item, path));
            return;
        }
        if (value && typeof value === "object") {
            Object.entries(value).forEach(([field, item]) => collect(item, path ? `${path}.${field}` : field));
        }
    };
    collect(payload);
    return messages.length ? messages.join(" ") : fallback;
}

async function parseResponse(response) {
    if (response.status === 204) return null;
    const contentType = response.headers.get("content-type") || "";
    if (contentType.includes("application/json")) return response.json();
    const text = await response.text();
    return text || null;
}

export function getAccessToken() {
    return sessionStorage.getItem(ACCESS_KEY);
}

export function getRefreshToken() {
    return sessionStorage.getItem(REFRESH_KEY);
}

export function storeTokens(tokens) {
    if (!tokens || !tokens.access || !tokens.refresh) {
        throw new ApiError("The JWT endpoint returned an incomplete response.");
    }
    sessionStorage.setItem(ACCESS_KEY, tokens.access);
    sessionStorage.setItem(REFRESH_KEY, tokens.refresh);
}

export function clearTokens() {
    sessionStorage.removeItem(ACCESS_KEY);
    sessionStorage.removeItem(REFRESH_KEY);
}

export function redirectToLogin() {
    clearTokens();
    if (window.location.pathname !== "/app/login/") {
        window.location.assign("/app/login/");
    }
}

async function refreshAccessToken() {
    if (refreshPromise) return refreshPromise;
    const refresh = getRefreshToken();
    if (!refresh) {
        redirectToLogin();
        return false;
    }

    refreshPromise = (async () => {
        try {
            const response = await fetch(sameOriginUrl("/api/auth/token/refresh/"), {
                method: "POST",
                credentials: "same-origin",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ refresh }),
            });
            const payload = await parseResponse(response);
            if (!response.ok || !payload || !payload.access) {
                redirectToLogin();
                return false;
            }
            sessionStorage.setItem(ACCESS_KEY, payload.access);
            if (payload.refresh) sessionStorage.setItem(REFRESH_KEY, payload.refresh);
            return true;
        } catch (_error) {
            redirectToLogin();
            return false;
        } finally {
            refreshPromise = null;
        }
    })();
    return refreshPromise;
}

export async function apiRequest(path, options = {}, allowRefresh = true) {
    const access = getAccessToken();
    if (!access) {
        redirectToLogin();
        throw new ApiError("Authentication is required.", 401);
    }

    const headers = new Headers(options.headers || {});
    headers.set("Authorization", `Bearer ${access}`);
    if (options.body && !(options.body instanceof FormData) && !headers.has("Content-Type")) {
        headers.set("Content-Type", "application/json");
    }

    let response;
    try {
        response = await fetch(sameOriginUrl(path), {
            ...options,
            credentials: "same-origin",
            headers,
        });
    } catch (_error) {
        throw new ApiError("The API is unavailable. Check your connection and try again.");
    }

    if (response.status === 401 && allowRefresh) {
        const refreshed = await refreshAccessToken();
        if (refreshed) return apiRequest(path, options, false);
    }

    const payload = await parseResponse(response);
    if (!response.ok) {
        const fallback = {
            400: "The request contains invalid data.",
            401: "Your session has expired. Sign in again.",
            403: "You do not have permission to perform this action.",
            404: "The requested resource was not found.",
            409: "The data was changed by another request. The latest information has been loaded.",
        }[response.status] || `The API returned HTTP ${response.status}.`;
        throw new ApiError(responseMessage(payload, fallback), response.status, payload);
    }
    return payload;
}

export async function authenticate(username, password) {
    let response;
    try {
        response = await fetch(sameOriginUrl("/api/auth/token/"), {
            method: "POST",
            credentials: "same-origin",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ username, password }),
        });
    } catch (_error) {
        throw new ApiError("Could not connect to the SecFlow API.");
    }
    const payload = await parseResponse(response);
    if (!response.ok) {
        throw new ApiError(responseMessage(payload, "Incorrect username or password."), response.status, payload);
    }
    storeTokens(payload);
    return payload;
}

export async function logout() {
    const access = getAccessToken();
    const refresh = getRefreshToken();
    try {
        if (access && refresh) {
            await fetch(sameOriginUrl("/api/auth/logout/"), {
                method: "POST",
                credentials: "same-origin",
                headers: {
                    "Authorization": `Bearer ${access}`,
                    "Content-Type": "application/json",
                },
                body: JSON.stringify({ refresh }),
            });
        }
    } finally {
        redirectToLogin();
    }
}
