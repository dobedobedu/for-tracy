import { useState, useEffect, useCallback, useMemo } from "react";
import { UploadZone } from "@/components/UploadZone";
import { ReportSelector } from "@/components/ReportSelector";
import { TransitionSummary } from "@/components/TransitionSummary";
import { CommunityFilter } from "@/components/CommunityFilter";
import { KanbanBoard } from "@/components/KanbanBoard";
import { getUploads, getCompare, getKanban, getStreetMappings, deleteUpload, type Upload, type CompareResult } from "@/api";

export default function App() {
  const [uploads, setUploads] = useState<Upload[]>([]);
  const [fromDate, setFromDate] = useState<string | null>(null);
  const [toDate, setToDate] = useState<string | null>(null);
  const [compareResult, setCompareResult] = useState<CompareResult | null>(null);
  const [selectedTransition, setSelectedTransition] = useState<{ from: string; to: string } | null>(null);
  const [selectedCommunities, setSelectedCommunities] = useState<string[]>([]);
  const [legendFilter, setLegendFilter] = useState<"changed" | "new" | "backward" | null>(null);
  const [kanbanData, setKanbanData] = useState<any>(null);
  const [refreshKey, setRefreshKey] = useState(0);
  const [streetMappings, setStreetMappings] = useState<{ id: number; street_name: string; community_name: string }[]>([]);

  const refresh = useCallback(() => setRefreshKey((k) => k + 1), []);

  const handleDeleteUpload = useCallback(async (id: number) => {
    try {
      await deleteUpload(id);
      refresh();
      setFromDate(null);
      setToDate(null);
      setCompareResult(null);
    } catch (err) {
      alert("Failed to delete upload: " + err);
    }
  }, [refresh]);

  useEffect(() => {
    getUploads().then(setUploads);
  }, [refreshKey]);

  useEffect(() => {
    getStreetMappings().then(setStreetMappings);
  }, [refreshKey]);

  useEffect(() => {
    if (uploads.length >= 2) {
      const dates = [...new Set(uploads.map((u) => u.report_date))].sort().reverse();
      setToDate(dates[0]);
      setFromDate(dates[1] || dates[0]);
    }
  }, [uploads]);

  useEffect(() => {
    let active = true;
    if (fromDate && toDate) {
      getCompare(fromDate, toDate).then((result) => { if (active) setCompareResult(result); });
    }
    return () => { active = false; };
  }, [fromDate, toDate, refreshKey]);

  useEffect(() => {
    let active = true;
    getKanban(selectedCommunities.length > 0 ? selectedCommunities : undefined, toDate || undefined, fromDate || undefined)
      .then((result) => { if (active) setKanbanData(result); });
    return () => { active = false; };
  }, [selectedCommunities, fromDate, toDate, refreshKey]);

  // Distinct LWR community names (from street_community mapping)
  const lwrCommunityNames = useMemo(() => {
    const set = new Set<string>();
    for (const m of streetMappings) set.add(m.community_name);
    return Array.from(set).sort();
  }, [streetMappings]);

  const handleUpload = () => {
    refresh();
  };

  const handleSelectReports = (from: string, to: string) => {
    setFromDate(from);
    setToDate(to);
    setSelectedTransition(null);
  };

  const handleSelectTransition = (from: string, to: string) => {
    if (!from && !to) {
      setSelectedTransition(null);
    } else {
      setSelectedTransition({ from, to });
    }
  };

  const handleToggleCommunity = (community: string) => {
    setSelectedCommunities((prev) =>
      prev.includes(community) ? prev.filter((c) => c !== community) : [...prev, community]
    );
  };

  const handleSelectAllLwr = () => {
    // If everything LWR is already selected, toggle off; otherwise select all
    const allSelected = lwrCommunityNames.length > 0 &&
      lwrCommunityNames.every((c) => selectedCommunities.includes(c));
    if (allSelected) {
      setSelectedCommunities([]);
    } else {
      setSelectedCommunities([...lwrCommunityNames]);
    }
  };

  const handleLegendFilter = (filter: "changed" | "new" | "backward" | null) => {
    setLegendFilter((prev) => (prev === filter ? null : filter));
  };

  return (
    <div className="min-h-screen bg-[#f8f9fb]">
      <header className="bg-[#0c111d] text-white px-6 py-4 flex items-center justify-between">
        <div className="flex items-baseline gap-3">
          <h1 className="text-lg font-bold tracking-tight">For Tracy</h1>
          <span className="text-xs opacity-50 font-normal">Lakewood Ranch Permit Tracker</span>
        </div>
      </header>

      <main className="max-w-[1480px] mx-auto p-6 space-y-8">
        {/* Upload + Report Selection */}
        <div className="flex gap-4 items-stretch">
          <UploadZone onUpload={handleUpload} />
          <ReportSelector
            uploads={uploads}
            fromDate={fromDate}
            toDate={toDate}
            onSelect={handleSelectReports}
            onDelete={handleDeleteUpload}
          />
        </div>

        {/* Transition Summary */}
        {compareResult && compareResult.summary.length > 0 && (
          <TransitionSummary
            summary={compareResult.summary}
            selected={selectedTransition}
            onSelect={handleSelectTransition}
          />
        )}
        {compareResult && (compareResult.already_closed_new_to_report?.length ?? 0) > 0 && (
          <p className="text-xs text-gray-500 px-1" data-testid="already-closed-note">
            {compareResult.already_closed_new_to_report!.length} homes were already closed when they first
            appeared in the newer report, so they are not counted as newly closed.
          </p>
        )}

        {/* Community Filter */}
        {uploads.length > 0 && (
          <section className="space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-xs font-semibold uppercase tracking-wide text-gray-400">
                Communities
              </h2>
              {selectedCommunities.length > 0 && (
                <button
                  onClick={() => setSelectedCommunities([])}
                  className="text-[10px] text-gray-400 hover:text-gray-600 underline underline-offset-2 transition-colors"
                >
                  Clear all ({selectedCommunities.length})
                </button>
              )}
            </div>
            <CommunityFilter
              refreshKey={refreshKey}
              fromDate={fromDate || undefined}
              toDate={toDate || undefined}
              selected={selectedCommunities}
              onToggle={handleToggleCommunity}
              onClear={() => setSelectedCommunities([])}
              onSelectAllLwr={handleSelectAllLwr}
              lwrCommunityNames={lwrCommunityNames}
            />
          </section>
        )}

        {/* Subtle divider */}
        <div className="h-px bg-gray-200/60" />

        {/* Kanban Board */}
        {kanbanData && (
          <KanbanBoard
            data={kanbanData}
            selectedTransition={selectedTransition}
            legendFilter={legendFilter}
            onLegendFilter={handleLegendFilter}
          />
        )}
      </main>
    </div>
  );
}
