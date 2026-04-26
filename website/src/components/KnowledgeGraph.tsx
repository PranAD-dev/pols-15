import { useEffect, useRef } from 'react';
import * as d3 from 'd3';
import type { Entity, Relationship } from '@/lib/api';

interface Props {
  entities: Entity[];
  relationships: Relationship[];
}

interface Node extends d3.SimulationNodeDatum {
  id: string;
  type: string;
  description: string;
}

const TYPE_COLORS: Record<string, string> = {
  stakeholder: '#7c5cff',
  agency: '#00e0c2',
  demographic: '#ff7a59',
  org: '#ffd166',
  concept: '#9aa0a6',
};

export default function KnowledgeGraph({ entities, relationships }: Props) {
  const svgRef = useRef<SVGSVGElement>(null);

  useEffect(() => {
    if (!svgRef.current || !entities.length) return;
    const svg = d3.select(svgRef.current);
    svg.selectAll('*').remove();

    const { width, height } = svgRef.current.getBoundingClientRect();
    const nodes: Node[] = entities.map((e) => ({ id: e.name, type: e.type, description: e.description }));
    const links = relationships
      .filter((r) => entities.some((e) => e.name === r.source) && entities.some((e) => e.name === r.target))
      .map((r) => ({ source: r.source, target: r.target, relation: r.relation }));

    const sim = d3
      .forceSimulation<Node>(nodes)
      .force(
        'link',
        d3
          .forceLink<Node, any>(links)
          .id((d) => d.id)
          .distance(120)
          .strength(0.5)
      )
      .force('charge', d3.forceManyBody().strength(-340))
      .force('center', d3.forceCenter(width / 2, height / 2))
      .force('collide', d3.forceCollide<Node>().radius(40));

    const g = svg.append('g');
    svg.call(
      d3
        .zoom<SVGSVGElement, unknown>()
        .scaleExtent([0.4, 2.5])
        .on('zoom', (e) => g.attr('transform', e.transform))
    );

    const link = g
      .append('g')
      .selectAll('line')
      .data(links)
      .join('line')
      .attr('stroke', 'rgba(255,255,255,0.18)')
      .attr('stroke-width', 1.2);

    const linkLabel = g
      .append('g')
      .selectAll('text')
      .data(links)
      .join('text')
      .attr('font-family', '"JetBrains Mono", ui-monospace, monospace')
      .attr('font-size', 9)
      .attr('fill', 'rgba(255,255,255,0.35)')
      .attr('text-anchor', 'middle')
      .text((d: any) => d.relation);

    const node = g
      .append('g')
      .selectAll('g')
      .data(nodes)
      .join('g')
      .style('cursor', 'pointer')
      .call(
        d3
          .drag<SVGGElement, Node>()
          .on('start', (event, d) => {
            if (!event.active) sim.alphaTarget(0.3).restart();
            d.fx = d.x;
            d.fy = d.y;
          })
          .on('drag', (event, d) => {
            d.fx = event.x;
            d.fy = event.y;
          })
          .on('end', (event, d) => {
            if (!event.active) sim.alphaTarget(0);
            d.fx = null;
            d.fy = null;
          })
      );

    node
      .append('circle')
      .attr('r', 14)
      .attr('fill', (d) => TYPE_COLORS[d.type] || '#aaa')
      .attr('fill-opacity', 0.18)
      .attr('stroke', (d) => TYPE_COLORS[d.type] || '#aaa')
      .attr('stroke-width', 1.5);

    node
      .append('text')
      .text((d) => d.id)
      .attr('x', 18)
      .attr('y', 4)
      .attr('font-family', 'Inter, system-ui, sans-serif')
      .attr('font-size', 12)
      .attr('font-weight', 600)
      .attr('fill', '#f5f7fb')
      .attr('paint-order', 'stroke')
      .attr('stroke', 'rgba(5,6,10,0.85)')
      .attr('stroke-width', 3);

    node.append('title').text((d) => `${d.id} (${d.type})\n${d.description}`);

    sim.on('tick', () => {
      link
        .attr('x1', (d: any) => d.source.x)
        .attr('y1', (d: any) => d.source.y)
        .attr('x2', (d: any) => d.target.x)
        .attr('y2', (d: any) => d.target.y);
      linkLabel
        .attr('x', (d: any) => (d.source.x + d.target.x) / 2)
        .attr('y', (d: any) => (d.source.y + d.target.y) / 2);
      node.attr('transform', (d) => `translate(${d.x},${d.y})`);
    });

    return () => {
      sim.stop();
    };
  }, [entities, relationships]);

  return (
    <div className="relative w-full h-full">
      <svg ref={svgRef} className="w-full h-full" />
      <div className="absolute bottom-3 left-3 flex flex-wrap gap-2 text-[10px] font-mono">
        {Object.entries(TYPE_COLORS).map(([t, c]) => (
          <div key={t} className="flex items-center gap-1.5 px-2 py-1 rounded-md bg-bg/80 border border-edge">
            <span className="w-2 h-2 rounded-full" style={{ background: c }} />
            <span className="text-muted">{t}</span>
          </div>
        ))}
      </div>
    </div>
  );
}
