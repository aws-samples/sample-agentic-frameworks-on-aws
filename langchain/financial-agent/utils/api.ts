export const API_BASE_URL = 'http://localhost:8000/api';
export const SESSION_HEADER = 'X-Session-Id';

// Session ID issued by the backend. It scopes generated documents and MCP
// settings to this browser session and is sent on every API request.
let currentSessionId: string | undefined;
let pendingSession: Promise<string> | null = null;

export function setApiSessionId(sessionId: string | undefined) {
  currentSessionId = sessionId;
}

export function getApiSessionId(): string | undefined {
  return currentSessionId;
}

// Return the current session ID, asking the backend for a new one if needed.
export async function ensureApiSession(): Promise<string> {
  if (currentSessionId) return currentSessionId;
  if (!pendingSession) {
    pendingSession = fetch(`${API_BASE_URL}/router/session`, { method: 'POST' })
      .then(async (response) => {
        if (!response.ok) throw new Error(`Failed to create session: ${response.status}`);
        const data = await response.json();
        currentSessionId = data.session_id;
        return data.session_id as string;
      })
      .finally(() => {
        pendingSession = null;
      });
  }
  return pendingSession;
}

export async function apiRequest(path: string, options: RequestInit = {}) {
  const url = `${API_BASE_URL}${path.startsWith('/') ? path : `/${path}`}`;
  console.log(`API Request to: ${url}`);
  const headers = new Headers(options.headers);
  if (currentSessionId && !headers.has(SESSION_HEADER)) {
    headers.set(SESSION_HEADER, currentSessionId);
  }
  return fetch(url, { ...options, headers });
}

// Like apiRequest, but makes sure a session exists first.
export async function sessionApiRequest(path: string, options: RequestInit = {}) {
  await ensureApiSession();
  return apiRequest(path, options);
}
