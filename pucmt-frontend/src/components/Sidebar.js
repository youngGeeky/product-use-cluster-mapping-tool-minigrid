/**
 * Sidebar.js
 */
import React, { useState } from 'react';
import { scoreColor } from './MapView';
import styles from './Sidebar.module.css';

function ScoreRing({ score, size = 40 }) {
  const color = scoreColor(score);
  const r = (size - 6) / 2;
  const circ = 2 * Math.PI * r;
  const dash = (score / 100) * circ;
  return (
    <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`}>
      <circle cx={size/2} cy={size/2} r={r} fill="none" stroke="rgba(255,255,255,0.08)" strokeWidth="3"/>
      <circle cx={size/2} cy={size/2} r={r} fill="none" stroke={color} strokeWidth="3"
        strokeDasharray={`${dash} ${circ}`} strokeLinecap="round"
        transform={`rotate(-90 ${size/2} ${size/2})`}/>
      <text x={size/2} y={size/2+4} textAnchor="middle"
        fill={color} fontSize="10" fontFamily="Space Mono, monospace" fontWeight="700">
        {Math.round(score)}
      </text>
    </svg>
  );
}

function ClusterRow({ cluster, rank, selected, onClick }) {
  const p = cluster.properties || cluster;
  const color = scoreColor(p.final_score ?? p.score ?? 0);
  const dq = p.data_quality || {};
  const hasEstimatedData = Object.values(dq).some((v) => v === 'mock' || v === 'missing');
  return (
    <button
      className={`${styles.clusterRow} ${selected ? styles.selected : ''}`}
      onClick={() => onClick(p.id)}
      title={p.name}
    >
      <span className={styles.rank}>{String(rank).padStart(2, '0')}</span>
      <div className={styles.rowBody}>
        <div className={styles.rowName}>{p.name || 'Unnamed'}</div>
        <div className={styles.rowMeta}>
          <span className={styles.region}>{p.region || '—'}</span>
          <span className={styles.pop}>
            {p.population || p.population_raw
              ? `${((p.population || p.population_raw) / 1000).toFixed(0)}k`
              : ''}
          </span>
          {hasEstimatedData && (
            <span className={styles.dqBadge} title="Contains estimated data">Est.</span>
          )}
        </div>
      </div>
      <ScoreRing score={p.final_score ?? p.score ?? 0} size={38}/>
      <span className={styles.indicator} style={{ background: color }}/>
    </button>
  );
}

function FilterSlider({ label, min, max, value, step = 1, format, onChange }) {
  return (
    <div className={styles.filterGroup}>
      <div className={styles.filterLabel}>
        <span>{label}</span>
        <span className={styles.filterValue}>{format ? format(value) : value}</span>
      </div>
      <div className={styles.sliderTrack}>
        <input type="range" min={min} max={max} step={step} value={value}
          onChange={(e) => onChange(Number(e.target.value))}
          className={styles.slider}
          style={{ '--pct': `${((value - min) / (max - min)) * 100}%` }}
        />
      </div>
    </div>
  );
}

export default function Sidebar({
  topClusters, filters, updateFilter, resetFilters,
  regions, maxPopulation, selectedId, onSelectCluster,
  clusterCount, loading,
  activeCountry, countries,
  activeState, mapLevel,
}) {
  const [tab, setTab] = useState('clusters');

  const activeCountryMeta = (countries || []).find((c) => c.key === activeCountry);
  const activeCountryName = activeCountryMeta?.name || (activeCountry || '').replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());

  return (
    <aside className={styles.sidebar}>
      <div className={styles.header}>
        <div className={styles.logo}>
          <svg width="22" height="22" viewBox="0 0 22 22" fill="none">
            <polygon points="11,2 20,7 20,15 11,20 2,15 2,7" stroke="#f5a623" strokeWidth="1.5" fill="rgba(245,166,35,0.1)"/>
            <circle cx="11" cy="11" r="3" fill="#f5a623"/>
          </svg>
          <span>PUCMT</span>
        </div>
        {activeState && (
          <div className={styles.levelBadge}>Communities in {activeState}</div>
        )}
        <div className={styles.countBadge}>
          {loading ? <span className={styles.pulse}>…</span> : <span>{clusterCount ?? 0} clusters</span>}
        </div>
      </div>

      <div className={styles.tabs}>
        <button className={`${styles.tab} ${tab === 'clusters' ? styles.tabActive : ''}`}
          onClick={() => setTab('clusters')}>Top Clusters</button>
        <button className={`${styles.tab} ${tab === 'filters' ? styles.tabActive : ''}`}
          onClick={() => setTab('filters')}>Filters</button>
      </div>

      {tab === 'clusters' && (
        <div className={styles.listWrap}>
          {loading ? (
            <div className={styles.empty}>
              {[...Array(5)].map((_, i) => (
                <div key={i} className={styles.skeleton} style={{ animationDelay: `${i * 80}ms` }}/>
              ))}
            </div>
          ) : topClusters?.length ? (
            topClusters.map((c, i) => (
              <ClusterRow
                key={c.properties?.id ?? c.id ?? i}
                cluster={c} rank={i + 1}
                selected={String(c.properties?.id ?? c.id) === String(selectedId)}
                onClick={onSelectCluster}
              />
            ))
          ) : (
            <div className={styles.empty}><span>No clusters found</span></div>
          )}
        </div>
      )}

      {tab === 'filters' && (
        <div className={styles.filterWrap}>
          {activeState && (
            <div className={styles.breadcrumb}>
              <span className={styles.breadcrumbItem}>{activeCountryName}</span>
              <span className={styles.breadcrumbSep}>›</span>
              <span className={styles.breadcrumbActive}>{activeState}</span>
            </div>
          )}

          <div className={styles.countryLabel}>
            <span className={styles.countryLabelText}>Filtering within</span>
            <span className={styles.countryLabelName}>{activeCountryName}</span>
          </div>

          <FilterSlider label="Min Score" min={0} max={100} step={1}
            value={filters.minScore} format={(v) => `${v}`}
            onChange={(v) => updateFilter('minScore', v)}/>

          <FilterSlider label="Min Population" min={0} max={maxPopulation} step={1000}
            value={filters.minPopulation}
            format={(v) => v >= 1000 ? `${(v/1000).toFixed(0)}k` : v}
            onChange={(v) => updateFilter('minPopulation', v)}/>

          <div className={styles.filterGroup}>
            <div className={styles.filterLabel}><span>Region</span></div>
            <select className={styles.select} value={filters.region}
              onChange={(e) => updateFilter('region', e.target.value)}>
              {regions.map((r) => (
                <option key={r} value={r}>{r === 'all' ? 'All Regions' : r}</option>
              ))}
            </select>
          </div>

          <button className={styles.resetBtn} onClick={resetFilters}>Reset Filters</button>
        </div>
      )}

      <div className={styles.footer}>
        <span>FastAPI Backend</span>
        <span className={styles.dot}>●</span>
        <span>{activeState ? activeState : activeCountryName}</span>
      </div>
    </aside>
  );
}
