import React, { useEffect, useRef, useState } from 'react';
import ForceGraph3D, { type ForceGraph3DInstance, type LinkObject, type NodeObject } from '3d-force-graph';
import * as THREE from 'three';
import SpriteText from 'three-spritetext';

export interface GraphNodeInput {
  id: string;
  text: string;
  count: number;
  paper_count: number;
  weight: number;
  tier: number;
}

export interface GraphEdgeInput {
  source: string;
  target: string;
  strength: number;
  kind?: string;
}

interface KnowledgeGraph3DProps {
  appearance?: 'light' | 'dark';
  nodes: GraphNodeInput[];
  edges: GraphEdgeInput[];
  selectedText?: string | null;
  resetNonce?: number;
  autoRotate?: boolean;
  onSelectKeyword: (kw: { text: string; count: number; paper_count: number }) => void;
}

// 与左下角层级图例（核心枢纽 / 一级领域 / 二级概念）严格一致的标准配色
const TIER_COLORS: Record<number, string> = {
  0: '#2dd4bf',
  1: '#60a5fa',
  2: '#a78bfa',
};

function createGlowTexture(colorHex: string): THREE.CanvasTexture {
  const size = 128;
  const canvas = document.createElement('canvas');
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext('2d');
  if (ctx) {
    const c = new THREE.Color(colorHex);
    const r = Math.round(c.r * 255);
    const g = Math.round(c.g * 255);
    const b = Math.round(c.b * 255);
    const grad = ctx.createRadialGradient(size / 2, size / 2, 4, size / 2, size / 2, size / 2);
    grad.addColorStop(0, `rgba(${r}, ${g}, ${b}, 0.85)`);
    grad.addColorStop(0.35, `rgba(${r}, ${g}, ${b}, 0.35)`);
    grad.addColorStop(0.75, `rgba(${r}, ${g}, ${b}, 0.08)`);
    grad.addColorStop(1, 'rgba(0, 0, 0, 0)');
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, size, size);
  }
  const tex = new THREE.CanvasTexture(canvas);
  tex.needsUpdate = true;
  return tex;
}

interface FGNode extends NodeObject {
  id: string;
  text: string;
  count: number;
  paper_count: number;
  weight: number;
  tier: number;
  color: string;
  val: number;
}

interface FGLink extends LinkObject<FGNode> {
  strength: number;
  kind: string;
  color: string;
}

/**
 * 基于开源 3d-force-graph + Three.js + d3-force-3d 的 3D 物理力导向知识图谱。
 * 支持真实三维弹性力场布局、节点单独拖拽牵引、自由 3D 轨道旋转缩放与平滑相机聚焦。
 */
export const KnowledgeGraph3D: React.FC<KnowledgeGraph3DProps> = ({
  appearance = 'dark',
  nodes,
  edges,
  selectedText,
  resetNonce = 0,
  autoRotate = true,
  onSelectKeyword,
}) => {
  const hostRef = useRef<HTMLDivElement | null>(null);
  const graphRef = useRef<ForceGraph3DInstance<FGNode, FGLink> | null>(null);
  const [webglError, setWebglError] = useState(false);
  const [hoveredId, setHoveredId] = useState<string | null>(null);
  const hoveredIdRef = useRef<string | null>(null);
  const pointerPausedRef = useRef(false);
  const autoRotateRef = useRef(autoRotate);
  autoRotateRef.current = autoRotate;
  const onSelectRef = useRef(onSelectKeyword);
  onSelectRef.current = onSelectKeyword;
  const selectedTextRef = useRef(selectedText);
  selectedTextRef.current = selectedText;

  // 构建 3D 图谱数据结构与邻居索引
  const graphDataRef = useRef<{ nodes: FGNode[]; links: FGLink[]; neighbors: Record<string, Set<string>> }>({
    nodes: [],
    links: [],
    neighbors: {},
  });

  useEffect(() => {
    const host = hostRef.current;
    if (!host || nodes.length <= 1) return;

    // 严格按节点层级（0 核心枢纽 / 1 一级领域 / 2 二级概念）统一着色，与左下角图例完全对应
    const nodeColorMap: Record<string, string> = {};
    for (const n of nodes) {
      const tierKey = n.id === '__root__' ? 0 : n.tier;
      nodeColorMap[n.id] = TIER_COLORS[tierKey] || TIER_COLORS[2];
    }

    const fgNodes: FGNode[] = nodes.map((n) => ({
      ...n,
      color: nodeColorMap[n.id] || TIER_COLORS[2],
      val: n.id === '__root__' ? 11 : n.tier === 1 ? 6 + n.weight * 0.45 : 3.2 + n.weight * 0.35,
    }));

    const validIds = new Set(fgNodes.map((n) => n.id));
    const neighbors: Record<string, Set<string>> = {};
    const fgLinks: FGLink[] = [];
    for (const ed of edges) {
      if (!validIds.has(ed.source) || !validIds.has(ed.target)) continue;
      neighbors[ed.source] = neighbors[ed.source] || new Set();
      neighbors[ed.target] = neighbors[ed.target] || new Set();
      neighbors[ed.source].add(ed.target);
      neighbors[ed.target].add(ed.source);
      fgLinks.push({
        source: ed.source,
        target: ed.target,
        strength: ed.strength || 1,
        kind: ed.kind || 'hierarchy',
        color: nodeColorMap[ed.target] || '#60a5fa',
      });
    }
    graphDataRef.current = { nodes: fgNodes, links: fgLinks, neighbors };

    let instance: ForceGraph3DInstance<FGNode, FGLink> | null = null;
    try {
      const initW = Math.max(320, host.clientWidth || 540);
      const initH = Math.max(280, host.clientHeight || 340);

      instance = new (ForceGraph3D as unknown as new (el: HTMLElement, opts?: object) => ForceGraph3DInstance<FGNode, FGLink>)(
        host,
        { controlType: 'orbit', rendererConfig: { alpha: true, antialias: true } }
      );
      graphRef.current = instance;

      const isLight = appearance === 'light' || document.body.getAttribute('data-theme') === 'light';
      const glowTexCache: Record<string, THREE.CanvasTexture> = {};
      const getGlowTex = (hex: string) => {
        if (!glowTexCache[hex]) glowTexCache[hex] = createGlowTexture(hex);
        return glowTexCache[hex];
      };

      // 开启高分屏 Retina 像素比，避免文字与球体边缘发虚
      const dpr = Math.min(window.devicePixelRatio || 2, 2.5);
      (instance.renderer() as { setPixelRatio?: (r: number) => void } | undefined)?.setPixelRatio?.(dpr);

      instance
        .width(initW)
        .height(initH)
        .backgroundColor('rgba(0,0,0,0)')
        .showNavInfo(false)
        .enableNodeDrag(true)
        .enableNavigationControls(true)
        .cooldownTicks(120)
        .d3AlphaDecay(0.028)
        .d3VelocityDecay(0.32)
        .nodeLabel((node) =>
          node.id === '__root__'
            ? `我的学术研究核心图谱（共 ${node.paper_count} 篇文献）`
            : `${node.text} · 权重 ${node.count} · 关联 ${node.paper_count} 篇`
        )
        .nodeThreeObject((node) => {
          const isRoot = node.id === '__root__';
          const isSelected = Boolean(selectedTextRef.current && selectedTextRef.current === node.text);
          const group = new THREE.Group();
          const radius = isRoot ? 8.2 : node.tier === 1 ? 5.0 + node.weight * 0.25 : 3.2 + node.weight * 0.20;

          // 外围柔光辉光精灵，营造灵动空间感
          const auraMat = new THREE.SpriteMaterial({
            map: getGlowTex(node.color),
            transparent: true,
            opacity: isLight
              ? isRoot
                ? 0.34
                : node.tier === 1
                ? 0.28
                : 0.20
              : isRoot
              ? 0.72
              : node.tier === 1
              ? 0.56
              : 0.42,
            blending: isLight ? THREE.NormalBlending : THREE.AdditiveBlending,
            depthWrite: false,
          });
          const aura = new THREE.Sprite(auraMat);
          const auraScale = radius * (isRoot ? 4.4 : 3.6);
          aura.scale.set(auraScale, auraScale, 1);
          group.add(aura);

          // 物理高光玻璃球体
          const geom = new THREE.SphereGeometry(radius, 28, 28);
          const mat = new THREE.MeshPhongMaterial({
            color: new THREE.Color(node.color),
            emissive: new THREE.Color(node.color),
            emissiveIntensity: isRoot || isSelected ? 0.48 : 0.24,
            shininess: 110,
            specular: new THREE.Color('#ffffff'),
            transparent: true,
            opacity: isRoot ? 0.96 : node.tier === 1 ? 0.92 : 0.86,
          });
          const sphere = new THREE.Mesh(geom, mat);
          group.add(sphere);

          // 中心枢纽、一级锚点或当前选中节点增加倾斜轨道光环
          if (isRoot || node.tier === 1 || isSelected) {
            const ringGeom = new THREE.RingGeometry(radius + 1.4, radius + 2.1, 40);
            const ringMat = new THREE.MeshBasicMaterial({
              color: isSelected ? '#facc15' : node.color,
              side: THREE.DoubleSide,
              transparent: true,
              opacity: isSelected ? 0.88 : isRoot ? 0.65 : 0.36,
            });
            const ring = new THREE.Mesh(ringGeom, ringMat);
            ring.rotation.x = Math.PI * 0.38;
            ring.rotation.y = Math.PI * 0.14;
            group.add(ring);
          }

          // 面向摄像机的高采样超清标签（关闭 depthTest 防止被连线和球体半遮挡）
          const label = node.text.length > 16 ? `${node.text.slice(0, 15)}…` : node.text;
          const sprite = new SpriteText(
            label,
            isRoot ? 6.4 : node.tier === 1 ? 5.4 : 4.5,
            isLight ? '#0f172a' : '#f8fafc'
          );
          sprite.fontSize = 96;
          sprite.fontFace = '-apple-system, BlinkMacSystemFont, "SF Pro Text", "PingFang SC", sans-serif';
          sprite.fontWeight = isRoot || node.tier === 1 ? '600' : '500';
          sprite.backgroundColor = isLight ? 'rgba(255, 255, 255, 0.90)' : 'rgba(11, 18, 34, 0.84)';
          sprite.borderWidth = 0.7;
          sprite.borderRadius = 4;
          sprite.borderColor = isSelected ? '#facc15' : node.color;
          sprite.padding = [1.8, 3.8];
          sprite.position.set(0, radius + 5.2, 0);
          sprite.renderOrder = 12;
          const spMat = sprite.material as THREE.SpriteMaterial;
          if (spMat) {
            spMat.depthTest = false;
            spMat.depthWrite = false;
          }
          group.add(sprite);

          return group;
        })
        .linkColor((link) => {
          const src = typeof link.source === 'object' ? (link.source as FGNode).id : String(link.source);
          const tgt = typeof link.target === 'object' ? (link.target as FGNode).id : String(link.target);
          if (hoveredIdRef.current && (src === hoveredIdRef.current || tgt === hoveredIdRef.current)) {
            return link.color;
          }
          return link.kind === 'cooccur'
            ? isLight
              ? 'rgba(100, 116, 139, 0.36)'
              : 'rgba(148, 163, 184, 0.34)'
            : link.color;
        })
        .linkWidth((link) => {
          const src = typeof link.source === 'object' ? (link.source as FGNode).id : String(link.source);
          const tgt = typeof link.target === 'object' ? (link.target as FGNode).id : String(link.target);
          if (hoveredIdRef.current && (src === hoveredIdRef.current || tgt === hoveredIdRef.current)) return 2.4;
          return link.kind === 'cooccur' ? 0.8 : 1.35;
        })
        .linkOpacity(0.58)
        .linkCurvature((link) => (link.kind === 'cooccur' ? 0.32 : 0.16))
        .linkCurveRotation((link) => {
          const tgt = typeof link.target === 'object' ? (link.target as FGNode).id : String(link.target);
          let hash = 0;
          for (let i = 0; i < tgt.length; i++) hash = (hash * 31 + tgt.charCodeAt(i)) % 360;
          return (hash * Math.PI) / 180;
        })
        .linkDirectionalParticles((link) => (link.kind === 'cooccur' ? 1 : 2))
        .linkDirectionalParticleSpeed(0.0046)
        .linkDirectionalParticleWidth(2.2)
        .linkDirectionalParticleColor((link) => link.color)
        .onNodeHover((node) => {
          const nextId = node ? node.id : null;
          hoveredIdRef.current = nextId;
          setHoveredId(nextId);
        })
        .onNodeClick((node) => {
          if (!node) return;
          if (node.id === '__root__') {
            instance?.zoomToFit(550, 18);
            return;
          }
          onSelectRef.current({ text: node.text, count: node.count, paper_count: node.paper_count });
          // 平滑相机聚焦到点击节点前上方
          const nx = node.x || 0;
          const ny = node.y || 0;
          const nz = node.z || 0;
          const dist = 96;
          const distRatio = 1 + dist / Math.max(20, Math.hypot(nx, ny, nz));
          instance?.cameraPosition(
            { x: nx * distRatio, y: ny * distRatio + 14, z: nz * distRatio },
            { x: nx, y: ny, z: nz },
            650
          );
        })
        .graphData({ nodes: fgNodes, links: fgLinks });

      // 调整 3D 物理力场：更紧凑饱满的立体星系构图
      const chargeForce = instance.d3Force('charge') as { strength?: (v: number) => void } | undefined;
      chargeForce?.strength?.(-95);
      const linkForce = instance.d3Force('link') as { distance?: (fn: (l: FGLink) => number) => void } | undefined;
      linkForce?.distance?.((l) => (l.kind === 'cooccur' ? 44 : 30));

      // 加一组柔和主光+环境光让球体呈现真实体积感
      instance.lights([
        new THREE.AmbientLight('#ffffff', 1.45),
        (() => {
          const dl = new THREE.DirectionalLight('#e0f2fe', 1.9);
          dl.position.set(120, 180, 160);
          return dl;
        })(),
        (() => {
          const pl = new THREE.PointLight('#2dd4bf', 1.35, 500);
          pl.position.set(-140, -90, 120);
          return pl;
        })(),
      ]);

      // 初次布局稳定后自动适配最佳充盈视角（边距紧凑为 18）
      const fitTimer = window.setTimeout(() => {
        instance?.zoomToFit(450, 18);
      }, 550);

      // 柔和缓慢空间轨道自转，交互或悬停时自动暂停保持可控性
      let rafId = 0;
      const tickOrbit = () => {
        rafId = window.requestAnimationFrame(tickOrbit);
        if (!instance || !autoRotateRef.current || pointerPausedRef.current || hoveredIdRef.current) return;
        try {
          const cam = instance.camera();
          const controls = instance.controls() as { target?: THREE.Vector3; update?: () => void } | undefined;
          const target = controls?.target || new THREE.Vector3(0, 0, 0);
          const dx = cam.position.x - target.x;
          const dz = cam.position.z - target.z;
          const angle = 0.0022;
          const cosA = Math.cos(angle);
          const sinA = Math.sin(angle);
          cam.position.x = target.x + dx * cosA - dz * sinA;
          cam.position.z = target.z + dx * sinA + dz * cosA;
          cam.lookAt(target);
        } catch {
          /* ignore */
        }
      };
      rafId = window.requestAnimationFrame(tickOrbit);

      const ro = new ResizeObserver((entries) => {
        const rect = entries[0]?.contentRect;
        if (rect && rect.width > 80 && rect.height > 80) {
          instance?.width(Math.round(rect.width)).height(Math.round(rect.height));
          (instance?.renderer() as { setPixelRatio?: (r: number) => void } | undefined)?.setPixelRatio?.(
            Math.min(window.devicePixelRatio || 2, 2.5)
          );
        }
      });
      ro.observe(host);

      return () => {
        window.cancelAnimationFrame(rafId);
        window.clearTimeout(fitTimer);
        ro.disconnect();
        Object.values(glowTexCache).forEach((tex) => tex.dispose());
        try {
          instance?._destructor();
        } catch {
          /* ignore */
        }
        graphRef.current = null;
      };
    } catch {
      setWebglError(true);
      return;
    }
  }, [nodes, edges, appearance]);

  // 悬停或选中变化时轻量刷新连线视觉，不重建物理模拟
  useEffect(() => {
    const inst = graphRef.current;
    if (!inst) return;
    inst.linkColor(inst.linkColor());
    inst.linkWidth(inst.linkWidth());
  }, [hoveredId, selectedText]);

  // 响应外部「复位」按钮
  useEffect(() => {
    if (resetNonce > 0 && graphRef.current) {
      graphRef.current.zoomToFit(500, 18);
    }
  }, [resetNonce]);

  if (webglError) {
    return (
      <div style={{ height: 384, display: 'flex', alignItems: 'center', justifyContent: 'center', color: 'var(--text-muted)', fontSize: 12.5 }}>
        当前视图暂不支持 WebGL 3D 渲染
      </div>
    );
  }

  return (
    <div style={{ position: 'relative', width: '100%', height: 384, borderRadius: 12, overflow: 'hidden' }}>
      <div
        ref={hostRef}
        data-testid="career-3d-graph"
        onMouseEnter={() => {
          pointerPausedRef.current = true;
        }}
        onMouseLeave={() => {
          pointerPausedRef.current = false;
        }}
        onMouseDown={() => {
          pointerPausedRef.current = true;
        }}
        style={{
          width: '100%',
          height: '100%',
          position: 'relative',
          overflow: 'hidden',
          cursor: 'grab',
          background:
            'radial-gradient(ellipse 80% 70% at 50% 48%, rgba(45, 212, 191, 0.12), rgba(59, 130, 246, 0.06) 52%, transparent 86%)',
        }}
      />
      <div
        style={{
          position: 'absolute',
          left: 10,
          bottom: 10,
          pointerEvents: 'none',
          display: 'inline-flex',
          alignItems: 'center',
          gap: 10,
          padding: '4px 10px',
          borderRadius: 999,
          fontSize: 10.5,
          color: 'var(--text-secondary)',
          background: 'var(--bg-elevated)',
          border: '1px solid var(--border-subtle)',
          backdropFilter: 'blur(8px)',
        }}
      >
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
          <span style={{ width: 7, height: 7, borderRadius: '50%', background: '#2dd4bf' }} />
          核心枢纽
        </span>
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
          <span style={{ width: 7, height: 7, borderRadius: '50%', background: '#60a5fa' }} />
          一级领域
        </span>
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
          <span style={{ width: 6, height: 6, borderRadius: '50%', background: '#a78bfa' }} />
          二级概念
        </span>
      </div>
    </div>
  );
};
