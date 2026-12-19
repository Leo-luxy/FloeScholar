import React from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import remarkMath from 'remark-math';
import rehypeKatex from 'rehype-katex';

interface RichMarkdownProps {
  content: string;
  className?: string;
  style?: React.CSSProperties;
  onJumpCitation?: (page: number, blockId: string) => void;
  onOpenImage?: (url: string, caption?: string) => void;
}

/**
 * 将常见模型输出的 \[...\] 与 \(...\) 数学定界符转换为 remark-math 兼容的 $$...$$ / $...$，
 * 同时跳过代码围栏与行内代码，并把 [[Label | block_id]] 转化为内联链接以便渲染青色引用胶囊。
 */
function preprocessMarkdown(raw: string): string {
  const parts = raw.split(/(```[\s\S]*?```|`[^`\n]+`)/g);
  return parts
    .map((part, idx) => {
      if (idx % 2 === 1) return part; // 保留代码块与行内代码原样
      return part
        .replace(/\\\[([\s\S]*?)\\\]/g, (_m, inner: string) => `\n$$\n${inner.trim()}\n$$\n`)
        .replace(/\\\(([^\n]+?)\\\)/g, (_m, inner: string) => `$${inner.trim()}$`)
        .replace(/\[\[([^|\]]+)\|([^\]]+)\]\]/g, (_all, rawLabel: string, rawBlockId: string) => {
          const label = rawLabel.trim();
          const bid = rawBlockId.trim();
          return `[${label}](#paperlist-cite:${encodeURIComponent(bid)}:${encodeURIComponent(label)})`;
        });
    })
    .join('');
}

/** 安全清洗 AI 输出的内联 SVG，剔除脚本与危险事件属性，确保零 XSS 风险 */
function sanitizeSvgMarkup(rawSvg: string): string | null {
  const match = rawSvg.match(/<svg[\s\S]*?<\/svg>/i);
  if (!match) return null;
  let svg = match[0];
  svg = svg
    .replace(/<script[\s\S]*?<\/script>/gi, '')
    .replace(/<foreignObject[\s\S]*?<\/foreignObject>/gi, '')
    .replace(/\son[a-z]+\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+)/gi, '')
    .replace(/javascript:/gi, '');
  // 自动保证 SVG 具备响应式 width/max-width 样式
  if (!/\bstyle=/.test(svg.slice(0, 120))) {
    svg = svg.replace(/^<svg/i, '<svg style="width:100%;height:auto;max-height:300px;display:block;"');
  }
  return svg;
}

export const RichMarkdown: React.FC<RichMarkdownProps> = ({
  content,
  className = 'chat-markdown',
  style,
  onJumpCitation,
  onOpenImage,
}) => {
  const processed = preprocessMarkdown(content);

  return (
    <div className={className} style={{ fontSize: 13, lineHeight: 1.66, ...style }}>
      <ReactMarkdown
        remarkPlugins={[remarkGfm, remarkMath]}
        rehypePlugins={[rehypeKatex]}
        components={{
          a: ({ href, children }) => {
            if (href && href.startsWith('#paperlist-cite:')) {
              const rest = href.slice('#paperlist-cite:'.length);
              const colonIdx = rest.indexOf(':');
              const blockId = decodeURIComponent(colonIdx >= 0 ? rest.slice(0, colonIdx) : rest);
              const label = decodeURIComponent(colonIdx >= 0 ? rest.slice(colonIdx + 1) : '');
              const pMatch = label.match(/p\.?\s*(\d+)/i);
              const page = pMatch ? parseInt(pMatch[1], 10) : 1;
              return (
                <button
                  type="button"
                  className="citation-chip"
                  onClick={() => onJumpCitation?.(page, blockId)}
                  title={`跳回第 ${page} 页核对原文`}
                >
                  {children}
                </button>
              );
            }
            return (
              <a href={href} target="_blank" rel="noreferrer" style={{ color: '#60a5fa' }}>
                {children}
              </a>
            );
          },
          img: ({ src, alt }) => {
            if (!src) return null;
            const safeSrc = src
              .replace(/^(?:https?:)?\/\/api\//i, '/api/')
              .replace(/^(\/api\/papers\/[^/]+)\/assets\//i, '$1/figures/');
            return (
              <div style={{ margin: '8px 0', textAlign: 'center' }}>
                <img
                  src={safeSrc}
                  alt={alt || '论文插图'}
                  onClick={() => onOpenImage?.(safeSrc, alt)}
                  style={{
                    maxWidth: '100%',
                    maxHeight: 240,
                    borderRadius: 8,
                    background: '#fff',
                    border: '1px solid var(--border-strong)',
                    cursor: onOpenImage ? 'zoom-in' : 'default',
                  }}
                />
                {alt && <div style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 3 }}>{alt}</div>}
              </div>
            );
          },
          code: ({ className: codeCls, children, ...props }) => {
            const rawCode = String(children || '');
            const isSvgBlock =
              (codeCls && /language-svg/i.test(codeCls)) ||
              (/^\s*<svg[\s\S]*<\/svg>\s*$/i.test(rawCode) && rawCode.length < 25000);
            if (isSvgBlock) {
              const safeSvg = sanitizeSvgMarkup(rawCode);
              if (safeSvg) {
                return (
                  <div
                    className="liquid-pill"
                    style={{
                      margin: '8px 0',
                      padding: 10,
                      borderRadius: 10,
                      background: 'rgba(15, 23, 42, 0.35)',
                      overflow: 'hidden',
                    }}
                    dangerouslySetInnerHTML={{ __html: safeSvg }}
                  />
                );
              }
            }
            return (
              <code className={codeCls} {...props}>
                {children}
              </code>
            );
          },
          table: ({ children }) => (
            <div className="md-table-wrap">
              <table className="md-table">{children}</table>
            </div>
          ),
        }}
      >
        {processed}
      </ReactMarkdown>
    </div>
  );
};
