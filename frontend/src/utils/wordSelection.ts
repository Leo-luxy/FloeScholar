/** 精准单词点选、拖选完整词边界吸附及多句交集定位工具 */

import type { ContentBlock } from '../types';

export function normalizeAcademicText(raw: string): string {
  return raw
    .replace(/\uFB01/g, 'fi')
    .replace(/\uFB02/g, 'fl')
    .replace(/\uFB00/g, 'ff')
    .replace(/\uFB03/g, 'ffi')
    .replace(/\uFB04/g, 'ffl')
    .replace(/\u00AD/g, '')
    .replace(/\s+/g, ' ')
    .trim();
}

export function isEnglishWordOrPhrase(text: string): boolean {
  const clean = normalizeAcademicText(text);
  if (!clean || clean.length > 64) return false;
  return /^[A-Za-z][A-Za-z0-9'’\-]*(?:\s+[A-Za-z0-9'’\-]+){0,3}$/.test(clean);
}

const WORD_CHAR_RE = /[A-Za-z0-9'’\-]/;
const ALPHA_CHAR_RE = /[A-Za-z]/;

function expandRangeToWholeEnglishWords(range: Range): void {
  if (range.startContainer.nodeType === Node.TEXT_NODE) {
    const startNode = range.startContainer as Text;
    const str = startNode.textContent || '';
    let sOff = range.startOffset;
    if (
      sOff > 0 &&
      sOff < str.length &&
      WORD_CHAR_RE.test(str[sOff - 1]) &&
      WORD_CHAR_RE.test(str[sOff])
    ) {
      while (sOff > 0 && WORD_CHAR_RE.test(str[sOff - 1])) {
        sOff -= 1;
      }
      range.setStart(startNode, sOff);
    }
  }

  if (range.endContainer.nodeType === Node.TEXT_NODE) {
    const endNode = range.endContainer as Text;
    const str = endNode.textContent || '';
    let eOff = range.endOffset;
    if (
      eOff > 0 &&
      eOff < str.length &&
      WORD_CHAR_RE.test(str[eOff - 1]) &&
      WORD_CHAR_RE.test(str[eOff])
    ) {
      while (eOff < str.length && WORD_CHAR_RE.test(str[eOff])) {
        eOff += 1;
      }
      range.setEnd(endNode, eOff);
    }
  }
}

/**
 * 在拖拽选区松开鼠标时提取完整文本，并在短词/短语起止切到字母中间时自动向两侧吸附到完整单词边界，
 * 防止因为少拖一个字母导致离线词典检索失败。
 */
export function extractRefinedSelection(
  sel: Selection,
  containerEl: HTMLElement | null,
  pageNum: number
): {
  range: Range;
  text: string;
  rects: Array<{ page: number; x: number; y: number; w: number; h: number }>;
  anchorX: number;
  anchorY: number;
  isWordOrPhrase: boolean;
} | null {
  if (sel.rangeCount === 0 || sel.isCollapsed) return null;
  const range = sel.getRangeAt(0).cloneRange();
  const rawTxt = normalizeAcademicText(range.toString());
  if (!rawTxt) return null;

  // 若选区偏短且包含英文字符，自动吸附完整单词边界，避免丢掉首尾字母
  if (rawTxt.length <= 72 && /[A-Za-z]/.test(rawTxt)) {
    const wordTokens = rawTxt.split(/\s+/);
    if (wordTokens.length <= 5) {
      expandRangeToWholeEnglishWords(range);
      sel.removeAllRanges();
      sel.addRange(range);
    }
  }

  const text = normalizeAcademicText(range.toString()).replace(/^[\-']+|[\-']+$/g, '');
  if (!text) return null;

  const clientRects = Array.from(range.getClientRects()).filter((cr) => cr.width > 1 && cr.height > 1);
  const normRects: Array<{ page: number; x: number; y: number; w: number; h: number }> = [];
  if (containerEl) {
    const cBox = containerEl.getBoundingClientRect();
    if (cBox.width > 0 && cBox.height > 0) {
      for (const cr of clientRects) {
        normRects.push({
          page: pageNum,
          x: Math.max(0, (cr.left - cBox.left) / cBox.width),
          y: Math.max(0, (cr.top - cBox.top) / cBox.height),
          w: Math.min(1, cr.width / cBox.width),
          h: Math.min(1, cr.height / cBox.height),
        });
      }
    }
  }

  const firstRect = clientRects[0] || range.getBoundingClientRect();
  return {
    range,
    text,
    rects: normRects,
    anchorX: firstRect.left + firstRect.width * 0.5,
    anchorY: firstRect.top,
    isWordOrPhrase: isEnglishWordOrPhrase(text),
  };
}

function hitTestCharInNode(textNode: Text, clientX: number, clientY: number): number | null {
  const str = textNode.textContent || '';
  if (!str) return null;
  const r = document.createRange();
  let bestIdx: number | null = null;
  let bestDist = Infinity;

  for (let i = 0; i < str.length; i += 1) {
    if (!ALPHA_CHAR_RE.test(str[i]) && !WORD_CHAR_RE.test(str[i])) continue;
    r.setStart(textNode, i);
    r.setEnd(textNode, i + 1);
    const rects = r.getClientRects();
    for (let j = 0; j < rects.length; j += 1) {
      const box = rects[j];
      if (box.width <= 0 || box.height <= 0) continue;
      if (
        clientX >= box.left - 5 &&
        clientX <= box.right + 5 &&
        clientY >= box.top - 6 &&
        clientY <= box.bottom + 6
      ) {
        const cx = (box.left + box.right) * 0.5;
        const cy = (box.top + box.bottom) * 0.5;
        const dist = Math.hypot(clientX - cx, clientY - cy);
        if (dist < bestDist) {
          bestDist = dist;
          bestIdx = i;
        }
      }
    }
  }
  return bestIdx;
}

/**
 * 精准识别鼠标单击位置处的完整英文单词（兼容 PDF.js textLayer 透明 span 间隙与细微偏移）。
 */
export function selectEnglishWordAtPoint(
  clientX: number,
  clientY: number,
  containerEl: HTMLElement | null,
  pageNum: number
): {
  text: string;
  rects: Array<{ page: number; x: number; y: number; w: number; h: number }>;
  anchorX: number;
  anchorY: number;
} | null {
  let targetNode: Text | null = null;
  let offset = 0;

  const docAny = document as unknown as {
    caretRangeFromPoint?: (x: number, y: number) => Range | null;
  };
  const caret = docAny.caretRangeFromPoint?.(clientX, clientY) || null;

  if (caret && caret.startContainer.nodeType === Node.TEXT_NODE) {
    const tn = caret.startContainer as Text;
    const hitIdx = hitTestCharInNode(tn, clientX, clientY);
    if (hitIdx !== null) {
      targetNode = tn;
      offset = hitIdx;
    } else {
      const str = tn.textContent || '';
      let off = Math.min(caret.startOffset, Math.max(0, str.length - 1));
      if (!WORD_CHAR_RE.test(str[off] || '') && off > 0 && WORD_CHAR_RE.test(str[off - 1])) {
        off -= 1;
      }
      if (WORD_CHAR_RE.test(str[off] || '')) {
        targetNode = tn;
        offset = off;
      }
    }
  }

  // 若直接命中的节点不是精确英文字符，则在点击坐标附近 TextLayer 元素内逐字符 HitTest
  if (!targetNode && containerEl) {
    const searchRoot = containerEl.querySelector('.pdf-text-layer') || containerEl;
    const els = document.elementsFromPoint(clientX, clientY);
    for (const el of els) {
      if (!searchRoot.contains(el)) continue;
      const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
      let node = walker.nextNode() as Text | null;
      while (node) {
        const hitIdx = hitTestCharInNode(node, clientX, clientY);
        if (hitIdx !== null) {
          targetNode = node;
          offset = hitIdx;
          break;
        }
        node = walker.nextNode() as Text | null;
      }
      if (targetNode) break;
    }
  }

  if (!targetNode) return null;

  const str = targetNode.textContent || '';
  if (!WORD_CHAR_RE.test(str[offset] || '')) return null;

  let start = offset;
  let end = offset + 1;
  while (start > 0 && WORD_CHAR_RE.test(str[start - 1])) start -= 1;
  while (end < str.length && WORD_CHAR_RE.test(str[end])) end += 1;

  // 去掉首尾连字符或单引号，仅保留完整单词主体
  while (start < end && (str[start] === '-' || str[start] === "'" || str[start] === '’')) start += 1;
  while (end > start && (str[end - 1] === '-' || str[end - 1] === "'" || str[end - 1] === '’')) end -= 1;

  const word = normalizeAcademicText(str.slice(start, end));
  if (!word || !/[A-Za-z]{2,}/.test(word)) return null;

  const range = document.createRange();
  range.setStart(targetNode, start);
  range.setEnd(targetNode, end);

  const sel = window.getSelection();
  if (sel) {
    sel.removeAllRanges();
    sel.addRange(range);
  }

  const r = range.getBoundingClientRect();
  const normRects: Array<{ page: number; x: number; y: number; w: number; h: number }> = [];
  if (containerEl && r.width > 0 && r.height > 0) {
    const cBox = containerEl.getBoundingClientRect();
    normRects.push({
      page: pageNum,
      x: Math.max(0, (r.left - cBox.left) / cBox.width),
      y: Math.max(0, (r.top - cBox.top) / cBox.height),
      w: Math.min(1, r.width / cBox.width),
      h: Math.min(1, r.height / cBox.height),
    });
  }

  return {
    text: word,
    rects: normRects,
    anchorX: r.left + r.width * 0.5,
    anchorY: r.top,
  };
}

/**
 * 精准计算用户划选 Range 真正覆盖的句子 ID 列表（以逗号分隔），避免落回段落首句 `sentences[0]`。
 */
export function findIntersectingSentenceIds(
  range: Range,
  rootEl: HTMLElement | null,
  fallbackBlock?: ContentBlock,
  selectedText?: string
): string {
  const matched: string[] = [];
  if (rootEl) {
    const spans = Array.from(rootEl.querySelectorAll<HTMLElement>('[data-sent-id]'));
    for (const sp of spans) {
      if (!range.intersectsNode(sp)) continue;
      // 构造交集 Range 过滤仅 0 字符边界擦碰的相邻句子
      try {
        const spRange = document.createRange();
        spRange.selectNodeContents(sp);
        const startCmp = range.compareBoundaryPoints(Range.START_TO_START, spRange);
        const endCmp = range.compareBoundaryPoints(Range.END_TO_END, spRange);
        const interRange = spRange.cloneRange();
        if (startCmp > 0) {
          interRange.setStart(range.startContainer, range.startOffset);
        }
        if (endCmp < 0) {
          interRange.setEnd(range.endContainer, range.endOffset);
        }
        if (interRange.toString().trim().length > 0) {
          const sid = sp.getAttribute('data-sent-id');
          if (sid && !matched.includes(sid)) matched.push(sid);
        }
      } catch {
        const sid = sp.getAttribute('data-sent-id');
        if (sid && !matched.includes(sid)) matched.push(sid);
      }
    }
  }

  if (matched.length > 0) {
    return matched.join(',');
  }

  if (fallbackBlock && selectedText) {
    const clean = normalizeAcademicText(selectedText).toLowerCase();
    for (const s of fallbackBlock.sentences) {
      const zh = normalizeAcademicText(s.text_zh || '').toLowerCase();
      const en = normalizeAcademicText(s.text_en || '').toLowerCase();
      if ((zh && zh.includes(clean)) || (en && en.includes(clean))) {
        return s.id;
      }
    }
  }
  return '';
}
