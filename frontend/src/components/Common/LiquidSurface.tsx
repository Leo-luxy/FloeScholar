import React, { forwardRef, useRef } from 'react';
import { Glass, type GlassLookInput, type MaterialPresetName } from 'open-glass-ui';

export interface LiquidSurfaceProps extends Omit<React.HTMLAttributes<HTMLElement>, 'color'> {
  as?: 'div' | 'section' | 'nav' | 'aside' | 'span';
  material?: MaterialPresetName;
  interactive?: boolean;
  /** 贴合窗口边缘的停靠面板（顶栏/左轨/侧栏），关闭整圈发光白边避免生硬方框 */
  docked?: boolean;
  look?: GlassLookInput;
  tone?: 'light' | 'dark' | 'auto';
  className?: string;
  children?: React.ReactNode;
}

/**
 * 基于 OpenGlass UI (`open-glass-ui`) 封装的 Apple 官方风格清透液态玻璃表面组件。
 * 区分「停靠结构栏（docked）」与「悬浮玻璃层（floating）」，消除刺眼白框并支持指针掠射光泽。
 */
export const LiquidSurface = forwardRef<HTMLElement, LiquidSurfaceProps>(
  (
    {
      as = 'div',
      material = 'regular',
      interactive = false,
      docked = false,
      look,
      tone = 'auto',
      className = '',
      style,
      onPointerMove,
      onPointerLeave,
      children,
      ...rest
    },
    ref
  ) => {
    const innerRef = useRef<HTMLElement | null>(null);

    const setMergedRef = (el: HTMLElement | null) => {
      innerRef.current = el;
      if (typeof ref === 'function') {
        ref(el);
      } else if (ref) {
        ref.current = el;
      }
    };

    const handlePointerMove: React.PointerEventHandler<HTMLElement> = (e) => {
      if (interactive && innerRef.current) {
        const rect = innerRef.current.getBoundingClientRect();
        if (rect.width > 0 && rect.height > 0) {
          const xPct = (((e.clientX - rect.left) / rect.width) * 100).toFixed(1);
          const yPct = (((e.clientY - rect.top) / rect.height) * 100).toFixed(1);
          innerRef.current.style.setProperty('--glass-mx', `${xPct}%`);
          innerRef.current.style.setProperty('--glass-my', `${yPct}%`);
        }
      }
      onPointerMove?.(e);
    };

    const handlePointerLeave: React.PointerEventHandler<HTMLElement> = (e) => {
      if (interactive && innerRef.current) {
        innerRef.current.style.removeProperty('--glass-mx');
        innerRef.current.style.removeProperty('--glass-my');
      }
      onPointerLeave?.(e);
    };

    const resolvedLook: GlassLookInput = docked
      ? {
          rim: 0,
          highlight: 0,
          lensing: 0.2,
          shadow: 0,
          ...(typeof look === 'object' ? look : {}),
        }
      : {
          rim: 0.24,
          highlight: 0.28,
          lensing: 0.6,
          shadow: 0.85,
          ...(typeof look === 'object' ? look : {}),
        };

    return (
      <Glass
        ref={setMergedRef}
        as={as}
        material={material}
        tone={tone}
        interactive={interactive}
        look={resolvedLook}
        data-ogui-rim={docked ? 'off' : undefined}
        className={`paperlist-ogui-surface ${docked ? 'paperlist-ogui-docked' : 'paperlist-ogui-floating'} ${interactive ? 'paperlist-ogui-interactive' : ''} ${className}`.trim()}
        style={style}
        onPointerMove={handlePointerMove}
        onPointerLeave={handlePointerLeave}
        {...rest}
      >
        {children}
      </Glass>
    );
  }
);

LiquidSurface.displayName = 'LiquidSurface';
