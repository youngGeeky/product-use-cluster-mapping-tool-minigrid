import React, { useEffect, useState } from 'react';
import { RadarChart, Radar, PolarGrid, PolarAngleAxis, ResponsiveContainer, Tooltip as ReTooltip } from 'recharts';
import { fetchClusterById, exportCluster } from '../services/api';
import { triggerBlobDownload } from '../utils/download';
import { scoreColor } from './MapView';
import styles from './ClusterDetail.module.css';

function MetricRow({ label, value, unit = '', highlight }) {
  return (
    <div className={styles.metricRow}>
      <span className={styles.metricLabel}>{label}</span>
      <span className={styles.metricValue} style={highlight ? { color: highlight } : {}}>
        {value ?? '—'}{unit && value != null ? <span className={styles.unit}> {unit}</span> : ''}
      </span>
    </div>
  );
}

const DQ_LABELS = {
  real: { text: 'Real', color: 'var(--signal-high)' },
  mock: { text: 'Estimated', color: 'var(--signal-mid)' },
  missing: { text: 'Unavailable', color: 'var(--text-muted)' },
};

function ScoreBar({ label, value }) {
  const color = scoreColor(value ?? 0);
  return (
    <div className={styles.scoreBar}>
      <div className={styles.scoreBarHeader}>
        <span className={styles.scoreBarLabel}>{label}</span>
        <span className={styles.scoreBarValue} style={{ color }}>{value?.toFixed(1) ?? '—'}</span>
      </div>
      <div className={styles.scoreTrack}>
        <div className={styles.scoreFill} style={{ width: `${value ?? 0}%`, background: color }}/>
      </div>
    </div>
  );
}

export default function ClusterDetail({ clusterId, onClose }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [exporting, setExporting] = useState(false);

  const handleExport = async () => {
    setExporting(true);
    try {
      const blob = await exportCluster(clusterId, 'csv');
      triggerBlobDownload(blob, `pucmt_cluster_${clusterId}.csv`);
    } catch (e) {
      setError(e.message);
    } finally {
      setExporting(false);
    }
  };

  useEffect(() => {
    if (!clusterId) return;
    setLoading(true); setError(null);
    fetchClusterById(clusterId)
      .then(setData).catch((e) => setError(e.message)).finally(() => setLoading(false));
  }, [clusterId]);

  const radarData = data?.score_breakdown
    ? Object.entries(data.score_breakdown).map(([k, v]) => ({
        subject: k.replace(/_/g,' ').replace(/\b\w/g,(c)=>c.toUpperCase()), value: v, fullMark: 100
      })) : [];

  const mainScore = data?.score ?? 0;
  const color = scoreColor(mainScore);

  return (
    <aside className={styles.panel}>
      <div className={styles.header}>
        <div className={styles.titleBlock}>
          <span className={styles.labelTag}>CLUSTER DETAIL</span>
          {loading ? <div className={styles.skeletonTitle}/> : <h2 className={styles.title}>{data?.name || '—'}</h2>}
          {data?.country && <span style={{fontSize:'10px',color:'var(--text-muted)'}}>{data.country}</span>}
        </div>
        <div className={styles.headerActions}>
          {data && (
            <button className={styles.closeBtn} onClick={handleExport} disabled={exporting} title="Export CSV">
              <svg width="16" height="16" viewBox="0 0 16 16" fill="none"><path d="M8 1v9M5 7l3 3 3-3M2 14h12" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round"/></svg>
            </button>
          )}
          <button className={styles.closeBtn} onClick={onClose}>
            <svg width="16" height="16" viewBox="0 0 16 16" fill="none"><path d="M3 3l10 10M13 3L3 13" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round"/></svg>
          </button>
        </div>
      </div>
      {error && <div className={styles.error}>{error}</div>}
      {loading && <div className={styles.body}>{[...Array(6)].map((_,i)=><div key={i} className={styles.skeletonRow} style={{width:`${85-i*5}%`}}/>)}</div>}
      {!loading && data && (
        <div className={styles.body}>
          <div className={styles.scoreHero} style={{ borderColor: color }}>
            <div>
              <div className={styles.scoreLabel}>INVESTABILITY SCORE</div>
              <div className={styles.scoreValue} style={{ color }}>{mainScore.toFixed(1)}</div>
              <div className={styles.scoreBand} style={{ color }}>{mainScore >= 70 ? 'HIGH POTENTIAL' : mainScore >= 40 ? 'MEDIUM POTENTIAL' : 'LOW POTENTIAL'}</div>
            </div>
            <svg width="72" height="72" viewBox="0 0 72 72">
              <circle cx="36" cy="36" r="30" fill="none" stroke="rgba(255,255,255,0.06)" strokeWidth="5"/>
              <circle cx="36" cy="36" r="30" fill="none" stroke={color} strokeWidth="5"
                strokeDasharray={`${(mainScore/100)*188.5} 188.5`} strokeLinecap="round"
                transform="rotate(-90 36 36)" style={{transition:'stroke-dasharray 0.8s ease'}}/>
              <text x="36" y="41" textAnchor="middle" fill={color} fontSize="16" fontFamily="Space Mono" fontWeight="700">{Math.round(mainScore)}</text>
            </svg>
          </div>
          <div className={styles.section}>
            <div className={styles.sectionTitle}>KEY METRICS</div>
            <MetricRow label="Country"  value={data.country}/>
            <MetricRow label="Region"   value={data.region}/>
            <MetricRow label="Population" value={data.population?.toLocaleString()}/>
            <MetricRow label="Nightlight Intensity" value={data.nightlight_intensity?.toFixed(2)} unit="lux" highlight="#f5a623"/>
            <MetricRow label="Distance from Grid"   value={data.distance_from_grid?.toFixed(1)} unit="km"/>
            <MetricRow label="Solar Irradiance" value={data.solar_irradiance?.toFixed(2)} unit="kWh/m²/day" highlight="#f5a623"/>
            {data.area_km2 != null && <MetricRow label="Area" value={data.area_km2?.toFixed(1)} unit="km²"/>}
          </div>
          {data.data_quality && Object.keys(data.data_quality).length > 0 && (
            <div className={styles.section}>
              <div className={styles.sectionTitle}>DATA QUALITY</div>
              {Object.entries(data.data_quality).map(([k, v]) => {
                const dq = DQ_LABELS[v] || { text: v, color: 'var(--text-muted)' };
                return (
                  <MetricRow
                    key={k}
                    label={k.replace(/_/g,' ').replace(/\b\w/g,(c)=>c.toUpperCase())}
                    value={dq.text}
                    highlight={dq.color}
                  />
                );
              })}
            </div>
          )}
          {data.score_breakdown && (
            <div className={styles.section}>
              <div className={styles.sectionTitle}>SCORE BREAKDOWN</div>
              {Object.entries(data.score_breakdown).map(([k,v]) => (
                <ScoreBar key={k} label={k.replace(/_/g,' ').replace(/\b\w/g,(c)=>c.toUpperCase())} value={v}/>
              ))}
            </div>
          )}
          {radarData.length >= 3 && (
            <div className={styles.section}>
              <div className={styles.sectionTitle}>RADAR VIEW</div>
              <div className={styles.radarWrap}>
                <ResponsiveContainer width="100%" height={200}>
                  <RadarChart data={radarData} cx="50%" cy="50%" outerRadius={72}>
                    <PolarGrid stroke="rgba(255,255,255,0.08)"/>
                    <PolarAngleAxis dataKey="subject" tick={{fill:'#8a9ab0',fontSize:9,fontFamily:'Space Mono'}}/>
                    <Radar name="Score" dataKey="value" stroke={color} fill={color} fillOpacity={0.18} strokeWidth={1.5}/>
                    <ReTooltip contentStyle={{background:'var(--bg-elevated)',border:'1px solid var(--border-strong)',borderRadius:'6px',fontFamily:'Space Mono',fontSize:'11px'}}/>
                  </RadarChart>
                </ResponsiveContainer>
              </div>
            </div>
          )}
        </div>
      )}
    </aside>
  );
}
