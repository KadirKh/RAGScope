import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { AuthPage } from "./AuthPage";
import * as api from "../api";

vi.mock("../api", () => ({
  login: vi.fn(),
  register: vi.fn(),
  ApiError: class ApiError extends Error { status = 401; },
}));

describe("AuthPage", () => {
  it("logs in and returns the in-memory session", async () => {
    vi.mocked(api.login).mockResolvedValue({
      access_token: "token",
      user: { user_id: "id", email: "user@example.com", created_at: "now" },
    });
    const onAuthenticated = vi.fn();
    render(<AuthPage mode="login" onAuthenticated={onAuthenticated} onModeChange={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "user@example.com" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "Strongpass123" } });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    await waitFor(() => expect(onAuthenticated).toHaveBeenCalledWith(
      "token",
      expect.objectContaining({ email: "user@example.com" }),
    ));
  });
});
