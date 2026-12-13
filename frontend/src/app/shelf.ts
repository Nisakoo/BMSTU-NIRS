import { mount } from "svelte";
import { AgentApi } from "../entities/dialog";
import { AuthApi, LOGIN_PATH } from "../entities/session";
import { ShelfPage, createShelf } from "../pages/shelf";

function navigate(url: string) {
  if (url === LOGIN_PATH) window.location.replace(url);
  else window.location.assign(url);
}

mount(ShelfPage, {
  target: document.getElementById("app")!,
  props: { model: createShelf(new AgentApi(), new AuthApi(), navigate) },
});
