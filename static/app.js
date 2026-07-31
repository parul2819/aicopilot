// Change this to point the UI at a different deployment (e.g. a staging
// Container App URL). Default "" means same-origin — the API this UI is
// being served from.
const API_BASE_URL = "";

async function apiGet(path) {
    const response = await fetch(`${API_BASE_URL}${path}`);
    const data = await response.json().catch(() => null);
    if (!response.ok) {
        throw new Error((data && data.detail) || `Request failed (${response.status})`);
    }
    return data;
}

async function apiPost(path, body) {
    const response = await fetch(`${API_BASE_URL}${path}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
    });
    const data = await response.json().catch(() => null);
    if (!response.ok) {
        throw new Error((data && data.detail) || `Request failed (${response.status})`);
    }
    return data;
}
