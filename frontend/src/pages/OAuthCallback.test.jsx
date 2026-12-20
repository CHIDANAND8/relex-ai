import { StrictMode } from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import OAuthCallback from "./OAuthCallback";
import Workspace from "./Workspace";
import { apiFetch } from "../services/apiClient";

jest.mock("../services/apiClient", () => ({ apiFetch: jest.fn() }));

beforeEach(() => {
  sessionStorage.clear();
  window.history.replaceState(null, "", "/oauth/callback?code=sample&state=expected");
});

test("sign in and registration offer Google", () => {
  const login = render(<Workspace/>);
  expect(screen.getByRole("button", {name: "Continue with Google"})).toBeTruthy();
  login.unmount();
  render(<Workspace createAccount/>);
  expect(screen.getByRole("button", {name: "Continue with Google"})).toBeTruthy();
});

test("forgot password offers Google and checks code form password confirmation", async () => {
  render(<Workspace/>);
  fireEvent.click(screen.getByText("Forgot password?"));
  expect(screen.getByText("Verify with Google")).toBeTruthy();
  const password = screen.getByLabelText("New password");
  fireEvent.change(password, {target:{value:"long password"}});
  fireEvent.submit(password.form);
  expect(screen.getByRole("alert").textContent).toMatch(/do not match/);
  expect(apiFetch).not.toHaveBeenCalled();
});

test("Google recovery asks for a new password without signing in", async () => {
  sessionStorage.setItem("hrGoogle", JSON.stringify({state:"expected", verifier:"proof", recovery:true, started:Date.now()}));
  apiFetch.mockResolvedValueOnce({resetCode:"private", username:"sam@gmail.com"});
  render(<OAuthCallback/>);
  expect(await screen.findByText("Set a new password")).toBeTruthy();
  expect(sessionStorage.getItem("hrSession")).toBeNull();
  expect(screen.queryByText("private")).toBeNull();
});

test("unmatched callback state cannot start a session", async () => {
  render(<OAuthCallback/>);
  expect((await screen.findByRole("alert")).textContent).toMatch(/expired/);
  expect(apiFetch).not.toHaveBeenCalled();
});

test("the callback only redeems a code once and clears the URL", async () => {
  sessionStorage.setItem("hrGoogle", JSON.stringify({state:"expected", verifier:"proof", role:"admin", started:Date.now()}));
  apiFetch.mockRejectedValueOnce(new Error("Denied"));
  render(<StrictMode><OAuthCallback/></StrictMode>);
  expect((await screen.findByRole("alert")).textContent).toBe("Denied");
  expect(window.location.search).toBe("");
  expect(apiFetch).toHaveBeenCalledTimes(1);
  expect(JSON.parse(apiFetch.mock.calls[0][1].body)).toMatchObject({verifier:"proof", role:"admin", code:"sample"});
  expect(sessionStorage.getItem("hrGoogle")).toBeNull();
});
