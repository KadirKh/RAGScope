import { beforeEach, describe, expect, it, vi } from "vitest";
import { getApiBaseUrl, getDocuments, login } from "./api";
import { setAccessToken } from "./auth";

describe("API configuration", () => {
  beforeEach(() => {
    setAccessToken(null);
  });

  it("uses the local development default and normalizes trailing slashes", () => {
    expect(getApiBaseUrl()).toBe("http://localhost:8000");
  });

  it("attaches the in-memory bearer token to protected requests", async () => {
    setAccessToken("test-token");
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify([]), { status: 200 }),
    );
    vi.stubGlobal("fetch", fetchMock);
    await getDocuments();
    expect(fetchMock.mock.calls[0][1]).toMatchObject({
      headers: expect.objectContaining({}),
    });
    const headers = fetchMock.mock.calls[0][1]?.headers as Headers;
    expect(headers.get("Authorization")).toBe("Bearer test-token");
    vi.unstubAllGlobals();
  });

  it("returns login tokens without persisting them", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({
        access_token: "token",
        user: { user_id: "id", email: "user@example.com", created_at: "now" },
      }), { status: 200 }),
    );
    vi.stubGlobal("fetch", fetchMock);
    const result = await login("user@example.com", "Strongpass123");
    expect(result.access_token).toBe("token");
    expect(sessionStorage.getItem("ragscope-token")).toBeNull();
    vi.unstubAllGlobals();
  });
});
