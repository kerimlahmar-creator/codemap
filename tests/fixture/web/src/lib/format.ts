export function formatName(n: string) {
  return n.trim();
}
export const shout = (s: string) => formatName(s).toUpperCase();
