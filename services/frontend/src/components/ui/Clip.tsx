/**
 * One line of text in a table cell, cut with "…" at the column's width, the
 * whole text on hover. For tables with a fixed layout, where a long name
 * must not make its row taller.
 */
import React from 'react';

export const Clip: React.FC<{ text: string }> = ({ text }) => (
  <span className="block truncate" title={text}>{text}</span>
);
