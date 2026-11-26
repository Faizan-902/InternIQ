function pdfText(text: string) {
  return text.normalize('NFKD').replace(/\p{Mark}/gu, '').replace(/[—–]/g, '-').replace(/[^\x20-\x7e]/g, '?');
}

export async function createResumePdf(name: string, details: string, heading: string, bullets: string[], skills: string[]): Promise<Blob> {
  const { PDFDocument, StandardFonts } = await import('pdf-lib');
  const document = await PDFDocument.create();
  const regular = await document.embedFont(StandardFonts.Helvetica);
  const bold = await document.embedFont(StandardFonts.HelveticaBold);
  const lines = [
    { text: name || 'Candidate résumé', heading: true },
    { text: details }, { text: '' }, { text: heading, heading: true }, { text: '' },
    ...bullets.flatMap((text) => [{ text: `- ${text}` }, { text: '' }]),
    { text: 'CORE SKILLS', heading: true }, { text: skills.join(', ') },
  ];
  let page = document.addPage([612, 792]);
  let y = 735;
  for (const line of lines) {
    const size = line.heading ? 14 : 10.5;
    const font = line.heading ? bold : regular;
    const segments = pdfText(line.text).match(/.{1,77}(?:\s|$)|.{1,77}/g) ?? [''];
    for (const segment of segments) {
      if (y < 57) {
        page = document.addPage([612, 792]);
        y = 735;
      }
      page.drawText(segment.trim(), { x: 54, y, size, font });
      y -= size + 6;
    }
  }
  document.setTitle(pdfText(name ? `${name} — Tailored Résumé` : 'Tailored résumé'));
  const bytes = await document.save();
  return new Blob([new Uint8Array(bytes)], { type: 'application/pdf' });
}
