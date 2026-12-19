import React, { useCallback, useEffect, useState } from 'react';

export function usePersistedWidth(storageKey: string, defaultWidth: number, minWidth: number, maxWidth: number) {
  const [width, setWidth] = useState<number>(() => {
    try {
      const saved = localStorage.getItem(storageKey);
      if (saved) {
        const parsed = parseInt(saved, 10);
        if (!Number.isNaN(parsed)) {
          return Math.max(minWidth, Math.min(maxWidth, parsed));
        }
      }
    } catch {
      /* ignore */
    }
    return defaultWidth;
  });

  const updateWidth = useCallback(
    (nextW: number) => {
      const dynamicMax =
        typeof window !== 'undefined'
          ? Math.min(maxWidth, Math.max(minWidth + 80, Math.floor(window.innerWidth * 0.62)))
          : maxWidth;
      const clamped = Math.max(minWidth, Math.min(dynamicMax, Math.round(nextW)));
      setWidth(clamped);
      try {
        localStorage.setItem(storageKey, String(clamped));
      } catch {
        /* ignore */
      }
    },
    [maxWidth, minWidth, storageKey]
  );

  const resetWidth = useCallback(() => updateWidth(defaultWidth), [defaultWidth, updateWidth]);

  return { width, updateWidth, resetWidth };
}

interface SidebarResizerProps {
  direction: 'left' | 'right';
  currentWidth: number;
  onChangeWidth: (nextWidth: number) => void;
  onResetWidth?: () => void;
}

export const SidebarResizer: React.FC<SidebarResizerProps> = ({
  direction,
  currentWidth,
  onChangeWidth,
  onResetWidth,
}) => {
  const [dragging, setDragging] = useState(false);

  useEffect(() => {
    if (!dragging) return;
    document.body.style.cursor = 'col-resize';
    document.body.style.userSelect = 'none';
    return () => {
      document.body.style.cursor = '';
      document.body.style.userSelect = '';
    };
  }, [dragging]);

  const handleMouseDown = (e: React.MouseEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.stopPropagation();
    const startX = e.clientX;
    const startW = currentWidth;
    setDragging(true);

    const onMove = (ev: MouseEvent) => {
      const dx = ev.clientX - startX;
      const next = direction === 'left' ? startW + dx : startW - dx;
      onChangeWidth(next);
    };

    const onUp = () => {
      setDragging(false);
      window.removeEventListener('mousemove', onMove);
      window.removeEventListener('mouseup', onUp);
    };

    window.addEventListener('mousemove', onMove);
    window.addEventListener('mouseup', onUp);
  };

  return (
    <div
      role="separator"
      aria-orientation="vertical"
      title="拖拽调整侧边栏宽度（双击恢复默认）"
      className={`sidebar-resizer ${dragging ? 'dragging' : ''}`}
      onMouseDown={handleMouseDown}
      onDoubleClick={() => onResetWidth?.()}
    />
  );
};
