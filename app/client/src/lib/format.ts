import type { Entrance, ItemCard, ItemRole } from '../types';

export const MAX_DRAFT_LENGTH = 1000;
export const DRAFT_COUNTER_THRESHOLD = 800;
export const LONG_REQUEST_THRESHOLD = 52;

export function countDraftChars(text: string): number {
  return Array.from(text.trim()).length;
}

export interface DraftLimitState {
  count: number;
  remaining: number;
  isOver: boolean;
  showCounter: boolean;
  label: string;
}

export function getDraftLimitState(
  text: string,
  maxLen: number = MAX_DRAFT_LENGTH,
): DraftLimitState {
  const count = countDraftChars(text);
  const remaining = maxLen - count;
  const isOver = remaining < 0;
  const showCounter = count >= DRAFT_COUNTER_THRESHOLD;
  const label = isOver
    ? `已超出 ${Math.abs(remaining)} 字`
    : `剩余 ${remaining} 字`;
  return { count, remaining, isOver, showCounter, label };
}

export const STATUS_LABELS: Record<string, string> = {
  understanding: '正在理解需求',
  matching: '正在找搭配',
  checking: '正在核对单品',
  writing: '正在整理回答',
};

export function getStatusLabel(stage: string | null | undefined): string {
  if (!stage) return '';
  return STATUS_LABELS[stage] ?? '正在处理中';
}

export function fillEntrancePrompt(entrance: Entrance): string {
  const chips = entrance.chips ?? {};
  return entrance.prompt.replace(/\{([^}]+)\}/g, (match, key: string) => {
    return key in chips ? chips[key] : match;
  });
}

export function appendDraftPrompt(
  current: string,
  addition: string,
  maxLen: number = MAX_DRAFT_LENGTH,
): { ok: true; value: string } | { ok: false; reason: string } {
  const trimmedCurrent = current.trim();
  const trimmedAddition = addition.trim();
  if (!trimmedAddition) {
    return { ok: true, value: current };
  }
  const next = trimmedCurrent ? `${trimmedCurrent}，${trimmedAddition}` : trimmedAddition;
  if (countDraftChars(next) > maxLen) {
    return {
      ok: false,
      reason: '当前输入已经较长，请先精简一下再追加场景。',
    };
  }
  return { ok: true, value: next };
}

/**
 * 逐套判断：当前套的单品都有 image 且都不带 from_look 时，切到完整版单品图排版；
 * 只要有一件仍是整张搭配原图（或无图），则用 v0.1 上线版式。
 */
export function shouldUseFullLayout(lookItems: ItemCard[]): boolean {
  if (lookItems.length === 0) return false;
  return lookItems.every(
    (item) =>
      item.image !== null &&
      Boolean(item.image.w480 || item.image.w1200) &&
      !item.image.from_look,
  );
}

export function getSafeHttpUrl(raw: string | null | undefined): string | null {
  if (!raw) return null;
  const trimmed = raw.trim();
  if (!trimmed) return null;
  try {
    const parsed = new URL(trimmed);
    if (parsed.protocol === 'http:' || parsed.protocol === 'https:') {
      return parsed.href;
    }
    return null;
  } catch {
    return null;
  }
}

export function getHostname(url: string): string {
  try {
    return new URL(url).hostname.replace(/^www\./, '');
  } catch {
    return url;
  }
}

export function getItemDisplayPrice(item: ItemCard): string {
  const label = item.price_label?.trim();
  if (label) return label;
  return '价格待补';
}

export interface ItemLinkDisplay {
  label: string;
  url: string | null;
  host: string | null;
}

export function getItemDisplayLink(item: ItemCard): ItemLinkDisplay {
  const safeUrl = getSafeHttpUrl(item.product_url);
  if (!safeUrl) {
    return {
      label: '链接待补',
      url: null,
      host: null,
    };
  }
  const fallbackLabel =
    item.link_kind === 'product' ? '商品页' : '品牌页（同款待找）';
  const label =
    item.link_label && item.link_label.trim() && item.link_label.trim() !== '链接待补'
      ? item.link_label.trim()
      : fallbackLabel;
  return {
    label,
    url: safeUrl,
    host: getHostname(safeUrl),
  };
}

export function getRoleTag(role: ItemRole): string | null {
  if (role === 'alt') return '近似色';
  if (role === 'anchor') return '对应你的单品';
  return null;
}

export interface TextSegment {
  text: string;
  bold: boolean;
}

/**
 * 仅解析段落与 **粗体**，不渲染任何 HTML 或链接。
 */
export function parseSafeParagraphs(raw: string): TextSegment[][] {
  if (!raw) return [];
  const normalized = raw.replace(/\r\n/g, '\n');
  const blocks = normalized
    .split(/\n{2,}/)
    .map((block) => block.trim())
    .filter((block) => block.length > 0);

  return blocks.map((block) => {
    const segments: TextSegment[] = [];
    const regex = /\*\*([^*]+)\*\*/g;
    let lastIndex = 0;
    let match: RegExpExecArray | null;
    while ((match = regex.exec(block)) !== null) {
      if (match.index > lastIndex) {
        segments.push({ text: block.slice(lastIndex, match.index), bold: false });
      }
      segments.push({ text: match[1], bold: true });
      lastIndex = regex.lastIndex;
    }
    if (lastIndex < block.length) {
      segments.push({ text: block.slice(lastIndex), bold: false });
    }
    return segments;
  });
}

export function filterVisibleGaps(gaps: string[] | undefined, answerText: string): string[] {
  if (!gaps || gaps.length === 0) return [];
  const normalizedAnswer = answerText.replace(/\s+/g, '');
  return gaps
    .map((g) => g.trim())
    .filter((g) => g.length > 0 && !normalizedAnswer.includes(g.replace(/\s+/g, '')));
}
