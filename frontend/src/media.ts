// Light JPEG preview of a stored image for display (the generated PNGs weigh 3 to 4 MB, often through
// a slow tunnel); links that open the image keep the full file. Other URLs are returned unchanged.
export const preview = (url: string, w = 320): string =>
  url.startsWith("/media/") && !url.includes("?") ? `${url}?w=${w}` : url;
