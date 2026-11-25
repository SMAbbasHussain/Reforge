export interface SearchHit {
  readonly id: string;
  readonly score: number;
}

export function search(index: Record<string, string[]>, query: string): SearchHit[] {
  return Object.keys(index)
    .filter((key) => index[key].includes(query))
    .map((key, position) => ({ id: key, score: 1 / (position + 1) });
}
