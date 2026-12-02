import { Fragment, type ReactNode } from 'react';
import { safeHttpUrl } from '../lib/format';

export interface MarkdownTextProps {
  text: string;
  className?: string;
  dir?: 'auto' | 'rtl' | 'ltr';
}

const INLINE_TOKEN_RE =
  /`([^`\n]+)`|\[([^\]]+)\]\(((?:[^()\n]+|\([^()\n]*\))+)\)|\*\*([^*]+(?:\*(?!\*)[^*]*)*)\*\*|\*([^*\n]+)\*|(https?:\/\/[^\s<>"')\]]+)/g;

const HEADING_RE = /^(#{1,4})\s+(.+)$/;
const HR_RE = /^\s*(?:---+|___+|\*\*\*+)\s*$/;
const BULLET_RE = /^\s*[-*•]\s+(.+)$/;
const ORDERED_RE = /^\s*\d+[.)]\s+(.+)$/;
const BLOCKQUOTE_RE = /^\s*>\s?(.*)$/;
const CODE_FENCE_RE = /^\s*```/;

function extractLinkHref(rawTarget: string): string | null {
  const trimmed = rawTarget.trim();
  if (!trimmed) {
    return null;
  }
  const firstToken = trimmed.split(/\s+/)[0] ?? '';
  const unwrapped = firstToken.replace(/^<|>$/g, '');
  return safeHttpUrl(unwrapped);
}

function splitTrailingUrlPunctuation(rawUrl: string): { url: string; trailing: string } {
  const match = rawUrl.match(/^(.*?)([.,;:!?)»\]،؛]+)?$/);
  if (!match) {
    return { url: rawUrl, trailing: '' };
  }
  return {
    url: match[1] ?? rawUrl,
    trailing: match[2] ?? '',
  };
}

function renderInline(
  text: string,
  keyPrefix: string,
  allowLinks = true
): ReactNode[] {
  if (!text) {
    return [];
  }

  const nodes: ReactNode[] = [];
  const regex = new RegExp(INLINE_TOKEN_RE.source, 'g');
  let lastIndex = 0;
  let match: RegExpExecArray | null;
  let tokenIdx = 0;

  while ((match = regex.exec(text)) !== null) {
    if (match.index > lastIndex) {
      nodes.push(text.slice(lastIndex, match.index));
    }

    const tokenKey = `${keyPrefix}-t-${tokenIdx++}`;
    const codeContent = match[1];
    const linkLabel = match[2];
    const linkTarget = match[3];
    const boldContent = match[4];
    const italicContent = match[5];
    const bareUrl = match[6];

    if (codeContent !== undefined) {
      nodes.push(<code key={tokenKey}>{codeContent}</code>);
    } else if (linkLabel !== undefined && linkTarget !== undefined) {
      const safeHref = allowLinks ? extractLinkHref(linkTarget) : null;
      const renderedLabel = renderInline(linkLabel, `${tokenKey}-lbl`, false);
      if (safeHref) {
        nodes.push(
          <a
            key={tokenKey}
            href={safeHref}
            target="_blank"
            rel="noopener noreferrer"
          >
            {renderedLabel}
          </a>
        );
      } else {
        nodes.push(<span key={tokenKey}>{renderedLabel}</span>);
      }
    } else if (boldContent !== undefined) {
      nodes.push(
        <strong key={tokenKey}>
          {renderInline(boldContent, `${tokenKey}-b`, allowLinks)}
        </strong>
      );
    } else if (italicContent !== undefined) {
      nodes.push(
        <em key={tokenKey} className="italic text-[#57534E]">
          {renderInline(italicContent, `${tokenKey}-i`, allowLinks)}
        </em>
      );
    } else if (bareUrl !== undefined) {
      if (allowLinks) {
        const { url, trailing } = splitTrailingUrlPunctuation(bareUrl);
        const safeHref = safeHttpUrl(url);
        if (safeHref) {
          nodes.push(
            <Fragment key={tokenKey}>
              <a
                href={safeHref}
                target="_blank"
                rel="noopener noreferrer"
                dir="ltr"
                className="inline-block max-w-full break-all"
              >
                {url}
              </a>
              {trailing}
            </Fragment>
          );
        } else {
          nodes.push(bareUrl);
        }
      } else {
        nodes.push(bareUrl);
      }
    }

    lastIndex = regex.lastIndex;
  }

  if (lastIndex < text.length) {
    nodes.push(text.slice(lastIndex));
  }

  return nodes;
}

function parseTableCells(line: string): string[] {
  const trimmed = line.trim();
  const stripped = trimmed.replace(/^\|/, '').replace(/\|$/, '');
  return stripped.split('|').map((cell) => cell.trim());
}

function isTableSeparatorLine(line: string): boolean {
  if (!line.includes('|')) {
    return false;
  }
  const cells = parseTableCells(line);
  if (cells.length === 0) {
    return false;
  }
  return cells.every((cell) => /^:?-{1,}:?$/.test(cell));
}

function getColumnAlignment(separatorCell: string): 'center' | 'end' | 'start' {
  const startsColon = separatorCell.startsWith(':');
  const endsColon = separatorCell.endsWith(':');
  if (startsColon && endsColon) {
    return 'center';
  }
  if (endsColon) {
    return 'end';
  }
  return 'start';
}

function isBlockStart(lines: string[], idx: number): boolean {
  const line = lines[idx] ?? '';
  if (!line.trim()) {
    return true;
  }
  if (
    CODE_FENCE_RE.test(line) ||
    HEADING_RE.test(line) ||
    HR_RE.test(line) ||
    BULLET_RE.test(line) ||
    ORDERED_RE.test(line) ||
    BLOCKQUOTE_RE.test(line)
  ) {
    return true;
  }
  if (
    line.includes('|') &&
    idx + 1 < lines.length &&
    isTableSeparatorLine(lines[idx + 1] ?? '')
  ) {
    return true;
  }
  return false;
}

export function MarkdownText({
  text,
  className = '',
  dir = 'auto',
}: MarkdownTextProps) {
  if (!text || !text.trim()) {
    return null;
  }

  const normalized = text.replace(/\r\n?/g, '\n');

  const lines = normalized.split('\n');
  const blocks: ReactNode[] = [];
  let i = 0;
  let blockIndex = 0;

  while (i < lines.length) {
    const line = lines[i] ?? '';

    if (!line.trim()) {
      i += 1;
      continue;
    }

    const key = `md-b-${blockIndex++}`;

    // Fenced code block
    if (CODE_FENCE_RE.test(line)) {
      const codeLines: string[] = [];
      i += 1;
      while (i < lines.length && !CODE_FENCE_RE.test(lines[i] ?? '')) {
        codeLines.push(lines[i] ?? '');
        i += 1;
      }
      if (i < lines.length && CODE_FENCE_RE.test(lines[i] ?? '')) {
        i += 1;
      }
      blocks.push(
        <pre key={key}>
          <code>{codeLines.join('\n')}</code>
        </pre>
      );
      continue;
    }

    // Horizontal rule
    if (HR_RE.test(line)) {
      blocks.push(<hr key={key} />);
      i += 1;
      continue;
    }

    // Headings (#, ##, ###, ####)
    const headingMatch = line.match(HEADING_RE);
    if (headingMatch) {
      const level = headingMatch[1]?.length ?? 3;
      const content = renderInline(headingMatch[2] ?? '', key);
      if (level === 1) {
        blocks.push(<h1 key={key}>{content}</h1>);
      } else if (level === 2) {
        blocks.push(<h2 key={key}>{content}</h2>);
      } else if (level === 3) {
        blocks.push(<h3 key={key}>{content}</h3>);
      } else {
        blocks.push(<h4 key={key}>{content}</h4>);
      }
      i += 1;
      continue;
    }

    // Markdown table
    if (
      line.includes('|') &&
      i + 1 < lines.length &&
      isTableSeparatorLine(lines[i + 1] ?? '')
    ) {
      const headers = parseTableCells(line);
      const separatorCells = parseTableCells(lines[i + 1] ?? '');
      const alignments = headers.map((_, ci) =>
        getColumnAlignment(separatorCells[ci] ?? '')
      );
      i += 2;

      const bodyRows: string[][] = [];
      while (i < lines.length) {
        const rowLine = lines[i] ?? '';
        if (!rowLine.trim() || !rowLine.includes('|') || isTableSeparatorLine(rowLine)) {
          break;
        }
        bodyRows.push(parseTableCells(rowLine));
        i += 1;
      }

      blocks.push(
        <table key={key} dir={dir === 'ltr' ? 'ltr' : 'rtl'} className="aqar-prose">
          <thead>
            <tr>
              {headers.map((headerCell, ci) => (
                <th
                  key={`${key}-th-${ci}`}
                  className={
                    alignments[ci] === 'center'
                      ? 'text-center'
                      : alignments[ci] === 'end'
                        ? 'text-end'
                        : 'text-start'
                  }
                >
                  {renderInline(headerCell, `${key}-th-${ci}`)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {bodyRows.map((row, ri) => (
              <tr key={`${key}-tr-${ri}`}>
                {headers.map((_, ci) => (
                  <td
                    key={`${key}-td-${ri}-${ci}`}
                    className={
                      alignments[ci] === 'center'
                        ? 'text-center'
                        : alignments[ci] === 'end'
                          ? 'text-end'
                          : 'text-start'
                    }
                  >
                    {renderInline(row[ci] ?? '', `${key}-td-${ri}-${ci}`)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      );
      continue;
    }

    // Blockquote
    if (BLOCKQUOTE_RE.test(line)) {
      const quoteLines: string[] = [];
      while (i < lines.length) {
        const qMatch = (lines[i] ?? '').match(BLOCKQUOTE_RE);
        if (!qMatch) {
          break;
        }
        quoteLines.push(qMatch[1] ?? '');
        i += 1;
      }
      blocks.push(
        <blockquote key={key}>
          {quoteLines.map((qLine, qi) => (
            <Fragment key={`${key}-ql-${qi}`}>
              {qi > 0 && <br />}
              {renderInline(qLine, `${key}-q-${qi}`)}
            </Fragment>
          ))}
        </blockquote>
      );
      continue;
    }

    // Bullet list
    if (BULLET_RE.test(line)) {
      const items: string[] = [];
      while (i < lines.length) {
        const bMatch = (lines[i] ?? '').match(BULLET_RE);
        if (!bMatch) {
          break;
        }
        items.push(bMatch[1] ?? '');
        i += 1;
      }
      blocks.push(
        <ul key={key}>
          {items.map((itemText, li) => (
            <li key={`${key}-ul-${li}`}>
              {renderInline(itemText, `${key}-ul-${li}`)}
            </li>
          ))}
        </ul>
      );
      continue;
    }

    // Numbered list
    if (ORDERED_RE.test(line)) {
      const items: string[] = [];
      while (i < lines.length) {
        const oMatch = (lines[i] ?? '').match(ORDERED_RE);
        if (!oMatch) {
          break;
        }
        items.push(oMatch[1] ?? '');
        i += 1;
      }
      blocks.push(
        <ol key={key}>
          {items.map((itemText, li) => (
            <li key={`${key}-ol-${li}`}>
              {renderInline(itemText, `${key}-ol-${li}`)}
            </li>
          ))}
        </ol>
      );
      continue;
    }

    // Paragraph (consume consecutive non-block lines)
    const paraLines: string[] = [];
    while (i < lines.length && !isBlockStart(lines, i)) {
      paraLines.push(lines[i] ?? '');
      i += 1;
    }
    if (paraLines.length === 0) {
      paraLines.push(line);
      i += 1;
    }
    blocks.push(
      <p key={key}>
        {paraLines.map((pLine, pi) => (
          <Fragment key={`${key}-pl-${pi}`}>
            {pi > 0 && <br />}
            {renderInline(pLine, `${key}-p-${pi}`)}
          </Fragment>
        ))}
      </p>
    );
  }

  return (
    <div dir={dir} className={`aqar-prose ${className}`.trim()}>
      {blocks}
    </div>
  );
}

export default MarkdownText;
