import { useMemo } from 'react'
import {
  ReactFlow, Background, Controls, MiniMap, Position,
} from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import './RelationshipGraph.css'

export default function RelationshipGraph({ relationships = [] }) {
  const { nodes, edges } = useMemo(() => {
    const selected = relationships.slice(0, 100)
    const names = [...new Set(selected.flatMap((r) =>
      [r.source_id, r.target_id].filter(Boolean)
    ))]
    const ids = new Map(names.map((name, i) => [name, `node-${i}`]))

    const nodes = names.map((name, i) => ({
      id: ids.get(name),
      position: { x: (i % 4) * 250, y: Math.floor(i / 4) * 115 },
      sourcePosition: Position.Right,
      targetPosition: Position.Left,
      data: { label: name.length > 38 ? `${name.slice(0, 35)}…` : name },
      style: {
        width: 205, padding: 12, borderRadius: 9,
        background: '#17212b', color: '#e7edf5',
        border: '1px solid #526579', fontSize: 11,
      },
    }))

    const edges = selected
      .filter((r) => ids.has(r.source_id) && ids.has(r.target_id))
      .map((r, i) => ({
        id: `edge-${i}`,
        source: ids.get(r.source_id),
        target: ids.get(r.target_id),
        label: r.relation_type,
        style: { stroke: '#7c9dbb', strokeWidth: 1.5 },
        labelStyle: { fill: '#aebfd0', fontSize: 10 },
        labelBgStyle: { fill: '#111820' },
      }))

    return { nodes, edges }
  }, [relationships])

  return (
    <section className="relationship-graph-panel">
      <div className="relationship-graph-heading">
        <div>
          <h3>Relationship graph</h3>
          <p>{nodes.length} nodes · {edges.length} connections
            {relationships.length > 100 ? ' · First 100 relationships shown' : ''}
          </p>
        </div>
      </div>
      {nodes.length ? (
        <div className="relationship-graph-canvas">
          <ReactFlow nodes={nodes} edges={edges} fitView
            minZoom={0.1} maxZoom={2} nodesDraggable
            nodesConnectable={false} elementsSelectable>
            <Background color="#344250" gap={22} />
            <MiniMap nodeColor="#526579" maskColor="rgba(5,10,16,.65)" />
            <Controls />
          </ReactFlow>
        </div>
      ) : (
        <p className="relationship-graph-empty">
          No relationship records match the current search.
        </p>
      )}
    </section>
  )
}
