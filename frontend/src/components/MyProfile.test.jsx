import { fireEvent, render, screen } from "@testing-library/react";
import MyProfile from "./MyProfile";

test("a profile edit requires fresh confirmation and displays the saved mobile status", async () => {
  const request = jest.fn().mockResolvedValueOnce({details:{name:"Sam"}})
    .mockResolvedValueOnce({details:{name:"Sam",phone:"+919876543210"},verified:false});
  render(<MyProfile account="sam" request={request}/>);
  const input = await screen.findByLabelText("Mobile number");
  fireEvent.change(input, {target:{value:"+919876543210"}});
  const save = screen.getByText("Save profile");
  expect(save.disabled).toBe(true);
  fireEvent.click(screen.getByRole("checkbox"));
  fireEvent.click(save);
  expect(await screen.findByText("Self-confirmed")).toBeTruthy();
  expect(request.mock.calls[1][1].confirmed).toBe(true);
  expect(save.disabled).toBe(true);
});
