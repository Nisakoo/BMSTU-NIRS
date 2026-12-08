import { mount } from "svelte";
import { AgentApi } from "../entities/dialog";
import { AuthApi } from "../entities/session";
import { ShelfPage, createShelf } from "../pages/shelf";

mount(ShelfPage, {
  target: document.getElementById("app")!,
  props: { model: createShelf(new AgentApi(), new AuthApi(), url => window.location.replace(url)) },
});
