import { useId, useLayoutEffect, useMemo, useRef, useState, type PointerEvent } from 'react';
import {
  BookOpen, CalendarClock, ChevronDown, ChevronRight, CircleDot, FileText, Focus,
  Landmark, Maximize, Minimize, Minus, Plus, Scale, Shield, Users, Wallet,
} from 'lucide-react';
import type { AtlasGraph, AtlasNode } from '../atlas';

const categories = {
  document: { label: 'Document', Icon: FileText },
  party: { label: 'Stakeholder', Icon: Users },
  right: { label: 'Right', Icon: Scale },
  obligation: { label: 'Obligation', Icon: Landmark },
  definition: { label: 'Definition', Icon: BookOpen },
  finance: { label: 'Financial term', Icon: Wallet },
  restriction: { label: 'Restriction', Icon: Shield },
  exception: { label: 'Exception', Icon: Shield },
  timing: { label: 'Timing', Icon: CalendarClock },
  penalty: { label: 'Penalty', Icon: Scale },
  termination: { label: 'Termination', Icon: Scale },
  topic: { label: 'Topic', Icon: CircleDot },
};

export function nodeKind(category: string) {
  return categories[category as keyof typeof categories] ?? categories.topic;
}

const NODE_W = 198;
const NODE_H = 80;
const STEP_X = 224;
const STEP_Y = 142;
const PAD = 24;

function layout(root: AtlasNode, children: Map<string, AtlasNode[]>, expanded: Set<string>) {
  const positions = new Map<string, { node: AtlasNode; x: number; y: number }>();
  let leaf = 0;
  let deepest = 0;
  function place(node: AtlasNode, depth: number): number {
    const branches = expanded.has(node.id) ? children.get(node.id) ?? [] : [];
    const centers = branches.map(branch => place(branch, depth + 1));
    const x: number = centers.length ? (centers[0] + centers[centers.length - 1]) / 2 : PAD + leaf++ * STEP_X;
    const y = PAD + depth * STEP_Y;
    deepest = Math.max(deepest, y);
    positions.set(node.id, { node, x, y });
    return x;
  }
  place(root, 0);
  return { positions, width: (leaf - 1) * STEP_X + NODE_W + PAD * 2, height: deepest + NODE_H + PAD };
}

export function AtlasCanvas({ graph, root, selected, expanded, children, onChoose }: {
  graph: AtlasGraph;
  root: AtlasNode;
  selected: string;
  expanded: Set<string>;
  children: Map<string, AtlasNode[]>;
  onChoose: (node: AtlasNode) => void;
}) {
  const { positions, width, height } = useMemo(() => layout(root, children, expanded), [root, children, expanded]);
  const visible = [...positions.values()].sort((a, b) => a.y - b.y || a.x - b.x);
  const [zoom, setZoom] = useState(1);
  const [large, setLarge] = useState(false);
  const [viewportWidth, setViewportWidth] = useState(0);
  const [viewportHeight, setViewportHeight] = useState(0);
  const canvas = useRef<HTMLDivElement>(null);
  const drag = useRef<{ x: number; y: number; left: number; top: number } | null>(null);
  const arrow = useId();
  const scaledWidth = width * zoom;
  const scaledHeight = height * zoom;
  const xOffset = Math.max(0, (viewportWidth - scaledWidth) / 2);
  const yOffset = Math.max(0, Math.min(32, (viewportHeight - scaledHeight) / 2));
  const center = positions.get(selected) ?? positions.get(root.id);

  useLayoutEffect(() => {
    const element = canvas.current;
    if (!element) return;
    const resize = new ResizeObserver(() => {
      setViewportWidth(element.clientWidth);
      setViewportHeight(element.clientHeight);
    });
    resize.observe(element);
    return () => resize.disconnect();
  }, []);

  useLayoutEffect(() => {
    if (!center) return;
    canvas.current?.scrollTo({
      left: xOffset + (center.x + NODE_W / 2) * zoom - viewportWidth / 2,
      top: yOffset + (center.y + NODE_H / 2) * zoom - viewportHeight / 2,
    });
  }, [center?.x, center?.y, zoom, xOffset, yOffset, viewportWidth, viewportHeight, selected]);

  function beginPan(event: PointerEvent<HTMLDivElement>) {
    if (event.button !== 0 || event.pointerType === 'touch' || (event.target as Element).closest('button')) return;
    const element = event.currentTarget;
    drag.current = { x: event.clientX, y: event.clientY, left: element.scrollLeft, top: element.scrollTop };
    element.setPointerCapture(event.pointerId);
  }

  function pan(event: PointerEvent<HTMLDivElement>) {
    if (!drag.current) return;
    event.currentTarget.scrollTo(
      drag.current.left + drag.current.x - event.clientX,
      drag.current.top + drag.current.y - event.clientY,
    );
  }

  const edges = graph.edges.filter(edge => positions.has(edge.source_id) && positions.has(edge.target_id)
    && (edge.type === 'group' || [edge.source_id, edge.target_id].includes(selected)));
  const related = new Set(edges.filter(edge => [edge.source_id, edge.target_id].includes(selected))
    .flatMap(edge => [edge.source_id, edge.target_id]));

  return (
    <div className={large ? 'atlas-canvas atlas-canvas-large' : 'atlas-canvas'}>
      <div className="atlas-canvas-tools" role="group" aria-label="Graph viewport">
        <button type="button" aria-label="Zoom out" disabled={zoom <= .65} onClick={() => setZoom(Math.max(.65, zoom - .15))}><Minus size={16} /></button>
        <button type="button" aria-label="Zoom in" disabled={zoom >= 1.6} onClick={() => setZoom(Math.min(1.6, zoom + .15))}><Plus size={16} /></button>
        <button type="button" aria-label="Fit graph to view" title="Fit graph to view" onClick={() =>
          setZoom(Math.max(.12, Math.min(1, viewportWidth / width, viewportHeight / height)))}><Focus size={16} /></button>
        <button type="button" aria-label={large ? 'Restore canvas size' : 'Expand canvas'} aria-expanded={large} onClick={() => setLarge(!large)}>
          {large ? <Minimize size={16} /> : <Maximize size={16} />}
        </button>
      </div>
      <div className="atlas-scroll" ref={canvas} tabIndex={0} aria-label="Interactive document graph"
        onPointerDown={beginPan} onPointerMove={pan} onLostPointerCapture={() => { drag.current = null; }}>
        <div style={{ width: Math.max(viewportWidth, scaledWidth), height: scaledHeight + yOffset }} className="atlas-bounds">
          <div className="atlas-stage" style={{ width, height, left: xOffset, top: yOffset, transform: `scale(${zoom})` }}>
            <svg width={width} height={height} aria-hidden="true" className="atlas-links">
              <defs><marker id={arrow} viewBox="0 0 8 8" refX="7" refY="4" markerWidth="6" markerHeight="6" orient="auto">
                <path d="M0 0L8 4L0 8z" />
              </marker></defs>
              {edges.map(edge => {
                const a = positions.get(edge.source_id)!;
                const b = positions.get(edge.target_id)!;
                const active = [edge.source_id, edge.target_id].includes(selected);
                const x1 = a.x + NODE_W / 2, x2 = b.x + NODE_W / 2;
                const y1 = a.y + (edge.type === 'group' ? NODE_H : NODE_H / 2);
                const y2 = b.y + (edge.type === 'group' ? 0 : NODE_H / 2);
                const mid = (y1 + y2) / 2;
                const line = edge.type === 'group'
                  ? `M${x1},${y1} C${x1},${mid} ${x2},${mid} ${x2},${y2}`
                  : `M${x1},${y1} Q${(x1 + x2) / 2},${mid - 74} ${x2},${y2}`;
                return <path key={edge.id} d={line} className={`atlas-link atlas-${edge.type} ${active ? 'atlas-link-active' : ''}`}
                  markerEnd={edge.type === 'group' ? `url(#${arrow})` : undefined} />;
              })}
            </svg>
            {visible.map(({ node, x, y }) => {
              const { label, Icon } = nodeKind(node.category);
              const hasChildren = !!children.get(node.id)?.length;
              const offspring = hasChildren ? (expanded.has(node.id) ? 'Expanded' : 'Collapsed') :
                node.expansion === 'available' ? 'Further exploration available' : 'End of branch';
              return <button key={node.id} type="button" className="atlas-node"
                data-kind={node.category} data-related={related.has(node.id)} aria-pressed={selected === node.id}
                aria-expanded={hasChildren ? expanded.has(node.id) : undefined}
                aria-label={`${node.label}, ${label}, ${offspring}`}
                style={{ left: x, top: y, width: NODE_W, height: NODE_H }} onClick={() => onChoose(node)}>
                <Icon size={19} aria-hidden="true" className="atlas-node-icon" />
                <span><small>{label}</small><strong>{node.label}</strong></span>
                {hasChildren ? (expanded.has(node.id) ? <ChevronDown size={16} /> : <ChevronRight size={16} />) :
                  node.expansion === 'available' ? <Plus size={15} /> : null}
              </button>;
            })}
          </div>
        </div>
      </div>
      {(visible.length >= 7 || scaledWidth > viewportWidth + 60) && (
        <svg className="atlas-minimap" viewBox={`0 0 ${width} ${height}`} role="img" aria-label="Miniature graph overview">
          {visible.map(({ node, x, y }) =>
            <rect key={node.id} x={x} y={y} width={NODE_W} height={NODE_H} rx="12" data-current={node.id === selected} />)}
        </svg>
      )}
    </div>
  );
}
