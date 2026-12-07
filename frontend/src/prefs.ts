// Per-browser preferences (chosen models, open tab...): localStorage, which may be unavailable.
export const remember = (k: string, v?: string): string => {
  try {
    if (v !== undefined) localStorage.setItem(k, v);
    return localStorage.getItem(k) ?? "";
  } catch {
    return v ?? "";
  }
};
