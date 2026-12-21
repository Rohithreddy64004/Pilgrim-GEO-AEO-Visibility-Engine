export function resolvePublicDemoMode(
  production: boolean,
  configuredValue: string | undefined,
): boolean {
  if (production) return true;
  return configuredValue?.trim().toLowerCase() === "true";
}

export const publicDemoMode = resolvePublicDemoMode(
  import.meta.env.PROD,
  import.meta.env.VITE_PUBLIC_DEMO_MODE,
);
