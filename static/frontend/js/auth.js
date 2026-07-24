import {
    apiRequest,
    authenticate,
    clearTokens,
    getAccessToken,
} from "./api.js";

const form = document.getElementById("login-form");
const errorBox = document.getElementById("login-error");
const submitButton = document.getElementById("login-submit");
const loadingIndicator = document.getElementById("login-loading");
const label = document.getElementById("login-label");

function setLoading(loading) {
    submitButton.disabled = loading;
    loadingIndicator.hidden = !loading;
    label.textContent = loading ? "Signing in…" : "Sign in";
}

function showError(message) {
    errorBox.textContent = message;
    errorBox.hidden = false;
}

form.addEventListener("submit", async (event) => {
    event.preventDefault();
    errorBox.hidden = true;
    const usernameInput = form.elements.username;
    const passwordInput = form.elements.password;
    const username = usernameInput.value.trim();
    const password = passwordInput.value;
    passwordInput.value = "";

    setLoading(true);
    try {
        await authenticate(username, password);
        await apiRequest("/api/auth/me/");
        window.location.replace("/app/");
    } catch (error) {
        clearTokens();
        showError(error.message || "Could not sign in.");
        passwordInput.focus();
    } finally {
        setLoading(false);
    }
});

if (getAccessToken()) {
    apiRequest("/api/auth/me/")
        .then(() => window.location.replace("/app/"))
        .catch(() => clearTokens());
}
