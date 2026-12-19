import React, { useState } from 'react';
import { RotateCcw, X, ZoomIn, ZoomOut } from 'lucide-react';

interface ImageLightboxProps {
  image: { url: string; caption?: string } | null;
  onClose: () => void;
}

export const ImageLightbox: React.FC<ImageLightboxProps> = ({ image, onClose }) => {
  const [scale, setScale] = useState(1);
  const [offset, setOffset] = useState({ x: 0, y: 0 });
  const [dragging, setDragging] = useState(false);
  const [dragStart, setDragStart] = useState({ x: 0, y: 0 });

  if (!image) return null;

  return (
    <div
      className="modal-backdrop"
      onClick={onClose}
      onWheel={(e) => {
        e.preventDefault();
        setScale((s) => Math.max(0.4, Math.min(4.0, +(s - e.deltaY * 0.0015).toFixed(2))));
      }}
    >
      <div
        onClick={(e) => e.stopPropagation()}
        style={{
          position: 'relative',
          width: '90vw',
          height: '86vh',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          overflow: 'hidden',
        }}
      >
        <div
          style={{
            position: 'absolute',
            top: 10,
            right: 14,
            zIndex: 10,
            display: 'flex',
            gap: 6,
            background: 'var(--bg-elevated)',
            border: '1px solid var(--border-strong)',
            borderRadius: 8,
            padding: 4,
          }}
        >
          <button type="button" className="tb-btn" onClick={() => setScale((s) => Math.max(0.4, +(s - 0.25).toFixed(2)))}>
            <ZoomOut size={14} />
          </button>
          <span style={{ fontSize: 12, lineHeight: '26px', padding: '0 4px' }}>{Math.round(scale * 100)}%</span>
          <button type="button" className="tb-btn" onClick={() => setScale((s) => Math.min(4, +(s + 0.25).toFixed(2)))}>
            <ZoomIn size={14} />
          </button>
          <button
            type="button"
            className="tb-btn"
            onClick={() => {
              setScale(1);
              setOffset({ x: 0, y: 0 });
            }}
          >
            <RotateCcw size={13} />
          </button>
          <button type="button" className="tb-btn" onClick={onClose}>
            <X size={15} />
          </button>
        </div>

        <img
          src={image.url}
          alt={image.caption || '插图放大'}
          draggable={false}
          onMouseDown={(e) => {
            setDragging(true);
            setDragStart({ x: e.clientX - offset.x, y: e.clientY - offset.y });
          }}
          onMouseMove={(e) => {
            if (!dragging) return;
            setOffset({ x: e.clientX - dragStart.x, y: e.clientY - dragStart.y });
          }}
          onMouseUp={() => setDragging(false)}
          onMouseLeave={() => setDragging(false)}
          style={{
            maxWidth: '88vw',
            maxHeight: '80vh',
            background: '#fff',
            borderRadius: 8,
            padding: 8,
            transform: `translate(${offset.x}px, ${offset.y}px) scale(${scale})`,
            cursor: dragging ? 'grabbing' : 'grab',
            userSelect: 'none',
          }}
        />
      </div>
    </div>
  );
};
