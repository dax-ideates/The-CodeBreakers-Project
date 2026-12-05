import { useId, useLayoutEffect, useMemo, useRef, useState, type PointerEvent, type ReactNode } from 'react';
import {
  BookOpen, CalendarClock, CircleDot, FileText, Focus, Landmark, Maximize, Minimize, Minus,
  Plus, Scale, Shield, Users, Wallet, X,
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

const NODE_W = 174;
const NODE_H = 76;
const PAD = 30;
type Point = { x: number; y: number };
type Tile = Point & { node: AtlasNode; visible: boolean };

function mapLayout(root: AtlasNode, children: Map<string, AtlasNode[]>, expanded: Set<string>) {
  const tiles: Tile[] = [{ node: root, x: 0, y: 0, visible: true }];
  const branches = children.get(root.id) ?? [];

  function place(node: AtlasNode, center: Point, angle: number, visible: boolean) {
    tiles.push({ node, ...center, visible });
    const descendants = children.get(node.id) ?? [];
    const dx = Math.cos(angle), dy = Math.sin(angle);
    const spacing = 1.25 / Math.max(Math.abs(dy) / NODE_W, Math.abs(dx) / NODE_H);
    descendants.forEach((child, index) => {
      const fan = (index - (descendants.length - 1) / 2) * spacing;
      const point = { x: center.x + dx * 205 - dy * fan, y: center.y + dy * 205 + dx * fan };
      place(child, point, angle + Math.atan2(fan, 360), visible && expanded.has(node.id));
    });
  }

  branches.forEach((node, index) => {
    const angle = -Math.PI / 3 + index * 2 * Math.PI / branches.length;
    place(node, { x: Math.cos(angle) * 260, y: Math.sin(angle) * 182 }, angle, true);
  });
  const xs = tiles.map(tile => tile.x), ys = tiles.map(tile => tile.y);
  const origin = { x: PAD + NODE_W / 2 - Math.min(...xs), y: PAD + NODE_H / 2 - Math.min(...ys) };
  const positions = new Map(tiles.filter(tile => tile.visible)
    .map(tile => [tile.node.id, { ...tile, x: tile.x + origin.x, y: tile.y + origin.y }]));
  return { positions, origin, width: Math.max(...xs) + origin.x + PAD + NODE_W / 2,
    height: Math.max(...ys) + origin.y + PAD + NODE_H / 2 };
}

function edgePoint(from: Point, toward: Point): Point {
  const dx = toward.x - from.x, dy = toward.y - from.y;
  const scale = 1 / Math.max(Math.abs(dx) / (NODE_W / 2), Math.abs(dy) / (NODE_H / 2), 1);
  return { x: from.x + dx * scale, y: from.y + dy * scale };
}

function cardPosition(shell: DOMRect, anchor: DOMRect, card: HTMLElement) {
  const margin = 10, gap = 12;
  const width = card.offsetWidth, height = card.offsetHeight;
  const center = anchor.left + anchor.width / 2 - shell.left;
  const cardSide = center >= shell.width / 2 ? 'right' : 'left';
  const left = anchor.left - shell.left - gap - width;
  const right = anchor.right - shell.left + gap;
  const fitsLeft = left >= margin && left + width <= shell.width - margin;
  const fitsRight = right >= margin && right + width <= shell.width - margin;
  const side = cardSide === 'right' ? (fitsRight ? 'right' : 'left') : (fitsLeft ? 'left' : 'right');
  const clamp = (v: number, size: number, area: number) => Math.max(margin, Math.min(v, area - size - margin));
  const anchorY = anchor.top + anchor.height / 2 - shell.top;
  if (fitsLeft || fitsRight) {
    const y = clamp(anchorY - 45, height, shell.height);
    return { x: side === 'right' ? right : left, y, origin: `${side === 'right' ? 'left' : 'right'} ${anchorY - y}px` };
  }
  const below = anchor.bottom - shell.top + gap;
  const above = anchor.top - shell.top - gap - height;
  const y = clamp(below + height <= shell.height - margin || above < margin ? below : above, height, shell.height);
  const x = clamp(center - width / 2, width, shell.width);
  return { x, y, origin: `${center - x}px ${y >= anchorY ? 'top' : 'bottom'}` };
}

export function AtlasCanvas({ graph, root, selected, expanded, children, card, onChoose, onClose }: {
  graph: AtlasGraph;
  root: AtlasNode;
  selected: string;
  expanded: Set<string>;
  children: Map<string, AtlasNode[]>;
  card: ReactNode;
  onChoose: (node: AtlasNode) => void;
  onClose: () => void;
}) {
  const { positions, origin, width, height } = useMemo(() => mapLayout(root, children, expanded), [root, children, expanded]);
  const visible = [...positions.values()];
  const [zoom, setZoom] = useState<number | null>(null);
  const [large, setLarge] = useState(false);
  const [size, setSize] = useState({ width: 0, height: 0 });
  const canvas = useRef<HTMLDivElement>(null);
  const shell = useRef<HTMLDivElement>(null);
  const panel = useRef<HTMLElement>(null);
  const buttons = useRef(new Map<string, HTMLButtonElement>());
  const previous = useRef<Point | null>(null);
  const drag = useRef<{ x: number; y: number; left: number; top: number } | null>(null);
  const identifier = useId();
  const scale = zoom ?? Math.max(.66, Math.min(1, size.width / 754 || 1));
  const offsetX = Math.max(0, (size.width - width * scale) / 2);
  const offsetY = Math.max(0, (size.height - height * scale) / 2);
  const center = { x: offsetX + origin.x * scale, y: offsetY + origin.y * scale };

  useLayoutEffect(() => {
    const element = canvas.current;
    if (!element) return;
    const update = () => setSize({ width: element.clientWidth, height: element.clientHeight });
    const resize = new ResizeObserver(update);
    update();
    resize.observe(element);
    return () => resize.disconnect();
  }, []);

  useLayoutEffect(() => {
    const element = canvas.current;
    if (!element || !size.width) return;
    if (previous.current) {
      element.scrollLeft += center.x - previous.current.x;
      element.scrollTop += center.y - previous.current.y;
    } else {
      element.scrollLeft = center.x - size.width / 2;
      element.scrollTop = center.y - size.height / 2;
    }
    previous.current = center;
  }, [center.x, center.y, size.width, size.height]);

  function positionCard() {
    const button = buttons.current.get(selected);
    const cardEl = panel.current;
    if (!button || !cardEl || !shell.current) return;
    const { x, y, origin } = cardPosition(shell.current.getBoundingClientRect(), button.getBoundingClientRect(), cardEl);
    cardEl.style.left = `${x}px`;
    cardEl.style.top = `${y}px`;
    cardEl.style.transformOrigin = origin;
  }

  useLayoutEffect(() => {
    const cardEl = panel.current;
    if (!cardEl || !positions.has(selected)) return;
    positionCard();
    const observer = new ResizeObserver(positionCard);
    observer.observe(cardEl);
    return () => observer.disconnect();
  });

  useLayoutEffect(() => {
    if (selected) panel.current?.querySelector<HTMLButtonElement>('.atlas-card-close')?.focus({ preventScroll: true });
  }, [selected]);

  function close() {
    buttons.current.get(selected)?.focus({ preventScroll: true });
    onClose();
  }

  function beginPan(event: PointerEvent<HTMLDivElement>) {
    if (event.button !== 0 || event.pointerType === 'touch' || (event.target as Element).closest('button')) return;
    const element = event.currentTarget;
    drag.current = { x: event.clientX, y: event.clientY, left: element.scrollLeft, top: element.scrollTop };
    element.setPointerCapture(event.pointerId);
  }

  function pan(event: PointerEvent<HTMLDivElement>) {
    if (!drag.current) return;
    event.currentTarget.scrollTo(drag.current.left + drag.current.x - event.clientX,
      drag.current.top + drag.current.y - event.clientY);
  }

  function fit() {
    const xs = visible.map(tile => tile.x), ys = visible.map(tile => tile.y);
    const w = Math.max(...xs) - Math.min(...xs) + NODE_W + 2 * PAD;
    const h = Math.max(...ys) - Math.min(...ys) + NODE_H + 2 * PAD;
    const next = Math.max(.22, Math.min(1, size.width / w, size.height / h));
    setZoom(next);
    requestAnimationFrame(() => canvas.current?.scrollTo({
      left: Math.max(0, (size.width - width * next) / 2) + (Math.max(...xs) + Math.min(...xs)) * next / 2 - size.width / 2,
      top: Math.max(0, (size.height - height * next) / 2) + (Math.max(...ys) + Math.min(...ys)) * next / 2 - size.height / 2,
    }));
  }

  const edges = graph.edges.filter(edge => positions.has(edge.source_id) && positions.has(edge.target_id) &&
    (edge.type === 'group' || edge.source_id === selected || edge.target_id === selected));
  const selectedTile = positions.get(selected);
  return <div className={large ? 'atlas-canvas atlas-canvas-large' : 'atlas-canvas'}>
    <div className="atlas-canvas-tools" role="group" aria-label="Graph viewport">
      <button type="button" aria-label="Zoom out" disabled={scale <= .55} onClick={() => setZoom(Math.max(.55, scale - .15))}><Minus size={16} /></button>
      <button type="button" aria-label="Zoom in" disabled={scale >= 1.6} onClick={() => setZoom(Math.min(1.6, scale + .15))}><Plus size={16} /></button>
      <button type="button" aria-label="Fit graph to view" onClick={fit}><Focus size={16} /></button>
      <button type="button" aria-label={large ? 'Restore canvas size' : 'Expand canvas'} aria-expanded={large} onClick={() => setLarge(!large)}>
        {large ? <Minimize size={16} /> : <Maximize size={16} />}
      </button>
    </div>
    <div className="atlas-canvas-frame" ref={shell} onKeyDown={event => {
      if (event.key === 'Escape' && selectedTile) { event.preventDefault(); close(); }
    }}>
      <div className="atlas-scroll" ref={canvas} tabIndex={0} aria-label="Interactive document graph"
        onScroll={positionCard} onPointerDown={beginPan} onPointerMove={pan}
        onLostPointerCapture={() => { drag.current = null; }}>
        <div className="atlas-bounds" style={{ width: Math.max(size.width, width * scale), height: Math.max(size.height, height * scale) }}>
          <div className="atlas-stage" style={{ width, height, left: offsetX, top: offsetY, transform: `scale(${scale})` }}>
            <svg width={width} height={height} aria-hidden="true" className="atlas-links">
              {edges.map(edge => {
                const source = positions.get(edge.source_id)!;
                const target = positions.get(edge.target_id)!;
                const a = edgePoint(source, target), b = edgePoint(target, source);
                const active = edge.source_id === selected || edge.target_id === selected;
                return <path key={edge.id} d={`M${a.x},${a.y} L${b.x},${b.y}`}
                  className={`atlas-link atlas-${edge.type}${active ? ' atlas-link-active' : ''}`} />;
              })}
            </svg>
            {visible.map(({ node, x, y }) => {
              const { label, Icon } = nodeKind(node.category);
              return <button key={node.id} type="button" className="atlas-node" data-kind={node.category}
                data-center={node.id === root.id} aria-expanded={selected === node.id} aria-controls={selected === node.id ? identifier : undefined}
                aria-label={node.label} ref={element => {
                  if (element) buttons.current.set(node.id, element);
                  else buttons.current.delete(node.id);
                }} style={{ left: x - NODE_W / 2, top: y - NODE_H / 2, width: NODE_W, height: NODE_H }}
                onClick={() => onChoose(node)}>
                <Icon size={19} aria-hidden="true" className="atlas-node-icon" />
                <span><small>{label}</small><strong>{node.label}</strong></span>
              </button>;
            })}
          </div>
        </div>
      </div>
      {(visible.length >= 7 || width * scale > size.width + 60) &&
        <svg className="atlas-minimap" viewBox={`0 0 ${width} ${height}`} role="img" aria-label="Miniature graph overview">
          {visible.map(({ node, x, y }) => <rect key={node.id} x={x - NODE_W / 2} y={y - NODE_H / 2}
            width={NODE_W} height={NODE_H} rx="12" data-current={node.id === selected} />)}
        </svg>}
      {selectedTile && card && <aside key={selected} id={identifier} ref={panel} className="atlas-inspector atlas-node-card"
        role="dialog" aria-labelledby={`${identifier}-title`}>
        <header className="atlas-card-heading">
          <div><p className="atlas-brand">{nodeKind(selectedTile.node.category).label}</p>
            <h3 id={`${identifier}-title`}>{selectedTile.node.label}</h3></div>
          <button type="button" className="atlas-card-close" aria-label="Close topic" onClick={close}><X size={19} /></button>
        </header>
        {card}
      </aside>}
    </div>
  </div>;
}
