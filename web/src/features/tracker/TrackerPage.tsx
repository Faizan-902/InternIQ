import { useState } from 'react';
import { Modal } from '../../components/Modal';
import { deleteTrackerRecord, recordDecision, saveTrackerNotes } from '../../lib/api/tracker';
import { deadlineLabel, downloadResume, triggerTextDownload } from '../../lib/downloadResume';
import { exportDeadlineIcs } from '../../lib/reminders';
import { useAppStore } from '../../store/useAppStore';
import type { ApplicationStatus, TailoredPacket, TrackerItem } from '../../types';

const statuses: ApplicationStatus[] = [
  'Saved',
  'Preparing',
  'Packet Approved',
  'Applied',
  'Shortlisted',
  'Interview',
  'Offer',
  'Rejected',
  'Withdrawn',
];
type Pending = { item: TrackerItem; status?: ApplicationStatus };

function TrackerNotes({ item }: { item: TrackerItem }) {
  const [notes, setNotes] = useState(item.notes ?? '');
  const [error, setError] = useState('');
  return (
    <form
      className="tracker-notes-form"
      onSubmit={(event) => {
        event.preventDefault();
        void saveTrackerNotes(item.opportunityId, notes.trim()).catch((err) => setError((err as Error).message));
      }}
    >
      <textarea
        aria-label={`Notes for ${item.company}`}
        rows={3}
        placeholder="Add follow-up notes or dates…"
        value={notes}
        maxLength={1000}
        onChange={(event) => setNotes(event.target.value)}
      />
      {error && <p className="upload-error" role="alert">{error}</p>}
      <button className="text-action" disabled={notes.trim() === (item.notes ?? '')}>
        Save notes
      </button>
    </form>
  );
}

export function TrackerPage() {
  const { trackerItems, packets, profile, opportunities } = useAppStore();
  const [filter, setFilter] = useState<ApplicationStatus | 'All'>('All');
  const [notice, setNotice] = useState('');
  const [pending, setPending] = useState<Pending | null>(null);
  const [viewed, setViewed] = useState<{ item: TrackerItem; packet: TailoredPacket } | null>(null);
  const items = filter === 'All' ? trackerItems : trackerItems.filter((item) => item.status === filter);

  const icsAll = exportDeadlineIcs(
    trackerItems.map((item) => ({
      id: item.opportunityId,
      company: item.company,
      role: item.role,
      deadlineDate: item.deadlineDate,
      applyUrl: opportunities.find((opt) => opt.id === item.opportunityId)?.applyUrl,
    })),
  );

  return (
    <div className="scene-copy portal-content tracker-panel">
      <div className="scene-index">04 // Application tracker</div>
      <h1>
        Application <em>tracker.</em>
      </h1>
      <div className="portal-inline-actions tracker-toolbar">
        {(['All', ...statuses] as const).map((status) => (
          <button key={status} className="pill" aria-pressed={filter === status} onClick={() => setFilter(status)}>
            {status}
          </button>
        ))}
        {icsAll && (
          <button
            type="button"
            className="pill tracker-export-btn"
            onClick={() => {
              triggerTextDownload('interniq-deadlines.ics', icsAll, 'text/calendar');
              setNotice('Calendar deadline reminders (.ics) exported.');
            }}
          >
            Export deadlines (.ics)
          </button>
        )}
      </div>
      <div className="tracker-table">
        <table>
          <thead>
            <tr>
              <th>Opportunity</th>
              <th>Status</th>
              <th>Deadline</th>
              <th>Notes</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            {items.map((item) => {
              const packet = item.packetSnapshot ?? packets[item.opportunityId];
              return (
                <tr key={item.id}>
                  <th scope="row">
                    {item.company}
                    <small>{item.role}</small>
                  </th>
                  <td>
                    <select
                      aria-label={`Status for ${item.company}`}
                      value={item.status}
                      onChange={(event) => setPending({ item, status: event.target.value as ApplicationStatus })}
                    >
                      {statuses.map((status) => (
                        <option key={status}>{status}</option>
                      ))}
                    </select>
                  </td>
                  <td>{deadlineLabel(item.deadlineDate)}</td>
                  <td>
                    <TrackerNotes item={item} />
                  </td>
                  <td>
                    <div className="tracker-actions">
                      {packet && (
                        <button
                          className="text-action"
                          onClick={() => setViewed({ item, packet })}
                        >
                          View packet
                        </button>
                      )}
                      {packet?.profileFactsVerified && (
                        <button
                          className="text-action"
                          onClick={() => {
                            void downloadResume(item.resumeProfile ?? profile, packet, item.company, item.role).catch(
                              () => setNotice('The PDF could not be generated.'),
                            );
                          }}
                        >
                          Download PDF
                        </button>
                      )}
                      <button className="text-action" onClick={() => setPending({ item })}>
                        Delete
                      </button>
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
        {!items.length && <p className="listing-empty">No applications to show.</p>}
      </div>
      {notice && <p className="portal-toast" role="status">{notice}</p>}
      {viewed && (
        <Modal title="Saved application packet" onClose={() => setViewed(null)}>
          <p>{viewed.item.company} · {viewed.item.role} · Recorded {viewed.item.timestamp}</p>
          <p>This is a saved record. Check current eligibility and source availability before preparing another application.</p>
          <h3>Tailored résumé bullets</h3>
          <ul>{viewed.packet.tailoredBullets.map((bullet, index) => <li key={index}>{bullet}</li>)}</ul>
          <label className="saved-packet-letter">Saved cover letter<textarea aria-label="Saved cover letter" readOnly rows={12} value={viewed.packet.coverLetter} /></label>
          {viewed.packet.sourceVerification && <p className="match-note">Source evidence at review: {viewed.packet.sourceVerification.reason}</p>}
        </Modal>
      )}
      {pending && (
        <Modal title={pending.status ? 'Confirm status change' : 'Delete tracker entry'} onClose={() => setPending(null)}>
          <p>
            {pending.status
              ? `Change the application for ${pending.item.company} to ${pending.status}?`
              : `Delete the tracker entry for ${pending.item.company}?`}
          </p>
          <button
            className="pill pill--light"
            onClick={() => {
              void (
                pending.status
                  ? recordDecision(pending.item.opportunityId, pending.status, pending.item.packetSnapshot)
                  : deleteTrackerRecord(pending.item.opportunityId)
              )
                .then(() => setPending(null))
                .catch((err) => setNotice((err as Error).message));
            }}
          >
            {pending.status ? 'Confirm change' : 'Delete entry'}
          </button>
        </Modal>
      )}
    </div>
  );
}
