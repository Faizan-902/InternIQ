import { notFound, redirect } from 'next/navigation';

export default async function PortalPage({ params }: { params: Promise<{ portal?: string[] }> }) {
  const { portal } = await params;
  if (!portal?.length) redirect('/app/profile');
  const [view, id] = portal;
  if ((view === 'apply' || view === 'studio') && portal.length === 2 && id) return null;
  if (portal.length === 1 && ['profile', 'discover', 'tracker', 'apply'].includes(view)) return null;
  notFound();
}
