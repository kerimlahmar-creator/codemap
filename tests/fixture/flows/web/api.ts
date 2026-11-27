import { bus } from "./bus";

export async function loadUser(id: string) {
  const res = await fetch(`/api/users/${id}`);
  bus.emit("user:loaded", id);
  return res.json();
}
