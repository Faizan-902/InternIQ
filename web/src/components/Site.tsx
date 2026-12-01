'use client';

import { useState, type ReactNode } from 'react';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { ArrowUpRight, Menu, ScanLine } from 'lucide-react';
import { StudentWorkspace } from '../features/workspace/StudentWorkspace';

const publicLinks = [
  ['/#workflow', 'Workflow'],
  ['/#discover', 'Match demo'],
] as const;

const portalLinks = [
  ['/app/profile', 'Profile'],
  ['/app/discover', 'Discover'],
  ['/app/apply', 'Apply'],
  ['/app/tracker', 'Tracker'],
] as const;

export function Site({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const workspace = pathname.startsWith('/app/');
  const [menuOpen, setMenuOpen] = useState(false);
  const links = workspace ? portalLinks : publicLinks;

  return (
    <>
      <a href="#main" className="skip-link">
        Skip to content
      </a>
      <header className={`topbar ${workspace ? 'topbar-workspace' : ''}`}>
        <div className="topbar-inner">
          <Link href="/" className="wordmark" onClick={() => setMenuOpen(false)}>
            <ScanLine aria-hidden="true" size={24} />
            InternIQ
          </Link>
          <button
            className="nav-toggle"
            type="button"
            aria-expanded={menuOpen}
            aria-controls="site-menu"
            onClick={() => setMenuOpen(!menuOpen)}
          >
            <Menu size={18} aria-hidden="true" /> Menu
          </button>
          <nav
            id="site-menu"
            data-open={menuOpen}
            aria-label={workspace ? 'Student portal' : 'Project navigation'}
          >
            {links.map(([href, label]) => (
              <Link
                href={href}
                key={href}
                onClick={() => setMenuOpen(false)}
                aria-current={workspace && (pathname === href || pathname.startsWith(href + '/')) ? 'page' : undefined}
              >
                {label}
              </Link>
            ))}
          </nav>
          {!workspace && (
            <Link href="/app/profile" className="header-cta" onClick={() => setMenuOpen(false)}>
              Open portal <ArrowUpRight aria-hidden="true" size={15} />
            </Link>
          )}
        </div>
      </header>
      <main id="main" className={workspace ? 'workspace' : ''} tabIndex={-1}>
        {workspace ? <StudentWorkspace pathname={pathname} /> : children}
      </main>
    </>
  );
}
