import React, { useState, useEffect, useCallback } from 'react';
import MapView from '../components/MapView';
import Sidebar from '../components/Sidebar';
import ClusterDetail from '../components/ClusterDetail';
import { fetchClusters, fetchTopClusters, fetchHeatmap, fetchCountries, fetchStates, exportClusters } from '../services/api';
import { useFilters } from '../hooks/useFilters';
import { triggerBlobDownload } from '../utils/download';
import styles from './Dashboard.module.css';

/* ── Status bar with country + state switcher ───────────── */
function StatusBar({
  loading, error, clusterCount,
  showHeatmap, onToggleHeatmap,
  countries, activeCountry, onCountryChange,
  stateList, activeState, onStateChange,
  onExport, exporting,
}) {
  return (
    <div className={styles.statusBar}>
      <div className={styles.brand}>
        <svg width="18" height="18" viewBox="0 0 18 18" fill="none">
          <polygon points="9,1 17,5.5 17,12.5 9,17 1,12.5 1,5.5"
            stroke="#f5a623" strokeWidth="1.4" fill="rgba(245,166,35,0.08)"/>
          <circle cx="9" cy="9" r="2.5" fill="#f5a623"/>
        </svg>
        <span className={styles.brandName}>Productive Use Cluster Mapping Tool</span>
        <span className={styles.version}>v1.0</span>
      </div>

      <div className={styles.countrySwitcher}>
        <svg width="12" height="12" viewBox="0 0 12 12" fill="none" style={{marginRight:4}}>
          <circle cx="6" cy="6" r="5" stroke="#f5a623" strokeWidth="1.2"/>
          <path d="M6 1 Q8 4 6 6 Q4 8 6 11" stroke="#f5a623" strokeWidth="1" fill="none"/>
          <line x1="1" y1="6" x2="11" y2="6" stroke="#f5a623" strokeWidth="1"/>
        </svg>
        <select
          className={styles.countrySelect}
          value={activeCountry}
          onChange={(e) => onCountryChange(e.target.value)}
          disabled={!countries.length}
        >
          {countries.length === 0 && (
            <option value="">Loading countries…</option>
          )}
          {['West Africa','East Africa','Central Africa','Southern Africa','North Africa', 'Europe'].map((region) => {
            const regionCountries = countries.filter((c) => c.region === region);
            if (!regionCountries.length) return null;
            return (
              <optgroup key={region} label={region}>
                {regionCountries.map((c) => (
                  <option key={c.key} value={c.key}>{c.name}</option>
                ))}
              </optgroup>
            );
          })}
        </select>
      </div>

      {stateList.length > 0 && (
        <>
          <div className={styles.switcherSeparator}/>
          <div className={styles.stateSwitcher}>
            <select
              className={styles.stateSelect}
              value={activeState || ''}
              onChange={(e) => onStateChange(e.target.value || null)}
            >
              <option value="">All States</option>
              {stateList.map((s) => (
                <option key={s} value={s}>{s}</option>
              ))}
            </select>
          </div>
        </>
      )}

      <div className={styles.statusCentre}>
        {loading && <span className={styles.statusLoading}>⟳ Loading…</span>}
        {error   && <span className={styles.statusError}>⚠ {error}</span>}
        {!loading && !error && (
          <span className={styles.statusOk}>
            <span className={styles.dot}>●</span>
            {clusterCount} clusters loaded
          </span>
        )}
      </div>

      <div className={styles.controls}>
        <button
          className={`${styles.ctrl} ${showHeatmap ? styles.ctrlActive : ''}`}
          onClick={onToggleHeatmap}
        >
          <svg width="14" height="14" viewBox="0 0 14 14" fill="none">
            <circle cx="7" cy="7" r="6" stroke="currentColor" strokeWidth="1.3"/>
            <circle cx="7" cy="7" r="3" fill="currentColor" opacity="0.5"/>
          </svg>
          Heatmap
        </button>
        <button className={styles.ctrl} onClick={onExport} disabled={exporting}>
          <svg width="14" height="14" viewBox="0 0 14 14" fill="none">
            <path d="M7 1v8M4 6l3 3 3-3M2 12h10" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" strokeLinejoin="round"/>
          </svg>
          {exporting ? 'Exporting…' : 'Export CSV'}
        </button>
      </div>
    </div>
  );
}

/* ── Dashboard ───────────────────────────────────────────── */
export default function Dashboard() {
  const [clusters,    setClusters]    = useState(null);
  const [topClusters, setTopClusters] = useState([]);
  const [heatmapData, setHeatmapData] = useState([]);
  const [selectedId,  setSelectedId]  = useState(null);
  const [showHeatmap, setShowHeatmap] = useState(false);
  const [loading,     setLoading]     = useState(true);
  const [error,       setError]       = useState(null);
  const [exporting,   setExporting]   = useState(false);

  const [countries,      setCountries]      = useState([]);
  const [activeCountry,  setActiveCountry]  = useState('nigeria');
  const [mapCenter,      setMapCenter]      = useState([9.082, 8.675]);
  const [mapZoom,        setMapZoom]        = useState(6);

  const [activeState, setActiveState] = useState(null);
  const [stateList,   setStateList]   = useState([]);
  const [mapLevel,    setMapLevel]    = useState('state');

  const { filters, updateFilter, resetFilters, filtered, regions, maxPopulation } = useFilters(clusters);

  useEffect(() => {
    fetchCountries()
      .then((data) => {
        setCountries(data.countries || []);
        if (data.active_country) {
          setActiveCountry(data.active_country);
          const meta = (data.countries || []).find((c) => c.key === data.active_country);
          if (meta) {
            setMapCenter(meta.center);
            setMapZoom(6);
          }
        }
      })
      .catch((e) => console.warn('Could not load countries:', e.message));
  }, []);

  useEffect(() => {
    if (!activeCountry) return;
    fetchStates(activeCountry)
      .then((data) => {
        setStateList(Array.isArray(data) ? data : data?.states ?? []);
      })
      .catch(() => setStateList([]));
  }, [activeCountry]);

  const loadData = useCallback(
    async (countryKey, level = 'state', stateName = null) => {
      setLoading(true);
      setError(null);
      try {
        const isCommunity = level === 'community';

        const [clusterData, topData, heatData] = await Promise.allSettled([
          fetchClusters({
            country:   countryKey,
            level:     level,
            state:     stateName,
            page_size: isCommunity ? 1000 : 100,
          }),
          fetchTopClusters(countryKey, isCommunity ? 50 : 20, level, stateName),
          fetchHeatmap(countryKey, level),
        ]);

        if (clusterData.status === 'fulfilled') setClusters(clusterData.value);
        else throw new Error(clusterData.reason?.message || 'Failed to load clusters');

        if (topData.status === 'fulfilled') {
          const raw = topData.value;
          setTopClusters(Array.isArray(raw) ? raw : raw?.features ?? []);
        }

        if (heatData.status === 'fulfilled') {
          const raw = heatData.value;
          setHeatmapData(raw?.points ?? (Array.isArray(raw) ? raw : []));
        }
      } catch (e) {
        setError(e.message);
      } finally {
        setLoading(false);
      }
    },
    []
  );

  useEffect(() => { loadData(activeCountry); }, []); // eslint-disable-line

  const handleCountryChange = useCallback((newCountryKey) => {
    setActiveCountry(newCountryKey);
    setActiveState(null);
    setMapLevel('state');
    setSelectedId(null);

    const meta = countries.find((c) => c.key === newCountryKey);
    if (meta) {
      setMapCenter(meta.center);
      setMapZoom(6);
    }

    loadData(newCountryKey, 'state', null);
  }, [countries, loadData]);

  const handleStateChange = useCallback((stateName) => {
    if (!stateName) {
      setActiveState(null);
      setMapLevel('state');
      // Restore country centre so MapView flies back
      const meta = countries.find((c) => c.key === activeCountry);
      if (meta) {
        setMapCenter(meta.center);
        setMapZoom(6);
      }
      loadData(activeCountry, 'state', null);
    } else {
      setActiveState(stateName);
      setMapLevel('community');
      // Do not set mapCenter — MapView fitBounds to loaded clusters handles zoom
      setMapZoom(10);
      loadData(activeCountry, 'community', stateName);
    }
    setSelectedId(null);
  }, [activeCountry, countries, loadData]);

  const handleSelect = useCallback((id) => {
    setSelectedId((prev) => (String(prev) === String(id) ? null : id));
  }, []);

  const handleExport = useCallback(async () => {
    setExporting(true);
    try {
      const blob = await exportClusters(
        {
          country:        activeCountry,
          level:          mapLevel,
          state:          activeState || undefined,
          min_score:      filters.minScore,
          region:         filters.region !== 'all' ? filters.region : undefined,
          min_population: filters.minPopulation,
        },
        'csv'
      );
      triggerBlobDownload(blob, `pucmt_${activeCountry}_clusters.csv`);
    } catch (e) {
      setError(e.message);
    } finally {
      setExporting(false);
    }
  }, [activeCountry, mapLevel, activeState, filters]);

  const clusterCount = filtered?.features?.length ?? 0;

  return (
    <div className={styles.root}>
      <StatusBar
        loading={loading} error={error}
        clusterCount={clusterCount}
        showHeatmap={showHeatmap}
        onToggleHeatmap={() => setShowHeatmap((v) => !v)}
        countries={countries}
        activeCountry={activeCountry}
        onCountryChange={handleCountryChange}
        stateList={stateList}
        activeState={activeState}
        onStateChange={handleStateChange}
        onExport={handleExport}
        exporting={exporting}
      />
      <div className={styles.layout}>
        <Sidebar
          topClusters={topClusters}
          filters={filters}
          updateFilter={updateFilter}
          resetFilters={resetFilters}
          regions={regions}
          maxPopulation={maxPopulation}
          selectedId={selectedId}
          onSelectCluster={handleSelect}
          clusterCount={clusterCount}
          loading={loading}
          activeCountry={activeCountry}
          countries={countries}
          activeState={activeState}
          mapLevel={mapLevel}
        />
        <main className={styles.mapWrap}>
          <div className={styles.legend}>
            <div className={styles.legendItem}><span className={styles.dot} style={{background:'#22c55e'}}/><span>High ≥70</span></div>
            <div className={styles.legendItem}><span className={styles.dot} style={{background:'#eab308'}}/><span>Mid 40–70</span></div>
            <div className={styles.legendItem}><span className={styles.dot} style={{background:'#ef4444'}}/><span>Low &lt;40</span></div>
          </div>
          {!loading && !error && clusterCount === 0 && (
            <div className={styles.emptyOverlay}>
              <p>No clusters match current filters</p>
            </div>
          )}
          <MapView
            clusters={filtered}
            heatmapData={heatmapData}
            showHeatmap={showHeatmap}
            selectedId={selectedId}
            onSelectCluster={handleSelect}
            mapCenter={mapCenter}
            mapZoom={mapZoom}
            mapLevel={mapLevel}
          />
        </main>
        {selectedId && (
          <ClusterDetail
            key={selectedId}
            clusterId={selectedId}
            onClose={() => setSelectedId(null)}
          />
        )}
      </div>
    </div>
  );
}
