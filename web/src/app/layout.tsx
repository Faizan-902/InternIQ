import type { Metadata } from 'next';
import localFont from 'next/font/local';
import { Site } from '../components/Site';
import './site.css';

const inter = localFont({
  src: '../../node_modules/@fontsource-variable/inter/files/inter-latin-wght-normal.woff2',
  variable: '--font',
  weight: '100 900',
  display: 'swap',
});
const mono = localFont({
  src: '../../node_modules/@fontsource-variable/jetbrains-mono/files/jetbrains-mono-latin-wght-normal.woff2',
  variable: '--mono',
  weight: '100 800',
  display: 'swap',
});

export const metadata: Metadata = {
  title: 'InternIQ — Internship discovery by Team HumanBot',
  description: 'Explore internships, review eligibility evidence, and prepare applications with InternIQ, a Team HumanBot group project.',
};

export default function Layout({children}: Readonly<{children:React.ReactNode}>) {
  return <html lang="en" className={`${inter.variable} ${mono.variable}`}><body><Site>{children}</Site></body></html>;
}
