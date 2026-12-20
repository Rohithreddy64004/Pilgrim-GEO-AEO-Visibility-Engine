export function isPublicLandingRoute(pathname: string, hash: string): boolean {
  return pathname === "/" && !hash.startsWith("#/");
}
