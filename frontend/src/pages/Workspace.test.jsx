import { fireEvent, render, screen, within } from "@testing-library/react";
import Workspace from "./Workspace";
import { apiFetch } from "../services/apiClient";

jest.mock("../services/apiClient", () => ({ apiFetch: jest.fn() }));

test("a text-only spreadsheet prompt returns a download link", async () => {
  sessionStorage.setItem("hrSession", "test");
  URL.createObjectURL = jest.fn(() => "blob:sheet");
  URL.revokeObjectURL = jest.fn();
  apiFetch.mockResolvedValueOnce({name: "Sam", role: "admin", people: [], entries: []})
    .mockResolvedValueOnce({headers: {get: () => "text/csv; charset=utf-8"}, blob: async () => new Blob(["a,b"])});
  render(<Workspace />);
  const box = await screen.findByLabelText("Ask RELEX");
  fireEvent.change(box, {target: {value:"Create CSV: a,b"}});
  fireEvent.submit(box.form);
  const download = await screen.findByRole("link", {name:/Download relex.csv/});
  expect(download.download).toBe("relex.csv");
  expect(apiFetch.mock.calls[1][1].body.get("text")).toBe("Create CSV: a,b");
});

test("the side assistant asks about the selected document and displays its answer", async () => {
  sessionStorage.setItem("hrSession", "test");
  HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  apiFetch.mockResolvedValueOnce({name: "Sam", role: "employee", people: [],
    entries: [{id: 5, kind: "Payslip", recipient: "Sam"}]})
    .mockResolvedValueOnce({headers: {get: () => "application/json"}, json: async () => ({reply: "Net pay 12345"})});
  render(<Workspace />);
  fireEvent.click(await screen.findByText(/Personal assistant/, {selector:"button"}));
  const dialog = within(screen.getByRole("dialog"));
  expect(dialog.queryByRole("combobox")).toBeNull();
  const file = new File(["Net pay 12345"], "salary.txt");
  fireEvent.click(dialog.getByRole("button", {name:"Attach file"}));
  fireEvent.change(dialog.getByLabelText("Choose attachment"), {target:{files:[file]}});
  fireEvent.change(screen.getByLabelText(/resolve/), {target:{value:"My salary?"}});
  fireEvent.click(screen.getByRole("button", {name:"Ask"}));
  expect(await screen.findByText("Net pay 12345")).toBeTruthy();
  expect(apiFetch.mock.calls[1][1].body.get("file").name).toBe("salary.txt");
});

test.each(["admin", "employee"])("%s can review an assistant draft without sending", async role => {
  sessionStorage.setItem("hrSession", "test");
  Object.defineProperty(window, "crypto", { configurable: true, value: require("crypto") });
  HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  HTMLDialogElement.prototype.close = function () { this.open = false; };
  apiFetch.mockResolvedValue({ name: "Sam", role, entries: [], people: [{ name: "Lee", role: "employee" }] });
  render(<Workspace />);
  fireEvent.click(await screen.findByText(/Personal assistant/, {selector:"button"}));
  fireEvent.change(screen.getByLabelText(/resolve/), {target:{value:"Project delay"}});
  fireEvent.click(screen.getByText("Create a plan"));
  fireEvent.click(screen.getByText(/Edit message to/));
  if (role === "admin") fireEvent.change(screen.getByRole("combobox"), {target:{value:"Lee"}});
  expect(screen.getByLabelText(role === "admin" ? "Content" : "Message to HR").value).toContain("realistic deadline");
  expect(apiFetch).toHaveBeenCalledTimes(1);
});
