/** The installed DNS plugins, by package name, with their versions. */
export type InstalledPlugins = Record<string, string>;

/** The one spelling of a package name, as PyPI treats "A_b.c" and "a-b-c" as the same. */
export const normalizedPackage = (name: string) =>
  name
    .trim()
    .replace(/[-_.]+/g, "-")
    .toLowerCase();

/** A name PyPI accepts; anything else can't be installed. */
export const isPackageName = (name: string) =>
  /^[A-Za-z0-9]([A-Za-z0-9._-]{0,98}[A-Za-z0-9])?$/.test(name.trim());

/** The installed version of a package, or null when it isn't installed. */
export function installedVersion(installed: InstalledPlugins, name: string) {
  return installed[normalizedPackage(name)] ?? null;
}
