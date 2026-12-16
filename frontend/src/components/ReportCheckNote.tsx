import type { ReportCheck } from "@/api";

const day = (iso: string) =>
  new Date(`${iso}T00:00:00`).toLocaleDateString("en-US", { month: "short", day: "numeric" });
const homes = (n: number) => `${n.toLocaleString("en-US")} ${n === 1 ? "home" : "homes"}`;

/** Shown only when the two reports do not cover the same homes. */
export function ReportCheckNote({ check }: { check?: ReportCheck | null }) {
  if (!check || (!check.only_in_newer && !check.only_in_older)) return null;
  const older = day(check.from_date);
  const newer = day(check.to_date);
  return (
    <div role="status" className="rounded-md border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900">
      <p className="font-semibold">These two reports don't cover the same homes.</p>
      {check.only_in_newer > 0 && (
        <p>The {newer} report has {homes(check.only_in_newer)} from earlier that the {older} one left out. We didn't count {check.only_in_newer === 1 ? "it" : "them"} as changes.</p>
      )}
      {check.only_in_older > 0 && (
        <p>The {newer} report is missing {homes(check.only_in_older)} that the {older} one had.</p>
      )}
      <p>For a full comparison, download both from Accela with the same search and dates.</p>
    </div>
  );
}
