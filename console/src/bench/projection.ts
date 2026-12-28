export function slots(before: readonly (number | null)[], ordered: readonly number[]) {
  const next = new Set(ordered);
  const result = before.map((id) => (id !== null && next.delete(id) ? id : null));
  const added = next.values();
  for (let i = 0; i < result.length; i++) {
    if (result[i] === null) result[i] = added.next().value ?? null;
  }
  while (result.length && result.at(-1) === null) result.pop();
  return result.concat([...added]);
}
export function windowOf<T>(all: readonly T[], page: number, size: number) {
  return all.slice(page * size, (page + 1) * size);
}

/** Keep spatial holes, but never ask the owner to page through an empty screen. */
export function populatedPages(all: readonly (number | null)[], size: number) {
  const pages = new Set<number>();
  all.forEach((id, i) => {
    if (id !== null) pages.add(Math.floor(i / size));
  });
  return pages.size ? [...pages] : [0];
}
