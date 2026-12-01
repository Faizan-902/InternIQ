import { recordDecision, saveTrackerNotes, deleteTrackerRecord } from '../../lib/api/tracker';
import { useState } from 'react';
import { Modal } from '../../components/Modal';
import { deadlineLabel, downloadResume } from '../../lib/downloadResume';
import { useAppStore } from '../../store/useAppStore';
import type { ApplicationStatus, TrackerItem } from '../../types';

const statuses: ApplicationStatus[] = ['Saved', 'Packet Approved', 'Applied', 'Shortlisted', 'Interview', 'Rejected'];
type Pending = { item: TrackerItem; status?: ApplicationStatus };

function TrackerNotes({ item }: { item: TrackerItem }) {
  const [notes, setNotes] = useState(item.notes ?? '');
  const [error, setError] = useState('');
  return <form onSubmit={event => { event.preventDefault(); void saveTrackerNotes(item.opportunityId, notes.trim()).catch(error => setError((error as Error).message)); }}>
    <textarea aria-label={`Notes for ${item.company}`} value={notes} maxLength={1000} onChange={(event) => setNotes(event.target.value)} />
    {error && <p role="alert">{error}</p>}
    <button className="text-action" disabled={notes.trim() === (item.notes ?? '')}>Save notes</button>
  </form>;
}

export function PortalTrackerView() {
  const { trackerItems, packets, profile, opportunities, selectOpportunity, setView } = useAppStore();
  const [filter, setFilter] = useState<ApplicationStatus | 'All'>('All');
  const [notice, setNotice] = useState('');
  const [pending, setPending] = useState<Pending | null>(null);
  const items = filter === 'All' ? trackerItems : trackerItems.filter((item) => item.status === filter);

  return (
    <div className="scene-copy portal-content tracker-panel">
      <div className="scene-index">04 // Application tracker</div>
      <h1>Application <em>tracker.</em></h1>
      <div className="portal-inline-actions">{(['All', ...statuses] as const).map((status) =>
        <button key={status} className="pill" aria-pressed={filter === status} onClick={() => setFilter(status)}>{status}</button>)}</div>
      <div className="tracker-table">
        <table>
          <thead><tr><th>Opportunity</th><th>Status</th><th>Deadline</th><th>Notes</th><th>Actions</th></tr></thead>
          <tbody>{items.map((item) => {
            const packet = item.packetSnapshot ?? packets[item.opportunityId];
            const listing = opportunities.find((option) => option.id === item.opportunityId);
            return <tr key={item.id}>
              <th scope="row">{item.company}<small>{item.role}</small></th>
              <td><select aria-label={`Status for ${item.company}`} value={item.status}
                onChange={(event) => setPending({ item, status: event.target.value as ApplicationStatus })}>
                {statuses.map((status) => <option key={status}>{status}</option>)}
              </select></td>
              <td>{deadlineLabel(item.deadlineDate)}</td>
              <td><TrackerNotes item={item} /></td>
              <td><div className="tracker-actions">
                {listing && <button className="text-action" onClick={() => { selectOpportunity(listing); setView('app-apply'); }}>View packet</button>}
                {packet?.profileFactsVerified && <button className="text-action" onClick={() => {
                  void downloadResume(item.resumeProfile ?? profile, packet, item.company, item.role).catch(() => setNotice('The PDF could not be generated.'));
                }}>Download PDF</button>}
                <button className="text-action" onClick={() => setPending({ item })}>Delete</button>
              </div></td>
            </tr>;
          })}</tbody>
        </table>
        {!items.length && <p className="listing-empty">No applications to show.</p>}
      </div>
      {notice && <p role="status">{notice}</p>}
      {pending && <Modal title={pending.status ? 'Confirm status change' : 'Delete tracker entry'} onClose={() => setPending(null)}>
        <p>{pending.status ? `Change the application for ${pending.item.company} to ${pending.status}?` : `Delete the tracker entry for ${pending.item.company}?`}</p>
        <button className="pill pill--light" onClick={() => {
          void (pending.status ? recordDecision(pending.item.opportunityId, pending.status, pending.item.packetSnapshot) : deleteTrackerRecord(pending.item.opportunityId)).then(() => setPending(null)).catch(error => setNotice((error as Error).message));
        }}>{pending.status ? 'Confirm change' : 'Delete entry'}</button>
      </Modal>}
    </div>
  );
}
