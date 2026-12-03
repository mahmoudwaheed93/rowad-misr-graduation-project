import { render, screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { MarkdownText } from './MarkdownText';

describe('MarkdownText', () => {
  it('renders headings, bold emphasis, lists, and Markdown comparison tables', () => {
    const markdown = [
      '# ملخص التوصية العقارية',
      '### مقارنة سريعة بين الوحدات',
      'تم اختيار **شقة التجمع الخامس** باعتبارها **الأفضل قيمة** مقابل السعر.',
      '',
      '| الوحدة | المساحة | السعر |',
      '| :--- | :---: | ---: |',
      '| شقة التجمع | 160 م² | **5,200,000 ج.م** |',
      '| فيلا زايد | 280 م² | 11,500,000 ج.م |',
      '',
      '- قريبة من الخدمات',
      '- تشطيب سوبر لوكس',
    ].join('\n');

    render(<MarkdownText text={markdown} />);

    expect(
      screen.getByRole('heading', { level: 1, name: 'ملخص التوصية العقارية' })
    ).toBeInTheDocument();
    expect(
      screen.getByRole('heading', { level: 3, name: 'مقارنة سريعة بين الوحدات' })
    ).toBeInTheDocument();

    const strongTerms = screen.getAllByText(/شقة التجمع الخامس|الأفضل قيمة|5,200,000 ج\.م/);
    expect(strongTerms.length).toBeGreaterThanOrEqual(3);
    for (const el of strongTerms) {
      expect(el.tagName).toBe('STRONG');
    }

    const table = screen.getByRole('table');
    expect(within(table).getByRole('columnheader', { name: 'الوحدة' })).toBeInTheDocument();
    expect(within(table).getByRole('columnheader', { name: 'المساحة' })).toBeInTheDocument();
    expect(within(table).getByRole('columnheader', { name: 'السعر' })).toBeInTheDocument();
    expect(within(table).getByRole('cell', { name: 'شقة التجمع' })).toBeInTheDocument();
    expect(within(table).getByRole('cell', { name: '160 م²' })).toBeInTheDocument();
    expect(within(table).getByRole('cell', { name: 'فيلا زايد' })).toBeInTheDocument();

    expect(screen.getByText('قريبة من الخدمات')).toBeInTheDocument();
    expect(screen.getByText('تشطيب سوبر لوكس')).toBeInTheDocument();
  });

  it('allows safe https:// markdown and bare links with rel="noopener noreferrer"', () => {
    const markdown =
      'راجع [تفاصيل الإعلان على Nawy](https://www.nawy.com/compound/madinaty) أو زر https://aqarmap.com.eg/ar/listing/999 مباشرة.';

    render(<MarkdownText text={markdown} />);

    const namedLink = screen.getByRole('link', { name: 'تفاصيل الإعلان على Nawy' });
    expect(namedLink).toHaveAttribute('href', 'https://www.nawy.com/compound/madinaty');
    expect(namedLink).toHaveAttribute('target', '_blank');
    expect(namedLink).toHaveAttribute('rel', 'noopener noreferrer');

    const bareLink = screen.getByRole('link', {
      name: 'https://aqarmap.com.eg/ar/listing/999',
    });
    expect(bareLink).toHaveAttribute('href', 'https://aqarmap.com.eg/ar/listing/999');
    expect(bareLink).toHaveAttribute('target', '_blank');
    expect(bareLink).toHaveAttribute('rel', 'noopener noreferrer');
  });

  it('strips unsafe javascript:, data:, and generic /search?q= links cleanly', () => {
    const markdown = [
      'اضغط [رابط خبيث](javascript:alert(1)) الآن.',
      'رابط آخر [بيانات](data:text/html,<script>alert(1)</script>) وهنا [بحث عام](https://example.com/search?q=villa).',
    ].join('\n');

    const { container } = render(<MarkdownText text={markdown} />);

    expect(screen.queryByRole('link')).not.toBeInTheDocument();
    expect(screen.getByText('رابط خبيث')).toBeInTheDocument();
    expect(screen.getByText('بيانات')).toBeInTheDocument();
    expect(screen.getByText('بحث عام')).toBeInTheDocument();
    expect(container.textContent).not.toContain('javascript:alert(1)');
    expect(container.textContent).not.toContain('رابط خبيث)');
  });

  it('never uses raw HTML injection and escapes script/img tags as text', () => {
    const payload =
      'نص عادي <script>window.__xss=true</script> و <img src="x" onerror="alert(1)" />';

    const { container } = render(<MarkdownText text={payload} />);

    expect(container.querySelector('script')).toBeNull();
    expect(container.querySelector('img')).toBeNull();
    expect(container.textContent).toContain('<script>window.__xss=true</script>');
    expect(container.textContent).toContain('<img src="x" onerror="alert(1)" />');
  });

  it('returns null when text is empty or whitespace', () => {
    const { container, rerender } = render(<MarkdownText text="" />);
    expect(container).toBeEmptyDOMElement();

    rerender(<MarkdownText text={'   \n\t  '} />);
    expect(container).toBeEmptyDOMElement();

    rerender(<MarkdownText text="   " />);
    expect(container).toBeEmptyDOMElement();
  });
});
