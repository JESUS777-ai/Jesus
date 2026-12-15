/** Server-side SDK for a consumer app talking to Eva's private client bridge. */
export interface EvaClientOptions {
  baseUrl: string;
  token: string; // EVA_CLIENT_API_TOKEN; server-side only.
  timeoutMs?: number;
}
export interface EvaChatResult {
  ok: true;
  host: "eva";
  reply: string;
  providers: { reasoning: string; final: string };
  eva_model: string;
}
export interface EvaInboxMessage {
  id: string;
  message: string;
  created_at: string;
}
export class EvaClient {
  private readonly baseUrl: string;
  constructor(private readonly options: EvaClientOptions) {
    const url = new URL(options.baseUrl);
    if (url.protocol !== "https:") throw new Error("Eva host must use HTTPS");
    if (options.token.length < 32) throw new Error("Eva token must be at least 32 characters");
    this.baseUrl = url.toString().replace(/\/$/, "");
  }
  private async request<T>(path: string, init: RequestInit = {}): Promise<T> {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), this.options.timeoutMs ?? 75_000);
    try {
      const response = await fetch(`${this.baseUrl}${path}`, {
        ...init,
        signal: controller.signal,
        cache: "no-store",
        headers: {
          authorization: `Bearer ${this.options.token}`,
          accept: "application/json",
          ...(init.body ? { "content-type": "application/json" } : {}),
          ...init.headers,
        },
      });
      if (!response.ok) throw new Error(`Eva bridge HTTP ${response.status}`);
      return await response.json() as T;
    } finally {
      clearTimeout(timer);
    }
  }
  chat(message: string, history: Array<{ user: string; assistant: string }> = []): Promise<EvaChatResult> {
    if (!message.trim()) throw new Error("Message cannot be empty");
    return this.request("/v1/client/chat", {
      method: "POST",
      body: JSON.stringify({ message: message.slice(0, 12_000), history: history.slice(-12) }),
    });
  }
  async inbox(limit = 20): Promise<EvaInboxMessage[]> {
    const bounded = Math.max(1, Math.min(100, Math.trunc(limit)));
    const result = await this.request<{ messages: EvaInboxMessage[] }>(`/v1/client/inbox?limit=${bounded}`);
    return result.messages;
  }
  acknowledge(messageId: string): Promise<{ acknowledged: boolean; id: string }> {
    if (!/^[0-9a-f]{32}$/.test(messageId)) throw new Error("Invalid Eva message ID");
    return this.request(`/v1/client/inbox/${messageId}/ack`, { method: "POST" });
  }
}

export class EvaHostPushClient {
  private readonly baseUrl: string;
  constructor(baseUrl: string, private readonly token: string) {
    const url = new URL(baseUrl);
    if (url.protocol !== "https:") throw new Error("Eva host must use HTTPS");
    if (token.length < 32) throw new Error("Host push token must be at least 32 characters");
    this.baseUrl = url.toString().replace(/\\/$/, "");
  }
  async enqueueForClient(message: string): Promise<{ accepted: boolean; id: string; created_at: string }> {
    if (!message.trim()) throw new Error("Message cannot be empty");
    const response = await fetch(`${this.baseUrl}/v1/client/outbound`, {
      method: "POST",
      headers: {
        authorization: `Bearer ${this.token}`,
        "content-type": "application/json",
        accept: "application/json",
      },
      body: JSON.stringify({ message: message.slice(0, 12_000) }),
      cache: "no-store",
    });
    if (!response.ok) throw new Error(`Eva host push HTTP ${response.status}`);
    return await response.json() as { accepted: boolean; id: string; created_at: string };
  }
}
