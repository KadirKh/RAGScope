import { describe, expect, it } from "vitest";
import { getApiBaseUrl } from "./api";

describe("API configuration", () => {
  it("uses the local development default and normalizes trailing slashes", () => {
    expect(getApiBaseUrl()).toBe("http://localhost:8000");
  });
});
