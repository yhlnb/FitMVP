import { parseSafeParagraphs } from '../lib/format';

interface SafeTextProps {
  text: string;
  className?: string;
}

export function SafeText({ text, className }: SafeTextProps) {
  const paragraphs = parseSafeParagraphs(text);
  if (paragraphs.length === 0) return null;

  return (
    <div className={className}>
      {paragraphs.map((segments, pIdx) => (
        <p key={pIdx}>
          {segments.map((seg, sIdx) =>
            seg.bold ? (
              <strong key={sIdx}>{seg.text}</strong>
            ) : (
              <span key={sIdx}>{seg.text}</span>
            ),
          )}
        </p>
      ))}
    </div>
  );
}
