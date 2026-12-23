import React, { memo, useMemo } from 'react';
import { BaseEdge } from '@xyflow/react';
import { wrapGraphCaption } from './graphCaptions.js';
import { routeGraphEdge } from './graphEdgeRouting.js';

/** Retain React Flow's path/interaction behavior, with readable multiline labels. */
export default memo(function GraphMechanismEdge(props) {
  const route = useMemo(() => routeGraphEdge({ sourceId: props.source, targetId: props.target, caption: typeof props.label === 'string' ? props.label : '', pathOptions: props.pathOptions, sourceX: props.sourceX, sourceY: props.sourceY, sourcePosition: props.sourcePosition, targetX: props.targetX, targetY: props.targetY, targetPosition: props.targetPosition }), [props.source, props.target, props.label, props.pathOptions, props.sourceX, props.sourceY, props.sourcePosition, props.targetX, props.targetY, props.targetPosition]);
  const label = useMemo(() => {
    if (typeof props.label !== 'string') return props.label;
    const lines = wrapGraphCaption(props.label);
    if (lines.length <= 1) return lines[0];
    return lines.map((line, index) => <tspan key={index} x="0" dy={index ? '1.3em' : `${-(lines.length - 1) * .65}em`}>{line}</tspan>);
  }, [props.label]);
  return <BaseEdge id={props.id} path={route.path} labelX={route.labelX} labelY={route.labelY} label={label} style={props.style} markerStart={props.markerStart} markerEnd={props.markerEnd} interactionWidth={props.interactionWidth} labelShowBg={props.labelShowBg} labelBgStyle={props.labelBgStyle} labelStyle={{ ...props.labelStyle, fontSize: 16 }} labelBgPadding={[8, 6]} labelBgBorderRadius={5} />;
});
