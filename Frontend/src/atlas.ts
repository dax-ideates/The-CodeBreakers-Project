import type { Citation } from './api';

export interface AtlasSource extends Citation {
  id: string;
  chunk_id: string;
  document_id: string;
  excerpt: string;
}

export interface AtlasNode {
  id: string;
  label: string;
  category: string;
  description: string;
  takeaway: string | null;
  details: { question: string; answer: string; citations: AtlasSource[] }[];
  parent_id: string | null;
  clause: string | null;
  expansion: 'available' | 'complete' | 'exhausted';
  citations: AtlasSource[];
}

export interface AtlasEdge {
  id: string;
  source_id: string;
  target_id: string;
  type: 'group' | 'legal';
  relationship: string | null;
  citations: AtlasSource[];
}

export interface AtlasGraph {
  document_id: string;
  root_id: string;
  verification?: 'full' | 'partial';
  nodes: AtlasNode[];
  edges: AtlasEdge[];
  timeline: {
    title: string;
    timing: string;
    timing_type: 'absolute' | 'relative';
    description: string;
    citations: AtlasSource[];
  }[];
  coverage: {
    selected_chunks: number;
    total_chunks: number;
    selected_pages: number;
    total_pages: number;
  };
}

export interface AtlasResult {
  graph: AtlasGraph;
  requests_used: number;
  request_limit: number;
  cached: boolean;
}

export interface ResearchResult {
  topic: string;
  jurisdiction: string;
  ideas: string[];
  findings: { heading: string; answer: string; source_url: string }[];
  sources: string[];
}
