import { useState, useMemo } from 'react';
const DEFAULT_FILTERS = { minScore: 0, region: 'all', minPopulation: 0 };
export function useFilters(clusters) {
  const [filters, setFilters] = useState(DEFAULT_FILTERS);
  const regions = useMemo(() => {
    if (!clusters?.features) return [];
    const set = new Set(clusters.features.map((f) => f.properties?.region).filter(Boolean));
    return ['all', ...Array.from(set).sort()];
  }, [clusters]);
  const maxPopulation = useMemo(() => {
    if (!clusters?.features) return 1000000;
    return Math.max(...clusters.features.map((f) => f.properties?.population_raw || 0));
  }, [clusters]);
  const filtered = useMemo(() => {
    if (!clusters?.features) return clusters;
    return { ...clusters, features: clusters.features.filter((f) => {
      const p = f.properties || {};
      if ((p.final_score || p.score || 0) < filters.minScore) return false;
      if (filters.region !== 'all' && p.region !== filters.region) return false;
      if ((p.population_raw || 0) < filters.minPopulation) return false;
      return true;
    })};
  }, [clusters, filters]);
  const updateFilter = (key, value) => setFilters((prev) => ({ ...prev, [key]: value }));
  const resetFilters = () => setFilters(DEFAULT_FILTERS);
  return { filters, updateFilter, resetFilters, filtered, regions, maxPopulation };
}
