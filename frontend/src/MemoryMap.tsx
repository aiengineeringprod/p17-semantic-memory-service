import { useEffect, useState } from "react";
import type { MemoryMap as MemoryMapData } from "./types";
import { staggerMs, toSvg } from "./logic";

const WIDTH = 640;
const HEIGHT = 420;
const CENTRE: [number, number] = [WIDTH / 2, HEIGHT / 2];

/**
 * Inline SVG projection of the caller's memories. Points start at the centre and travel to their
 * coordinates; the query pulses; top-k hits are linked to the query. Reduced motion shows the final state.
 */
export default function MemoryMap({ map, hitIds }: { map: MemoryMapData | null; hitIds: string[] }) {
  const [settled, setSettled] = useState(false);
  useEffect(() => {
    const frame = requestAnimationFrame(() => setSettled(true));
    return () => cancelAnimationFrame(frame);
  }, []);

  if (!map) {
    return <div className="map-empty" role="status">Run a recall or load the map to plot your memories.</div>;
  }
  const hits = new Set(hitIds);
  const queryPoint = map.query_point ? toSvg(map.query_point[0], map.query_point[1], WIDTH, HEIGHT) : null;
  const pointPositions = new Map(map.points.map((point) => [point.memory_id, toSvg(point.x, point.y, WIDTH, HEIGHT)]));
  const summary = `${map.points.length} memories plotted with ${map.method}. ${hits.size} recalled hits highlighted.`;

  return <figure className="memory-map">
    <svg viewBox={`0 0 ${WIDTH} ${HEIGHT}`} role="img" aria-label={summary} className="map-svg">
      <title>Memory map</title>
      <defs>
        <radialGradient id="map-glow" cx="50%" cy="50%" r="50%">
          <stop offset="0%" stopColor="#6bd4bc" stopOpacity="0.35" />
          <stop offset="100%" stopColor="#6bd4bc" stopOpacity="0" />
        </radialGradient>
      </defs>
      <rect x="0" y="0" width={WIDTH} height={HEIGHT} rx="18" className="map-backdrop" />
      <circle cx={CENTRE[0]} cy={CENTRE[1]} r="170" fill="url(#map-glow)" />
      {[0.25, 0.5, 0.75].map((step) => <line key={`h${step}`} x1="36" x2={WIDTH - 36} y1={HEIGHT * step} y2={HEIGHT * step} className="map-grid" />)}
      {[0.25, 0.5, 0.75].map((step) => <line key={`v${step}`} y1="36" y2={HEIGHT - 36} x1={WIDTH * step} x2={WIDTH * step} className="map-grid" />)}

      {queryPoint && hitIds.map((id, index) => {
        const target = pointPositions.get(id);
        if (!target) return null;
        return <line key={`link-${id}`} x1={queryPoint[0]} y1={queryPoint[1]} x2={target[0]} y2={target[1]}
          className="map-link" style={{ animationDelay: `${staggerMs(index, 120)}ms` }} />;
      })}

      {map.points.map((point, index) => {
        const [x, y] = pointPositions.get(point.memory_id) ?? CENTRE;
        const hit = hits.has(point.memory_id);
        const classes = ["map-point", `scope-${point.scope}`, `status-${point.status}`, hit ? "is-hit" : ""].join(" ");
        return <g key={point.memory_id} className={classes} style={{
          transform: settled ? `translate(${x}px, ${y}px)` : `translate(${CENTRE[0]}px, ${CENTRE[1]}px)`,
          transitionDelay: `${staggerMs(index)}ms`,
        }}>
          <circle r={hit ? 9 : 6} />
          <title>{`${point.label} (${point.scope}, ${point.status})`}</title>
        </g>;
      })}

      {queryPoint && <g className="map-query" style={{ transform: `translate(${queryPoint[0]}px, ${queryPoint[1]}px)` }}>
        <circle r="14" className="query-pulse" />
        <circle r="5" />
        <text y="-18" textAnchor="middle">query</text>
      </g>}
      {map.points.length < 3 && <text x={WIDTH / 2} y={HEIGHT - 14} textAnchor="middle" className="map-hint">Add at least three memories to see them spread out.</text>}
    </svg>
    <figcaption className="map-legend">
      <span><i className="dot scope-team" /> Team</span>
      <span><i className="dot scope-personal" /> Personal</span>
      <span><i className="dot status-conflicting" /> Held for review</span>
      <span>Axes are PCA components scaled to [-1, 1]. Distance on this map is a visual aid, not the similarity score.</span>
    </figcaption>
  </figure>;
}
